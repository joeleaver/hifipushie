"""Artist retopo, step 2 (Blender): subdivide the cage, PRESS it onto the sculpt, relax, check for folds, render wires.
    blender -b --factory-startup --python blender_artretopo_press.py -- job.json
job: dir, cage / out (default cage / low; a separate part: part_<name>_cage / part_<name>_low, no LOD1), high (the sculpt to press onto: high_body.ply when props were cut), levels (Catmull-Clark levels before
pressing), relax (smooth-and-press rounds), after (extra subdivision levels AFTER pressing, unpressed: the form;
then the pressed mesh is also LOD1), centre, scale (render framing).
Reads cage.ply + cage_{pinned,seams,groups}.json (and cage_lines.json, cage_drawn.json); writes low.ply, low_seams.json, low_groups.json, low_invented.json,
lod1.ply + lod1_{seams,groups}.json (when after > 0), press.json (numbers), wire_{cage,low}_{front,side,back,3q}.png.

Pressing is ALONG each vertex's normal, both ways (shrinkwrap PROJECT, limit 3 cm), so thin and touching parts keep
their own side; a vertex nearest to the back of a thin wall (the socket's, a few mm behind a brow) goes to the wall's front (artretopo_onto;
press.json's through_a_wall: how many at the first press); nearest-point folds thin cupped ears and touching armpits. (mode "nearest" presses
to the nearest point instead: only for a test.) Pinned cage vertices (cage_pinned.json: invented
surfaces) and the lids (groups lid, lid_low) carry press weight 0 (subdivision interpolates them); a lid's vertices the cage didn't pin that lie on
the sculpt's skin (a brow that is the lid) aren't written as invented: press.json's lid_on_skin. Not those of a lid `Cage.lid` was given
(cage_drawn.json), nor where other skin of the cage lies on the sculpt there: a shell under its brow (artretopo_onto.on_skin); the `freeze` group (the designed mouth) isn't relaxed.
eyes ([{c, R}]) and lid (this part is a lid: none of it is pressed): the lids' outer face (groups lid, lid_low) is held outside the eyeball after every
subdivision, which draws it inside. press.json's lids_held_off_ball: how many vertices moved for it.
Before the last subdivision (after), which is not pressed, the pressed points move out by what it will take, so the FORM lies on the sculpt
(artretopo_round); LOD1 has the points from before that, on the sculpt, but the pinned ones of the cage's lines (`Cage.follow`: a rim, a lip) where the full mesh has them. press.json's rounded_out_mm: the furthest one moved.
A cage with EVERY vertex pinned (a designed part, or a wholly designed body) is not relaxed: press.json gets
relax_skipped. press.json's unreached: pressed vertices with no sculpt within 3 cm along their normal (the cage is too far off there).
Fold check: a face whose normal disagrees with the nearest sculpt normal (dot < 0.2), invented faces skipped."""
import json
import os
import sys

import bpy
import bmesh
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import artretopo_extra as EXTRA  # noqa: E402
import artretopo_onto as ONTO  # noqa: E402
import artretopo_round as ROUND  # noqa: E402
import blender_artretopo_common as C  # noqa: E402

DRAWN_G, LINE_G, BAG_G = "press: drawn", "press: line", ("press: lips", "press: bag")      # this script's own vertex groups: a cage's may be called anything a person would write
REACH = 0.03                    # how far along its normal a vertex looks for the sculpt (metres)
J = C.job(); D = J["dir"]; LEVELS = J.get("levels", 1); RELAX = J.get("relax", 6); AFTER = J.get("after", 1)
CN, ON = J.get("cage", "cage"), J.get("out", "low")      # a separate part: part_<name>_cage -> part_<name>_low
sc = C.reset()
high = C.load_ply(f"{D}/{J.get('high', 'high.ply')}", "high")
cage = C.load_ply(f"{D}/{CN}.ply", "cage")
bvh = BVHTree.FromObject(high, bpy.context.evaluated_depsgraph_get())
bm = bmesh.new(); bm.from_mesh(high.data); OUT = 1 if bm.calc_volume(signed=True) >= 0 else -1; bm.free()       # -1: a sculpt wound inside out
bm = bmesh.new(); bm.from_mesh(cage.data); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
if bm.calc_volume(signed=True) < 0:      # recalc guesses the side; a closed cage's signed volume doesn't
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
out = {"cage_volume": round(bm.calc_volume(signed=True), 5)}
bm.to_mesh(cage.data); bm.free()

pin = set(json.load(open(f"{D}/{CN}_pinned.json"))) if os.path.exists(f"{D}/{CN}_pinned.json") else set()
GROUPS = json.load(open(f"{D}/{CN}_groups.json")) if os.path.exists(f"{D}/{CN}_groups.json") else {}
# a lid keeps the ball it is drawn on: pressed, its part under the brow would go to the brow's outside and come out of the head as it turns
LID = {int(i) for _, g in EXTRA.LIDS.values() for i in GROUPS.get(g, []) if not isinstance(GROUPS[g], dict) or GROUPS[g][i] > 0}
if J.get("lid"):                # a lid that is its own piece: all of it
    LID = set(range(len(cage.data.vertices)))
PINNED = set(pin)                                                     # what the cage itself pinned
DRAWN = PINNED | (LID if J.get("lid") else set(json.load(open(f"{D}/{CN}_drawn.json"))) if os.path.exists(f"{D}/{CN}_drawn.json") else set())
pin |= LID
if LID:
    fz = GROUPS.get("freeze", {}); GROUPS["freeze"] = {**(fz if isinstance(fz, dict) else {i: 1.0 for i in fz}), **{i: 1.0 for i in LID}}
g = cage.vertex_groups.new(name="press")
g.add([v.index for v in cage.data.vertices if v.index not in pin], 1.0, "REPLACE")
if pin:
    g.add(sorted(pin), 0.0, "REPLACE")
g = cage.vertex_groups.new(name=DRAWN_G); g.add([v.index for v in cage.data.vertices], 0.0, "REPLACE")
if DRAWN:
    g.add(sorted(DRAWN), 1.0, "REPLACE")
LINES = json.load(open(f"{D}/{CN}_lines.json")) if os.path.exists(f"{D}/{CN}_lines.json") else {}
ONLINE = sorted({i for it in LINES.values() for i in it["loop"]} & PINNED); g = cage.vertex_groups.new(name=LINE_G); g.add([v.index for v in cage.data.vertices], 0.0, "REPLACE")
if ONLINE:                      # subdivided, the points between two of a line's are on it too
    g.add(ONLINE, 1.0, "REPLACE")
BAG = json.load(open(f"{D}/{CN}_bag.json")) if ON == "low" and os.path.exists(f"{D}/{CN}_bag.json") else None
for name in BAG_G if BAG else ():
    g = cage.vertex_groups.new(name=name); g.add([v.index for v in cage.data.vertices], 0.0, "REPLACE"); g.add(BAG[name[7:]], 1.0, "REPLACE")
SEAMS = json.load(open(f"{D}/{CN}_seams.json")) if os.path.exists(f"{D}/{CN}_seams.json") else []
want = {tuple(sorted(e)) for e in SEAMS}
for e in cage.data.edges:
    if tuple(sorted(e.vertices)) in want:
        e.use_seam = True
for name, ids in GROUPS.items():
    gg = cage.vertex_groups.new(name=name); gg.add([v.index for v in cage.data.vertices], 0.0, "REPLACE")
    if isinstance(ids, dict):
        for i, w in ids.items():
            gg.add([int(i)], float(w), "REPLACE")
    else:
        gg.add(ids, 1.0, "REPLACE")
low = cage.copy(); low.data = cage.data.copy(); low.name = "low"; sc.collection.objects.link(low)
if LEVELS:                      # 0: the cage is already as fine as the pressed mesh is to be
    sub = low.modifiers.new("sub", "SUBSURF"); sub.levels = sub.render_levels = LEVELS
    C.apply_mod(low, sub)


def press(o, nearest=False):
    """onto the sculpt; returns how many vertices went through the back of a thin wall to its front"""
    P = [(v.co.copy(), v.normal.copy()) for v in o.data.vertices]
    sw = o.modifiers.new("sw", "SHRINKWRAP"); sw.target = high; sw.vertex_group = "press"
    if nearest:
        sw.wrap_method = "NEAREST_SURFACEPOINT"
    else:
        sw.wrap_method = "PROJECT"; sw.use_negative_direction = True; sw.use_positive_direction = True
        sw.project_limit = REACH; sw.cull_face = "OFF"
    C.apply_mod(o, sw)
    if nearest:
        return 0
    gp = o.vertex_groups["press"].index; through = 0
    for v, (p, n) in zip(o.data.vertices, P):
        w = next((x.weight for x in v.groups if x.group == gp), 0.0); hits = along(p, n) if w > 0 else []
        t = ONTO.choose(hits)
        if t is not None and t != min((h[0] for h in hits), key=abs):
            v.co = p + w * t * n; through += 1
    o.data.update()
    return through


def along(p, n):
    """every skin of the sculpt within reach of p along n, both ways: [(distance, cosine between n and the skin's own normal)]"""
    out = []
    for s in (1, -1):
        gone = 0.0
        while gone < REACH:
            _, m, _, d = bvh.ray_cast(p + n * s * gone, n * s, REACH - gone)
            if d is None:
                break
            out.append((s * (gone + d), OUT * m.dot(n))); gone += d + 1e-5
    return out


def lids_over_ball(o):
    """the lids' outer face, pressed, pinned or subdivided into the eyeball, back outside it (artretopo_extra.over_ball)"""
    todo = [(g, 1 if k == "upper" else -1) for k, (_, g) in EXTRA.LIDS.items() if g in o.vertex_groups and not J.get("lid")] or [(None, 1)] * bool(J.get("lid"))
    if not J.get("eyes") or not todo:
        return 0
    P = np.array([v.co[:] for v in o.data.vertices]); Q = P; E = np.array([e.vertices[:] for e in o.data.edges])
    for g, up in todo:
        share = np.ones(len(P)) if g is None else np.array([sum(x.weight for x in v.groups if x.group == o.vertex_groups[g].index) for v in o.data.vertices])
        beside = np.zeros(len(P), bool); on = share > 0.01; beside[E[on[E].any(1)].ravel()] = True          # the brow's own edge
        Q = EXTRA.over_ball(Q, np.array([v.normal[:] for v in o.data.vertices]), share, J["eyes"], beside, up)
    o.data.vertices.foreach_set("co", Q.ravel()); o.data.update()
    return int((np.linalg.norm(Q - P, axis=1) > 1e-5).sum())


out["through_a_wall"] = press(low, nearest=J.get("mode") == "nearest")
if pin and len(pin) == len(cage.data.vertices):
    # a designed cage (a flat ribbon, a strap; any cage wholly pinned): nothing is pressed, so relax has nothing to settle and would only
    # smooth the designed outline away (it rounded a swallowtail notch into a curve)
    RELAX = 0; out["relax_skipped"] = "every cage vertex is pinned: the designed shape is kept"
for _ in range(RELAX):          # relax along the surface: smooth, then back onto the sculpt
    sm = low.modifiers.new("sm", "SMOOTH"); sm.factor = 0.5; sm.iterations = 2
    if "freeze" in low.vertex_groups:
        sm.vertex_group = "freeze"; sm.invert_vertex_group = True
    C.apply_mod(low, sm)
    press(low)
held = lids_over_ball(low)


def unreached(o):
    """the vertices to be pressed that no longer have the sculpt within reach along their normal: they stayed where the cage put
    them, and the bake finds nothing there either"""
    gp = o.vertex_groups["press"].index; out = []
    for v in o.data.vertices:
        if next((x.weight for x in v.groups if x.group == gp), 1.0) < 0.5:
            continue
        if bvh.find_nearest(v.co, REACH / 30)[0] is not None:       # on it: a ray from there may slip between two triangles
            continue
        if all(bvh.ray_cast(v.co - v.normal * 1e-5 * s, v.normal * s, REACH)[0] is None for s in (1, -1)):
            out.append(v.co.copy())
    return out


def rounded_onto(o):
    """o's points moved so that the last, unpressed subdivision lies on the sculpt instead of inside it (artretopo_round)"""
    t = o.copy(); t.data = o.data.copy(); sc.collection.objects.link(t); s = t.modifiers.new("s", "SUBSURF"); s.levels = s.render_levels = 1
    n = len(o.data.vertices); gp = o.vertex_groups["press"].index

    def surface(X):                 # Blender's own subdivision: its first vertices lie over the mesh's own
        t.data.vertices.foreach_set("co", X.ravel()); t.data.update(); t.update_tag()
        me = t.evaluated_get(bpy.context.evaluated_depsgraph_get()).data; P, N = np.empty(3 * len(me.vertices)), np.empty(3 * len(me.vertices))
        me.vertices.foreach_get("co", P); me.vertices.foreach_get("normal", N); return P.reshape(-1, 3)[:n], N.reshape(-1, 3)[:n]

    def nearest(P):
        h = [bvh.find_nearest(p) for p in P.tolist()]; return np.array([x[0][:] for x in h]), OUT * np.array([x[1][:] for x in h])

    P = np.array([v.co[:] for v in o.data.vertices]); w = [next((x.weight for x in v.groups if x.group == gp), 0.0) for v in o.data.vertices]
    X = ROUND.fit(P, w, surface, nearest); bpy.data.objects.remove(t)
    o.data.vertices.foreach_set("co", X.ravel()); o.data.update()
    return round(1e3 * float(np.linalg.norm(X - P, axis=1).max()), 1)


def lid_skin(o, ids):
    """those of ids (the lids and what is pinned) that are the sculpt's own skin, a brow that is the lid itself: the bake reads their colour there"""
    gd = o.vertex_groups[DRAWN_G].index; vs = o.data.vertices; faces = [tuple(p.vertices) for p in o.data.polygons]; mine = {i: set() for i in ids}
    for k, f in enumerate(faces):
        for i in mine.keys() & f:
            mine[i].add(k)
    cage_skin = BVHTree.FromPolygons([v.co[:] for v in vs], faces)

    def taken(i, t):                # other skin of the cage lies on the sculpt there
        _, _, k, gap = cage_skin.find_nearest(vs[i].co + t * vs[i].normal); return k not in mine[i] and ONTO.other_nearer(t, gap)
    free = [i for i in ids if next((x.weight for x in vs[i].groups if x.group == gd), 0.0) < 0.5]
    return {i for i in free if ONTO.on_skin(along(vs[i].co, vs[i].normal), lambda t: taken(i, t))}


def export_ply(o, path):
    for k in (DRAWN_G, LINE_G, *BAG_G):
        if k in o.vertex_groups:
            o.vertex_groups.remove(o.vertex_groups[k])
    C.select_only(o)
    bpy.ops.wm.ply_export(filepath=path, export_selected_objects=True, export_colors="NONE", export_uv=False,
                          export_normals=False, apply_modifiers=True)


missed = unreached(low); out["unreached"] = len(missed)
if missed:
    out["unreached_at"] = [[round(x, 3) for x in p] for p in missed[:12]]
if AFTER and ON == "low":   # the coarse pressed mesh is LOD1 (same loops); the FORM is it subdivided further, unpressed
    coarse = low.copy(); coarse.data = low.data.copy(); sc.collection.objects.link(coarse)
    json.dump([list(e.vertices) for e in low.data.edges if e.use_seam], open(f"{D}/lod1_seams.json", "w"))
    json.dump({g: [sum(x.weight for x in v.groups if x.group == low.vertex_groups[g].index) for v in low.data.vertices]
               for g in ("lid", "lid_low") if g in low.vertex_groups}, open(f"{D}/lod1_groups.json", "w"))
    out["lod1_faces"] = len(low.data.polygons)
if AFTER:
    if len(pin) < len(cage.data.vertices):
        out["rounded_out_mm"] = rounded_onto(low)
    sub2 = low.modifiers.new("sub2", "SUBSURF"); sub2.levels = sub2.render_levels = AFTER
    C.apply_mod(low, sub2); held = max(held, lids_over_ball(low))
    if ON == "low":             # a line's pinned points were moved out for this last subdivision (Cage.land): low detail has none, and takes them where they came out
        gl = coarse.vertex_groups[LINE_G].index
        for v in coarse.data.vertices:
            if any(x.group == gl and x.weight > 0.99 for x in v.groups):
                v.co = low.data.vertices[v.index].co
        coarse.data.update(); export_ply(coarse, f"{D}/lod1.ply"); bpy.data.objects.remove(coarse)
if J.get("eyes") and held:
    out["lids_held_off_ball"] = held
if not AFTER and ON == "low" and os.path.exists(f"{D}/lod1.ply"):
    os.remove(f"{D}/lod1.ply")
gp = low.vertex_groups["press"].index
pw = {v.index: next((x.weight for x in v.groups if x.group == gp), 1.0) for v in low.data.vertices}
json.dump([list(e.vertices) for e in low.data.edges if e.use_seam], open(f"{D}/{ON}_seams.json", "w"))
json.dump({name: [next((x.weight for x in v.groups if x.group == low.vertex_groups[name].index), 0.0) for v in low.data.vertices]
           for name in GROUPS}, open(f"{D}/{ON}_groups.json", "w"))
if BAG:                         # the finished mesh's lips, and all that lies behind them
    of = lambda name, least: [v.index for v in low.data.vertices if any(x.group == low.vertex_groups[name].index and x.weight > least for x in v.groups)]
    json.dump({"lips": of(BAG_G[0], 0.99), "bag": of(BAG_G[1], 0.0)}, open(f"{D}/low_bag.json", "w"))
elif ON == "low" and os.path.exists(f"{D}/low_bag.json"):
    os.remove(f"{D}/low_bag.json")
skin = lid_skin(low, [i for i, w in pw.items() if LID and w < 0.5])
json.dump([i for i, w in pw.items() if w < 0.5 and i not in skin], open(f"{D}/{ON}_invented.json", "w"))
bad = []
for f in low.data.polygons:
    if min(pw[i] for i in f.vertices) < 0.5:
        continue
    loc, nrm, _, _ = bvh.find_nearest(f.center)
    if nrm is not None and f.normal.dot(nrm) < 0.2:
        bad.append(f.index)
low.data.materials.append(C.flat_mat("ok", (0.86, 0.84, 0.80, 1))); low.data.materials.append(C.flat_mat("bad", (0.9, 0.1, 0.1, 1)))
for i in bad:
    low.data.polygons[i].material_index = 1
export_ply(low, f"{D}/{ON}.ply")
out.update({"pinned_cage_verts": len(pin), "seam_edges": sum(e.use_seam for e in low.data.edges),
            "low_verts": len(low.data.vertices), "low_faces": len(low.data.polygons), "folded": len(bad),
            "folded_at": [list(map(lambda x: round(x, 3), low.data.polygons[i].center)) for i in bad[:12]],
            "invented_verts": sum(1 for w in pw.values() if w < 0.5) - len(skin), "lid_on_skin": len(skin)})
json.dump(bad, open(f"{D}/{ON}_folded.json", "w"))
json.dump(out, open(f"{D}/press.json" if ON == "low" else f"{D}/{ON}_press.json", "w"), indent=1)

# ---- render: solid grey + dark wire on top (red faces = folded)
C.workbench(sc, 900)
cam = C.ortho_camera(sc, J["scale"])
for o in (high, cage, low):
    o.color = (0.86, 0.84, 0.80, 1)
high.data.materials.append(C.flat_mat("h", (0.86, 0.84, 0.80, 1)))
wc = C.wire_copy(sc, cage, 0.004 * J["scale"] / 1.1, (0.85, 0.2, 0.1, 1))
wl = C.wire_copy(sc, low, 0.0012 * J["scale"] / 1.1, (0.1, 0.1, 0.12, 1))
for tag, shown in {"cage": [high, wc], "low": [low, wl]}.items():
    for o in sc.objects:
        if o.type == "MESH":
            o.hide_render = o not in shown
    for vn in ("front", "side", "back", "3q"):
        C.aim(cam, J["centre"], C.VIEWS[vn])
        sc.render.filepath = f"{D}/wire_{tag}_{vn}.png" if ON == "low" else f"{D}/wire_{ON}_{tag}_{vn}.png"; bpy.ops.render.render(write_still=True)
print("PRESS", json.dumps(out))
