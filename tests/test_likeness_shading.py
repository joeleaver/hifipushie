"""The fast renderer's shadows (likeness_render._DepthMap): a floor with a square tile floating 20 mm over it."""
import numpy as np

from hifipushie import likeness_render


def _grid(n, half, z):
    xs = np.linspace(-half, half, n)
    X, Y = np.meshgrid(xs, xs, indexing="ij")
    V = np.c_[X.ravel(), Y.ravel(), np.full(n * n, z)]
    F = []
    for i in range(n - 1):
        for j in range(n - 1):
            a, b, c, d = i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1
            F += [[a, b, c], [a, c, d]]
    return V, np.array(F)


def _scene():
    Vf, Ff = _grid(81, 0.06, 0.0)      # floor, 1.5 mm cells
    Vt, Ft = _grid(9, 0.01, 0.02)      # tile 20 x 20 mm, 20 mm up
    return np.r_[Vf, Vt], np.r_[Ff, Ft + len(Vf)], len(Vf)


def test_shadow_falls_where_the_geometry_says():
    V, F, nf = _scene()
    floor = V[:nf]
    n = np.tile([0, 0, 1.0], (nf, 1))
    for ang in (0.0, 30.0):
        d = np.array([np.sin(np.radians(ang)), 0, np.cos(np.radians(ang))])
        lit = likeness_render._DepthMap(V, F, d).lit(floor, n)
        # exact: the ray from p toward the light meets the tile's plane at p + 0.02 * d / d_z
        hit = floor[:, :2] + 0.02 * d[:2] / d[2]
        shadowed = (np.abs(hit) < 0.01).all(1)
        margin = (np.abs(np.abs(hit) - 0.01) > 0.0015).all(1)   # (the edges: a map pixel + the bias either way)
        assert (lit[margin] != shadowed[margin]).all(), ang
        assert shadowed.sum() > 50
