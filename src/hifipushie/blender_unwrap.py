"""Charts of the game export's low poly, inside Blender (blender_asset.py imports this): smart project, poor charts
merged, neighbours joined where they unwrap evenly, scaled to their density, packed. No chart may lie over itself:
two pieces of surface on the same texels both show whichever was baked last (an ear's rim wore the dark of its
hollow). Every chart is checked (`_overlaps`) and one that does is cut in two between the pieces (`_unfold`)."""
import heapq
import math
import time

import bmesh
import bpy
import numpy as np

OVERLAP = 0.05  # texels two faces of a chart may lie over each other: rounding, not a fold


def _islands(bm):
    """Island label per face: faces joined across every edge that isn't a seam."""
    parent = np.arange(len(bm.faces))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for e in bm.edges:
        lf = e.link_faces
        if not e.seam and len(lf) == 2:
            a, b = find(lf[0].index), find(lf[1].index)
            if a != b:
                parent[a] = b
    return np.array([find(i) for i in range(len(bm.faces))])


def _charts(bm, texel, cone_deg, min_width=6.0, min_area=100.0, group=None):
    """Islands from the seams, with the poor ones merged: an island narrower than `min_width` texels (2 area /
    perimeter) or smaller than `min_area` texels^2 costs more in margin than it holds, so it joins the neighbour
    it shares the most boundary with, as long as every face of the merged chart stays within `cone_deg` of the
    chart's mean normal (so no face is turned over; one sheet can still lie over another: `_unfold`). Returns
    {chart: face indices} and the set of charts that changed (they need projecting again)."""
    F = len(bm.faces)
    N = np.array([f.normal for f in bm.faces]).reshape(F, 3)
    A = np.array([f.calc_area() for f in bm.faces])
    lab = _islands(bm)
    members = {}
    for i, lb in enumerate(lab):
        members.setdefault(int(lb), []).append(i)
    members = {k: np.array(v) for k, v in members.items()}
    area = {k: float(A[v].sum()) for k, v in members.items()}
    nsum = {k: (N[v] * A[v, None]).sum(0) for k, v in members.items()}
    per = {k: 0.0 for k in members}
    shared = {}
    for e in bm.edges:
        lf = e.link_faces
        ln = e.calc_length()
        if len(lf) == 2:
            a, b = int(lab[lf[0].index]), int(lab[lf[1].index])
            if a != b:
                s = shared.setdefault((min(a, b), max(a, b)), [0.0, []])
                s[0] += ln
                s[1].append(e.index)
                per[a] += ln
                per[b] += ln
        elif len(lf) == 1:
            per[int(lab[lf[0].index])] += ln
    nbr = {k: set() for k in members}
    for a, b in shared:
        nbr[a].add(b)
        nbr[b].add(a)
    cosc = math.cos(math.radians(cone_deg))

    def poor(k):
        return 2 * area[k] / max(per[k], 1e-12) < min_width * texel or area[k] < min_area * texel * texel

    changed = set()
    bm.edges.ensure_lookup_table()
    again = True
    while again:
        again = False
        for k in sorted(members, key=lambda k: area[k]):
            if k not in members or not poor(k):
                continue
            for o in sorted(nbr[k], key=lambda o: -shared[(min(k, o), max(k, o))][0]):
                m = nsum[k] + nsum[o]
                nm = np.linalg.norm(m)
                idx = np.concatenate([members[k], members[o]])
                if nm < 1e-12 or (N[idx] @ (m / nm)).min() < cosc or (
                        group is not None and group[members[k][0]] != group[members[o][0]]):
                    continue
                ln, es = shared.pop((min(k, o), max(k, o)))
                for ei in es:
                    bm.edges[ei].seam = False
                members[o] = idx
                area[o] += area.pop(k)
                nsum[o] = m
                per[o] += per.pop(k) - 2 * ln
                del members[k]
                for x in nbr.pop(k):
                    if x == o:
                        continue
                    s = shared.pop((min(k, x), max(k, x)))
                    ox = (min(o, x), max(o, x))
                    if ox in shared:
                        shared[ox][0] += s[0]
                        shared[ox][1] += s[1]
                    else:
                        shared[ox] = s
                    nbr[x].discard(k)
                    nbr[x].add(o)
                    nbr[o].add(x)
                nbr[o].discard(k)
                changed.discard(k)
                changed.add(o)
                again = True
                break
    return members, nsum, changed


def _disk(faces) -> bool:
    """A chart can be unwrapped in one piece without cutting it when it is a disk: one boundary, no holes
    (Euler characteristic V - E + F = 1). Merging round a log would close it into a tube (0)."""
    vs, es = set(), set()
    for f in faces:
        vs.update(v.index for v in f.verts)
        es.update(e.index for e in f.edges)
    return len(vs) - len(es) + len(faces) == 1


def _stretch(bm, uvl, idx):
    """How unevenly an unwrapped chart spends its texels: area-weighted mean of (r + 1/r) / 2 over its faces,
    r = uv area / surface area normalised over the chart (1 = even), and whether any face turned over."""
    a3, au = [], []
    for i in idx:
        q = [lp[uvl].uv for lp in bm.faces[i].loops]
        au.append(sum((q[j] - q[0]).cross(q[j + 1] - q[0]) for j in range(1, len(q) - 1)) / 2)
        a3.append(bm.faces[i].calc_area())
    a3, au = np.array(a3), np.array(au)
    if au.sum() < 0:
        au = -au
    if a3.sum() <= 0 or au.sum() <= 0:
        return np.inf, True
    flipped = au[a3 > 1e-12 * a3.sum()].min(initial=1.0) <= 0
    r = np.maximum(au / au.sum(), 1e-12) / np.maximum(a3 / a3.sum(), 1e-12)
    return float((a3 * (r + 1 / r) / 2).sum() / a3.sum()), bool(flipped)


def _chart_tris(bm, uvl, idx):
    """A chart's faces as uv triangles in metres (uv scaled so its area is the surface's), and each one's face."""
    T, fi, a3, auv = [], [], 0.0, 0.0
    for i in idx:
        f = bm.faces[i]
        q = [tuple(lp[uvl].uv) for lp in f.loops]
        a3 += f.calc_area()
        for j in range(1, len(q) - 1):
            T.append((q[0], q[j], q[j + 1]))
            fi.append(int(i))
    T = np.array(T, np.float64)
    e, g = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    auv = np.abs(e[:, 0] * g[:, 1] - e[:, 1] * g[:, 0]).sum() / 2
    return (T - T.reshape(-1, 2).min(0)) * math.sqrt(a3 / auv if auv > 1e-20 else 0.0), np.array(fi)


def _overlaps(T, fi, tol):
    """Pairs of faces (n, 2) of one chart lying over each other by more than `tol` (metres, as T) across every
    direction: triangles binned in a grid, the pairs of a cell tested by separating axes."""
    if len(T) < 2:
        return np.zeros((0, 2), np.int64)
    lo, hi = T.min(1), T.max(1)
    h = max(float(np.median((hi - lo).max(1))), float(hi.max()) / 64, 1e-12)
    while True:  # small cells keep tiny faces apart; not so small that the long ones fill thousands each
        a, b = np.floor(lo / h).astype(np.int64), np.floor(hi / h).astype(np.int64)
        n = b - a + 1
        cnt = n[:, 0] * n[:, 1]
        if cnt.sum() <= 16 * len(T):
            break
        h *= 1.5
    t = np.repeat(np.arange(len(T)), cnt)
    k = np.arange(len(t)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    cell = (a[t, 0] + k % n[t, 0]) * (int(b[:, 1].max()) + 1) + a[t, 1] + k // n[t, 0]
    o = np.argsort(cell, kind="stable")
    t, cell = t[o], cell[o]
    found, d = [], 1
    while d < len(t):
        same = cell[d:] == cell[:-d]
        if not same.any():
            break
        p, q = t[:-d][same], t[d:][same]
        d += 1
        ok = np.minimum(hi[p], hi[q]) - np.maximum(lo[p], lo[q])
        ok = (ok.min(1) > tol) & (fi[p] != fi[q])
        p, q = p[ok], q[ok]
        for i in range(6):  # the edges of the first, then of the second
            S = T[p] if i < 3 else T[q]
            e = S[:, (i + 1) % 3] - S[:, i % 3]
            ax = np.stack([-e[:, 1], e[:, 0]], -1) / np.maximum(np.linalg.norm(e, axis=1), 1e-15)[:, None]
            u, v = np.einsum("nij,nj->ni", T[p], ax), np.einsum("nij,nj->ni", T[q], ax)
            ok = np.minimum(u.max(1), v.max(1)) - np.maximum(u.min(1), v.min(1)) > tol
            p, q = p[ok], q[ok]
        found.append(np.sort(np.stack([fi[p], fi[q]], -1), axis=1))
    return np.unique(np.concatenate(found), axis=0) if found else np.zeros((0, 2), np.int64)


def _halves(bm, idx, a, b):
    """A chart's faces shared out between faces a and b, each to the one it is nearer to along the surface."""
    inside, side, heap = set(int(i) for i in idx), {a: 0, b: 1}, []

    def reach(i, d):
        c = bm.faces[i].calc_center_median()
        for e in bm.faces[i].edges:
            for g in e.link_faces if not e.seam else ():
                if g.index in inside and g.index not in side:
                    heapq.heappush(heap, (d + (g.calc_center_median() - c).length, g.index, side[i]))
    reach(a, 0.0)  # (both have their face before either spreads: neither half is ever empty)
    reach(b, 0.0)
    while heap:
        d, i, s = heapq.heappop(heap)
        if i not in side:
            side[i] = s
            reach(i, d)
    lab = np.array([side.get(int(i), 0) for i in idx])
    return idx[lab == 0], idx[lab == 1]


def _unfold(bm, uvl, members, tol):
    """Cut every chart that lies over itself (an ear's rim over its hollow, both facing out: no face is turned over
    and the projection still folds) midway between the two pieces, until none does. The pieces keep their uvs,
    moved apart (the packer takes corners at the same uv for one island). Returns the number of cuts."""
    cuts, new = 0, max(members, default=0) + 1
    for k in list(members):
        T, fi = _chart_tris(bm, uvl, members[k])
        pairs = _overlaps(T, fi, tol)
        if not len(pairs):
            continue
        todo, done = [(members[k], pairs)], []
        while todo:
            idx, pr = todo.pop()
            pr = pr[np.isin(pr, idx).all(1)]
            if not len(pr):
                done.append(idx)
                continue
            far = [(bm.faces[a].calc_center_median() - bm.faces[b].calc_center_median()).length for a, b in pr]
            halves = _halves(bm, idx, *(int(i) for i in pr[int(np.argmax(far))]))
            one = set(halves[0].tolist())
            for i in halves[0]:
                for e in bm.faces[i].edges:
                    if any(g.index not in one for g in e.link_faces):
                        e.seam = True
            todo += [(h, pr) for h in halves]
            cuts += 1
        u = [lp[uvl].uv.x for i in members[k] for lp in bm.faces[i].loops]
        step = 1.5 * (max(u) - min(u))
        for j, idx in enumerate(done):
            for i in idx:
                for lp in bm.faces[i].loops:
                    lp[uvl].uv.x += j * step
            if j:
                members[new] = idx
                new += 1
            else:
                members[k] = idx
    return cuts


def _grow(obs, state, limit, share=0.3, rounds=12):
    """Join neighbouring charts that share a long border (a log's strips, a pot's wedges): each round pairs every
    chart with the neighbour it shares most of its perimeter with (at least `share` of the shorter one's),
    keeps pairs whose union is a disk, unwraps them all at once (conformal, along the seams) and accepts the
    ones that come out even (`_stretch` <= limit, nothing turned over, nothing over itself); the
    rest get their seams and uvs back. Returns the number of joins per object. Accepted charts keep their
    unwrap (not projected flat)."""
    grown = {ob.name: 0 for ob in obs}
    for _ in range(rounds):
        trial = {}
        for ob in obs:
            members, group, tol = state[ob.name]
            bm = bmesh.from_edit_mesh(ob.data)
            bm.faces.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            uvl = bm.loops.layers.uv.verify()
            chart = {}
            for k, idx in members.items():
                for i in idx:
                    chart[int(i)] = k
            per, shared = {k: 0.0 for k in members}, {}
            for e in bm.edges:
                lf = e.link_faces
                if len(lf) == 1:
                    per[chart[lf[0].index]] += e.calc_length()
                elif len(lf) == 2:
                    a, b = chart[lf[0].index], chart[lf[1].index]
                    if a != b:
                        ln = e.calc_length()
                        per[a] += ln
                        per[b] += ln
                        s = shared.setdefault((min(a, b), max(a, b)), [0.0, []])
                        s[0] += ln
                        s[1].append(e.index)
            cand = sorted(((ln / max(min(per[a], per[b]), 1e-12), a, b, es) for (a, b), (ln, es) in shared.items()),
                          key=lambda c: -c[0])
            used, pairs = set(), []
            for ratio, a, b, es in cand:
                if ratio < share:
                    break
                if a in used or b in used or group[members[a][0]] != group[members[b][0]]:
                    continue
                idx = np.concatenate([members[a], members[b]])
                if not _disk([bm.faces[i] for i in idx]):
                    continue
                used.update((a, b))
                old = {int(i): [lp[uvl].uv.copy() for lp in bm.faces[i].loops] for i in idx}
                for ei in es:
                    bm.edges[ei].seam = False
                pairs.append((a, b, idx, es, old))
            for f in bm.faces:
                f.select = False
            for p in pairs:
                for i in p[2]:
                    bm.faces[i].select = True
            bm.select_flush_mode()
            bmesh.update_edit_mesh(ob.data)
            trial[ob.name] = pairs
        if not any(trial.values()):
            break
        bpy.ops.uv.unwrap(method="CONFORMAL", margin=0.0, correct_aspect=True)
        accepted = 0
        for ob in obs:
            members, group, tol = state[ob.name]
            bm = bmesh.from_edit_mesh(ob.data)
            bm.faces.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            uvl = bm.loops.layers.uv.verify()
            for a, b, idx, es, old in trial[ob.name]:
                st, flipped = _stretch(bm, uvl, idx)
                if st <= limit and not flipped and not len(_overlaps(*_chart_tris(bm, uvl, idx), tol)):
                    members[b] = idx
                    del members[a]
                    grown[ob.name] += 1
                    accepted += 1
                    continue
                for ei in es:
                    bm.edges[ei].seam = True
                for i, uvs in old.items():
                    for lp, uv in zip(bm.faces[i].loops, uvs):
                        lp[uvl].uv = uv
            bmesh.update_edit_mesh(ob.data)
        if not accepted:
            break
    for ob in obs:
        bm = bmesh.from_edit_mesh(ob.data)
        for f in bm.faces:
            f.select = True
        bmesh.update_edit_mesh(ob.data)
    return grown


def _unwrap_atlas(obs, cfg, job, atlas):
    """Smart project, merge poor islands, project merged charts along their mean normal, scale every island to
    its part's density, pack. All objects in `obs` share the atlas."""
    size = job["textures"][str(atlas)]
    margin = job["margins"][str(atlas)] / size
    bpy.ops.object.select_all(action="DESELECT")
    for ob in obs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    ta = time.time()
    bpy.ops.uv.smart_project(angle_limit=math.radians(job.get("angle", 66)), island_margin=margin,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.seams_from_islands()
    tb = time.time()
    # texel size (density-weighted metres) the atlas would have at half fill: what "thin" and "small" refer to
    load = sum(cfg[ob.name]["density"] ** 2 * sum(p.area for p in ob.data.polygons) for ob in obs)
    stats, state, cut = {}, {}, {}
    for ob in obs:
        d = cfg[ob.name]["density"]
        texel = math.sqrt(load / 0.5) / size / d
        bm = bmesh.from_edit_mesh(ob.data)
        bm.faces.ensure_lookup_table()
        uvl = bm.loops.layers.uv.verify()
        # focus regions (a face, a hand): faces whose centre is inside one get its density; seams along their
        # edge so no island straddles it, and no merging across it
        focus = cfg[ob.name].get("focus") or []
        group = np.full(len(bm.faces), -1)
        if focus:
            cen = np.array([f.calc_center_median() for f in bm.faces]).reshape(-1, 3)
            for gi, (x, y, zz, r, _) in enumerate(focus):
                inside = np.linalg.norm(cen - [x, y, zz], axis=1) <= r
                group[inside & (group < 0)] = gi
            for e in bm.edges:
                lf = e.link_faces
                if len(lf) == 2 and group[lf[0].index] != group[lf[1].index]:
                    e.seam = True
        members, nsum, changed = _charts(bm, texel, job.get("cone", 75), group=group)
        for k in changed:  # merged: project along the chart's mean normal
            m = nsum[k] / np.linalg.norm(nsum[k])
            ref = np.array([0.0, 0.0, 1.0]) if abs(m[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
            u = np.cross(m, ref)
            u /= np.linalg.norm(u)
            v = np.cross(m, u)
            for i in members[k]:
                for lp in bm.faces[i].loops:
                    co = np.array(lp.vert.co)
                    lp[uvl].uv = (float(co @ u), float(co @ v))
        tol = OVERLAP * texel
        cut[ob.name] = _unfold(bm, uvl, members, tol)
        bmesh.update_edit_mesh(ob.data)
        state[ob.name] = (members, group, tol)
    grown = _grow(obs, state, job.get("stretch", 1.08), job.get("share", 0.3)) if job.get("grow", True) else {}
    for ob in obs:
        d = cfg[ob.name]["density"]
        focus = cfg[ob.name].get("focus") or []
        members, group, tol = state[ob.name]
        bm = bmesh.from_edit_mesh(ob.data)
        bm.faces.ensure_lookup_table()
        uvl = bm.loops.layers.uv.verify()
        for k, idx in members.items():
            faces = [bm.faces[i] for i in idx]
            g = group[idx[0]]
            dk = d * (focus[g][4] if g >= 0 else 1.0)
            # scale the island so its uv area is its surface area times density^2 (pack keeps relative scale)
            a3 = sum(f.calc_area() for f in faces)
            auv = 0.0
            for f in faces:
                q = [lp[uvl].uv for lp in f.loops]
                auv += abs((q[1] - q[0]).cross(q[2] - q[0])) / 2
            if auv > 1e-20 and a3 > 0:
                s = dk * math.sqrt(a3 / auv)
                for f in faces:
                    for lp in f.loops:
                        lp[uvl].uv = lp[uvl].uv * s
        stats[ob.name] = {"islands": len(members), "grown": grown.get(ob.name, 0), "unfolded": cut[ob.name]}
        bmesh.update_edit_mesh(ob.data)
    tc = time.time()
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method="FRACTION", margin=margin,
                            shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")
    TIMES.append({"project_s": round(tb - ta, 1), "charts_s": round(tc - tb, 1), "pack_s": round(time.time() - tc, 1)})
    return stats


TIMES = []
