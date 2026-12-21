"""Artist retopo, repose (Blender): the sculpt's arms turned out into an A-pose, the fused band cut, the torso's sides
rebuilt (artretopo_repose's docstring is the spec).
    blender -b --factory-startup --python blender_artretopo_repose.py -- job.json
job: dir, src, dst (PLY names in dir), theta (deg), pivot (LEFT [x, y, z]), gap [x_in, x_out], top [z_full, z_none],
floor (artretopo_repose.repose says what each is). Writes dst and repose_report.json (moved, cut faces, holes filled, parts, torso fit sigma)."""
import heapq
import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import kdtree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_artretopo_common as C  # noqa: E402

J = C.job(); D = J["dir"]
TH = math.radians(J["theta"]); PIV = np.array(J["pivot"], float)
G0, G1 = J["gap"]; TOPF, TOPN = J["top"]; FLOOR = J["floor"]   # top: [z_still, z_turned]
ARMPIT = J.get("armpit"); REACH = J.get("reach", 0.05)


def sm(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t)


C.reset()
ob = C.load_ply(f"{D}/{J['src']}", "sculpt"); me = ob.data
cols = me.color_attributes[0] if me.color_attributes else None
OLD_C = np.array([d.color[:] for d in cols.data]) if cols is not None and cols.domain == "POINT" else None
bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table()
V = np.array([v.co[:] for v in bm.verts]); OLD_V = V.copy()

# 1. weights: 1 = arm (turned rigidly), 0 = torso / legs / head, between = the band that is cut
W = np.zeros(len(V))


def regions(mask):
    """the connected regions of the sculpt's vertices in `mask`, as index lists"""
    seen = ~mask; out = []
    for v in bm.verts:
        if seen[v.index]:
            continue
        st = [v]; seen[v.index] = True; ids = []
        while st:
            u = st.pop(); ids.append(u.index)
            for e in u.link_edges:
                o = e.other_vert(u)
                if not seen[o.index]:
                    seen[o.index] = True; st.append(o)
        out.append(np.array(ids))
    return out


# the arm is the skin that reaches the shoulder: of the regions past gap[0] between floor and z_still, the one nearest
# the pivot. A hanging ear, a knee above the floor or a prop out there is not it, and never moves
arm = np.zeros(len(V), bool)
for sd in (1, -1):
    zone = regions((V[:, 0] * sd > G0) & (V[:, 2] > FLOOR) & (V[:, 2] < TOPF))
    if not zone:
        raise SystemExit(f"nothing of the sculpt lies past gap[0] {G0:.3f} on the {'left' if sd > 0 else 'right'}")
    piv = PIV * np.array([sd, 1, 1]); big = max(map(len, zone))      # (a void or a fleck by the shoulder is no arm)
    zone = [ids for ids in zone if len(ids) >= 0.1 * big]
    arm[min(zone, key=lambda ids: np.linalg.norm(V[ids] - piv, axis=1).min())] = True
if ARMPIT is not None:                        # below the armpit arm and torso are apart and both may lie past gap[0]: the
    below = (V[:, 2] < ARMPIT) & (V[:, 2] > FLOOR); keep = np.zeros(len(V), bool)    # arm's regions there are the arm's
    for ids in regions(below):                                                       # that stay off the middle
        if arm[ids].any() and np.abs(V[ids, 0]).min() > G0 / 2:
            keep[ids] = True
    for sd in (1, -1):
        if not (keep & (V[:, 0] * sd > 0)).any():
            raise SystemExit(f"armpit {ARMPIT:.3f}: arm and torso are still joined there on the "
                             f"{'left' if sd > 0 else 'right'}: lower armpit (retopo_slices shows where two regions "
                             "begin), or leave it out to cut the whole band")
    arm = np.where(below, keep, arm)
for sd in (1, -1):
    side = arm & (V[:, 0] * sd > 0)
    w = sm(G0, G1, V[:, 0] * sd) * sm(TOPF, TOPN, V[:, 2])
    if ARMPIT is not None:                    # a hard split below, nothing cut
        w = np.where(below, 1.0, w)
    W = np.where(side, w, W)
# loose bits (a void inside the arm, a button on it: under 5% of the sculpt, joined to nothing) go whole with the skin
# they sit on
whole = regions(np.ones(len(V), bool)); loose = [ids for ids in whole if len(ids) < 0.05 * len(V)]
if loose:
    skin = np.concatenate([ids for ids in whole if len(ids) >= 0.05 * len(V)]); kd = kdtree.KDTree(len(skin))
    for i in skin:
        kd.insert(V[i], int(i))
    kd.balance()
    for ids in loose:
        if arm[ids].any():                    # a thin arm that is a part of its own is no loose bit: it has its weights
            continue
        W[ids] = float(np.median([W[kd.find(V[i])[1]] for i in ids]) >= 0.5)
moved = 0
for sd in (1, -1):
    sel = (W >= 0.999) & (V[:, 0] * sd > 0)
    piv = PIV * np.array([sd, 1, 1]); r = V[sel] - piv; t = sd * TH; c, s = math.cos(t), math.sin(t)
    V[sel, 0] = piv[0] + r[:, 0] * c - r[:, 2] * s; V[sel, 2] = piv[2] + r[:, 0] * s + r[:, 2] * c
    moved += int(sel.sum())
band = (W > 0.0) & (W < 0.999)
for i, v in enumerate(bm.verts):
    v.co = V[i]

# 2. cut the band, fill each hole, subdivide the fills so they can bend
TURNED = W >= 0.999
isfill = bm.faces.layers.int.new("fill")      # marks the fill; a split face keeps its mark, so sculpt triangles beside
#                                               the fill, split along a shared edge, stay sculpt. (New layer: before any ref)
kill = [f for f in bm.faces if any(band[v.index] for v in f.verts)
        or len({bool(TURNED[v.index]) for v in f.verts}) > 1]          # a face from a turned vertex to a still one
cut = len(kill)
rim = {v for f in kill for v in f.verts}
bmesh.ops.delete(bm, geom=kill, context="FACES")


def rim_edges(v):
    return [e for e in v.link_edges if e.is_boundary]


teeth = pinches = 0
while True:                                   # teeth (a face on the rim by two edges) and pinches (a vertex two rims
    st = [v for v in rim if v.is_valid]; rim = set(st)       # share) go, until every rim is one simple loop: no fill can
    while st:                                                # fold over it. A rim that runs on into the sculpt's own
        for e in rim_edges(st.pop()):                        # open edge is followed there, so every walk below closes
            for o in e.verts:
                if o not in rim:
                    rim.add(o); st.append(o)
    bad = {f for v in rim for f in v.link_faces if sum(e.is_boundary for e in f.edges) > 1}; teeth += len(bad)
    pin = [v for v in rim if len(rim_edges(v)) not in (0, 2)]; pinches += len(pin)
    bad |= {f for v in pin for f in v.link_faces}
    if not bad:
        break
    rim |= {v for f in bad for v in f.verts}; cut += len(bad)
    bmesh.ops.delete(bm, geom=list(bad), context="FACES")
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
rim = {v for v in rim if v.is_valid}
holes = 0; seen = set()
for v0 in sorted((v for v in rim if rim_edges(v)), key=lambda v: v.co[:]):      # only the cut's own holes
    if v0 in seen:
        continue
    loop = [v0]; seen.add(v0); e = rim_edges(v0)[0]
    while True:
        o = e.other_vert(loop[-1])
        if o is v0:
            break
        if o in seen:
            raise SystemExit("the cut's rim is not a simple loop: the sculpt has non-manifold edges near the arm; clean it")
        loop.append(o); seen.add(o); e = next(x for x in rim_edges(o) if x is not e)
    e0 = bm.edges.get((loop[0], loop[1])); lp = e0.link_loops[0]
    if lp.vert is loop[0]:                    # the fill runs the other way round the edge than the sculpt's face
        loop.reverse()
    hub = bm.verts.new(np.mean([v.co[:] for v in loop], axis=0))      # a fan, made even below
    for i, v in enumerate(loop):
        bm.faces.new((v, loop[(i + 1) % len(loop)], hub))[isfill] = 1
    holes += 1
bm.normal_update()
# the fan is slivers as long as the hole: split long edges, flip to the best triangles and relax to a membrane between the rim, a few times, so it ends as even as the sculpt round it
el = [e.calc_length() for e in bm.edges]; EDGE = float(np.median(el))


def relax(rounds):
    """each inner fill vertex to the mean of its neighbours (the rim stays): towards the smooth membrane"""
    inner = [v for v in bm.verts if v.link_faces and all(f[isfill] for f in v.link_faces)]
    if not inner:
        return
    ix = {v: i for i, v in enumerate(inner)}; ring = {}
    pair = [(i, e.other_vert(v)) for i, v in enumerate(inner) for e in v.link_edges]
    for _, o in pair:
        if o not in ix:
            ring.setdefault(o, len(inner) + len(ring))
    X = np.array([v.co[:] for v in inner] + [v.co[:] for v in ring])
    A = np.array([i for i, _ in pair]); B = np.array([ix[o] if o in ix else ring[o] for _, o in pair])
    deg = np.bincount(A, minlength=len(inner))[:, None]
    for _ in range(rounds):
        X[:len(inner)] = np.stack([np.bincount(A, X[B, k], len(inner)) for k in range(3)], 1) / deg
    for v, x in zip(inner, X):
        v.co = x


for step in range(12):
    ff = [f for f in bm.faces if f[isfill]]
    long = [e for e in {e for f in ff for e in f.edges} if e.calc_length() > 2.0 * EDGE]
    if long:
        bmesh.ops.subdivide_edges(bm, edges=long, cuts=1)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    ff = [f for f in bm.faces if f[isfill]]
    ins = [e for e in {e for f in ff for e in f.edges} if len(e.link_faces) == 2 and all(f[isfill] for f in e.link_faces)]
    bmesh.ops.beautify_fill(bm, faces=ff, edges=ins, method="ANGLE")
    relax(40)
    if not long:
        break
relax(300)
bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
bm.verts.ensure_lookup_table(); bm.verts.index_update()

# parts: the biggest is the torso (arms come off as their own closed parts); fill debris (closed slivers) dropped
comp = -np.ones(len(bm.verts), int); cid = 0
for v in bm.verts:
    if comp[v.index] >= 0:
        continue
    st = [v]; comp[v.index] = cid
    while st:
        u = st.pop()
        for e in u.link_edges:
            o = e.other_vert(u)
            if comp[o.index] < 0:
                comp[o.index] = cid; st.append(o)
    cid += 1
sizes = np.bincount(comp); keep = sizes >= 0.005 * len(comp)
cut_comp = {comp[v.index] for f in bm.faces if f[isfill] for v in f.verts}
keep |= ~np.isin(np.arange(cid), list(cut_comp))              # a small part the cut never touched is the sculpt's own
dropped = int((~keep).sum())
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not keep[comp[v.index]]], context="VERTS")
comp = np.array([comp[v.index] for v in bm.verts])
bm.verts.ensure_lookup_table(); bm.verts.index_update()
body = comp == sizes.argmax(); cid = int((sizes >= 0.005 * sizes.sum()).sum())
fset = {v.index for f in bm.faces if f[isfill] for v in f.verts}
P = np.array([v.co[:] for v in bm.verts])

# 3. the torso's sides onto one smooth mirrored surface fitted to the torso: a cos series round it times a quintic up
#    it, fitted robustly (lumps and the old join don't count)
ZLO, ZHI = FLOOR + 0.05, TOPF; ZC, ZS = (ZLO + ZHI) / 2, max((ZHI - ZLO) / 2, 1e-3)
XLIM = G1 + 0.07
isf = np.isin(np.arange(len(P)), list(fset))
zb = body & (P[:, 2] > ZLO) & (P[:, 2] < ZHI) & (np.abs(P[:, 0]) < XLIM)
if zb.sum() < 200:
    raise SystemExit(f"the torso between z {ZLO:.3f} and {ZHI:.3f} inside |x| {XLIM:.3f} has {int(zb.sum())} vertices: "
                     "check floor, top and gap")
cy_c = np.polyfit(P[zb, 2], P[zb, 1], 3); cy = np.polyval(cy_c, P[:, 2])
TA = np.arctan2(np.abs(P[:, 0]), -(P[:, 1] - cy)); R = np.hypot(P[:, 0], P[:, 1] - cy)   # |x|: mirrored


def basis(th, z):
    zz = (np.clip(z, ZLO, ZHI) - ZC) / ZS
    return np.stack([np.cos(k * th) * zz ** j for k in range(7) for j in range(6)], 1)


fitm = zb & ~isf
A = basis(TA[fitm], P[fitm, 2]); y = R[fitm]; wt = np.ones(len(y)); sig = 0.0
for _ in range(6):
    co = np.linalg.lstsq(A * wt[:, None], y * wt, rcond=None)[0]
    res = y - A @ co; sig = 1.4826 * np.median(np.abs(res))
    wt = np.where(np.abs(res) < 2.5 * sig, 1.0, 0.05)
inb = body & (P[:, 2] > ZLO - 0.01) & (P[:, 2] < ZHI + 0.04) & (np.abs(P[:, 0]) < XLIM)
fitR = np.zeros(len(P)); fitR[inb] = basis(TA[inb], P[inb, 2]) @ co
zf = sm(ZLO - 0.01, ZLO + 0.03, P[:, 2]) * sm(ZHI + 0.04, ZHI - 0.01, P[:, 2])
# only the skin near the cut is rebuilt (front, back and belly keep their sculpted profile): full within a third of
# `reach` of a filled vertex, none past reach
kf = kdtree.KDTree(max(len(fset), 1))
for i in fset:
    kf.insert(P[i], i)
kf.balance()
dist = np.array([kf.find(p)[2] if fset else 1e9 for p in P])
g = sm(REACH, REACH / 3, dist) * zf * inb
g = np.where(isf & inb, np.maximum(g, sm(ZHI + 0.04, ZHI - 0.01, P[:, 2])), g)
newR = R + g * (fitR - R)
sgn = np.where(P[:, 0] < 0, -1.0, 1.0)
P2 = P.copy()
P2[:, 0] = np.where(g > 0, sgn * newR * np.sin(TA), P[:, 0]); P2[:, 1] = np.where(g > 0, cy - newR * np.cos(TA), P[:, 1])
# skin near the cut in the air but not along the sculpt (an ear hanging beside the shoulder) is no torso side: say so
walk = {i: 0.0 for i in fset}; heap = [(0.0, i) for i in fset]
while heap:
    s, i = heapq.heappop(heap)
    if s > walk[i]:
        continue
    for e in bm.verts[i].link_edges:
        o = e.other_vert(bm.verts[i]).index; so = s + float(np.linalg.norm(P[o] - P[i]))
        if so <= 2 * REACH and so < walk.get(o, 1e9):
            walk[o] = so; heapq.heappush(heap, (so, o))
pull = np.linalg.norm(P2 - P, axis=1); far = np.ones(len(P), bool); far[list(walk)] = False
pulled = far & (pull > 0.0005)
for i, v in enumerate(bm.verts):
    v.co = P2[i]
fl = [bm.verts[i] for i in fset]
for _ in range(10):
    bmesh.ops.smooth_vert(bm, verts=fl, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
bm.to_mesh(me); me.update(); bm.free()

# colours: the rebuilt side takes the torso's colour from past `reach` (the skin at the old join is stained by its
# shade), blended in by g; an arm's fill takes the nearest vertex of the turned sculpt
if OLD_C is not None and len(me.color_attributes):
    cl = me.color_attributes[0]
    kd = kdtree.KDTree(len(V))
    for i, p in enumerate(V):                 # V: the old vertices AFTER the arm turn, so arms find their own colour
        kd.insert(p, i)
    kd.balance()
    for i in fset:                            # the rest kept theirs through bmesh
        cl.data[i].color = OLD_C[kd.find(me.vertices[i].co)[1]]
    clean = np.nonzero(body & (g <= 0) & (dist < 2 * REACH) & (P[:, 2] > ZLO) & (P[:, 2] < ZHI))[0]
    if len(clean) >= 32:
        kc = kdtree.KDTree(len(clean)); col = np.array([d.color[:] for d in cl.data])
        for i in clean:
            kc.insert(P2[i], int(i))
        kc.balance()
        for i in np.nonzero(g > 0)[0]:
            near = kc.find_n(P2[i], 32)
            w = np.array([1 / (d + 0.005) for _, _, d in near])
            c = (col[[j for _, j, _ in near]] * w[:, None]).sum(0) / w.sum()
            cl.data[int(i)].color = (1 - g[i]) * col[i] + g[i] * c
C.select_only(ob, active=ob)
bpy.ops.wm.ply_export(filepath=f"{D}/{J['dst']}", export_selected_objects=True, export_colors="SRGB", export_normals=False,
                      export_uv=False, ascii_format=False, export_triangulated_mesh=True)
json.dump({"moved_vertices": moved, "cut_faces": cut, "holes_filled": holes, "parts": cid, "debris_dropped": dropped, "rim_teeth": teeth, "rim_pinches": pinches,
           "torso_fit_sigma_mm": round(float(sig) * 1000, 2), "vertices": len(me.vertices),
           "pulled_vertices": int(pulled.sum()), "pulled_max_mm": round(float(pull[pulled].max()) * 1000, 1) if pulled.any() else 0.0},
          open(f"{D}/repose_report.json", "w"), indent=1)
print("REPOSED")
