"""Artist retopo: the lines a face is drawn on (`c.trace`, `c.meets`, `c.spread`), on made-up skins whose edges are known by formula.
The loops drawn between them: test_artretopo_loops.py. All of it together: test_artretopo_pit.py."""
import numpy as np
import pytest

from hifipushie import artretopo_trace as T
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_lines import _to_line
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


def apart(A, B):
    """how far two lines lie from each other at most"""
    return max(_to_line(A, B).max(), _to_line(B, A).max())


WAVE = lambda x: 0.02 * np.cos(20 * x)                      # the height the made-up edge runs at
ROUGH = [(-0.06, 0, WAVE(-0.06) + 0.004), (0, 0, 0.024), (0.06, 0, WAVE(0.06) - 0.004)]


# ---- trace
@pytest.mark.parametrize("kind, out", [("ridge", 0.6), ("valley", -0.6)])
def test_trace_follows_the_edge_between_rough_points(kind, out):
    c = Cage(sheet(lambda x, z: out * np.abs(z - WAVE(x)))); L = c.trace(ROUGH, kind)
    assert np.abs(L[:, 2] - WAVE(L[:, 0])).max() < 0.001                 # the points were 4 mm off it, and the straight way between them 8
    assert L[0][0] < -0.055 and L[-1][0] > 0.055 and edges(L).max() < 0.0025 and c.notes == []
    assert np.linalg.norm(L - c.s.closest(L), axis=1).max() < 1e-9       # on the skin
    assert np.array_equal(L, c.trace(ROUGH, kind))                       # asked again: the same line


def test_a_closed_trace_runs_right_round_and_is_not_joined_twice():
    s = sheet(lambda x, z: np.maximum(0, np.hypot(x, z) - 0.03)); a = np.array([0, 2, 4])
    L = Cage(s).trace(np.c_[0.033 * np.cos(a), 0 * a, 0.033 * np.sin(a)], closed=True); r = np.hypot(L[:, 0], L[:, 2])
    assert 0.028 < r.min() and r.max() < 0.031 and 0.001 < edges(L, True).min() and edges(L, True).max() < 0.003
    turn = np.unwrap(np.arctan2(L[:, 2], L[:, 0])); assert turn[-1] - turn[0] > 6


def test_trace_reads_an_edge_on_a_sculpt_coarser_than_its_patch():
    """its corners 5 mm apart, the patch 4 mm in radius: too few of them to read a bend from, and a sharp edge was told to be none"""
    c = Cage(sheet(lambda x, z: 0.6 * np.abs(z), h=0.005)); L = c.trace([(-0.06, 0, 0.004), (0.06, 0, -0.004)]); assert c.notes == [] and np.abs(L[:, 2]).max() < 1e-3
    c = Cage(sheet(lambda x, z: 0.0, h=0.005)); c.trace([(-0.06, 0, 0), (0.06, 0, 0)]); assert len(c.notes) == 1


def test_trace_is_the_same_on_the_other_side():
    f = lambda x, z: 0.6 * np.abs(z - 0.3 * x); P = np.array([(-0.05, 0, -0.012), (0.05, 0, 0.018)]); M = np.array([-1, 1, 1])
    L, R = (Cage(sheet(g)).trace(Q) for g, Q in ((f, P), (lambda x, z: f(-x, z), P * M)))
    assert np.linalg.norm(L[[0, -1]] * M - R[[0, -1]], axis=1).max() < 1e-9 and apart(L * M, R) < 0.0005


def test_trace_says_where_there_is_no_edge():
    c = Cage(sheet(lambda x, z: 0.0)); c.trace(ROUGH, name="brow"); assert len(c.notes) == 2 and all("'brow': next to no ridge" in n for n in c.notes)
    fades = sheet(lambda x, z: 0.6 * np.abs(z) * np.clip(-x / 0.02, 0, 1))      # an edge that is gone from the middle on
    c = Cage(fades); c.trace([(-0.07, 0, 0), (-0.03, 0, 0), (0.06, 0, 0)]); note, = c.notes
    assert "between points 1 and 2" in note
    c = Cage(sheet(lambda x, z: 0.6 * np.abs(z))); c.trace([(-0.05, 0, 0), (0.05, 0, 0)], "valley"); assert len(c.notes) == 1      # the other kind


def test_trace_refuses_what_it_cannot_follow():
    c = Cage(sheet(lambda x, z: 0.6 * np.abs(z))); ok = (0.03, 0, 0)
    for P, k, say in (([ok], {}, "2 or more points"), ([ok, (0, 0, 0)], {"closed": True}, "3 or more points"), ([ok, (0, 0, np.nan)], {}, "2 or more"),
                      ([ok, (0, 0, 0)], {"kind": "edge"}, "'ridge'"), ([ok, (0, -0.02, 0)], {}, "point 1 .* is 20 mm off the sculpt"),
                      ([(1, 1, 1), (1, 1, 1.1)], {}, "off the sculpt"), ([ok, (0.0301, 0, 0)], {}, "land on one place")):
        with pytest.raises(ValueError, match=say):
            c.trace(P, **k)


# ---- meets
def _slab(x0=0.01, y0=0.0):
    """a slab 4 cm thick, its front at y = -0.02, with a ball of 3.5 cm through it"""
    return solid(lambda x, y, z: np.minimum(block(x, y, z, (0, 0, 0), (0.06, 0.02, 0.06), 0.005), ball(x, y, z, (x0, y0, 0), 0.035)),
                 np.array((-0.07, -0.05, -0.07)), (0.07, 0.05, 0.07))


@pytest.mark.parametrize("x0", [0.01, -0.01])
def test_meets_is_the_circle_where_the_ball_leaves_the_skin(x0):
    c = (x0, 0.0, 0.0); L = Cage(_slab(x0)).meets(c, 0.035, gap=0.003); r = np.sqrt(0.038 ** 2 - 0.02 ** 2)
    assert np.allclose(L[:, 1], -0.02, atol=1e-4) and np.allclose(np.hypot(L[:, 0] - x0, L[:, 2]), r, atol=2e-4)
    assert edges(L, True).max() < 0.005                                  # in order, all the way round
    assert L[0][0] == pytest.approx(x0 + np.sign(x0) * r, abs=1e-3)      # from the outer corner, up first, on either side
    assert L[len(L) // 4][2] > 0.02 and L[3 * len(L) // 4][2] < -0.02


def test_meets_takes_the_line_in_front_when_the_ball_comes_out_behind_too():
    assert np.allclose(Cage(_slab(y0=0.008)).meets((0.01, 0.008, 0), 0.035)[:, 1], -0.02, atol=1e-4)      # the line behind is longer


def test_meets_steps_over_nicks_but_not_over_a_gap():
    """an eye cut out of the sculpt leaves an open edge with nicks in it"""
    flat = sheet(lambda x, z: 0.0); m = flat.m; mid = m.tri.mean(1); a = np.degrees(np.arctan2(mid[:, 2], mid[:, 0])); c, R = (0, 0, 0), 0.04
    whole = Cage(flat).meets(c, R)
    nick = Cage(Sculpt(m.submesh(np.abs(a - 90) > 4))).meets(c, R)       # 6 mm of it gone
    assert len(whole) - 8 < len(nick) < len(whole) and np.allclose(np.linalg.norm(nick, axis=1), 0.043, atol=2e-4) and edges(nick, True).max() < 0.008
    with pytest.raises(ValueError, match="no closed line"):
        Cage(Sculpt(m.submesh(np.abs(a - 90) > 20))).meets(c, R)


def test_a_ball_that_never_meets_the_skin_is_refused():
    c = Cage(_slab())
    for at, R in (((0, 0.2, 0), 0.03), ((-0.045, 0, 0), 0.005), ((0, 0, 0), 0.2)):         # beside it, inside it, round it
        with pytest.raises(ValueError, match="meets: no closed line where the skin stands 3.0 mm off a ball"):
            c.meets(at, R)


# ---- spread
SQUARE = np.array([[0, 0, 0], [4, 0, 0], [4, 0, 2], [0, 0, 2]], float)


def test_spread_open_keeps_both_ends_and_goes_evenly_by_length():
    line = [[0, 0, 0], [0.1, 0, 0], [0.2, 0, 0], [1, 0, 0]]
    assert np.allclose(T.spread(line, 5)[:, 0], [0, 0.25, 0.5, 0.75, 1]) and np.allclose(T.spread(line, 2)[:, 0], [0, 1])


def test_spread_closed_comes_back_to_its_start_without_repeating_it():
    for line in (SQUARE, np.vstack([SQUARE, SQUARE[:1]])):               # the first point given again at the end, or not
        P = T.spread(line, 12, closed=True); assert np.allclose(P[0], SQUARE[0]) and np.allclose(edges(P, True), 1)


def test_spread_keeps_corners_and_shares_the_rest_by_length():
    line = [[0, 0, 0], [6, 0, 0], [6, 0, 3]]; P = T.spread(line, 7, at=[[6, 0.1, 0]])      # 9 long, 6 edges
    assert np.allclose(P[4], [6, 0, 0]) and np.allclose(edges(P), 1.5)
    assert np.linalg.norm(T.spread(line, 6) - [6, 0, 0], axis=1).min() > 0.5               # not told, the corner is cut
    P = T.spread(SQUARE, 7, closed=True, at=SQUARE[[2, 1]]); assert np.allclose(P[0], SQUARE[2])          # the first given one comes first
    assert np.linalg.norm(P - SQUARE[1], axis=1).min() < 1e-9 and P[1][0] < 4              # and it runs the line's own way


def test_spread_takes_a_corner_given_twice_once():
    X = np.random.default_rng(0).random((40, 7, 3))
    for L in X:
        for at in (L[[2, 2]], np.vstack([L[2], L[2] + 1e-12]), L[[0, 2, 6]]):
            assert edges(T.spread(L, 12, closed=True, at=at), True).min() > 1e-3 and edges(T.spread(L, 12, at=at)).min() > 1e-3


def test_spread_refuses_too_few_points():
    for n, k in ((1, {}), (2, {"closed": True}), (3, {"at": SQUARE}), (3, {"at": SQUARE[[1, 2]]})):       # the last: two corners and both ends
        with pytest.raises(ValueError, match="spread"):
            T.spread(SQUARE, n, **k)
    with pytest.raises(ValueError, match="spread"):
        T.spread(SQUARE[[0, 0]], 4)
