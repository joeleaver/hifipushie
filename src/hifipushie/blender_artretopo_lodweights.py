"""Artist retopo, inside Blender: a low-detail copy's weights where two sheets of skin lie close together (blender_artretopo_rig.py)."""
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

import artretopo_skin as SKIN

NEAR = 0.012            # how far the full mesh's own face may lie from a low-detail vertex


def own_side(lo, body) -> int:
    """each vertex of lo whose nearest face on body looks the other way takes its weights from the nearest that looks its way (an
    eyelid lies a few mm under the brow's underside, and stood still with the brow); the others stay. How many changed"""
    me = body.data; tree = BVHTree.FromPolygons([v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
    to = body.matrix_world.inverted() @ lo.matrix_world; turn = to.to_3x3(); names = [g.name for g in body.vertex_groups]; n = 0
    for v in lo.data.vertices:
        p = to @ v.co; near = tree.find_nearest_range(p, NEAR)
        if not near:
            continue
        k = SKIN.facing(turn @ v.normal, [(d, nr) for _, nr, _, d in near])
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
