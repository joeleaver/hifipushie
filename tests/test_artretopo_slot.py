"""Artist retopo: a cleft narrower than a quad opened to three columns (`c.slot`), on a made-up block with a slit in it."""
import copy

import numpy as np
import pytest
from test_artretopo_face import block, solid

from hifipushie import artretopo_check as check
from hifipushie import artretopo_land as land
from hifipushie import artretopo_lines as lines
from hifipushie.artretopo_cage import Cage

DEEP, HALF = 0.015, 0.0015                       # how far in the slit's floor lies, half its width
XS, YS = (-0.05, -0.02, 0, 0.02, 0.05), (0, 0.025, 0.05)
SHUT, FORK = (-0.05, -0.03, -0.015, 0, 0.015, 0.03, 0.05), (-0.05, -0.025, 0, 0.012, 0.024, 0.036, 0.05)
OFF = 0.07                                       # the block stands off the mirror plane


def _sculpt(fork=False, sd=1):
    """a block with a slit down its front from z = -0.025 to 0.025, or (fork) from 0.03 down and, under z = 0, right through"""
    def f(x, y, z):
        x = sd * x - OFF; b = block(x, y, z, (0, 0.025, 0), (0.05, 0.025, 0.05), 0.008)
        cut = np.maximum(np.abs(x) - HALF, np.maximum(y - DEEP, z - 0.03)) if fork else np.maximum(np.abs(x) - HALF, np.maximum(y - DEEP, np.abs(z) - 0.025))
        cut = np.minimum(cut, np.maximum(np.abs(x) - HALF, z)) if fork else cut; k = 0.006
        return np.maximum(b, -cut) + np.maximum(k - np.abs(b + cut), 0) ** 2 / (4 * k)
    lo, hi = sorted((sd * (OFF - 0.056), sd * (OFF + 0.056))); return solid(f, (lo, -0.006, -0.056), (hi, 0.056, 0.056), 0.001)


def _cage(s, fork=False, sd=1):
    """(the block in quads, one column down the slit's floor; its vertices by grid place). fork: under z = 0 the middle column is two, one a finger"""
    c = Cage(s); c.levels = 0; ZS = FORK if fork else SHUT; n = [len(a) - 1 for a in (XS, YS, ZS)]; ids = {}; low = 2 if fork else 0

    def v(k, side):
        k = (*k, side if k[0] == 2 and k[2] < low else 0)
        if k not in ids:
            x, y, z = XS[k[0]] + 0.009 * k[3], YS[k[1]], ZS[k[2]]; x = sd * (x + OFF)
            ids[k] = c.add(c.front(x, z) if k[1] == 0 and 0 < k[2] < n[2] and 0 < k[0] < 4 else c.closest([x, y, z]))
        return ids[k]
    for cell in np.ndindex(*n):
        for ax in range(3):
            for end in (0, 1):
                to = cell[ax] + 2 * end - 1; side = 1 if cell[0] >= 2 else -1
                if 0 <= to < n[ax] and not (ax == 0 and cell[2] < low and {cell[0], to} == {1, 2}):
                    continue
                q = [v(tuple(int(t) + cell[i] for i, t in enumerate(np.insert([a, b], ax, end))), side) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
                c.quad(*(q if ((end > 0) != (ax == 1)) != (sd < 0) else q[::-1]))
    return c, ids


@pytest.fixture(scope="module")
def shut():
    return _sculpt()


@pytest.fixture(scope="module")
def fork():
    return _sculpt(True)


def _line(ids, fork=False):
    return [ids[2, 0, k, 0] for k in ((5, 4, 3, 2) if fork else (5, 4, 3, 2, 1))]


def _whole(c):
    r = check.check_cage(np.array(c.V), c.F); return r["faults"] == [] and r["euler"] == 2 and not any("wound" in n for n in r["notes"])


def _off(c, z0, z1):
    """how far the pressed skin lies from the sculpt round the slit, the mean over the middles of its faces, once smoothed, from z0 to z1"""
    F = land._wound(c.F); free = np.ones(len(c.V)); free[list(c.pinned)] = 0
    P, G, _ = land.pressed(np.array(c.V), F, free, c.s.m, 0); P, G = lines.smoothed(P, G, 1)
    M = P[G].mean(1); M = M[(np.abs(np.abs(M[:, 0]) - OFF) < 0.018) & (M[:, 1] < 0.012) & (M[:, 2] > z0) & (M[:, 2] < z1)]; return np.linalg.norm(M - c.s.closest(M), axis=1).mean()


def _state(c):
    return copy.deepcopy((np.array(c.V).tolist(), c.F, c.pinned, c.seams, c.groups, c.lines, c.drawn, c.slots, c.notes))


def test_a_shut_slit_opens_to_three_columns_and_its_skin_lies_on_the_sculpt(shut):
    c, ids = _cage(shut); line = _line(ids); assert _whole(c); n, before = len(c.F), _off(c, -0.02, 0.02); ends = [c.V[line[k]] for k in (0, -1)]
    left, right = c.slot(line); assert _whole(c) and len(c.F) == n + 6 and len(left) == len(right) == 3 and c.notes == []
    assert before > 0.004 and _off(c, -0.02, 0.02) < before / 2
    L, R, floor = (np.array([c.V[i] for i in q]) - [OFF, 0, 0] for q in (left, right, line[1:-1]))
    assert (abs(floor[:, 1] - DEEP) < 0.0015).all() and (abs(floor[:, 0]) < HALF).all() and np.array_equal([c.V[line[0]], c.V[line[-1]]], ends)
    assert (L[:, 0] > HALF).all() and (R[:, 0] < -HALF).all() and (np.r_[L, R][:, 1] < 0.004).all() and (L[:, 0] - R[:, 0] < 0.0161).all()      # left, seen from outside going down: +x
    c, _ = _cage(shut); a, b = c.slot(line, width=0.008); assert max(c.V[i][0] - c.V[j][0] for i, j in zip(a, b)) < 0.0085            # nearer, if asked


BAD = {"one": (lambda i, l: l[:1], "in order, 4 or more"), "two": (lambda i, l: l[:2], "nothing between"), "three": (lambda i, l: l[:3], "too few"),
       "not joined": (lambda i, l: [l[0], *l[2:]], "no edge of the cage joins"), "not there": (lambda i, l: l + [9999], "no face of the cage has vertex 9999"),
       "crosses itself": (lambda i, l: [l[0], l[1], i[1, 0, 4, 0], i[1, 0, 3, 0], l[2], l[1]], "comes back to vertex"),
       "turns back": (lambda i, l: [l[0], l[1], l[2], i[1, 0, 3, 0], i[1, 0, 4, 0]], "turns back beside itself"),
       "no cleft": (lambda i, l: [i[1, 0, k, 0] for k in (5, 4, 3, 2, 1)], "no cleft along this line")}


@pytest.mark.parametrize("bad", BAD)
def test_a_line_it_cant_open_is_refused_and_the_cage_left_as_it_was(shut, bad):
    c, ids = _cage(shut); pick, says = BAD[bad]; was = _state(c)
    with pytest.raises(ValueError, match=f"slot: .*{says}"):
        c.slot(pick(ids, _line(ids)))
    assert _state(c) == was
