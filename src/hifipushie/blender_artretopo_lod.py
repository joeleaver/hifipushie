"""Artist retopo (Blender side): where each texel of the low-detail mesh lies on the full mesh. LOD1 has its own UVs and
bake; what that bake cannot see (a ray through a lid finds the head's inside, one beside an eye finds nothing) the full
mesh has already mended, so the fill step (artretopo_fill.py) copies it from there, texel by texel. By vertex is too
coarse: one lid vertex's colour spreads over half a brow. A hit is wrong when it lies deep AND the ray went past a much
nearer piece of the sculpt to get there. Depth alone will not do: a coarse mesh can stand as far off the sculpt as a wrong
hit lies (under a chin 12 to 15 mm, the nearest surface 10 to 13: right). Nor will which skin was drawn (most rays there are
right), nor the distance to the full mesh (drawn skin stands up to 9 cm off the sculpt). The ray is the bake's own, along
the smooth normal: along the face's, good hits on a coarse mesh look deep. An eyelid drawn under a brow is never on the sculpt:
its ray hits the brow over it, and not deep, so all of it comes from the full mesh."""
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def _triangles(o):
    """(triangles x 3) positions, uvs, face normals, and (triangles x 3) smooth normals"""
    me = o.data; me.calc_loop_triangles(); uv = me.uv_layers.active.data
    P = np.array([[me.vertices[i].co[:] for i in t.vertices] for t in me.loop_triangles])
    return P, np.array([[uv[i].uv[:] for i in t.loops] for t in me.loop_triangles]), np.array([t.normal[:] for t in me.loop_triangles]), np.array([[me.vertices[i].normal[:] for i in t.vertices] for t in me.loop_triangles])


def low_under(lod, low, high, res, extrusion, reach, drawn=(), facing=0.3, more=0.02):
    """(res, res, 3) float32, rows from the top, nan outside the islands: the full mesh's uv at each texel of the low-detail
    one, from the nearest surface that faces the same way (else the nearest of all), and 1 where the bake's ray (from
    extrusion in front of it, reach long, 0: without end) ends nowhere, or on another surface than the one it stands for:
    farther behind it than it began in front, and more than twice as far as the sculpt's nearest point (a flat sculpt is hit
    that deep only by a ray 60 degrees askew), or the full mesh is a drawn lid there (drawn: the lids' vertices of it). more: metres past the nearest surface to look for one that faces the same way"""
    P, U, N, S = _triangles(lod); Q, W, M, _ = _triangles(low)
    lid = [set(t.vertices) <= set(drawn) for t in low.data.loop_triangles] if drawn else [False] * len(Q)
    tree = BVHTree.FromPolygons([Vector(p) for p in Q.reshape(-1, 3)], [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(Q))])
    sculpt = BVHTree.FromObject(high, bpy.context.evaluated_depsgraph_get())
    at = np.full((res, res, 3), np.nan, np.float32)

    def shares(a, b, c, p):
        """p's barycentric shares in the triangle a b c, kept inside it"""
        u, v, w = b - a, c - a, p - a; uu, uv, vv, wu, wv = u @ u, u @ v, v @ v, w @ u, w @ v; d = uu * vv - uv * uv
        if d <= 1e-24:
            return np.array([1.0, 0.0, 0.0])
        s = np.clip([1 - ((vv - uv) * wu + (uu - uv) * wv) / d, (vv * wu - uv * wv) / d, (uu * wv - uv * wu) / d], 0, None); return s / s.sum()
    for p, u, n, sm in zip(P, U, N, S):
        (x0, y0), (x1, y1), (x2, y2) = u * res - 0.5; d = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(d) < 1e-9:
            continue
        x, y = np.meshgrid(np.arange(max(int(np.floor(min(x0, x1, x2))), 0), min(int(np.ceil(max(x0, x1, x2))) + 1, res)),
                           np.arange(max(int(np.floor(min(y0, y1, y2))), 0), min(int(np.ceil(max(y0, y1, y2))) + 1, res)))
        b = ((x - x0) * (y2 - y0) - (x2 - x0) * (y - y0)) / d; c = ((x1 - x0) * (y - y0) - (x - x0) * (y1 - y0)) / d
        on = (b >= -1e-6) & (c >= -1e-6) & (b + c <= 1 + 1e-6)
        for i, j, sb, sc in zip(x[on], y[on], b[on], c[on]):
            q = Vector((1 - sb - sc) * p[0] + sb * p[1] + sc * p[2]); hit, _, k, far = tree.find_nearest(q)
            if M[k] @ n < facing:
                same = [(f, h, m) for h, _, m, f in tree.find_nearest_range(q, far + more) if M[m] @ n >= facing]
                if same:
                    _, hit, k = min(same, key=lambda s: s[0])
            at[res - 1 - j, i, :2] = shares(*Q[k], np.array(hit)) @ W[k]
            way = Vector((1 - sb - sc) * sm[0] + sb * sm[1] + sc * sm[2]).normalized(); far = sculpt.ray_cast(q + way * extrusion, -way, reach or 1e6)[3]
            at[res - 1 - j, i, 2] = lid[k] or far is None or (far - extrusion > extrusion and far - extrusion > 2 * sculpt.find_nearest(q)[3])
    return at
