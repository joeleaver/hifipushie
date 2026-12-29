"""Artist retopo: the line a face is drawn on (`c.trace`), on made-up skins whose edges are known by formula.
The loops drawn between them: test_artretopo_loops.py. All of it together: test_artretopo_pit.py."""
import numpy as np
import pytest

from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_mesh import Mesh
from hifipushie.artretopo_sculpt import Sculpt


def sheet(f, h=0.002, w=0.08):
    """an open skin y = f(x, z), seen from the front (-y)"""
    a = np.arange(-w, w + h / 2, h); n = len(a); x, z = np.meshgrid(a, a, indexing="ij"); i = np.arange(n * n).reshape(n, n)
    A, B, C, D = (q.ravel() for q in (i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]))
    return Sculpt(Mesh(np.c_[x.ravel(), np.broadcast_to(f(x, z), x.shape).ravel(), z.ravel()], np.vstack([np.c_[A, B, C], np.c_[A, C, D]])))


def solid(f, lo, hi, h=0.0025):
    """the closed skin round where f(x, y, z) < 0"""
    from skimage import measure
    ax = [np.arange(a, b + h / 2, h) for a, b in zip(lo, hi)]
    V, F, _, _ = measure.marching_cubes(f(*np.meshgrid(*ax, indexing="ij")), 0.0, spacing=(h,) * 3); return Sculpt(Mesh(V + lo, F))


def block(x, y, z, c, half, r):
    """distance to a block round c, its edges rounded by r"""
    q = [np.abs(p - k) - (e - r) for p, k, e in zip((x, y, z), c, half)]
    return np.sqrt(sum(np.maximum(a, 0) ** 2 for a in q)) + np.minimum(np.maximum(np.maximum(q[0], q[1]), q[2]), 0) - r


def ball(x, y, z, c, r):
    return np.sqrt((x - c[0]) ** 2 + (y - c[1]) ** 2 + (z - c[2]) ** 2) - r


def edges(P, closed=False):
    P = np.asarray(P); return np.linalg.norm((np.roll(P, -1, 0) if closed else P[1:]) - (P if closed else P[:-1]), axis=1)


WAVE = lambda x: 0.02 * np.cos(20 * x)                      # the height the made-up edge runs at
ROUGH = [(-0.06, 0, WAVE(-0.06) + 0.004), (0, 0, 0.024), (0.06, 0, WAVE(0.06) - 0.004)]


@pytest.mark.parametrize("kind, out", [("ridge", 0.6), ("valley", -0.6)])
def test_trace_follows_the_edge_between_rough_points(kind, out):
    c = Cage(sheet(lambda x, z: out * np.abs(z - WAVE(x)))); L = c.trace(ROUGH, kind)
    assert np.abs(L[:, 2] - WAVE(L[:, 0])).max() < 0.001                 # the points were 4 mm off it, and the straight way between them 8
    assert L[0][0] < -0.055 and L[-1][0] > 0.055 and edges(L).max() < 0.0025 and c.notes == []
    assert np.linalg.norm(L - c.s.closest(L), axis=1).max() < 1e-9       # on the skin
    assert np.array_equal(L, c.trace(ROUGH, kind))                       # asked again: the same line


