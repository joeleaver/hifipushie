"""settle_start.clear: off the body to the solver's standoff, with overlapping fronts still apart afterwards."""
import types

import numpy as np
import pytest

from hifipushie import cloth, settle_start as ss


def _sheet(y, n=13, w=0.12, dx=0.0):
    x, z = np.meshgrid(np.linspace(-w / 2, w / 2, n) + dx, np.linspace(0, w, n))
    V = np.c_[x.ravel(), np.full(n * n, y), z.ravel()]
    q = np.arange(n * n).reshape(n, n)
    a, b, c, d = q[:-1, :-1].ravel(), q[:-1, 1:].ravel(), q[1:, 1:].ravel(), q[1:, :-1].ravel()
    return V, np.r_[np.c_[a, b, c], np.c_[a, c, d]]


def _case(under=-0.001, over=-0.0024, closures=True):
    """A flat body facing -Y at y = 0 and two fronts before it: the under one inside the standoff."""
    bV, bT = _sheet(0.0, n=9, w=0.4)
    bV[:, 2] -= 0.1
    A, F = _sheet(under)
    B, _ = _sheet(over, dx=0.013)
    M = {"F": np.r_[F, F + len(A)], "piece": np.r_[np.zeros(len(A), int), np.ones(len(B), int)], "names": ["front.R", "front.L"],
         "closures": [{"name": "front", "over": "front.L", "under": "front.R"}] if closures else []}
    return M, np.r_[A, B], types.SimpleNamespace(V=bV, T=bT)


def _hits(M, X):
    return len(cloth._pair_crossing_verts(X, M["F"], M["piece"], 1, 0)) + len(cloth._pair_crossing_verts(X, M["F"], M["piece"], 0, 1))


def test_lap_stays_apart_after_clearing():
    M, X, body = _case()
    X[:169, 1] += 0.0006 * np.sin(90 * X[:169, 0])  # (rippled, as a fitted front is)
    out, rep = ss.clear(M, X, body, {})
    assert _hits(M, out) == 0 and rep["front"]["after_mm"] >= 1.0
    assert (-out[:, 1]).min() > ss.standoff({})  # off the body, both fronts


def test_a_crossing_lap_is_opened_by_the_over_piece_only():
    M, X, body = _case(under=-0.008, over=-0.0085)
    X[:169, 1] -= 0.002 * np.sin(90 * X[:169, 0])
    assert _hits(M, X) > 0
    alone, _ = ss.clear(dict(M, closures=[]), X, body, {})
    assert _hits(M, alone) > 0  # (clearing the body alone leaves it crossing: the test can fail)
    out, rep = ss.clear(M, X, body, {})
    assert _hits(M, out) == 0 and rep["front"]["before_mm"] < 0
    assert np.allclose(out[:169], X[:169])


def test_the_standoff_follows_the_garment():
    assert np.isclose(ss.standoff({}), 0.003)
    assert np.isclose(ss.standoff({"zozo": {"body_offset": 0.004, "contact_gap": 0.002}}), 0.006)


def _round(under, g, over=0.0014, R=0.15):
    """Two fronts lapping on a round torso: under `under` off the body, over a further `over`; the over piece's gap."""
    def cyl(r, a0, a1, z0, z1, na, nz):
        a, z = np.meshgrid(np.linspace(a0, a1, na), np.linspace(z0, z1, nz))
        q = np.arange(na * nz).reshape(nz, na)
        A, B, C, D = q[:-1, :-1].ravel(), q[:-1, 1:].ravel(), q[1:, 1:].ravel(), q[1:, :-1].ravel()
        return np.c_[r * np.sin(a.ravel()), -r * np.cos(a.ravel()), z.ravel()], np.r_[np.c_[A, B, C], np.c_[A, C, D]]
    bV, bT = cyl(R, -1.2, 1.2, -0.1, 0.5, 60, 40)
    U, Fu = cyl(R + under, -0.9, 0.1, 0, 0.4, 24, 40)
    O, Fo = cyl(R + under + over, -0.1, 0.9, 0.003, 0.403, 24, 40)
    M = {"F": np.r_[Fu, Fo + len(U)], "piece": np.r_[np.zeros(len(U), int), np.ones(len(O), int)], "names": ["front.R", "front.L"],
         "closures": [{"name": "front", "over": "front.L", "under": "front.R"}]}
    out, rep = ss.clear(M, np.r_[U, O], types.SimpleNamespace(V=bV, T=bT), g)
    ang = np.arctan2(out[:, 0], -out[:, 1])
    lap = np.abs(ang) < 0.08
    r = np.hypot(out[:, 0], out[:, 1])
    k = len(U)
    return r[k:][lap[k:]].min() - r[:k][lap[:k]].max(), rep["front"]


@pytest.mark.parametrize("under, g", [(0.001, {}), (0.002, {}), (0.004, {}), (0.004, {"zozo": {"body_offset": 0.004, "contact_gap": 0.002}})])
def test_a_lap_never_swaps_whole(under, g):
    """Both fronts pushed out to one standoff, the over one can end wholly INSIDE the under one, crossing nothing."""
    gap, rep = _round(under, g)
    assert gap > 0 and rep["after_mm"] >= 1.0 and rep["crossing"] == 0, (gap, rep)
