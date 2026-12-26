"""Artist retopo, the range-of-motion pass (imported by blender_artretopo_posecheck.py inside Blender).

The poses are artretopo_poses.POSES (every arm pose AIMED, so an A-pose bind and an arms-down bind get the same
motion; arms_down from the rig's bind). Each is [(bone, world axis, degrees)], [(bone, "lx", degrees)] (about the
bone's own x: a finger's curl) or [(bone, "aim", direction)] (resolved from the bone's CURRENT direction), applied
parent-first about each joint. Past 60 deg of arm lift about an axis the clavicle takes a share
(0.3), never for an aimed arm; a helper bone turns half as far as its joint (half the aim, for an aim). Measured per pose on the body: folds (faces whose normal opposes their
neighbours' mean), turned_over (triangles inside out, and how many of them can be seen; LOD1's own beside it), squashed edges (< 0.5 x rest length), stretched (> 1.8 x), min / max ratio, seam_gap_mm (the widest a
UV seam opens; LOD1's own beside it): anything over 0 is a slit you can see through. mouth_open_20's
stretched edges are the mouth bag opening (expected), not a fault."""
import math

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

import artretopo_animal as ANIMAL
import artretopo_posefit as FIT
import artretopo_skin as SK
import blender_artretopo_common as C

from artretopo_poses import POSES, S30, C30  # noqa: E402,F401 (the table: plain Python, tested without Blender)


def expand(spec, J, rig, HELP, PFX):
    """the clavicle's share (an arm turned past 60 deg about a world axis) and the half-angle helpers. An AIMED bone
    is resolved in set_pose from its CURRENT direction (a child's rest direction is wrong once its parent moved) and
    takes no clavicle share (it pulls an aimed arm inward); its helper turns half the aim there."""
    if "skeleton" in J["joints"]:                 # no clavicle and no helpers: the bones as they were given
        return list(spec)
    out = []
    clav = J.get("clavicle", 0.3)
    for bn, ax, deg in spec:
        if ax == "aim":
            out.append((bn, "aim", deg)); continue
        side = "Left" if bn.startswith("Left") else "Right" if bn.startswith("Right") else ""
        j = bn[len(side):]
        if ax != "lx" and j == "Arm" and clav and abs(deg) > 60:       # past 60 deg the clavicle lifts a share of it
            out.append((side + "Shoulder", ax, deg * clav)); deg = deg * (1 - clav)
        out.append((bn, ax, deg))
        if j in HELP:
            out.append((bn + "_bend", ax, deg * 0.5))
    return out


def set_pose(rig, spec, J, BONES, HELP, PFX):
    """each entry turns its bone about its joint, parents first: (bone, world axis, deg), (bone, "lx", deg) about the
    bone's own current x axis (a finger curling), (bone, "aim", direction) pointing the bone along a world direction"""
    spec = expand(spec, J, rig, HELP, PFX)
    order = [PFX + n for n, *_ in BONES]
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = Quaternion(); pb.location = (0, 0, 0)
    bpy.context.view_layer.update()
    key = lambda n: order.index(PFX + n) if PFX + n in order else 10 ** 6 + order.index(PFX + n.replace("_bend", ""))

    def turn(pb, axis, ang):
        hd = pb.matrix.to_translation()
        pb.matrix = Matrix.Translation(hd) @ Matrix.Rotation(ang, 4, axis) @ Matrix.Translation(-hd) @ pb.matrix
        bpy.context.view_layer.update()

    for n in sorted({s[0] for s in spec}, key=key):
        pb = rig.pose.bones[PFX + n]
        for bn, ax, deg in spec:
            if bn != n:
                continue
            if ax == "aim":
                cur = (pb.matrix.to_3x3() @ Vector((0, 1, 0))).normalized()
                axis, ang = cur.rotation_difference(Vector(deg).normalized()).to_axis_angle()
                turn(pb, axis, ang)
                hb = rig.pose.bones.get(PFX + n + "_bend")
                if hb:
                    turn(hb, axis, ang / 2)
                continue
            if ax == "lx":
                ax = (pb.matrix.to_3x3() @ Vector((1, 0, 0))).normalized()
            turn(pb, Vector(ax), math.radians(deg))


ROUND = [Vector((math.cos(a) * r, math.sin(a) * r, z)) for k in range(80)          # 80 directions evenly round a point
         for z, a in [(1 - (2 * k + 1) / 80, math.pi * (1 + 5 ** 0.5) * (k + 0.5))] for r in [math.sqrt(1 - z * z)]]


class Rest:
    def __init__(self, body):
        bm = bmesh.new(); bm.from_mesh(body.data); bm.verts.ensure_lookup_table()
        self.length = [e.calc_length() for e in bm.edges]
        self.edges = [(e.verts[0].index, e.verts[1].index) for e in bm.edges]
        self.faces = [[v.index for v in f.verts] for f in bm.faces]
        self.nbr = [[g.index for e in f.edges for g in e.link_faces if g.index != f.index] for f in bm.faces]
        self.e2f = {}
        for f in bm.faces:
            for e in f.edges:
                self.e2f.setdefault(e.index, []).append(f.index)
        self.place = SK.places([v.co[:] for v in bm.verts], self.faces)
        self.lo = [min(v.co[k] for v in bm.verts) for k in range(3)]
        self.hi = [max(v.co[k] for v in bm.verts) for k in range(3)]
        bm.free()


def posed(body):
    dg = bpy.context.evaluated_depsgraph_get(); ev = body.evaluated_get(dg); m = ev.to_mesh()
    co = [v.co.copy() for v in m.vertices]; ev.to_mesh_clear()
    return co


def seam_gap(co, R):
    return round(SK.gap([v[:] for v in co], R.place) * 1000, 2)


def skin_counts(o):
    """bones per vertex: a file holds four, so with more it moves differently from what is measured here"""
    n = [sum(g.weight > 1e-6 for g in v.groups) for v in o.data.vertices]
    return {"max_bones": max(n), "over_4": sum(k > 4 for k in n)}


def turned_over(o, rig, R, co) -> tuple[int, int]:
    """the triangles whose posed normal points against their rest normal as the bones carry it, and how many of them can be seen
    from outside (over 5 % of the directions round one are clear). `folds` compares a face with its neighbours, so a patch
    that turned over whole passes there"""
    P = np.array([v.co[:] for v in o.data.vertices]); o.data.calc_loop_triangles(); T = np.array([t.vertices[:] for t in o.data.loop_triangles])
    names = [g.name for g in o.vertex_groups]; W = np.zeros((len(P), len(names)))
    for v in o.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    B = rig.pose.bones; M = np.array([np.array(B[n].matrix @ B[n].bone.matrix_local.inverted()) if n in B else np.eye(4) for n in names])
    bad = np.nonzero(FIT.turned(W / np.maximum(W.sum(1, keepdims=True), 1e-9), P, T, M[None])[0])[0]
    if not len(bad):
        return 0, 0
    tree = BVHTree.FromPolygons([v[:] for v in co], T.tolist()); H = R.hi[2] - R.lo[2]; seen = 0
    for t in bad:
        c = sum((co[i] for i in T[t]), Vector()) / 3
        seen += sum(tree.ray_cast(c + d * 3e-4 * H, d)[0] is None for d in ROUND) > 0.05 * len(ROUND)
    return len(bad), seen


def measure(body, R):
    co = posed(body)
    ratio = [(co[i] - co[j]).length / max(L, 1e-9) for (i, j), L in zip(R.edges, R.length)]
    fn = [((co[f[1]] - co[f[0]]).cross(co[f[2]] - co[f[0]])).normalized() for f in R.faces]
    folds = 0
    for k in range(len(R.faces)):
        avg = Vector((0, 0, 0))
        for g in R.nbr[k]:
            avg += fn[g]
        if avg.length > 1e-9 and fn[k].dot(avg.normalized()) < 0.0:
            folds += 1
    return dict(folds=folds, squashed=sum(r < 0.5 for r in ratio), stretched=sum(r > 1.8 for r in ratio),
                min_ratio=round(min(ratio), 3), max_ratio=round(max(ratio), 3), seam_gap_mm=seam_gap(co, R)), ratio


# where each pose is seen from; a four-legged body from its side, and from its left front: its left legs are the ones that move
VIEWS = {"person": {"front": (0, -1, 0), "3q": (-0.9, -1, 0.35)}, "animal": {"side": (1, 0, 0), "3q": (0.9, -1, 0.35)}}


def width(R, given) -> float:
    """how wide the camera sees: by the height for a person, by the longest side for a body that may be longer than it is tall"""
    return 1.25 * max(b - a for a, b in zip(R.lo, R.hi)) if given else 1.45 * (R.hi[2] - R.lo[2])


def spec_of(v):
    """a pose from JSON: [[bone, [axis], degrees] | [bone, "lx", degrees] | [bone, "aim", [direction]], ...]"""
    return [(b, a if a in ("aim", "lx") else tuple(a), tuple(d) if a == "aim" else float(d)) for b, a, d in v]


def run(J, sc, rig, body, LODS, props, BONES, HELP, PFX, poses, wheel=None):
    """pose, measure, render (front + 3/4) every pose in `poses` ({name: spec}); LOD1 in four of them"""
    D = J["dir"]; R = Rest(body); globals()["_REST"] = R
    H = R.hi[2] - R.lo[2]; ctr = [(a + b) / 2 for a, b in zip(R.lo, R.hi)]
    sh = C.workbench(sc, 520, colour="TEXTURE"); sh.show_cavity = False
    given = J["joints"].get("skeleton"); cam = C.ortho_camera(sc, width(R, given))
    res = {}; RL = [Rest(o) for o in LODS]
    for o in LODS:                  # LOD1 has its own pictures below
        o.hide_render = True
    for name, spec in poses.items():
        if wheel:
            wheel.hide_render = name != "wheel_grip"
        set_pose(rig, spec, J, BONES, HELP, PFX)
        r, _ = measure(body, R); r["turned_over"], r["turned_over_seen"] = turned_over(body, rig, R, posed(body))
        if LODS:
            r["lod1_turned_over"] = sum(turned_over(o, rig, q, posed(o))[0] for o, q in zip(LODS, RL))
            r["lod1_seam_gap_mm"] = max(seam_gap(posed(o), q) for o, q in zip(LODS, RL))
        res[name] = r; print("POSE", name, r)
        for vn, d in VIEWS["animal" if given else "person"].items():
            C.aim(cam, ctr, d); sc.render.filepath = f"{D}/rom_{name}_{vn}.png"; bpy.ops.render.render(write_still=True)
    if LODS and J.get("lod_renders", True):
        for nm in [n for n in (["rest", *ANIMAL.attach(given)[1:4]] if given else ("rest", "arms_side_80", "knee_up_100", "mouth_open_20")) if n in poses]:
            set_pose(rig, poses[nm], J, BONES, HELP, PFX)
            for o in sc.objects:
                if o.type == "MESH":
                    o.hide_render = not (o in LODS or o in props)
            C.aim(cam, ctr, VIEWS["animal" if given else "person"]["3q"]); sc.render.filepath = f"{D}/lod1_{nm}.png"; bpy.ops.render.render(write_still=True)
        for o in sc.objects:
            if o.type == "MESH":
                o.hide_render = o in LODS
    set_pose(rig, [], J, BONES, HELP, PFX)
    return {"poses": res, "height": round(H, 4), "skin": {o.name: skin_counts(o) for o in [body, *LODS]}}


def close_framing(J, H):
    """close-up views from the joints (left side, +x): (direction, target, ortho scale) per pose"""
    if "skeleton" in J["joints"]:
        R = globals()["_REST"]; size = max(b - a for a, b in zip(R.lo, R.hi))
        return {k: (d, Vector(T), s) for k, (d, T, s) in ANIMAL.close(J["joints"]["skeleton"], size).items()}
    jt = {k: Vector(v) for k, v in J["joints"].items() if isinstance(v, (list, tuple)) and len(v) == 3
          and all(isinstance(x, (int, float)) for x in v)}
    sh, el, kn = jt["shoulder"], jt["elbow"], jt["knee"]
    out = {"arms_side_80": ((-0.3, -1, 0.3), sh + Vector((0.05, 0, 0.0)) * H, 0.5 * H),
           "arms_up_150": ((-0.6, -1, 0.2), sh + Vector((0.06, 0, 0.1)) * H, 0.5 * H),
           "arms_forward_90": ((0.9, -0.6, 0.3), sh, 0.5 * H),
           "elbows_120": ((-0.5, -1, 0.1), el, 0.4 * H),
           "knee_up_100": ((-0.9, -1, 0.1), kn, 0.55 * H),
           "crouch": ((-1, -0.8, 0.2), Vector((0, kn.y, kn.z)), 0.6 * H)}
    if "wheel" in J["joints"]:
        wc = Vector(J["joints"]["wheel"]["c"])
        out.update({"wheel_grip#3q": ((-0.9, -1, 0.35), wc, 0.6 * H), "wheel_grip#side": ((-1, -0.05, 0.05), wc, 0.6 * H)})
    if "jaw" in jt:
        m = jt["jaw"] * 0.3 + jt["jaw_tip"] * 0.7
        out.update({"rest#mouth_front": ((0, -1, 0.1), m, 0.22 * H), "mouth_open_20#front": ((0, -1, 0.1), m, 0.22 * H),
                    "mouth_open_20#3q": ((-0.7, -1, 0.0), m, 0.22 * H)})
    return out


def close_ups(J, sc, rig, body, BONES, HELP, PFX, poses, extra=None, standard=True, wheel=None):
    """grey clay, faces with an edge squashed < 0.5 or stretched > 1.8 in red, a thin wire"""
    D = J["dir"]; R = globals()["_REST"]; H = R.hi[2] - R.lo[2]
    sh = C.workbench(sc, 700); sh.show_cavity = True
    body.data.materials.clear()
    body.data.materials.append(C.flat_mat("grey", (0.82, 0.8, 0.77, 1))); body.data.materials.append(C.flat_mat("red", (0.9, 0.12, 0.1, 1)))
    C.wire_copy(sc, body, 0.0009 * H, (0.1, 0.1, 0.12, 1))
    cam = sc.camera
    frames = {k: v for k, v in close_framing(J, H).items() if k.split("#")[0] in poses} if standard else {}
    for k, v in (extra or {}).items():            # your own close-ups: {name: {view, target, scale}}
        if k.split("#")[0] not in poses:
            raise ValueError(f"close-up {k!r}: no pose {k.split('#')[0]!r} in this run")
        frames[k] = (tuple(v["view"]), Vector(v["target"]), float(v["scale"]))
    for name, (d, T, scale) in frames.items():
        if wheel:
            wheel.hide_render = name.split("#")[0] != "wheel_grip"
        set_pose(rig, poses[name.split("#")[0]], J, BONES, HELP, PFX)
        co = posed(body); badf = set()
        for k, ((i, j), L) in enumerate(zip(R.edges, R.length)):
            r = (co[i] - co[j]).length / max(L, 1e-9)
            if r < 0.5 or r > 1.8:
                badf.update(R.e2f.get(k, []))
        for p in body.data.polygons:
            p.material_index = 1 if p.index in badf else 0
        cam.data.ortho_scale = scale; C.aim(cam, T, d)
        sc.render.filepath = f"{D}/close_{name.replace('#', '_')}.png"; bpy.ops.render.render(write_still=True)
    set_pose(rig, [], J, BONES, HELP, PFX)


# ---- a racer's grip on a wheel (joints "wheel": {c, r, tilt}, "grip_deg", "fingers"): two-bone IK, solved by a curl
def wheel_frame(JT):
    t = math.radians(JT["wheel"]["tilt"]); Cw = Vector(JT["wheel"]["c"]); r = JT["wheel"]["r"]
    n = Vector((0, -math.sin(t), math.cos(t))); up = Vector((0, math.cos(t), math.sin(t)))   # the wheel's normal; its 'up'
    return Cw, r, n, up


def grip_spec(rig, JT, PFX, curl):
    """each wrist just outside its grip point (two-bone IK, elbow out and down), the hand aimed over the rim, every
    finger joint curled `curl` deg about the rim's tangent there"""
    Cw, r, n, up = wheel_frame(JT); spec = []; B = rig.data.bones
    for side, sg, clock in (("Left", 1, JT.get("grip_deg", 30)), ("Right", -1, 180 - JT.get("grip_deg", 30))):
        th = math.radians(clock); u = (Vector((math.cos(th), 0, 0)) + up * math.sin(th)).normalized()
        Pg = Cw + u * r; tang = (Vector((-math.sin(th), 0, 0)) + up * math.cos(th)).normalized()
        S = B[PFX + side + "Arm"].head_local; E0 = B[PFX + side + "ForeArm"].head_local; W0 = B[PFX + side + "Hand"].head_local
        a_, b_ = (E0 - S).length, (W0 - E0).length
        Wt = Pg + u * 0.035 - n * 0.015
        dv = Wt - S; d = min(dv.length, 0.985 * (a_ + b_)); uu = dv.normalized()
        pole = Vector((sg, 0.0, -0.6)).normalized(); vp = (pole - uu * pole.dot(uu)).normalized()
        ca = max(-1, min(1, (a_ * a_ + d * d - b_ * b_) / (2 * a_ * d)))
        E = S + (uu * ca + vp * math.sqrt(1 - ca * ca)) * a_; Wp = S + uu * d
        spec += [(side + "Arm", "aim", tuple(E - S)), (side + "ForeArm", "aim", tuple(Wp - E)),
                 (side + "Hand", "aim", tuple((Pg + n * 0.01 - Wp).normalized()))]
        spec += [(f"{side}Hand{f}{k}", tuple(tang * sg), curl) for f in JT["fingers"] for k in (1, 2, 3)]
    return spec


def grip_error(rig, JT, PFX):
    """mean distance of the finger tips and middle joints from the rim's centre line"""
    Cw, r, n, _ = wheel_frame(JT); err = []
    for side in ("Left", "Right"):
        for f in JT["fingers"]:
            for k in (2, 3):
                p = rig.pose.bones[PFX + f"{side}Hand{f}{k}"].tail; q = p - Cw; q -= n * q.dot(n)
                err.append((p - (Cw + q.normalized() * r)).length)
    return sum(err) / len(err)


def solve_grip(rig, J, BONES, HELP, PFX):
    JT = J["joints"]; best = None
    for curl in range(-75, 80, 5):
        spec = grip_spec(rig, JT, PFX, curl); set_pose(rig, spec, J, BONES, HELP, PFX); e = grip_error(rig, JT, PFX)
        if best is None or e < best[0]:
            best = (e, curl, spec)
    return best


def wheel_object(JT):
    bpy.ops.mesh.primitive_torus_add(major_radius=JT["wheel"]["r"], minor_radius=0.012, location=JT["wheel"]["c"],
                                     rotation=(math.radians(JT["wheel"]["tilt"]), 0, 0))
    w = bpy.context.active_object; w.name = "wheel"; w.hide_render = True
    return w
