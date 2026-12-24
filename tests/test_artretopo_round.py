"""Artist retopo: the pressed mesh is moved until its ROUNDED surface lies on the sculpt (artretopo_round). The sums run without
Blender; the slow test presses a coarse cage onto a ball in it."""
import json

import numpy as np
import pytest

from hifipushie import artretopo_land as land
from hifipushie.artretopo_lines import smoothed
from hifipushie.artretopo_mesh import Mesh, read_ply, write_ply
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


def test_points_move_out_not_along_the_skin():
    """rounding also evens out uneven points; that slide does nothing for the form, and undoing it is what crumpled finished faces"""
    V, F = _ball(pull=0.01); N = land._normals(V, F); X = fit(V, np.ones(len(V)), _surface(F), _skin()); t = X - V; along = t - (t * N).sum(1)[:, None] * N
    assert np.linalg.norm(t, axis=1).max() > 2e-3 and np.linalg.norm(along, axis=1).max() < 0.15 * np.linalg.norm(t, axis=1).max()
    slid = V - smoothed(V, F, 1)[0][:len(V)]; back = slid - (slid * N).sum(1)[:, None] * N
    assert np.linalg.norm(back, axis=1).max() > 2 * np.linalg.norm(along, axis=1).max()              # what giving each point its own place back would do


def test_pinned_points_and_points_never_pressed_stay():
    V, F = _ball(); w = np.ones(len(V)); w[:20] = 0; far = 30; V[far] *= 1.1; X = fit(V, w, _surface(F), _skin()); moved = np.linalg.norm(X - V, axis=1)
    assert not moved[:20].any() and moved[far] == 0 and (np.delete(moved[20:], far - 20) > 0).all()
    assert np.array_equal(fit(V, np.zeros(len(V)), _surface(F), _skin()), V)


def test_a_thin_part_keeps_its_own_side():
    """a plate 2 mm thick whose surface was rounded 1.5 mm in: its other side is nearer, and is not where it goes"""
    n = np.array([[0, 0, 1.0], [0, 0, -1.0]]); P = np.array([[0, 0, 1e-3], [0, 0, -1e-3]])

    def surface(X):
        return X - 1.5e-3 * n, n

    def nearest(Q):
        s = np.where(Q[:, 2:] >= 0, 1.0, -1.0); return np.c_[Q[:, :2], 1e-3 * s], np.c_[np.zeros((len(Q), 2)), s]
    X = fit(P, np.ones(2), surface, nearest); assert np.allclose(surface(X)[0], P, atol=1e-9)


@pytest.mark.slow
def test_the_press_delivers_its_form_on_the_sculpt(tmp_path):
    """a coarse cage of a ball, inside it: low detail's points on the ball as before, the full detail's surface on it too"""
    from hifipushie.artretopo_steps import blender
    S, G = _ball(41); write_ply(tmp_path / "high.ply", S, G); V, F = _ball(); write_ply(tmp_path / "cage.ply", 0.9 * V, F.tolist())
    job = {"dir": str(tmp_path), "levels": 0, "relax": 0, "after": 1, "centre": [0, 0, 0], "scale": 0.15}
    blender("press", job, 2); low = Mesh.load(tmp_path / "low.ply").V; P, H = read_ply(tmp_path / "lod1.ply")[:2]
    off = lambda X: np.abs(np.linalg.norm(X, axis=1) - R).mean()
    assert off(P) < 1e-4 and off(low) < 4e-4 < 1.5e-3 < off(smoothed(P, np.array([list(q) for q in H]), 1)[0])       # the last: only subdivided
    out = json.loads((tmp_path / "press.json").read_text()); assert out["folded"] == 0 and out["rounded_out_mm"] > 1.5
