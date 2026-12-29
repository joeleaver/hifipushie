"""Artist retopo: the pressed mesh is moved until its ROUNDED surface lies on the sculpt (artretopo_round). Without Blender."""

import numpy as np

from hifipushie import artretopo_land as land
from hifipushie.artretopo_lines import smoothed
from hifipushie.artretopo_round import fit

R = 0.05


def _ball(n=5, pull=0.0):
    """a cube of n x n points a side blown up to a ball, wound outward; pull: how far its points are slid along the skin toward +x (m)"""
    g = np.linspace(-1, 1, n); V, F, at = [], [], {}

    def add(p):
        k = tuple(np.round(p, 6))
        if k not in at:
            at[k] = len(V); V.append(p)
        return at[k]
    for a in range(3):
        for s in (-1, 1):
            u, v = (a + 1) % 3, (a + 2) % 3
            for i in range(n - 1):
                for j in range(n - 1):
                    q = []
                    for x, y in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)):
                        p = np.zeros(3); p[a], p[u], p[v] = s, g[x], g[y]; q.append(add(p))
                    F.append(q[::s])
    V = np.array(V); V += [pull / R, 0, 0] * (1 - np.abs(V[:, :1])); return R * V / np.linalg.norm(V, axis=1)[:, None], np.array(F)


def _skin(r=R):
    return lambda P: (r * P / np.linalg.norm(P, axis=1)[:, None], P / np.linalg.norm(P, axis=1)[:, None])


def _surface(F):
    def f(X):
        S, G = smoothed(X, F, 1); return S[:len(X)], land._normals(S, G)[:len(X)]
    return f


def _off(X, F):
    return np.abs(np.linalg.norm(smoothed(X, F, 1)[0], axis=1) - R)


def test_the_rounded_surface_meets_the_sculpt():
    V, F = _ball(); X = fit(V, np.ones(len(V)), _surface(F), _skin())
    assert _off(V, F).mean() > 1.5e-3 and _off(X, F).mean() < 3e-4


def test_pinned_points_and_points_never_pressed_stay():
    V, F = _ball(); w = np.ones(len(V)); w[:20] = 0; far = 30; V[far] *= 1.1; X = fit(V, w, _surface(F), _skin()); moved = np.linalg.norm(X - V, axis=1)
    assert not moved[:20].any() and moved[far] == 0 and (np.delete(moved[20:], far - 20) > 0).all()
    assert np.array_equal(fit(V, np.zeros(len(V)), _surface(F), _skin()), V)
