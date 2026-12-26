"""Artist retopo, inside Blender: the rig of a skeleton given as named bones (artretopo_skeleton; blender_artretopo_rig.py calls these where
a two-legged rig has its own passes).

bones: the rig script's (bone, parent, head point, tail point) list and the points, under names of their own.
weights: after bone heat. The cage's groups that draw a bone's skin, empty vertices, then the loose pieces.
A LOOSE PIECE (an eyeball, an ear tag, a hoof joined into the body's mesh: skin of its own, under SMALL of the whole surface) rides one bone
whole: by itself bone heat gives an eyeball a different share at every point, and it dents as the head turns. Its bone: the one
said (rides: [{at, bone}]), else the one that holds the skin nearest to it."""
import bpy
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

import blender_artretopo_extra as X
import blender_artretopo_skin as SKIN
import blender_artretopo_weights as W

SMALL = 0.1             # of the surface


def bones(JT) -> list:
    """the armature's list; the points go into JT (no dots: a dot there means a side)"""
    out = []
    for k, b in enumerate(JT["skeleton"]["bones"]):
        JT[f"at{k}"], JT[f"at{k}_end"] = b["head"], b["tail"]; out.append((b["name"], b["parent"], f"at{k}", f"at{k}_end"))
    return out


def edit(arm_d, JT):
    """each bone by itself (a clip may move one off its parent), its x across the body, so a turn about x bends it fore and aft; and
    markers take no skin"""
    for b in JT["skeleton"]["bones"]:
        e = arm_d.edit_bones[b["name"]]; e.use_connect = False; d = (e.tail - e.head).normalized(); z = Vector((1, 0, 0)).cross(d)
        e.align_roll(z if z.length > 0.2 else Vector((0, -1, 0))); e.use_deform = b["skin"]


def loose(o) -> list:
    """[vertex numbers] of each loose piece of a mesh, the body itself left out"""
    n = len(o.data.vertices); at = np.arange(n); E = np.array([e.vertices[:] for e in o.data.edges]).reshape(-1, 2)
    while True:                                         # every vertex takes the lowest number it is joined to
        low = at.copy(); np.minimum.at(low, E[:, 0], at[E[:, 1]]); np.minimum.at(low, E[:, 1], at[E[:, 0]]); low = low[low]
        if (low == at).all():
            break
        at = low
    area = np.zeros(n)
    for p in o.data.polygons:
        area[at[p.vertices[0]]] += p.area
    ids = [i for i in np.unique(at) if area[i] < SMALL * area.sum() and i != area.argmax()]
    return [np.nonzero(at == i)[0] for i in ids]


def nearest_bone(points, tree, on, table, names) -> str:
    """the bone with the most hold on the skin nearest to some points"""
    share = np.zeros(len(names))
    for p in points:
        _, i, d = tree.find(p); share += table[on[i]] / (d + 1e-3)
    return names[int(share.argmax())]


def skin_tree(o, but=()):
    """(tree, the vertices in it) of a mesh's skin without the vertices `but`"""
    off = set(map(int, but)); on = [v.index for v in o.data.vertices if v.index not in off]; kd = KDTree(len(on))
    for k, i in enumerate(on):
        kd.insert(o.matrix_world @ o.data.vertices[i].co, k)
    kd.balance(); return kd, on


def ride(o, rides=()) -> tuple[list, list]:
    """every loose piece whole on one bone: (the vertices that ride, [{at, bone, vertices, asked}])"""
    pieces = loose(o)
    if not pieces:
        if rides:
            raise SystemExit("rides: the body has no loose pieces")
        return [], []
    held = np.concatenate(pieces); names = [g.name for g in o.vertex_groups]; T = SKIN.table(o); tree, on = skin_tree(o, held)
    P = np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices]); size = np.ptp(P, axis=0).max(); asked = {}
    for r in rides:
        far = [np.linalg.norm(P[i] - r["at"], axis=1).min() for i in pieces]; k = int(np.argmin(far))
        if far[k] > 0.05 * size:
            raise SystemExit(f"rides: no loose piece near {r['at']}; they lie at {[P[i].mean(0).round(3).tolist() for i in pieces]}")
        if asked.setdefault(k, r["bone"]) != r["bone"]:
            raise SystemExit(f"rides: the piece at {P[pieces[k]].mean(0).round(3).tolist()} is given both {asked[k]!r} and {r['bone']!r}")
    said = []
    for k, i in enumerate(pieces):
        bone = asked.get(k) or nearest_bone([Vector(p) for p in P[i]], tree, on, T, names)
        if bone not in names:
            o.vertex_groups.new(name=bone); names.append(bone); T = np.c_[T, np.zeros(len(T))]
        T[i] = 0; T[i, names.index(bone)] = 1
        said.append({"at": P[i].mean(0).round(3).tolist(), "bone": bone, "vertices": len(i), "asked": k in asked})
    SKIN.write(o, names, T)
    return held.tolist(), said


def weights(J, D, skin, G, look) -> tuple[list, dict]:
    """the passes after bone heat; (the vertices that ride, the numbers for rig.json)"""
    JT = J["joints"]; given = JT["skeleton"]; T = SKIN.table(skin); on = [b["name"] for b in given["bones"] if b["skin"]]
    if not len(T) or T.sum() < 1e-6:
        raise SystemExit("bone heat gave no bone any skin: the bones must lie inside the body, and the body be one closed skin (retopo_check mesh=low)")
    info = {}
    if any(b.get("group") for b in given["bones"]):
        X.set_aside(skin, JT, ""); info["extra_verts"] = X.lay(skin, JT, G, look, "")
    info["empty_filled"] = W.fill_empty(skin); held, said = ride(skin, J.get("rides") or ()); info["normalised"] = W.normalise(skin)
    if said:
        info["loose_pieces"] = said
    names = [g.name for g in skin.vertex_groups]; most = dict(zip(names, SKIN.table(skin).max(0))); bare = [n for n in on if most.get(n, 0) < 0.05]
    if bare:
        info["warning_no_skin"] = f"nothing follows {bare}: they lie outside the skin or behind another bone"
    return held, info


def prop_bone(o, want, skin_of, arm) -> tuple[str, str | None]:
    """(the bone a prop rides, what to say of it): the one asked for; where none was, or the two-legged rig's Head or Jaw was and this skeleton
    has none, the one that holds the skin nearest"""
    if want and (want in arm.bones or want not in ("Head", "Jaw")):
        return want, None
    tree, on = skin_tree(skin_of); vs = o.data.vertices; step = max(1, len(vs) // 200)
    bone = nearest_bone([o.matrix_world @ vs[i].co for i in range(0, len(vs), step)], tree, on, SKIN.table(skin_of), [g.name for g in skin_of.vertex_groups])
    return bone, f"{o.name}: " + (f"the bone asked for, {want!r}, is not in this skeleton" if want else "no bone was given") + f": it rides {bone!r}, the nearest"


def _transform(d, M):
    """a mesh's vertices moved by M, shape keys too; by a mirroring one its faces turned over again, so their fronts stay outside"""
    if M.determinant() >= 0:
        d.transform(M, shape_keys=True); return
    own = [{v: n.vector.copy() for v, n in zip(p.vertices, d.corner_normals[p.loop_start:p.loop_start + p.loop_total])} for p in d.polygons] if d.has_custom_normals else None
    d.transform(M, shape_keys=True); d.flip_normals(); d.update()
    if own:
        N = M.to_3x3().inverted().transposed(); d.normals_split_custom_set([(N @ own[p.index][v]).normalized() for p in d.polygons for v in p.vertices])


def straight(objs, turned):
    """what was imported, its own places and turns (and a file that faces -z) put into its vertices"""
    from mathutils import Matrix
    half = Matrix.Rotation(np.pi, 4, "Z") if turned else Matrix()
    for o in objs:
        M = half @ o.matrix_world; o.parent = None; o.data = o.data if o.data.users == 1 else o.data.copy()
        _transform(o.data, M); o.matrix_world = Matrix()
    bpy.context.view_layer.update()
