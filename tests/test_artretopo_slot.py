"""Artist retopo: a cleft narrower than a quad opened to three columns (`c.slot`), on made-up blocks: a slit that closes at both ends, and one that
runs out between two fingers."""
import copy

import numpy as np
import pytest
from test_artretopo_face import block, solid

from hifipushie import artretopo_check as check
from hifipushie import artretopo_land as land
from hifipushie import artretopo_lines as lines
from hifipushie import artretopo_slot as slot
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


def test_soft_lips_are_found_where_the_wall_has_turned_over(shut):
    """asked for lips up to 30 mm apart it takes the sculpt's, not the 30"""
    c, ids = _cage(shut); a, b = c.slot(_line(ids), width=0.03); gap = np.array([c.V[i][0] - c.V[j][0] for i, j in zip(a, b)]); assert (gap > 0.004).all() and (gap < 0.02).all()


def test_the_slit_runs_out_between_two_fingers(fork):
    c, ids = _cage(fork, True); line = _line(ids, True); web = ids[2, 1, 2, 0]; assert _whole(c); n = len(c.F); before = _off(c, 0.004, 0.03)
    c.seam([ids[2, 2, 2, 0], web, line[-1]], closed=False); left, right = c.slot(line); assert _whole(c) and len(c.F) == n + 6 and len(left) == 3 and c.notes == []
    f = line[-1]; at = [q for q in c.F if f in q]; assert not any(web in q and f in (q[q.index(web) - 1], q[(q.index(web) + 1) % 4]) for q in at)      # the gap's floor is a face now
    assert sum(web in q for q in at) == 1 and any({f, left[-1]} <= set(q) and web not in q for q in at)
    assert c.V[left[-1]][0] - c.V[right[-1]][0] > 2 * HALF and _off(c, 0.004, 0.03) < before
    assert len(c.seams) == 1                                                                         # the seam ends at the gap's floor


def test_the_other_side_comes_out_as_the_mirror_image(shut):
    got = []
    for sd in (1, -1):
        c, ids = _cage(shut if sd > 0 else _sculpt(sd=-1), sd=sd); a, b = c.slot(_line(ids)); assert _whole(c); got.append([c.V[i] * np.array([sd, 1, 1]) for i in (a + b if sd > 0 else b + a)])
    assert np.abs(np.array(got[0]) - got[1]).max() < 1e-3


def test_groups_pins_seams_and_followed_lines_go_with_it(shut):
    c, ids = _cage(shut); line = _line(ids); beside = [ids[3, 0, k, 0] for k in (4, 3, 2)]; other = [ids[1, 0, k, 0] for k in (4, 3, 2)]
    c.groups = {"soft": dict.fromkeys(line, 1.0), "half": set(line + beside), "far": {ids[0, 2, 0, 0]}}; c.pin(line, beside); at = [c.V[i] for i in line]
    c.seam([beside[1], line[2], other[1]], closed=False); c.seam(line, closed=False); c.follow("across", [beside[0], line[1], other[0]], [c.V[i] for i in (beside[0], line[1], other[0])])
    left, right = c.slot(line); assert all(0.2 < c.groups["soft"][i] < 0.8 for i in left + right) and set(left) <= set(c.groups["half"]) and c.groups["far"] == {ids[0, 2, 0, 0]}
    away = lambda i, j: np.linalg.norm(c.V[i] - c.V[j]); near = [away(i, b) / (away(i, b) + away(i, f)) for i, b, f in zip(left, beside, line[1:-1])]
    assert np.allclose([c.groups["soft"][i] for i in left], near)                                     # by how near it lies: the floor's share is what the column's is not
    assert all(c.groups["half"][i] == 1 for i in left) and all(c.groups["half"][i] < 1 for i in right)
    assert set(left) <= c.pinned and not set(right) & c.pinned and np.array_equal(at, [c.V[i] for i in line])           # invented only between two that are; a pinned floor stays
    edges = {frozenset(e) for q in c.F for e in zip(q, q[1:] + q[:1])}; assert {frozenset(e) for e in c.seams} <= edges and len(c.seams) == 4 + 6
    assert c.lines["across"]["loop"] == [beside[0], left[0], line[1], right[0], other[0]]; c.sound()


def test_a_line_that_stops_short_or_leaves_the_cleft_is_told(shut):
    c, ids = _cage(shut); c.slot(_line(ids)[:-1]); assert len(c.notes) == 1 and "still 1" in c.notes[0] and "carry the line on" in c.notes[0]
    c, ids = _cage(shut); c.slot([ids[2, 0, 6, 0]] + _line(ids)); assert len(c.notes) == 1 and "no two walls" in c.notes[0]


def _beside(s, off):
    """its cage, the columns beside the slit `off` away"""
    c, ids = _cage(s)
    for i, x in ((1, -off), (3, off)):
        for k in range(1, 6):
            c.put(ids[i, 0, k, 0], c.front(OFF + x, SHUT[k]))
    return c, ids


def _wedge(top, bottom):
    """a block whose slit widens on its way down, from `top` to `bottom` metres"""
    def f(x, y, z):
        x = x - OFF; b = block(x, y, z, (0, 0.025, 0), (0.05, 0.025, 0.05), 0.008); half = (top + (bottom - top) * np.clip((0.025 - z) / 0.05, 0, 1)) / 2; k = 0.006
        cut = np.maximum(np.abs(x) - half, np.maximum(y - DEEP, np.abs(z) - 0.025)); return np.maximum(b, -cut) + np.maximum(k - np.abs(b + cut), 0) ** 2 / (4 * k)
    return solid(f, (OFF - 0.056, -0.006, -0.056), (OFF + 0.056, 0.056, 0.056), 0.001)


def test_a_cleft_that_grows_wider_than_the_width_takes_its_lips_out_with_it():
    """the width bounds how far out a lip lies on soft skin, never how wide the cleft is: no lip on its floor, nor half way up a wall"""
    s = _wedge(0.003, 0.0095); depth = lambda c, q: max(c.V[i][1] for i in q)
    c, ids = _beside(s, 0.01); line = _line(ids); before = _off(c, -0.02, 0.02); a, b = c.slot(line); assert _whole(c) and depth(c, a + b) < 0.004 and c.notes == [] and _off(c, -0.02, 0.02) < before / 2
    c, ids = _beside(s, 0.01); a, b = c.slot(line, width=0.002); assert depth(c, a + b) < 0.004 and len(c.notes) == 1 and "wider than the 2 mm asked for" in c.notes[0]


def _slope(ang, high, both, slit=0.0015):
    """a slit 3 mm wide and 12 deep at the bottom of a valley, or (not both) at the foot of a step on its +x side: from it the skin itself rises at `ang` to `high`.
    slit None: the valley alone"""
    T = np.tan(np.radians(ang)); k = 0.003

    def f(x, y, z):
        x = x - OFF; rise = np.clip(T * ((np.abs(x) if both else x) - HALF), 0, high)
        b = np.maximum(np.maximum((-y - rise) * np.cos(np.radians(ang)), y - 0.05), np.maximum(np.abs(x), np.abs(z)) - 0.05)
        if slit is None:
            return b
        cut = np.maximum(np.abs(x) - slit, np.maximum(y - 0.012, np.abs(z) - 0.025)); return np.maximum(b, -cut) + np.maximum(k - np.abs(b + cut), 0) ** 2 / (4 * k)
    return solid(f, (OFF - 0.056, -high - 0.006, -0.056), (OFF + 0.056, 0.056, 0.056), 0.001)


def _apart(c, a, b):
    return np.array([np.linalg.norm(c.V[i] - c.V[j]) for i, j in zip(a, b)])


def test_the_slope_beside_a_slit_is_skin_and_no_wall_of_it():
    """a slit at the bottom of a valley: the lips lie by its mouth, not at the valley's crests 40 mm apart, and where the slit has closed the valley is no cleft"""
    s = _slope(40, 0.017, True); c, ids = _beside(s, 0.012); before = _off(c, -0.02, 0.02); a, b = c.slot(_line(ids)); gap = _apart(c, a, b)
    assert _whole(c) and c.notes == [] and (gap > 2 * HALF).all() and (gap < 0.0105).all() and max(c.V[i][1] for i in a + b) < 0.001 and _off(c, -0.02, 0.02) < before / 2
    c, ids = _beside(s, 0.017); wide = _apart(c, *c.slot(_line(ids))); c, ids = _beside(s, 0.017); near = _apart(c, *c.slot(_line(ids), width=0.009))
    assert (wide > 0.0125).all() and (near < 0.0095).all() and c.notes == []                             # out on the slope `width` rules


def test_a_slit_at_the_foot_of_a_step_leans_and_its_lips_are_no_further_apart_for_it():
    c, ids = _beside(_slope(60, 0.014, False), 0.012); a, b = c.slot(_line(ids), width=0.008); gap = _apart(c, a, b)
    assert _whole(c) and (gap > 2 * HALF).all() and (gap < 0.01).all() and max(c.V[i][1] for i in a + b) < 0.002


def test_a_wide_valley_with_no_slit_in_it_has_no_mouth_to_keep_the_lips_off():
    c, ids = _beside(_slope(40, 0.012, True, None), 0.012); gap = _apart(c, *c.slot(_line(ids), width=0.006)); assert (gap < 0.0065).all() and c.notes == []


def test_a_line_past_the_clefts_end_takes_no_walls_of_the_slits_beside_it():
    """two more slits run on 8 mm either side of the line, shallower than its own"""
    def f(x, y, z):
        x = np.abs(x - OFF); b = block(x, y, z, (0, 0.025, 0), (0.05, 0.025, 0.05), 0.008); k = 0.002
        cut = np.minimum(np.maximum(x - HALF, np.maximum(y - DEEP, np.abs(z) - 0.025)), np.maximum(np.abs(x - 0.008) - HALF, np.maximum(y - 0.01, np.abs(z) - 0.045)))
        return np.maximum(b, -cut) + np.maximum(k - np.abs(b + cut), 0) ** 2 / (4 * k)
    c, ids = _beside(solid(f, (OFF - 0.056, -0.006, -0.056), (OFF + 0.056, 0.056, 0.056), 0.001), 0.014); line = [ids[2, 0, 6, 0]] + _line(ids)
    c.put(line[1], c.front(OFF, 0.032)); a, b = c.slot(line); assert [n for n in c.notes if "no two walls" in n and "at 1 of the 4" in n]
    assert abs(c.V[line[1]][0] - OFF) < 0.001 and max(c.V[i][1] for i in a + b) < 0.002 and _apart(c, a, b).max() < 0.0065


def test_a_vertex_out_of_the_cleft_gets_its_lips_as_far_off_as_the_others():
    c, ids = _beside(_wedge(0.002, 0.011), 0.01); line = [ids[2, 0, 6, 0]] + _line(ids); a, b = c.slot(line, width=0.002); gap = [np.linalg.norm(c.V[i] - c.V[j]) for i, j in zip(a, b)]
    assert abs(gap[0] - np.median(gap[1:])) < 0.0008 and min(gap[1:]) < gap[0] - 0.0012 and max(gap[1:]) > gap[0] + 0.0012


def test_the_floor_is_found_over_a_bump_and_the_lips_where_the_wall_ends():
    """cut by hand: a slit 4 mm wide and 15 deep, its wall with a bump on it, the line's vertex half way down that wall"""
    P = np.array([[-0.03, 0], [-0.002, 0], [-0.002, -0.015], [0.002, -0.015], [0.002, -0.009], [0.0016, -0.0085], [0.0016, -0.0086], [0.002, -0.0078], [0.002, 0], [0.03, 0]])

    class Cut:
        def outlines(self, p, t, u, n):
            return [(P - [0.002, -0.007], False)]
    t, n = np.array([0, 0, 1.0]), np.array([0, -1.0, 0]); u = np.cross(n, t)
    for wide in (0.008, 0.003):                                                          # wider than the slit, and narrower
        cut = slot.cross_cut(Cut(), np.zeros(3), t, n, wide, 0.02); deep = cut.deep; low, a, b = ((q @ u, q @ n) for q in (cut.floor, *cut.lips(wide, True)))
        assert abs(low[1] + 0.008) < 1e-3 and abs(deep - 0.015) < 1.5e-3 and min(a[1], b[1]) > 0.0055 and a[0] - b[0] >= 0.0038


def test_walls_that_rise_from_under_the_floor_are_another_clefts():
    """cut by hand: the vertex on a flat 8 mm across, a slit 10 deep on either side of it, the skin beyond them 1 mm higher"""
    half = np.array([[0.004, 0], [0.004, -0.01], [0.007, -0.01], [0.007, 0.001], [0.03, 0.001]]); P = np.vstack([half[::-1] * [-1, 1], half])

    class Cut:
        def outlines(self, p, t, u, n):
            return [(P, False)]
    assert slot.cross_cut(Cut(), np.zeros(3), np.array([0, 0, 1.0]), np.array([0, -1.0, 0]), 0.008, 0.014) is None


def test_a_fork_drawn_under_the_web_is_told_and_a_weight_that_is_no_number_refused(fork):
    c, ids = _cage(fork, True); line = _line(ids, True); c.put(line[-1], c.V[line[-1]] - np.array([0, 0, 0.002])); c.slot(line); assert any("where two fingers part" in n for n in c.notes)
    c, ids = _cage(fork, True); c.groups = {"soft": {line[1]: None}}; was = _state(c)
    with pytest.raises(ValueError, match="no finite number"):
        c.slot(line)
    assert _state(c) == was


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


def test_borders_other_faces_widths_and_a_second_call_are_refused(shut):
    def refused(c, says, *a):
        was = _state(c)
        with pytest.raises(ValueError, match=f"slot: .*{says}"):
            c.slot(*a)
        assert _state(c) == was
    c, ids = _cage(shut); line = _line(ids); side = {line[1], line[2], ids[3, 0, 3, 0]}; c.F = [q for q in c.F if not side <= set(q)]; refused(c, "1 face, not two", line)
    c, _ = _cage(shut); k = next(k for k, q in enumerate(c.F) if side <= set(q)); q = c.F.pop(k); c.F += [q[:3], [q[0], q[2], q[3]]]; refused(c, "no quad", line)
    c, _ = _cage(shut); [refused(c, "lip to lip at most", line, w) for w in (0, -1, "wide", float("nan"))]; c.slot(line); refused(c, "a slot already", line); refused(c, "a slot already", line[1:4])
    c, ids = _cage(shut)
    for k in (4, 3, 2):
        c.put(ids[3, 0, k, 0], c.V[ids[3, 0, k, 0]] - np.array([0.017, 0, 0]))                       # a column 3 mm from the slit's middle: the lip lies past it
    refused(c, "would turn over", line)


def test_the_cages_border_may_cross_no_vertex_between_the_ends(fork):
    """through the gap to the other side: a hole beside the line touches it at one corner, along none of its edges"""
    c, ids = _cage(fork, True); f, line = ids[2, 0, 2, 0], _line(ids, True) + [ids[2, 1, 2, 0], ids[2, 2, 2, 0]]; gone = {f, ids[3, 0, 2, 0], ids[2, 0, 1, 1]}
    c.F = [q for q in c.F if not gone <= set(q)]; was = _state(c)
    with pytest.raises(ValueError, match="lies on the cage's border"):
        c.slot(line)
    assert _state(c) == was


def test_a_line_part_way_down_and_faces_wound_backwards_come_out_the_same(shut):
    c, ids = _cage(shut); line = _line(ids); left, right = c.slot(line); d, _ = _cage(shut); d.F = [q[::-1] for q in d.F]
    for i in line[1:-1]:
        d.put(i, np.array([OFF + 0.0005, 0.007, d.V[i][2]]))
    assert d.slot(line) == (left, right) and _whole(d) and np.abs(np.array(d.V) - c.V)[:, :2].max() < 0.002
