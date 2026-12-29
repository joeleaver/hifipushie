"""Runs inside headless Blender for export_asset: the low-poly mesh with UVs, and a preview of the finished asset.

blender -b --factory-startup --python blender_asset.py -- job.json
Jobs:
  {"mode": "lowpoly", "mesh": high.npz, "out": low.npz, "triangles": n, "min_part": n, "voxel": scene voxel,
   "textures": {atlas index: px}, "margins": {atlas index: px}, "angle": deg, "cone": deg, "symmetry": bool,
   "parts": {name: {"weight": triangle weight, "density": relative texels per metre, "atlas": index,
                    "focus": [[x, y, z, radius, density]], "copies": instances drawn (1)}}}
      Flat regions (faces within 0.5 deg of a seed face's normal and a quarter voxel of its plane) are dissolved
      to ngons and retriangulated first, so the collapse spends nothing on them. Then decimates all parts together
      to `triangles` drawn (quadric collapse, mirrored across X), which sets each part's share; weights and the
      floor (shrunk by the part's flat share) adjust those, and a part whose budget moved or whose mirrored collapse folded
      triangles over is decimated again on its own. Then per atlas: smart-projects its parts, cuts islands at
      focus regions, merges islands too thin or small to be worth their margin into a neighbour (when the
      merged chart still faces one way), joins neighbours sharing a long border when their union is a disk that
      unwraps evenly (`_grow`), scales every island to its density and packs them `margin` texels
      apart. Writes, per part, the vertices and per-corner uv / normal / MikkTSpace tangent + bitangent sign
      (exactly what the textures are baked against and the GLB carries), its atlas, and an info json.
  {"mode": "preview", "glb": path, "views": [{"dir", "up", "center", "scale", "out"}], "size": px, "hide": [part]}
      Imports the GLB (minus the hidden parts) and renders it with Cycles under a simple light rig, to check the
      textured asset.
"""

import json
import os
import math
import sys
import time


def _mem_workers(per_gb=2.0, cap=8):
    """Worker Blenders that fit in free memory (half of RAM at most, 12% kept back; see resources.py, whose
    container-aware limits this mirrors: this runs inside Blender, without the package)."""
    try:
        m = {l.split(":")[0]: int(l.split()[1]) / 2**20 for l in open("/proc/meminfo")}
        total, avail = m["MemTotal"], m["MemAvailable"]
        try:
            raw = open("/sys/fs/cgroup/memory.max").read().strip()
            if raw.isdigit():
                limit = int(raw) / 2**30
                used = int(open("/sys/fs/cgroup/memory.current").read().strip()) / 2**30
                total, avail = min(total, limit), min(avail, limit - used)
        except (OSError, ValueError):
            pass
        budget = min(0.5 * total, avail - max(6.0, 0.12 * total))
    except OSError:
        budget = 8.0
    ncpu = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 4)
    try:
        q, per = open("/sys/fs/cgroup/cpu.max").read().split()[:2]
        if q != "max":
            ncpu = min(ncpu, max(1, int(q) // int(per)))
    except (OSError, ValueError):
        pass
    return max(1, min(cap, ncpu // 2, int(budget // per_gb)))

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blender_unwrap import TIMES, _unwrap_atlas  # noqa: E402


def _clear():
    for coll in (bpy.data.objects, bpy.data.meshes, bpy.data.cameras, bpy.data.lights, bpy.data.materials,
                 bpy.data.images):
        for item in list(coll):
            coll.remove(item)


def _mesh(name, verts, faces):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    me.loops.add(faces.size)
    me.loops.foreach_set("vertex_index", faces.astype(np.int32).ravel())
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", np.arange(0, faces.size, 3, dtype=np.int32))
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _poly_arrays(ob):
    """(verts, loop vertex indices, loop starts) of an object: its polygons as they are (ngons too)."""
    me = ob.data
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    vi = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", vi)
    ls = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_start", ls)
    return co.reshape(-1, 3), vi, ls


def _poly_mesh(name, verts, loops, starts):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", np.asarray(verts, np.float32).ravel())
    me.loops.add(len(loops))
    me.loops.foreach_set("vertex_index", np.asarray(loops, np.int32))
    me.polygons.add(len(starts))
    me.polygons.foreach_set("loop_start", np.asarray(starts, np.int32))
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _tri_arrays(ob):
    """(verts, triangles) of an object as arrays (one row per face if it is all triangles)."""
    me = ob.data
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    me.calc_loop_triangles()
    vi = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", vi)
    return co.reshape(-1, 3).astype(np.float64), vi.reshape(-1, 3)


def _face_normals(V, F):
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    a = np.linalg.norm(n, axis=1)
    return n / np.maximum(a, 1e-30)[:, None], a / 2


def _folded(ob, tree, hn):
    """Area fraction of the object's faces facing against the nearest high-poly face: triangles the decimation
    turned over (they render black from outside)."""
    V, F = _tri_arrays(ob)
    n, a = _face_normals(V, F)
    cen = V[F].mean(1)
    bad = 0.0
    for i in range(len(F)):
        hit = tree.find_nearest(Vector(cen[i]))
        if hit[2] is not None and float(np.dot(n[i], hn[hit[2]])) < -0.5:
            bad += a[i]
    return bad / max(a.sum(), 1e-30)


def _decimate(ob, ratio, symmetry):
    mod = ob.modifiers.new("dec", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_symmetry = symmetry
    mod.symmetry_axis = "X"
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier="dec")


def _clean(ob):
    bm = bmesh.new()  # collapse can leave slivers with no area (and so no normal): dissolve them
    bm.from_mesh(ob.data)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_area() < 1e-12], context="FACES")
    bm.to_mesh(ob.data)
    bm.free()
    ob.modifiers.new("tri", "TRIANGULATE")
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier="tri")


# ---- planar pre-pass -------------------------------------------------------------------------------------------
# Blender's collapse keeps roughly a fixed fraction of every part's faces, so a flat wall kept thousands of
# triangles with zero error while round things starved. Flat regions are dissolved to ngons first, so the collapse
# only spends its budget where the surface bends.

def _flat_mesh(name, V, L, S, pid=None):
    """A part's polygons (its flat regions as single ngons, from `planar.flatten`, run before Blender starts)
    triangulated again: the collapse then spends nothing on flat walls. `pid`: a part id per polygon, kept as a face
    attribute through the triangulation."""
    ob = _poly_mesh(name, V, L, np.r_[0, np.cumsum(S)[:-1]])
    ob.data.update(calc_edges=True)
    if pid is not None:
        ob.data.attributes.new("pid", "INT", "FACE").data.foreach_set("value", np.asarray(pid, np.int32))
    tri = ob.modifiers.new("tri", "TRIANGULATE")
    tri.quad_method, tri.ngon_method = "BEAUTY", "BEAUTY"
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier="tri")
    return ob


PRE, PRE_MIN = 80, 1500  # parts are first collapsed on their own to 80x their average share (at least 1500):
# the joint collapse then keeps the shares the full-resolution one gives within ~3% (cabin5), in ~1/6 the time


def _sub(verts, faces, sel):
    """The vertices and re-indexed faces of a subset of faces."""
    fc = faces[sel]
    used = np.unique(fc)
    remap = np.full(len(verts), -1, np.int64)
    remap[used] = np.arange(len(used))
    return verts[used].astype(np.float64), remap[fc]


def _reduce(name, poly, V, F, target, symmetry):
    """Collapse-decimate a part (`poly`: its flattened polygons, (V, F): its triangles, for the fold check) to
    `target` faces. Mirrored across X when asked, unless that turns triangles over: Blender's mirrored collapses skip
    its fold check, and on flat faces they fold (black triangles)."""
    ob = _flat_mesh(name, *poly[:3])
    n = len(ob.data.polygons)
    if target >= n:
        return ob, False
    if symmetry:
        flat = ob.data.copy()
        _decimate(ob, target / n, True)
        tree = BVHTree.FromPolygons(V.tolist(), F.tolist(), all_triangles=True)
        if _folded(ob, tree, _face_normals(V, F)[0]) == 0:
            bpy.data.meshes.remove(flat)
            return ob, True
        old, ob.data = ob.data, flat
        bpy.data.meshes.remove(old)
    _decimate(ob, target / n, False)
    return ob, False


def _flip_to_fit(obs, pn, src):
    """Turn the edges of obs[pn] (all triangles) that lie across the surface `src` (vertices, loops, loop sizes: the
    dense polygons it was collapsed from) bends smoothly under: flipfit.flip_to_fit. Returns the number turned."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import flipfit
    ob = obs[pn]
    if any(p.loop_total != 3 for p in ob.data.polygons) or not len(ob.data.polygons):
        return 0
    V, F = _tri_arrays(ob)
    v, lp, sz = src
    st = np.r_[0, np.cumsum(sz)[:-1]]
    lp = np.asarray(lp).tolist()
    tree = BVHTree.FromPolygons(np.asarray(v, np.float64).tolist(), [lp[a:a + k] for a, k in zip(st.tolist(), np.asarray(sz).tolist())])

    def nearest(X):
        n, d = np.zeros((len(X), 3)), np.full(len(X), 1e9)
        for i, x in enumerate(X.tolist()):
            hit = tree.find_nearest(Vector(x))
            if hit[1] is not None:
                n[i], d[i] = hit[1], hit[3]
        return n, d
    F2, k = flipfit.flip_to_fit(V, F, nearest)
    if k:
        old = ob.data
        new = _mesh(pn, V, F2)
        obs[pn] = new
        bpy.data.objects.remove(ob)
        bpy.data.meshes.remove(old)
        new.name = pn
    return k


def budgets(counts, faces, weights, total, floor, copies=None):
    """Triangles per part: the joint decimation's counts (what each part needs for one geometric error everywhere)
    scaled by each part's weight and renormalised so the triangles drawn (a part's count x its copies: a shared
    prefab's instances) come to `total`, but at least its `floor` (or all it has) and never more than it has."""
    copies = copies or {}
    share = {pn: weights[pn] * max(counts.get(pn, 0), 1) for pn in faces}
    fixed = {}
    for _ in range(len(share) + 1):
        free = [pn for pn in share if pn not in fixed]
        if not free:
            break
        left = max(total - sum(fixed[pn] * copies.get(pn, 1) for pn in fixed), 0)
        tot = sum(share[pn] * copies.get(pn, 1) for pn in free)
        want = {pn: left * share[pn] / tot for pn in free}
        lo = {pn: min(floor[pn], faces[pn]) for pn in free}
        clamp = {pn: lo[pn] if w < lo[pn] else faces[pn] for pn, w in want.items() if w < lo[pn] or w > faces[pn]}
        fixed.update(clamp or want)
        if not clamp:
            break
    return {pn: int(round(fixed[pn])) for pn in faces}


def lowpoly(job):
    _clear()
    t0 = time.time()
    dec = job.get("decimated")  # {"path", "key"}: the decimated parts of an earlier call with the same inputs
    if dec and os.path.exists(dec["path"]):
        c = np.load(dec["path"])
        if str(c["key"]) == dec["key"]:
            info = json.loads(str(c["info"]))
            obs = []
            for i, pn in enumerate(str(n) for n in c["names"]):
                ob = _poly_mesh(pn, c[f"{i}_V"], c[f"{i}_L"], c[f"{i}_S"])
                ob.data.shade_smooth()
                obs.append(ob)
            return _unwrap_and_save(job, obs, info, t0, float(c["t1"]), float(c["t1b"]), cached=True)
    z = np.load(job["mesh"])
    verts, faces, part = z["verts"], z["faces"], z["part"]
    all_names = [str(n) for n in z["part_names"]]
    cfg = job["parts"]
    fpart = part[faces[:, 0]]
    names = [pn for i, pn in enumerate(all_names) if pn in cfg and (fpart == i).any()  # skip parts all hidden
             and not cfg[pn].get("fixed")]  # (parts with a mesh of their own: a character's quad topology)
    fixed = {pn: np.load(c["fixed"]) for pn, c in cfg.items() if c.get("fixed")}
    pidx = {pn: all_names.index(pn) for pn in names}
    nfaces = {pn: int((fpart == pidx[pn]).sum()) for pn in names}
    total = int(job["triangles"]) - sum(int((z["sizes"] - 2).sum()) * int(cfg[pn].get("copies", 1))
                                        for pn, z in fixed.items())
    sym = job.get("symmetry", True)

    # 1. one quadric decimation of all parts together: it spends triangles where they cut the geometric error
    #    most, so flat walls get few and small round things enough (area shares starve those). Parts share no
    #    vertices, so collapses never merge them; a face attribute carries the part through.
    copies = {pn: int(cfg[pn].get("copies", 1)) for pn in names}
    ratio = min(1.0, total / sum(nfaces[pn] * copies[pn] for pn in names))  # drawn triangles: prefabs per copy
    flat_frac = {pn: 0.0 for pn in names}
    _, polys = _part_arrays(job)
    pre_file, unfocused = None, None
    if ratio >= 1.0:  # nothing to decimate: the parts as they are
        keep = np.isin(fpart, [pidx[pn] for pn in names])
        pid_of = np.full(len(all_names), -1)
        for k, pn in enumerate(names):
            pid_of[pidx[pn]] = k
        joint = _mesh("joint", *_sub(verts, faces, keep))
        joint.data.attributes.new("pid", "INT", "FACE").data.foreach_set("value", pid_of[fpart[keep]].astype(np.int32))
    else:
        # flat regions are ngons already (`planar.flatten`: they cost nothing). Every part is first collapsed on
        # its own to PRE times its average share (parallel workers), so the joint collapse, which decides the
        # shares, runs on a few hundred thousand triangles instead of millions
        tf = time.time()
        nf, source = {}, {}
        for pn in names:
            v, lp, sz, gone = polys(pn)
            nf[pn] = int((np.asarray(sz) - 2).sum())
            flat_frac[pn] = float(np.mean(gone)) if len(gone) else 0.0
            source[pn] = (v, lp, sz)
        r = total / sum(nf[pn] * copies[pn] for pn in names)
        pre = {pn: [max(int(job.get("pre_min", PRE_MIN)), int(job.get("pre", PRE) * r * nf[pn])), sym] for pn in names}
        pre = {pn: t for pn, t in pre.items() if t[0] < 0.8 * nf[pn]}
        for pn, (v, lp, sz, _) in _reduce_parts(job, pre).items():
            source[pn] = (v, lp, sz)
        print(f"@@t pre-decimated {len(pre)} parts {time.time() - tf:.1f}s", flush=True)
        tf = time.time()
        Vs, Ls, Ss, Ps, off = [], [], [], [], 0
        for k, pn in enumerate(names):
            v, lp, sz = source[pn]
            Vs.append(v)
            Ls.append(np.asarray(lp, np.int64) + off)
            Ss.append(sz)
            Ps.append(np.full(len(sz), k))
            off += len(v)
        joint = _flat_mesh("joint", np.concatenate(Vs), np.concatenate(Ls), np.concatenate(Ss), np.concatenate(Ps))
        n = len(joint.data.polygons)
        fp = np.empty(n, np.int32)
        joint.data.attributes["pid"].data.foreach_get("value", fp)
        nfaces = {pn: int((fp == k).sum()) for k, pn in enumerate(names)}
        ratio = min(1.0, total / sum(nfaces[pn] * copies[pn] for pn in names))
        if ratio < 1.0 and job.get("focus_warp"):  # what each part takes unfocused: the same collapse of the joint
            # mesh put back (focuswarp.py), only counted. The focus's triangles then come on top of the budget
            # (step 2); shared out by the focused counts, the face took them from the clothes (Garrett: jacket
            # 2,771 -> 1,532 at 15k). Estimating it per triangle from the warp's magnification missed most of it.
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import focuswarp
            plain = joint.copy()
            plain.data = joint.data.copy()
            bpy.context.scene.collection.objects.link(plain)
            P = np.empty(len(plain.data.vertices) * 3)
            plain.data.vertices.foreach_get("co", P)
            plain.data.vertices.foreach_set("co", focuswarp.unwarp(P.reshape(-1, 3), job["focus_warp"]).ravel())
            plain.data.update()
            _decimate(plain, ratio, sym)
            _clean(plain)
            _, Fp = _tri_arrays(plain)
            pp = np.empty(len(Fp), np.int32)
            plain.data.attributes["pid"].data.foreach_get("value", pp)
            unfocused = {pn: int((pp == k).sum()) for k, pn in enumerate(names)}
            bpy.data.objects.remove(plain)
        if ratio < 1.0:
            _decimate(joint, ratio, sym)
        print(f"@@t joint {n} faces {time.time() - tf:.1f}s", flush=True)
        pre_file = os.path.join(os.path.dirname(os.path.abspath(job["out"])), "lowpoly_pre.npz")
        np.savez(pre_file, **{f"{pn}|{k}": a for pn in pre for k, a in zip("VLS", source[pn])})
    _clean(joint)
    Vj, Fj = _tri_arrays(joint)
    jpart = np.empty(len(Fj), np.int32)
    joint.data.attributes["pid"].data.foreach_get("value", jpart)
    counts = {pn: int((jpart == k).sum()) for k, pn in enumerate(names)}
    bpy.data.objects.remove(joint)
    t1 = time.time()

    # 2. per-part budgets from those counts, the weights and a floor. A part keeps its share of the joint result
    #    unless its budget moved or the mirrored collapse folded some of its triangles over (Blender skips its
    #    fold check for mirrored collapses; on flat faces they turn over and render black): then it is
    #    decimated again on its own
    #    The floor keeps round things round, so it shrinks with the part's flat share: a box needs no floor.
    floor = {pn: int(round(int(job.get("min_part", 300)) * (1 - flat_frac[pn]))) if cfg[pn].get("min") is None
             else int(cfg[pn]["min"]) for pn in names}  # parts.<p>.min_triangles overrides
    # the focus's triangles on top: budgets shared by what each part takes unfocused, then a focused part's
    # multiplied back up by its focused / unfocused counts
    eq = {pn: max(1, unfocused[pn]) if counts[pn] else 0 for pn in names} if unfocused else counts
    want = budgets(eq, nfaces, {pn: cfg[pn]["weight"] for pn in names}, total, floor, copies)
    extra = {}
    for pn in names:
        if eq[pn] and counts[pn] > eq[pn]:
            w = min(nfaces[pn], round(want[pn] * counts[pn] / eq[pn]))
            extra[pn], want[pn] = w - want[pn], w
    for pn in names:  # parts.<p>.max_triangles: a ceiling (the budget it frees is left unspent, not handed on)
        if cfg[pn].get("max") is not None and eq[pn]:
            want[pn] = min(want[pn], int(cfg[pn]["max"]))
    obs, info, redo_parts = {}, {}, {}
    for k, pn in enumerate(names):
        redo, s = abs(want[pn] - counts[pn]) > 0.1 * max(counts[pn], 1), sym and ratio < 1.0
        if cfg[pn].get("split"):  # a slab of a split part: alone, its cut edges would open a crack
            redo = False
        if not redo:
            ob = _mesh(pn, *_sub(Vj, Fj, jpart == k))
            Vh, Fh = _sub(verts, faces, fpart == pidx[pn])
            if s and _folded(ob, BVHTree.FromPolygons(Vh.tolist(), Fh.tolist(), all_triangles=True),
                             _face_normals(Vh, Fh)[0]) > 0:
                bpy.data.objects.remove(ob)
                redo, s = True, False
            else:
                obs[pn] = ob
        if redo:
            redo_parts[pn] = [int(want[pn]), bool(s)]
        info[pn] = {"joint_count": counts[pn], "budget": want[pn], "flat": round(flat_frac[pn], 3), "symmetric": s,
                    **({"focus_extra": extra[pn]} if extra.get(pn) else {})}
    # 3. the parts decimated again on their own: independent, so in parallel Blender processes
    for pn, (v, lp, sz, s) in _reduce_parts(job, redo_parts, pre_file).items():
        obs[pn] = _flat_mesh(pn, v, lp, sz)
        info[pn]["symmetric"] = s
    if pre_file:
        os.remove(pre_file)
    # 4. edges the collapse left lying across a bend are turned (flipfit.py): judged against the dense mesh each part
    #    was collapsed from (its pre-collapsed polygons; still magnified here when there is a focus warp)
    if ratio < 1.0 and job.get("flip", True):
        tf = time.time()
        for pn in names:
            n_flip = _flip_to_fit(obs, pn, source[pn])
            if n_flip:
                info[pn]["flipped_edges"] = n_flip
        print(f"@@t edge flips {sum(i.get('flipped_edges', 0) for i in info.values())} {time.time() - tf:.1f}s", flush=True)
    obs = [obs[pn] for pn in names]
    for pn, z in fixed.items():  # as given, its quads split in two (everything downstream reads triangles: kept as
        # quads, corners were read three at a time and the body came out as shards)
        ob = _flat_mesh(pn, z["verts"], z["loops"], z["sizes"])
        obs.append(ob)
        info[pn] = {"joint_count": int((z["sizes"] - 2).sum()), "budget": int((z["sizes"] - 2).sum()),
                    "flat": 0.0, "symmetric": False, "fixed": True}
    if job.get("focus_warp"):  # the mesh came magnified round focus spheres (focuswarp.py): put back
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import focuswarp
        for ob in obs:
            if info.get(ob.name, {}).get("fixed"):
                continue
            P = np.empty(len(ob.data.vertices) * 3)
            ob.data.vertices.foreach_get("co", P)
            ob.data.vertices.foreach_set("co", focuswarp.unwarp(P.reshape(-1, 3), job["focus_warp"]).ravel())
            ob.data.update()
    for ob in obs:
        ob.data.shade_smooth()
    t1b = time.time()
    if dec:  # the unwrap may be redone with other atlases (a regroup): keep the decimation
        arrays = {}
        for i, ob in enumerate(obs):
            arrays[f"{i}_V"], arrays[f"{i}_L"], arrays[f"{i}_S"] = _poly_arrays(ob)
        np.savez(dec["path"], key=np.array(dec["key"]), names=np.array([ob.name for ob in obs]),
                 info=np.array(json.dumps(info)), t1=np.array(t1 - t0), t1b=np.array(t1b - t0), **arrays)
    return _unwrap_and_save(job, obs, info, t0, t1 - t0, t1b - t0)


def _part_arrays(job):
    """The high mesh's triangles and the flattened polygons, per part: (triangles of, polygons of)."""
    z = np.load(job["mesh"])
    verts, faces, part = z["verts"], z["faces"], z["part"]
    all_names = [str(n) for n in z["part_names"]]
    fpart = part[faces[:, 0]]
    fl = np.load(job["flat"]) if job.get("flat") else None
    flat_of = {str(n): i for i, n in enumerate(fl["names"])} if fl is not None else {}

    def tris(pn):
        return _sub(verts, faces, fpart == all_names.index(pn))

    def polys(pn):
        """The part's flattened polygons (vertices, loop vertices, loop sizes, which triangles were dissolved)."""
        if pn in flat_of:
            i = flat_of[pn]
            return fl[f"{i}_V"], fl[f"{i}_L"], fl[f"{i}_S"], fl[f"{i}_gone"]
        Vh, Fh = tris(pn)
        return Vh, Fh.ravel(), np.full(len(Fh), 3), np.zeros(len(Fh), bool)
    return tris, polys


def reduce(job):
    """Worker: decimate some parts on their own ({part: [target, symmetric]}), from `source` (an npz of earlier
    results, "<part>|V/L/S") where it has them, else from their flattened polygons; save their polygons."""
    _clear()
    tris, polys = _part_arrays(job)
    src = np.load(job["source"]) if job.get("source") else None
    arrays, sym = {}, {}
    for i, (pn, (target, s)) in enumerate(job["parts"].items()):
        tr = time.time()
        Vh, Fh = tris(pn)
        poly = (src[f"{pn}|V"], src[f"{pn}|L"], src[f"{pn}|S"]) if src is not None and f"{pn}|V" in src.files \
            else polys(pn)
        ob, sym[pn] = _reduce(pn, poly, Vh, Fh, target, s)
        _clean(ob)
        V, L, st = _poly_arrays(ob)
        arrays[f"{i}_V"], arrays[f"{i}_L"], arrays[f"{i}_S"] = V, L, np.diff(np.r_[st, len(L)])
        bpy.data.objects.remove(ob)
        print(f"@@t reduce {pn} {int((np.asarray(poly[2]) - 2).sum())} -> {target}: {time.time() - tr:.1f}s", flush=True)
    np.savez(job["out"], names=np.array(list(job["parts"])), sym=np.array(json.dumps(sym)), **arrays)


def _reduce_parts(job, parts, source=None):
    """{part: (vertices, loop vertices, loop sizes, symmetric)} for parts decimated on their own (from `source`, see
    `reduce`), spread over worker Blender processes (biggest parts first, each to the least loaded worker)."""
    import subprocess
    import tempfile
    if not parts:
        return {}
    z = np.load(job["mesh"])
    all_names = [str(n) for n in z["part_names"]]
    size = dict(zip(all_names, np.bincount(z["part"][z["faces"][:, 0]], minlength=len(all_names)).tolist()))
    def shared_out(n):
        load, groups = [0] * n, [dict() for _ in range(n)]
        for pn in sorted(parts, key=lambda pn: -size.get(pn, 0)):
            i = int(np.argmin(load))
            groups[i][pn] = parts[pn]
            load[i] += size.get(pn, 0)
        return max(load), groups
    n = max(1, min(len(parts), int(job.get("workers", _mem_workers()))))
    # no more Blenders (0.25 GB each before it holds anything) than finish as soon as all n would: beside a character's
    # body its other parts all fit in one
    n = next(m for m in range(1, n + 1) if shared_out(m)[0] <= shared_out(n)[0])
    groups = shared_out(n)[1]
    out = {}
    with tempfile.TemporaryDirectory(prefix="hifipushie-reduce-") as tmp:
        procs = []
        for i, g in enumerate(groups):
            if not g:
                continue
            w = {"mode": "reduce", "mesh": job["mesh"], "flat": job.get("flat"), "parts": g, "source": source,
                 "out": os.path.join(tmp, f"r{i}.npz")}
            jp = os.path.join(tmp, f"r{i}.json")
            json.dump(w, open(jp, "w"))
            procs.append((subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1",
                                            "--python", os.path.abspath(__file__), "--", jp],
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True), w))
        for p, w in procs:
            log, _ = p.communicate()
            for line in log.splitlines():
                if line.startswith("@@t"):
                    print(line, flush=True)
            if p.returncode:
                raise RuntimeError(f"decimation worker failed:\n{log[-3000:]}")
            r = np.load(w["out"])
            sym = json.loads(str(r["sym"]))
            for i, pn in enumerate(str(x) for x in r["names"]):
                out[pn] = (r[f"{i}_V"], r[f"{i}_L"], r[f"{i}_S"], sym[pn])
    return out


def _object_arrays(ob) -> dict:
    """What the export bakes against and the GLB carries: vertices and per-corner vertex / uv / normal /
    MikkTSpace tangent + bitangent sign."""
    me = ob.data
    me.calc_tangents(uvmap="UVMap")
    nl = len(me.loops)
    vi = np.empty(nl, np.int32)
    me.loops.foreach_get("vertex_index", vi)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    uv = np.empty(nl * 2, np.float32)
    me.uv_layers["UVMap"].data.foreach_get("uv", uv)
    nrm = np.empty(nl * 3, np.float32)
    me.loops.foreach_get("normal", nrm)
    tan = np.empty(nl * 3, np.float32)
    me.loops.foreach_get("tangent", tan)
    sgn = np.empty(nl, np.float32)
    me.loops.foreach_get("bitangent_sign", sgn)
    return {"verts": co.reshape(-1, 3), "corner_vert": vi, "uv": uv.reshape(-1, 2), "normal": nrm.reshape(-1, 3),
            "tangent": tan.reshape(-1, 3), "sign": sgn}


def unwrap(job):
    """Worker: unwrap and pack some atlases (`only`: atlas indices) from the decimation cache, save each part's
    arrays (`_object_arrays`), its stats and the timings."""
    _clear()
    c = np.load(job["decimated"]["path"])
    cfg = job["parts"]
    only = set(job["only"])
    atlases = {}
    for i, pn in enumerate(str(n) for n in c["names"]):
        if cfg[pn]["atlas"] in only:
            ob = _poly_mesh(pn, c[f"{i}_V"], c[f"{i}_L"], c[f"{i}_S"])
            ob.data.shade_smooth()
            ob.data.uv_layers.new(name="UVMap")
            atlases.setdefault(cfg[pn]["atlas"], []).append(ob)
    out, stats = {}, {}
    for ai, group in atlases.items():
        stats.update(_unwrap_atlas(group, cfg, job, ai))
        for ob in group:
            out.update({f"{ob.name}|{k}": v for k, v in _object_arrays(ob).items()})
    np.savez(job["out"], stats=np.array(json.dumps(stats)), times=np.array(json.dumps(TIMES)), **out)


def _unwrap_parallel(job, atlases):
    """{part: arrays}, stats and timings of the atlases unwrapped by worker Blender processes (heaviest atlases
    first, each to the least loaded worker): the pack is ~50 s an atlas, and a density export has dozens."""
    import subprocess
    import tempfile
    n = max(1, min(len(atlases), int(job.get("workers", _mem_workers()))))
    load, groups = [0] * n, [[] for _ in range(n)]
    for ai in sorted(atlases, key=lambda a: -sum(len(ob.data.polygons) for ob in atlases[a])):
        i = int(np.argmin(load))
        groups[i].append(ai)
        load[i] += sum(len(ob.data.polygons) for ob in atlases[ai])
    arrays, stats, times = {}, {}, []
    with tempfile.TemporaryDirectory(prefix="hifipushie-unwrap-") as tmp:
        procs = []
        for i, g in enumerate(groups):
            if not g:
                continue
            w = {**job, "mode": "unwrap", "only": g, "out": os.path.join(tmp, f"u{i}.npz")}
            jp = os.path.join(tmp, f"u{i}.json")
            json.dump(w, open(jp, "w"))
            procs.append((subprocess.Popen([bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1",
                                            "--python", os.path.abspath(__file__), "--", jp],
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True), w))
        for p, w in procs:
            log, _ = p.communicate()
            if p.returncode:
                raise RuntimeError(f"unwrap worker failed:\n{log[-3000:]}")
            r = np.load(w["out"])
            stats.update(json.loads(str(r["stats"])))
            times += json.loads(str(r["times"]))
            for key in r.files:
                if "|" in key:
                    pn, k = key.rsplit("|", 1)
                    arrays.setdefault(pn, {})[k] = r[key]
    return arrays, stats, times


def _unwrap_and_save(job, obs, info, t0, joint_s, decimate_s, cached=False):
    cfg = job["parts"]
    t1b = time.time()
    atlases = {}
    for ob in obs:
        atlases.setdefault(cfg[ob.name]["atlas"], []).append(ob)
    dec = job.get("decimated")
    if len(atlases) > 1 and dec and os.path.exists(dec["path"]):  # independent atlases: in parallel
        arrays, stats, times = _unwrap_parallel(job, atlases)
        TIMES.extend(times)
    else:
        arrays, stats = {}, {}
        for ob in obs:
            ob.data.uv_layers.new(name="UVMap")
        for ai, group in atlases.items():
            stats.update(_unwrap_atlas(group, cfg, job, ai))
        for ob in obs:
            arrays[ob.name] = _object_arrays(ob)
    for pn, st in stats.items():
        info[pn].update(st)
    t2 = time.time()

    out = {"part_names": np.array([ob.name for ob in obs]), "atlas": np.array([cfg[ob.name]["atlas"] for ob in obs]),
           "info": np.array(json.dumps({"parts": info, "joint_s": joint_s, "decimate_s": decimate_s,
                                        "unwrap_s": t2 - t1b, "unwrap": TIMES, "decimation_cached": cached}))}
    for i, ob in enumerate(obs):
        out.update({f"{i}_{k}": v for k, v in arrays[ob.name].items()})
    np.savez(job["out"], **out)


def preview(job):
    _clear()
    bpy.ops.import_scene.gltf(filepath=job["glb"])
    for ob in list(bpy.data.objects):  # parts (or instances, prefabs) left out, e.g. the roof to see an interior
        # a part split for the atlases ("roof~2") goes with its part's name
        base = ob.name.split("~")[0]
        if any(n == h or n.endswith("_" + h) or ob.get("prefab") == h for h in job.get("hide", []) for n in (ob.name, base)):
            bpy.data.objects.remove(ob)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = job.get("samples", 24)
    scene.cycles.use_denoising = bool(job.get("denoise", True))  # off for texture close-ups: OIDN moved edges
    scene.render.resolution_x = scene.render.resolution_y = job.get("size", 512)
    scene.render.film_transparent = False
    scene.world = scene.world or bpy.data.worlds.new("w")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    lt = job.get("lighting")
    if lt:  # the model's style look (spec.style.look: suns, world, AgX look), as the scene's look renders it: a
        # preview under other lights and view transform read the stubble grey and the skin pale next to the look
        lin = lambda c: [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c[:3]]
        scene.view_settings.view_transform = lt.get("view", "AgX")
        if lt.get("look"):
            try:
                scene.view_settings.look = lt["look"]
            except TypeError:  # names differ between Blender versions ("AgX - Punchy" / "Punchy")
                scene.view_settings.look = lt["look"].split(" - ")[-1]
        scene.view_settings.exposure = float(lt.get("exposure", 0.0))
        wc = lt.get("world") or {}
        bg.inputs["Color"].default_value = (*lin(wc.get("color", [0.77, 0.81, 0.86])), 1)
        bg.inputs["Strength"].default_value = float(wc.get("strength", 0.6))
        lights = [(L["dir"], float(L.get("energy", 3.5)), math.radians(float(L.get("angle", 3.0))),
                   lin(L.get("color", [1.0, 1.0, 1.0])), L.get("shadow", True)) for L in lt.get("lights") or []]
    else:
        scene.view_settings.view_transform = "Standard"
        bg.inputs["Color"].default_value = (0.23, 0.24, 0.27, 1)
        bg.inputs["Strength"].default_value = 0.6
        lights = [((-1.0, -1.2, 1.4), 3.2, 0.03, (1, 1, 1), True), ((1.4, -0.6, 0.6), 1.2, 0.15, (1, 1, 1), True),
                  ((0.3, 1.5, 1.0), 2.0, 0.05, (1, 1, 1), True)]
    for k, (d, e, ang, col, shadow) in enumerate(lights):  # sun lamps, so the model's scale doesn't matter
        ld = bpy.data.lights.new(f"sun{k}", "SUN")
        ld.energy, ld.angle, ld.color = e, ang, col
        ld.use_shadow = bool(shadow)
        lo = bpy.data.objects.new(f"sun{k}", ld)
        lo.rotation_euler = Vector(d).to_track_quat("Z", "Y").to_euler()
        scene.collection.objects.link(lo)
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = "ORTHO"
    cam_data.clip_start, cam_data.clip_end = 0.001, 1000
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    poses = job.get("poses")
    if poses is None:
        _render_views(job, scene, cam, cam_data, "")
        return
    keyed = [ob for ob in scene.objects if ob.type == "MESH" and ob.data.shape_keys]
    arms = [ob for ob in scene.objects if ob.type == "ARMATURE"]
    for i, pose in enumerate(poses):  # face shapes: the morph targets (shape keys on import) at these weights
        for ob in keyed:
            for kb in ob.data.shape_keys.key_blocks[1:]:
                if kb.name.startswith("corr_"):  # pose correctives are driven by joint angles, never reset here
                    continue
                kb.slider_min = min(kb.slider_min, -1.0)
                kb.value = float(pose.get(kb.name, 0.0))
        # "turns": {joint: [x, y, z, deg]}: each joint turned about a model-space axis through its own head, on top
        # of its parent's turn (rig_model.pose's convention). The importer gives bones its own rest axes, so the turn is
        # carried into each bone's rest frame.
        turns = pose.get("turns") or {}
        for arm in arms:
            for pb in arm.pose.bones:
                pb.rotation_mode = "QUATERNION"
                t = turns.get(pb.name)
                if t is None:
                    pb.rotation_quaternion = (1, 0, 0, 0)
                    continue
                rest = pb.bone.matrix_local.to_3x3()
                r = Matrix.Rotation(math.radians(float(t[3])), 3, Vector(t[:3]).normalized())
                pb.rotation_quaternion = (rest.inverted() @ r @ rest).to_quaternion()
        bpy.context.view_layer.update()
        _render_views(job, scene, cam, cam_data, f"_p{i}")


def _render_views(job, scene, cam, cam_data, sfx):
    for v in job["views"]:
        d = Vector(v["dir"]).normalized()
        up = Vector(v["up"])
        right = up.cross(d).normalized()
        up = d.cross(right).normalized()
        if v.get("eye") is not None:  # a perspective camera (render.camera_frame): close-ups of the textures
            cam_data.type, cam_data.angle = "PERSP", math.radians(v["fov"])
            cam_data.sensor_fit = "HORIZONTAL"
            cam.matrix_world = Matrix.Translation(Vector(v["eye"])) @ Matrix((right, up, d)).transposed().to_4x4()
        else:
            cam_data.type = "ORTHO"
            cam.matrix_world = Matrix.Translation(Vector(v["center"]) + d * 50) @ Matrix((right, up, d)).transposed().to_4x4()
            cam_data.ortho_scale = v["scale"]
        scene.render.filepath = v["out"][:-4] + sfx + ".png" if sfx else v["out"]
        bpy.ops.render.render(write_still=True)


def graft_topology(job):
    """A body's quads (the template wrap) and a grafted head's own quads, each already cut at a clean neck loop
    (retopo_fit.graft_head), joined: the head un-subdivided `unsub` times (GNM's 12k quads to ~6k), the two open neck
    loops bridged (`cuts` rings between). Writes {verts, loops, sizes, bridge (new vertex mask)}."""
    import bmesh
    _clear()
    c, n, g = Vector(job["plane_c"]), Vector(job["plane_n"]).normalized(), float(job["gap"])

    def load(path, name):
        z = np.load(path)
        ob = _poly_mesh(name, z["verts"], z["loops"], np.r_[0, np.cumsum(z["sizes"])[:-1]])
        ob.data.update(calc_edges=True)
        return ob
    body, head = load(job["body"], "body"), load(job["head"], "head")
    bpy.context.view_layer.objects.active = head
    for _ in range(int(job.get("unsub", 1))):
        m = head.modifiers.new("d", "DECIMATE")
        m.decimate_type, m.iterations = "UNSUBDIV", 1
        bpy.ops.object.modifier_apply(modifier="d")
    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    head.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    ob = body
    n0 = len(ob.data.vertices)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    reach = float(job.get("reach", 0.15))
    for x in (*bm.verts, *bm.faces):  # (everything comes in selected: the bridge then ate the faces)
        x.select = False
    for e in bm.edges:
        e.select = e.is_boundary and all(abs((v.co - c).dot(n)) < g and (v.co - c).length < reach for v in e.verts)
    for e in bm.edges:
        if e.select:
            for v in e.verts:
                v.select = True
    bm.to_mesh(ob.data)
    bm.free()
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="EDGE")
    bpy.ops.mesh.bridge_edge_loops(number_cuts=int(job.get("cuts", 2)), interpolation="SURFACE", smoothness=1.0)
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    me = ob.data
    V = np.array([v.co[:] for v in me.vertices])
    S = np.array([len(p.vertices) for p in me.polygons])
    L = np.array([i for p in me.polygons for i in p.vertices])
    bridge = np.zeros(len(V), bool)
    bridge[n0:] = True
    np.savez(job["out"], verts=V, loops=L, sizes=S, bridge=bridge)
    print(f"@@graft {len(V)} verts, {len(S)} faces, {np.bincount(S).tolist()} by size, {int(bridge.sum())} bridge verts",
          flush=True)


job = json.load(open(sys.argv[sys.argv.index("--") + 1]))
{"graft_topology": graft_topology, "lowpoly": lowpoly, "reduce": reduce, "unwrap": unwrap, "preview": preview}[job["mode"]](job)
