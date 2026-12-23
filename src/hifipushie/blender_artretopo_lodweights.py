"""Artist retopo, inside Blender: a low-detail copy's weights where two sheets of skin lie close together (blender_artretopo_rig.py)."""
import json
import os

import bpy
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc
from mathutils.kdtree import KDTree

import artretopo_skin as SKIN
import blender_artretopo_common as C

NEAR = 0.012            # how far the full mesh's own face may lie from a low-detail vertex


def _follows(lo, folder):
    """how far each vertex of lo follows an eyelid, by the cage's groups (the press writes lod1_groups.json); None without them"""
    if not os.path.exists(f"{folder}/lod1_groups.json"):
        return None
    G = json.load(open(f"{folder}/lod1_groups.json")); src = C.load_ply(f"{folder}/lod1.ply", "lod1_at"); kd = KDTree(len(src.data.vertices))
    for v in src.data.vertices:
        kd.insert(v.co, v.index)
    kd.balance(); bpy.data.objects.remove(src)
    return [sum(g[j] for g in G.values()) for j in (kd.find(lo.matrix_world @ v.co)[1] for v in lo.data.vertices)] if G else None


def own_side(lo, body, folder) -> int:
    """each vertex of lo whose nearest face on body is another sheet's (artretopo_skin.facing) takes its weights from its own sheet: an
    eyelid lies a few mm under the brow, and stood still with it; the others stay. How many changed"""
    lids = {g.index for g in body.vertex_groups if "Lid" in g.name}; own = _follows(lo, folder)
    on = [sum(g.weight for g in v.groups if g.group in lids) for v in body.data.vertices]
    me = body.data; tree = BVHTree.FromPolygons([v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
    to = body.matrix_world.inverted() @ lo.matrix_world; turn = to.to_3x3(); names = [g.name for g in body.vertex_groups]; n = 0
    for v in lo.data.vertices:
        p = to @ v.co; near = tree.find_nearest_range(p, NEAR)
        if not near:
            continue
        k = SKIN.facing(turn @ v.normal, [(d, nr, sum(on[i] for i in me.polygons[f].vertices) / len(me.polygons[f].vertices)) for _, nr, f, d in near],
                        own[v.index] if own else None)
        if near[k][3] <= min(h[3] for h in near) + 1e-7:
            continue
        ids = me.polygons[near[k][2]].vertices; w = {}
        for i, s in zip(ids, poly_3d_calc([me.vertices[i].co for i in ids], near[k][0])):
            for g in me.vertices[i].groups:
                w[names[g.group]] = w.get(names[g.group], 0.0) + s * g.weight
        for g in list(v.groups):
            lo.vertex_groups[g.group].remove([v.index])
        for name, x in w.items():
            if x > 0:
                (lo.vertex_groups.get(name) or lo.vertex_groups.new(name=name)).add([v.index], x, "REPLACE")
        n += 1
    return n
