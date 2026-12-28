"""settle_start.clear: off the body to the solver's standoff, with overlapping fronts still apart afterwards."""
import types

import numpy as np
import pytest

from hifipushie import cloth, settle_open as so, settle_start as ss


def _sheet(y, n=13, w=0.12, dx=0.0):
    x, z = np.meshgrid(np.linspace(-w / 2, w / 2, n) + dx, np.linspace(0, w, n))
    V = np.c_[x.ravel(), np.full(n * n, y), z.ravel()]
    q = np.arange(n * n).reshape(n, n)
    a, b, c, d = q[:-1, :-1].ravel(), q[:-1, 1:].ravel(), q[1:, 1:].ravel(), q[1:, :-1].ravel()
    return V, np.r_[np.c_[a, b, c], np.c_[a, c, d]]


def _flat(uv):
    return {"uv": uv, "sew": np.zeros((0, 2), int), "stitch": np.zeros((0, 2), int)}


def _case(under=-0.001, over=-0.0024, closures=True):
    """A flat body facing -Y at y = 0 and two fronts before it: the under one inside the standoff."""
    bV, bT = _sheet(0.0, n=9, w=0.4)
    bV[:, 2] -= 0.1
    A, F = _sheet(under)
    B, _ = _sheet(over, dx=0.013)
    M = {"F": np.r_[F, F + len(A)], "piece": np.r_[np.zeros(len(A), int), np.ones(len(B), int)], "names": ["front.R", "front.L"],
         "closures": [{"name": "front", "over": "front.L", "under": "front.R"}] if closures else [], **_flat(np.r_[A, B][:, [0, 2]])}
    return M, np.r_[A, B], types.SimpleNamespace(V=bV, T=bT)


def _hits(M, X):
    return len(cloth._pair_crossing_verts(X, M["F"], M["piece"], 1, 0)) + len(cloth._pair_crossing_verts(X, M["F"], M["piece"], 0, 1))


def test_lap_stays_apart_after_clearing():
    M, X, body = _case()
    X[:169, 1] += 0.0006 * np.sin(90 * X[:169, 0])  # (rippled, as a fitted front is)
    out, rep, _ = ss.clear(M, X, body, {})
    assert _hits(M, out) == 0 and rep["front"]["after_mm"] >= 1.0
    assert (-out[:, 1]).min() > ss.standoff({})  # off the body, both fronts


def test_a_crossing_lap_is_opened_by_the_over_piece_only():
    M, X, body = _case(under=-0.008, over=-0.0085)
    X[:169, 1] -= 0.002 * np.sin(90 * X[:169, 0])
    assert _hits(M, X) > 0
    alone, _, _ = ss.clear(dict(M, closures=[]), X, body, {})
    assert _hits(M, alone) > 0  # (clearing the body alone leaves it crossing: the test can fail)
    out, rep, _ = ss.clear(M, X, body, {})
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
    M |= _flat(np.concatenate([np.c_[np.hypot(V[:, 0], V[:, 1]) * np.arctan2(V[:, 0], -V[:, 1]), V[:, 2]] for V in (U, O)]))
    out, rep, _ = ss.clear(M, np.r_[U, O], types.SimpleNamespace(V=bV, T=bT), g)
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


def test_three_layers_keep_their_order_whatever_order_they_are_listed_in():
    bV, bT = _sheet(0.0, n=9, w=0.4)
    bV[:, 2] -= 0.1
    S, F = _sheet(0.0)
    n = len(S)
    X = np.concatenate([S + [0, -y, 0] for y in (0.0010, 0.0012, 0.0014)])  # c on the body, b over it, a over b
    M = {"F": np.concatenate([F + k * n for k in range(3)]), "piece": np.repeat(range(3), n), "names": ["c", "b", "a"],
         "closures": [{"name": "ab", "over": "a", "under": "b"}, {"name": "bc", "over": "b", "under": "c"}], **_flat(np.tile(S[:, [0, 2]], (3, 1)))}
    out, rep, _ = ss.clear(M, X, types.SimpleNamespace(V=bV, T=bT), {})
    c, b, a = (-out[k * n:(k + 1) * n, 1] for k in range(3))
    assert (b - c).min() > 0.001 and (a - b).min() > 0.001, rep
    assert min(r["after_mm"] for r in rep.values()) >= 1.0


def test_cloth_past_the_under_edge_is_left_alone():
    """The under front's free edge turns out by 30 degrees; the over front beyond that edge laps nothing and stays."""
    M, X, body = _case(under=-0.006, over=-0.0122)
    U = X[:169]
    lip = U[:, 0] > 0.045
    U[lip, 1] -= (U[lip, 0] - 0.045) * np.tan(np.radians(30))
    X[169:, 1] = -0.0150 - 0.002
    X[169:, 0] += 0.02
    X[169:, 1][X[169:, 0] > 0.0665] = -0.0105  # past the edge, back in toward the body: a correct place to be
    past = np.r_[np.zeros(169, bool), X[169:, 0] > 0.0665]
    out, _, _ = ss.clear(M, X, body, {})
    assert past.sum() > 10 and np.allclose(out[past], X[past])


# ------------------------------------------------------------------ cloth squeezed on itself (settle_open)


def _squeezed(through=False):
    """Two sheets sewn side to side, 5 mm off a flat body; in the first a row of vertices stands 0.1 mm from the next
    (`through`: past it, so the cloth crosses itself)."""
    bV, bT = _sheet(0.0, n=9, w=0.5)
    bV[:, 2] -= 0.15
    A, F = _sheet(-0.005)
    B, _ = _sheet(-0.005, dx=0.12)
    X = np.r_[A, B]
    seam = np.c_[np.flatnonzero(np.isclose(A[:, 0], 0.06)), np.flatnonzero(np.isclose(B[:, 0], 0.06)) + len(A)]
    M = {"F": np.r_[F, F + len(A)], "piece": np.repeat([0, 1], len(A)), "names": ["front", "back"], "closures": [],
         **_flat(X[:, [0, 2]].copy()), "sew": seam}
    k = 5 * 13 + 10
    X[k] = X[k + 1] + ([0.004, 0.0006, 0.001] if through else [-0.0001, 0.0, 0.0])
    X[k + 13] = X[k + 14] + ([0.004, -0.0008, 0.001] if through else [-0.0001, 0.0, 0.0])
    return M, X, types.SimpleNamespace(V=bV, T=bT), k


@pytest.mark.parametrize("through", [False, True])
def test_cloth_squeezed_on_itself_is_opened_and_the_rest_stays(through):
    M, X, body, k = _squeezed(through)
    near, (crossed, _) = so.crushed(X, M), so.crossings(X, M)
    assert len(near) and (len(crossed) > 0) == through
    out, rep = so.relax(M, X, body, 0.0035)
    near, (crossed, _) = so.crushed(out, M), so.crossings(out, M)
    assert rep["left"] == 0 and not len(near) and not len(crossed)
    assert np.allclose(out[M["sew"][:, 0]], out[M["sew"][:, 1]], atol=1e-9)  # (the seam beside it stays shut)
    assert (-out[:, 1]).min() >= 0.0034
    far = np.abs(M["uv"] - M["uv"][k]).max(1) > 0.085  # (five edges round the spot, and the spot is a face wide)
    assert far.sum() > 90 and (out[far] == X[far]).all()
    assert np.linalg.norm(out[k] - out[k + 1]) > 0.5 * 0.01


def test_a_start_with_no_squeezed_cloth_is_returned_as_it_came():
    M, X, body, _ = _squeezed()
    flat = np.c_[M["uv"][:, 0], np.full(len(X), -0.005), M["uv"][:, 1]]
    out, rep = so.relax(M, flat, body, 0.0035)
    assert rep["spots"] == 0 and (out == flat).all()


def test_a_made_piece_keeps_its_shape():
    M, X, body, _ = _squeezed()
    out, _, _ = ss.clear(M, X, body, {}, ["front"])
    assert (out == X).all()
    assert not (ss.clear(M, X, body, {})[0] == X).all()


# ------------------------------------------------------------------ cloth through cloth (settle_untangle), the solver's scan


def _far_body():
    V, T = _sheet(0.5, n=3, w=0.2)
    return types.SimpleNamespace(V=V, T=T)


def _layers(bump: float):
    """Two sheets 1.6 mm apart with no closure between them; the near one bulges `bump` m through the other at its edge."""
    A, F = _sheet(0.0)
    B, _ = _sheet(-0.0016, dx=0.003)  # (off the other's grid: an edge through a corner is no crossing)
    A[:, 1] -= bump * np.exp(-((A[:, 0] - 0.06) ** 2 + (A[:, 2] - A[:, 2].mean()) ** 2) / 0.02 ** 2)
    X = np.r_[A, B]
    M = {"F": np.r_[F, F + len(A)], "piece": np.repeat([0, 1], len(A)), "names": ["front", "back"], "closures": [],
         **_flat(X[:, [0, 2]].copy())}
    return M, X


def test_a_sheet_through_its_neighbour_is_pulled_back_out():
    M, X = _layers(0.006)
    assert len(so.crossings(X, M)[0]) > 5
    out, rep = so.relax(M, X, _far_body(), 0.0035)
    assert rep["left"] == 0 and not len(so.crossings(out, M)[0])
    assert (out[:, 1][:169] - out[:, 1][169:]).mean() > 0  # (the sheets still lie the same way round)


def test_crushed_cloth_is_not_opened_through_the_piece_beside_it():
    M, X = _layers(0.0)
    c = np.flatnonzero(np.linalg.norm(X[:169, [0, 2]] - X[84, [0, 2]], axis=1) < 0.025)
    X[c] = X[84] + 0.12 * (X[c] - X[84])   # a patch drawn into a bunch
    X[c, 1] += 0.0004 * (np.arange(len(c)) % 2)
    assert len(so.crushed(X, M)) and not len(so.crossings(X, M)[0])
    out, rep = so.relax(M, X, _far_body(), 0.0035)
    assert rep["left"] < rep["spots"] and not len(so.crossings(out, M)[0])


def test_relax_returns_its_best_state(monkeypatch):
    M, X, body, k = _squeezed()

    def worse(Y, *a):  # (one more vertex on its neighbour each round)
        Y = Y.copy()
        Y[k + 26] = Y[k + 27] - [0.0001, 0, 0]
        return Y
    monkeypatch.setattr(so, "_lengths", worse)
    monkeypatch.setattr(so, "ROUNDS", 2)
    out, rep = so.relax(M, X, body, 0.0035)
    assert (out == X).all() and rep["left"] == rep["spots"] and rep["moved"] == 0


def test_the_first_clearing_moves_sewn_ends_as_one():
    M, X, body, _ = _squeezed()
    X = np.c_[M["uv"][:, 0], np.full(len(X), -0.005), M["uv"][:, 1]]
    X[X[:, 0] > 0.0599, 1] = -0.001       # the second sheet and the seam too near the body
    X[M["sew"][:, 0], 1] = X[M["sew"][:, 1], 1] = -0.001
    out = ss.off_body(M, X, body, 0.0035)
    assert np.allclose(out[M["sew"][:, 0]], out[M["sew"][:, 1]], atol=1e-9) and (-out[:, 1]).min() > 0.0034


def test_a_pair_at_the_edge_of_crossing_is_found_and_moved_clear():
    from hifipushie import settle_scan
    T = np.array([[0, 0, 0], [0.01, 0, 0], [0, 0.01, 0]], float)
    pierce = lambda x: np.r_[T, [[x, 0.004, -0.004], [x, 0.004, 0.004], [x - 0.008, 0.004, 0.004]]]
    F = np.array([[0, 1, 2], [3, 4, 5]])
    for x, pairs, unsure in ((0.002, True, False), (-2e-9, False, True), (-0.001, False, False)):
        r = settle_scan.solver_scan(pierce(x), F)
        assert (len(r["unsure"]) > 0) == unsure, x
        assert (len(r["pairs"]) > len(r["unsure"])) == pairs, x
    M = {"F": F, "piece": np.array([0, 0, 0, 1, 1, 1]), "names": ["a", "b"], "sew": np.zeros((0, 2), int), "stitch": np.zeros((0, 2), int)}
    X = pierce(-2e-9)
    assert len(ss.unsure(M, X, {})[1])
    out = ss.apart(M, X, {})
    assert not len(ss.unsure(M, out, {})[1]) and 0 < np.abs(out - X).max() < 1e-4


def test_the_start_is_worked_out_once(monkeypatch):
    from hifipushie import cloth
    M, X, body, _ = _squeezed()
    monkeypatch.setattr(cloth, "interfacing", lambda *a: None)
    monkeypatch.setattr(cloth, "made_pieces", lambda *a: [])
    calls, real = [], ss.clear
    monkeypatch.setattr(ss, "clear", lambda *a: calls.append(1) or real(*a))
    res = {"mesh": M, "A": X, "body": body, "pieces": {}}
    a, b = ss.start(res, {}), ss.start(res, {})
    assert len(calls) == 1 and (a[0] == b[0]).all()
    ss.start(res, {"zozo": {"body_offset": 0.004}})
    ss.start(dict(res, A=X + 1e-6), {})
    assert len(calls) == 3
