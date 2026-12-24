"""Artist retopo, inside Blender: the colours of the drawn skin round an eye and a mouth, and of what a moving eyelid shows (blender_artretopo_bake.py calls them).

lid_colour: a lid is drawn, so pinned, so "invented" to the bake, and its colour would be spread in from the skin round the eye:
a drab mixture. artretopo_tint.lid chooses: on with what shows of it at rest, or, hidden under a brow, the brow's colour just above its edge.
rim_colour, lip_colour: the drawn skin round an eye, and of closed lips, takes the sculpt's own colour beside it.
bake_eye: seen from outside, the part of an eyeball behind the skin reads the SKIN in front of it: a strip of brow painted on the
ball, there as soon as the lid opens past its rest. That part is baked from the sculpt's own ball under the skin, and what the
sculpt has not (a fused one) takes the nearest colour on the ball.
without_ball, unseen: a lid that is its own piece. Baked from the whole sculpt, its part under the brow would find the eyeball
below it and take the eye's colour: it is baked with no eyeball there, and what does not show at rest is spread from what does."""
import os

import bmesh
import bpy
import mathutils
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc
from mathutils.kdtree import KDTree

import artretopo_tint as TINT
import blender_artretopo_common as C


def _tree(P):
    kd = KDTree(len(P))
    for i, p in enumerate(P):
        kd.insert(p, i)
    kd.balance(); return kd


def _shows(P, N, c, R, skin) -> bool:
    """a lid's point the sculpt has a colour for: on its outer face, with none of `skin` (a BVHTree) out from it"""
    if N.dot(P - c) < 0.3 * R:
        return False                                    # the lining, the rim: no skin of the sculpt's
    u = (P - c).normalized()
    return skin.ray_cast(P + u * 0.01 * R, u, 0.8 * R)[0] is None


def _ball_of(o, eyes):
    """the eyeball a lid is on: the nearest to its middle"""
    m = sum((v.co for v in o.data.vertices), mathutils.Vector()) / len(o.data.vertices)
    return min(eyes, key=lambda e: (mathutils.Vector(e["c"]) - m).length)


def unseen(o, skin, eyes) -> dict:
    """{vertex: 1.0} of a lid piece that no colour can be read for; empty when that is all of it (nothing to spread from then)"""
    e = _ball_of(o, eyes); c = mathutils.Vector(e["c"])
    got = {v.index: 1.0 for v in o.data.vertices if not _shows(v.co, v.normal, c, e["R"], skin)}
    return got if len(got) < len(o.data.vertices) else {}


def without_ball(full, o, eyes):
    """the sculpt less the eyeball under the lid o, as an object. A lid lies 3 % outside its ball; 1.5 % leaves the ball's own bumps out"""
    e = _ball_of(o, eyes)
    return _less(full, lambda at, nr: np.linalg.norm(at - np.array(e["c"]), axis=1) > 1.015 * e["R"], "no_ball")


def _less(full, keep, name):
    """full's faces that keep(centres, normals) says, as an object; None under 20 of them"""
    me = full.data; n = len(me.polygons); at, nr = np.empty(n * 3), np.empty(n * 3)
    me.polygons.foreach_get("center", at); me.polygons.foreach_get("normal", nr); k = keep(at.reshape(-1, 3), nr.reshape(-1, 3))
    if k.sum() < 20:
        return None
    o = full.copy(); o.data = me.copy(); o.name = name; bpy.context.scene.collection.objects.link(o)
    bm = bmesh.new(); bm.from_mesh(o.data); bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.nonzero(~k)[0]], context="FACES"); bm.to_mesh(o.data); bm.free()
    return o


def _near_eyes(high, balls, k=1.7):
    return [v for v in high.data.vertices if any((v.co - c).length < k * R for c, R in balls)]


def lid_colour(low, high, share, eyes, lower=()) -> dict:
    """{vertex of low: linear colour} for every vertex that follows a lid (share over a half), eye by eye. lower: those of the lower lids"""
    layer = high.data.color_attributes; lid = [i for i, w in enumerate(share) if w > 0.5]
    if not layer or not lid or not eyes:
        return {}
    balls = [(mathutils.Vector(e["c"]), e["R"]) for e in eyes]; mine = {i: min(range(len(balls)), key=lambda k: (low.data.vertices[i].co - balls[k][0]).length) for i in lid}
    hv = _near_eyes(high, balls)
    if not hv:
        return {}
    kd = _tree([v.co for v in hv]); graph = bpy.context.evaluated_depsgraph_get(); got = {}
    skin, sculpt = BVHTree.FromObject(low, graph), BVHTree.FromObject(high, graph); col = lambda j: layer[0].data[j].color[:3]
    for k, (c, R) in enumerate(balls):
        L = [i for i in lid if mine[i] == k]; none = (np.nan,) * 3; own, above, edge, outer = [], [], [], []
        over = lambda w: _above(c + mathutils.Vector(w) * max(1, 1.02 * R / np.linalg.norm(w)), c, R, sculpt, high, col)       # outside the ball's own bumps
        frame = TINT.across(np.mean([low.data.vertices[i].co - c for i in L], axis=0), eyes[k].get("axis")) if L else None
        turn = {i: TINT.turned(np.array(low.data.vertices[i].co - c), frame) for i in L if low.data.vertices[i].normal.dot(low.data.vertices[i].co - c) >= 0.3 * R}
        front = {s: f([a for i, a in turn.items() if (i in lower) == s], default=0) for s, f in ((False, min), (True, max))}       # how far shut each lid stands at rest
        for i in L:
            v = low.data.vertices[i]; outer.append(v.normal.dot(v.co - c) >= 0.3 * R); j = None
            if _shows(v.co, v.normal, c, R, skin):
                j = next((j for _, j, d in kd.find_n(v.co, 24) if d < 0.15 * R and hv[j].normal.dot(v.normal) > 0.5), None)
            own.append(none if j is None else col(hv[j].index)); above.append(_above(v.co, c, R, sculpt, high, col) or none)
            edge.append(TINT.under_edge(np.array(v.co - c), frame, over, front[i in lower], i in lower) or none)
        if L:
            above = edge if np.isfinite(edge).any() else above              # skin that nowhere ends over the eye: straight out
            for i, q in zip(L, TINT.lid(np.array([low.data.vertices[i].co for i in L]), outer, own, above)):
                if np.isfinite(q).all():
                    got[i] = tuple(q)
    return got


def _above(p, c, R, sculpt, high, col):
    """the colour of the sculpt's skin straight out from the ball at p: the first of its faces met from below.
    None where there is none; nan across the midline: a big ball reaches over it, and the other half of the face may be another colour"""
    u = (p - c).normalized(); at, end = p + u * 0.002 * R, 0.8 * R
    while end > 0:
        hit, n, f, d = sculpt.ray_cast(at, u, end)
        if hit is None:
            return None
        if n.dot(u) > 0:
            if abs(c.x) > 0.3 * R and hit.x * c.x < 0:
                return (np.nan,) * 3
            return col(min(high.data.polygons[f].vertices, key=lambda j: (high.data.vertices[j].co - hit).length))
        at, end = hit + u * 1e-4, end - d - 1e-4
    return None


def rim_colour(low, high, drawn, eyes, reach) -> dict:
    """{vertex: linear colour} of the drawn skin round an eye, no further than `reach` from the sculpt's: the sculpt's own there.
    Spread along the rim instead, one side's colour ran round the whole eye"""
    layer = high.data.color_attributes
    if not layer or not eyes:
        return {}
    balls = [(mathutils.Vector(e["c"]), e["R"]) for e in eyes]; hv = _near_eyes(high, balls); got = {}
    if hv:
        kd = _tree([v.co for v in hv])
        for i in drawn:
            _, j, d = kd.find(low.data.vertices[i].co)
            if d < reach:
                got[i] = tuple(layer[0].data[hv[j].index].color[:3])
    return got


def lip_colour(low, high, drawn, lips, bag, reach) -> dict:
    """{vertex: linear colour} of the drawn skin of closed lips, no further than `reach` from the sculpt's skin: the sculpt's own there, between
    its vertices too (a coarse one's lie further apart than `reach`). A painted lip lies right on their line; spread from the skin round it, it came out in the cheek's colour"""
    layer = high.data.color_attributes; mine = TINT.lips(drawn, [tuple(e.vertices) for e in low.data.edges], lips, bag) if layer else (); got = {}
    if mine:
        skin = BVHTree.FromObject(high, bpy.context.evaluated_depsgraph_get())
        for i in mine:
            p, _, f, d = skin.find_nearest(low.data.vertices[i].co)
            if d < reach:
                js = high.data.polygons[f].vertices; w = poly_3d_calc([high.data.vertices[j].co for j in js], p)
                got[i] = tuple(sum(a * layer[0].data[j].color[k] for a, j in zip(w, js)) for k in range(3))
    return got


def pixels(img):
    """an image's texels, n x 4"""
    a = np.empty(img.size[0] * img.size[1] * 4, np.float32); img.pixels.foreach_get(a); return a.reshape(-1, 4)


def _places(o, res, bake_self):
    """each texel's place on o (its own coordinates), and whether it is inside an island"""
    P = np.array([v.co[:] for v in o.data.vertices]); lo, size = P.min(0), np.ptp(P, axis=0).max()
    ca = o.data.color_attributes.new("place", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.c_[(P - lo) / size, np.ones(len(P))].astype(np.float32).ravel())
    img = bpy.data.images.new("places", res, res, float_buffer=True, alpha=True); img.colorspace_settings.name = "Non-Color"
    bake_self(o, C.emission_material("place", "place"), img, 0); a = pixels(img); o.data.color_attributes.remove(o.data.color_attributes["place"])
    bpy.data.images.remove(img); return a[:, :3] * size + lo


def own_ball(full, e, margin):
    """the sculpt's own eyeball: its faces inside the ball (grown by margin) that look outward, as an object; None when there are none"""
    c = np.array(e["c"])

    def ball(at, nr):
        d = at - c; r = np.linalg.norm(d, axis=1)
        return (r < e["R"] + margin) & (r > 0.9 * e["R"]) & ((nr * d).sum(1) > 0.3 * r)
    return _less(full, ball, "own_ball")


def bake_eye(o, full, skin, e, margin, bake_onto, bake_self, D, res=512, extr=0.015, reach=0.045) -> int:
    """o's maps; how many of its texels lie behind the skin. skin: the sculpt with the balls cut out of it"""
    tag = o.name; got = {}; img = lambda k: bpy.data.images[k]
    ball = own_ball(full, e, margin)
    for name, src, far in (("behind", skin, extr), ("own", ball, reach)):
        if src is None:
            continue
        t = f"{tag}{name}"; bake_onto(o, src, t, res, extr, far)
        got[name] = {k: pixels(img(f"{t}_{k}")).copy() for k in ("color", "normal", "cover")}
        for k in ("color", "normal", "cover", "island"):
            os.remove(f"{D}/{t}_{k}.png")
    if ball is not None:
        bpy.data.objects.remove(ball)
    bake_onto(o, full, tag, res, extr, reach)
    now = {k: pixels(img(f"{tag}_{k}")).copy() for k in ("color", "normal", "cover")}; island = pixels(img(f"{tag}_island"))[:, 0] > 0.5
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
