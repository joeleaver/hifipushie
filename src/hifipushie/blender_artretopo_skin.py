"""Artist retopo, inside Blender: the body is weighed as one skin and no vertex keeps more than four bones
(blender_artretopo_rig.py; the sums are in artretopo_skin.py).

welded: glTF import merges a UV seam's doubles only where their normals agree, so the body is still cut in places, and bone
heat and every smoothing pass stop at a cut: the two sides got different weights, and the seam opened when posed. The
weights are therefore made on a copy with one vertex per place, and take_from gives them back: doubles are equal because
they ARE the same vertex.
fitted: the shares worked out over all the poses, then four bones, on the welded copy and on LOD1 (whose weights are
interpolated from the body, up to eight bones again)."""
import bpy
import numpy as np

import artretopo_posefit as FIT
import artretopo_poses as POSES
import artretopo_skeleton as SKELETON
import artretopo_skin as SK
import blender_artretopo_rom as ROM

CHAINS = [["Hips", "Spine", "Spine1", "Spine2"]] + [[s + b for b in ("Shoulder", "Arm_bend", "Arm")] for s in ("Left", "Right")]


def _places(o):
    """the object's vertices, and per vertex its place: (points of the places, place of each vertex)"""
    me = o.data; P = np.array([v.co[:] for v in me.vertices])
    first, place = np.unique(SK.places(P, [list(p.vertices) for p in me.polygons]), return_inverse=True)
    return P[first], place.ravel()


def welded(body):
    """a copy of the body with one vertex per place (no UVs, no material), and each body vertex's vertex on it"""
    P, place = _places(body); faces = [list(dict.fromkeys(int(place[i]) for i in p.vertices)) for p in body.data.polygons]
    me = bpy.data.meshes.new("skin"); me.from_pydata(P.tolist(), [], [f for f in faces if len(f) > 2]); me.update()
    o = bpy.data.objects.new("skin", me); bpy.context.scene.collection.objects.link(o); o.matrix_world = body.matrix_world.copy()
    return o, place


def table(o):
    W = np.zeros((len(o.data.vertices), len(o.vertex_groups)))
    for v in o.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    return W


def write(o, names, W):
    """the object's groups: `names`, holding W and nothing else"""
    o.vertex_groups.clear(); groups = [o.vertex_groups.new(name=n) for n in names]
    for i, j in zip(*np.nonzero(W)):
        groups[j].add([int(i)], float(W[i, j]), "REPLACE")


def take_from(body, skin, place):
    write(body, [g.name for g in skin.vertex_groups], table(skin)[place])


def pose_moves(rig, J, BONES, HELP, PFX, names):
    """(pose, bone, 4, 4): what each bone does to a vertex, in the poses the range of motion checks, on either side (a table's one
    raised leg is the left), and with each finger curled in turn (no standard pose moves one)"""
    out = []; poses = POSES.standard(J["joints"], J.get("bind"))
    poses = {k: v for k, v in poses.items() if not k.startswith("lids_")}         # a lid's skin is drawn: nothing there to fit
    for f in J["joints"].get("fingers") or {}:
        poses[f"curl_{f}"] = [(f"{side}Hand{f}{k}", "lx", 50) for side in ("Left", "Right") for k in (1, 2, 3)]
    specs = list(poses.values()); specs += [m for m in (POSES.mirrored(s, J["joints"]) for s in specs) if sorted(m, key=str) not in [sorted(s, key=str) for s in specs]]
    for spec in specs:
        ROM.set_pose(rig, spec, {"clavicle": 0.3, **J}, BONES, HELP, PFX)
        out.append([np.array(rig.pose.bones[n].matrix @ rig.data.bones[n].matrix_local.inverted()) if n in rig.pose.bones
                    else np.eye(4) for n in names])
    ROM.set_pose(rig, [], J, BONES, HELP, PFX)
    return np.array(out)


def fitted(o, rig, J, BONES, HELP, PFX, own=False, still=()) -> dict:
    """the shares worked out over the poses (artretopo_posefit), four bones a vertex and one set of weights per place; returns
    the counts. What the head holds alone stays as the passes made it, and so do the shares of the lids; those of the jaw, a tail
    and the ears too, but at the corners of a triangle that would still turn over (a lip's). own: each vertex keeps to the bones it
    has (LOD1, weighted from the fitted body). still: vertices that stay as they are (a loose piece that rides one bone)"""
    P, place = _places(o); names = [g.name for g in o.vertex_groups]; W = np.zeros((len(P), len(names)))
    np.add.at(W, place, table(o)); W /= np.bincount(place)[:, None]; W /= W.sum(1, keepdims=True)
    given = J["joints"].get("skeleton"); own_bones = [e["bone"] for e in J["joints"].get("extra", [])] if not given else [b for c in SKELETON.drawn(given) for b in c[0]]
    chains = [[names.index(PFX + b) for b in c if PFX + b in names] for c in (SKELETON.limbs(given) if given else CHAINS)]; chains = [c for c in chains if len(c) > 1]
    E = place[np.array([e.vertices[:] for e in o.data.edges]).reshape(-1, 2)]; E = np.unique(np.sort(E, 1), axis=0); E = E[E[:, 0] != E[:, 1]]
    faces = [f for f in (list(dict.fromkeys(int(place[i]) for i in p.vertices)) for p in o.data.polygons) if len(f) > 2]
    M = pose_moves(rig, J, BONES, HELP, PFX, names)
    own_bones = [b for b in own_bones if PFX + b in names]; drawn = [names.index(PFX + b) for b in own_bones]
    four = lambda w: SK.limit(w, P, E, M, chains, kept=drawn)[0]
    had = int(((W > SK.FAINT).sum(1) > SK.BONES).sum()); share = lambda *b: W[:, [names.index(PFX + n) for n in b if PFX + n in names]].sum(1)
    free = share(*(() if given else ("Head", "Jaw")), *own_bones) < 0.999; free[place[list(still)]] = False
    kept = ([names.index(PFX + "Jaw")] if PFX + "Jaw" in names else []) + drawn
    X, said = FIT.fit(four(W) if own else W, P, faces, M, free, None if own else four, kept, firm=[names.index(PFX + b) for b in own_bones if "EyeLid" in b])
    write(o, names, X[place])
    return {"over_4_before": had, "max_bones": int((X > 0).sum(1).max()), **said}
