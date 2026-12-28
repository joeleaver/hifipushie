"""settle_start.clear: off the body to the solver's standoff, with overlapping fronts still apart afterwards."""
import types

import numpy as np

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
    assert _hits(M, out) == 0 and rep["front"]["after"] == 0
    assert (-out[:, 1]).min() > ss.standoff({})  # off the body, both fronts


def test_a_crossing_lap_is_opened_by_the_over_piece_only():
    M, X, body = _case(under=-0.008, over=-0.0085)
    X[:169, 1] -= 0.002 * np.sin(90 * X[:169, 0])
    assert _hits(M, X) > 0
    alone, _ = ss.clear(dict(M, closures=[]), X, body, {})
    assert _hits(M, alone) > 0  # (clearing the body alone leaves it crossing: the test can fail)
    out, rep = ss.clear(M, X, body, {})
    assert _hits(M, out) == 0 and rep["front"]["before"] > 0
    assert np.allclose(out[:169], X[:169])


def test_the_standoff_follows_the_garment():
    assert np.isclose(ss.standoff({}), 0.003)
    assert np.isclose(ss.standoff({"zozo": {"body_offset": 0.004, "contact_gap": 0.002}}), 0.006)
