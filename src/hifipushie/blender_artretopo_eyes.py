"""Artist retopo, inside Blender: the colours a moving eyelid shows (blender_artretopo_bake.py calls both).

lid_colour: a lid is drawn, so pinned, so "invented" to the bake, and its colour would be spread in from the skin round the eye:
a drab mixture. Where the lid shows at rest it lies on the sculpt's own, and that is its colour; its part under the brow goes on with the nearest
of that, not with the brow's.
bake_eye: seen from outside, the part of an eyeball behind the skin reads the SKIN in front of it: a strip of brow painted on the
ball, there as soon as the lid opens past its rest. That part is baked from the sculpt's own ball under the skin, and what the
sculpt has not (a fused one) takes the nearest colour on the ball."""
import os

import bpy
import mathutils
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

import blender_artretopo_common as C


def _tree(P):
    kd = KDTree(len(P))
    for i, p in enumerate(P):
        kd.insert(p, i)
    kd.balance(); return kd


def lid_colour(low, high, share, eyes) -> dict:
    """{vertex of low: linear colour} for every vertex that follows a lid (share over a half)"""
    layer = high.data.color_attributes; lid = [i for i, w in enumerate(share) if w > 0.5]
    if not layer or not lid or not eyes:
        return {}
    balls = [(mathutils.Vector(e["c"]), e["R"]) for e in eyes]; mine = {i: min(balls, key=lambda b: (low.data.vertices[i].co - b[0]).length) for i in lid}
    hv = [v for v in high.data.vertices if any((v.co - c).length < 1.7 * R for c, R in balls)]
    if not hv:
        return {}
    kd = _tree([v.co for v in hv]); got = {}; skin = BVHTree.FromObject(low, bpy.context.evaluated_depsgraph_get())
    for i in lid:
        v = low.data.vertices[i]; c, R = mine[i]
        if v.normal.dot(v.co - c) < 0.3 * R:
            continue                                    # the lining, the rim: no skin of the sculpt's
        out_ = (v.co - c).normalized()
        if skin.ray_cast(v.co + out_ * 0.01 * R, out_, 0.8 * R)[0] is not None:
            continue                                    # under the brow
        j = next((j for _, j, d in kd.find_n(v.co, 24) if d < 0.15 * R and hv[j].normal.dot(v.normal) > 0.5), None)
        if j is not None:
            got[i] = tuple(layer[0].data[hv[j].index].color[:3])
    if got:
        at = list(got); near = _tree([low.data.vertices[i].co for i in at])
        for i in set(lid) - set(got):
            got[i] = got[at[near.find(low.data.vertices[i].co)[1]]]
    return got


def _pixels(img):
    a = np.empty(img.size[0] * img.size[1] * 4, np.float32); img.pixels.foreach_get(a); return a.reshape(-1, 4)


def _places(o, res, bake_self):
    """each texel's place on o (its own coordinates), and whether it is inside an island"""
    P = np.array([v.co[:] for v in o.data.vertices]); lo, size = P.min(0), np.ptp(P, axis=0).max()
    ca = o.data.color_attributes.new("place", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.c_[(P - lo) / size, np.ones(len(P))].astype(np.float32).ravel())
    img = bpy.data.images.new("places", res, res, float_buffer=True, alpha=True); img.colorspace_settings.name = "Non-Color"
    bake_self(o, C.emission_material("place", "place"), img, 0); a = _pixels(img); o.data.color_attributes.remove(o.data.color_attributes["place"])
    bpy.data.images.remove(img); return a[:, :3] * size + lo


def own_ball(full, e, margin):
    """the sculpt's own eyeball: its faces inside the ball (grown by margin) that look outward, as an object; None when there are none"""
    c = np.array(e["c"]); me = full.data; n = len(me.polygons); at, nr = np.empty(n * 3), np.empty(n * 3)
    me.polygons.foreach_get("center", at); me.polygons.foreach_get("normal", nr); d = at.reshape(-1, 3) - c; r = np.linalg.norm(d, axis=1)
    keep = (r < e["R"] + margin) & (r > 0.9 * e["R"]) & ((nr.reshape(-1, 3) * d).sum(1) > 0.3 * r)
    if keep.sum() < 20:
        return None
    o = full.copy(); o.data = me.copy(); o.name = "own_ball"; bpy.context.scene.collection.objects.link(o)
    import bmesh
    bm = bmesh.new(); bm.from_mesh(o.data); bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.nonzero(~keep)[0]], context="FACES"); bm.to_mesh(o.data); bm.free()
    return o


def bake_eye(o, full, skin, e, margin, bake_onto, bake_self, D, res=512, extr=0.015, reach=0.045) -> int:
    """o's maps; how many of its texels lie behind the skin. skin: the sculpt with the balls cut out of it"""
    tag = o.name; got = {}; img = lambda k: bpy.data.images[k]
    ball = own_ball(full, e, margin)
    for name, src, far in (("behind", skin, extr), ("own", ball, reach)):
        if src is None:
            continue
        t = f"{tag}{name}"; bake_onto(o, src, t, res, extr, far)
        got[name] = {k: _pixels(img(f"{t}_{k}")).copy() for k in ("color", "normal", "cover")}
        for k in ("color", "normal", "cover", "island"):
            os.remove(f"{D}/{t}_{k}.png")
    if ball is not None:
        bpy.data.objects.remove(ball)
    bake_onto(o, full, tag, res, extr, reach)
    now = {k: _pixels(img(f"{tag}_{k}")).copy() for k in ("color", "normal", "cover")}; island = _pixels(img(f"{tag}_island"))[:, 0] > 0.5
    behind = got["behind"]["cover"][:, 0] > 0.5; seen = island & ~behind & (now["cover"][:, 0] > 0.5); ok = seen.copy()
    if "own" in got:
        use = island & ~seen & (got["own"]["cover"][:, 0] > 0.5); ok |= use
        for k in ("color", "normal"):
            now[k][use] = got["own"][k][use]
    todo = np.nonzero(island & ~ok)[0]
    if ok.any() and len(todo):
        P = _places(o, res, bake_self); src = np.nonzero(ok)[0]; kd = _tree(P[src])
        near = src[[kd.find(P[i])[1] for i in todo]]; now["color"][todo] = now["color"][near]; now["normal"][todo] = (0.5, 0.5, 1, 1)
    now["cover"][island, :3] = 1
    for k, a in now.items():
        i = img(f"{tag}_{k}"); i.pixels.foreach_set(a.ravel()); i.update(); i.save()
    return int((island & behind).sum())
