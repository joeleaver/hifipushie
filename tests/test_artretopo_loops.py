"""Artist retopo: what is drawn between a face's lines (`c.join`, `c.loops`, `c.cut_out`) and vertices that come out where they are drawn
(`c.land`), on made-up skins."""
from collections import Counter

import numpy as np
import pytest
from test_artretopo_face import ball, block, edges, sheet, solid

from hifipushie import artretopo_land as land
from hifipushie import artretopo_lines as lines
from hifipushie import artretopo_loops as loops_
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_sculpt import Sculpt

FLAT = sheet(lambda x, z: 0.0, h=0.01)


def circle(c, n, r, y=0.0, start=0.0, way=1):
    a = start + way * np.arange(n) * 2 * np.pi / n; return [c.add(p) for p in np.c_[r * np.cos(a), np.full(n, y), r * np.sin(a)]]


def between(c, a, b):
    """the faces are sound quads that fill the band between loops a and b, all turned one way"""
    E = Counter(e for q in c.F for e in zip(q, q[1:] + q[:1])); assert max(E.values()) == 1 and all(len(set(q)) == 4 for q in c.F)
    rim = {frozenset(e) for e in E if e[::-1] not in E}
    assert rim == {frozenset(e) for loop in (a, b) for e in zip(loop, loop[1:] + loop[:1])}
    V = np.array(c.V); P = V[np.array(c.F)][:, :, [0, 2]]; d = np.roll(P, -1, 1) - P
    turn = d[:, :, 0] * np.roll(d, -1, 1)[:, :, 1] - d[:, :, 1] * np.roll(d, -1, 1)[:, :, 0]        # every corner, seen from the front
    assert (turn > 0).all() or (turn < 0).all()


# ---- join
@pytest.mark.parametrize("n, m", [(12, 12), (12, 14), (8, 16), (6, 18), (16, 10)])
@pytest.mark.parametrize("start, way", [(0.0, 1), (2.0, -1)])
def test_join_fills_the_band_between_loops_of_different_counts(n, m, start, way):
    """equal, a few more, twice, three times as many, the finer one first; begun anywhere and run either way"""
    c = Cage(FLAT); a = circle(c, n, 0.06); b = circle(c, m, 0.03, start=start, way=way); new = c.join(a, b)
    between(c, a, b); assert len(new) == abs(m - n) and len(c.F) == min(n, m) + 3 * abs(m - n) // 2 and not c.pinned


def test_join_refuses_counts_no_quads_can_join():
    c = Cage(FLAT)
    for n, m in ((8, 11), (6, 20)):
        with pytest.raises(ValueError, match=f"loops of {n} and {m} vertices can't be joined"):
            c.join(circle(c, n, 0.06), circle(c, m, 0.03))
    assert c.F == []


def test_join_turns_its_faces_as_those_already_there():
    for flip in (False, True):
        c = Cage(FLAT); a, b, o = circle(c, 8, 0.05), circle(c, 12, 0.03), circle(c, 8, 0.07); c.bridge(o, a)
        c.F = [q[::-1] for q in c.F] if flip else c.F
        c.join(a, b); between(c, o, b)


def test_join_puts_what_it_adds_on_the_skin_or_leaves_it_pinned():
    c = Cage(FLAT); a, b = circle(c, 8, 0.06, y=-0.01), circle(c, 12, 0.03, y=-0.01)
    c.groups = {"jaw": {i: 1.0 for i in b}, "freeze": {i: 1.0 for i in b}, "tail": {i: 1.0 for i in a}, "head_only": set(a + b)}
    new = c.join(a, b); assert np.allclose([c.V[i][1] for i in new], 0)
    assert [c.groups["jaw"][i] for i in new] == [0.5] * 4 and np.allclose([c.groups["tail"][i] for i in new], 0.5) and not set(new) & set(c.groups["freeze"]) and set(new) <= c.groups["head_only"]
    c = Cage(FLAT); new = c.join(circle(c, 8, 0.06, y=-0.01), circle(c, 12, 0.03, y=-0.01), pin=True)
    assert np.allclose([c.V[i][1] for i in new], -0.01) and c.pinned == set(new)


# ---- loops
def test_loops_lie_on_the_skin_at_their_share_of_the_way_along_it():
    """over a ball that stands out of a flat skin: 2 cm along the flat, then up over it, never through the air between"""
    R = 0.04; s = solid(lambda x, y, z: np.minimum(block(x, y, z, (0, 0.03, 0), (0.09, 0.03, 0.09), 0.01), ball(x, y, z, (0, 0, 0), R)),
                        np.array((-0.1, -0.05, -0.1)), (0.1, 0.07, 0.1), 0.0025)
    c = Cage(s); a = circle(c, 12, 0.06); b = circle(c, 16, R * np.sin(0.5), y=-R * np.cos(0.5), start=2.0, way=-1); rings = c.loops(a, b, at=(0.25, 0.75), hold=(0.004,))
    between(c, a, b); P = [np.array([c.V[i] for i in r]) for r in rings]; way = 0.02 + R * (np.pi / 2 - 0.5)
    assert [len(r) for r in rings] == [16] * 3 and np.linalg.norm(np.vstack(P) - s.closest(np.vstack(P)), axis=1).max() < 5e-4
    assert np.allclose(np.hypot(P[0][:, 0], P[0][:, 2]), 0.06 - 0.25 * way, atol=0.002) and np.allclose(P[0][:, 1], 0, atol=1e-3)
    t = 0.5 + 0.25 * way / R; assert np.allclose(P[1][:, 1], -R * np.cos(t), atol=0.002)           # up on the ball
    assert np.allclose(np.linalg.norm(P[2] - [c.V[i] for i in b], axis=1), 0.004, atol=3e-4)       # the supporting ring, in b's own order
    assert not c.pinned


def test_loops_follow_a_skin_with_a_hole_in_it_elsewhere():
    """an eye cut out of the back of the ball leaves every slice through it open: a ring that finds no way round runs straight through the ball"""
    s = solid(lambda x, y, z: ball(x, y, z, (0, 0, 0), 0.04), np.full(3, -0.05), np.full(3, 0.05), 0.0025); m = s.m
    whole = len(m.F); m = m.submesh(np.linalg.norm(m.tri.mean(1) - [0, 0.04, 0], axis=1) > 0.015); assert 0 < len(m.F) < whole
    c = Cage(Sculpt(m)); a, b = (circle(c, 12, 0.04 * np.sin(t), y=-0.04 * np.cos(t)) for t in (1.4, 0.3)); ring, = c.loops(a, b, at=(0.5,)); P = np.array([c.V[i] for i in ring])
    assert np.allclose(np.linalg.norm(P, axis=1), 0.04, atol=4e-4) and np.allclose(P[:, 1], -0.04 * np.cos(0.85), atol=1e-3)
    (line, closed), = m.outlines((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)); assert not closed and not m.section((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1))
    step = np.linalg.norm(np.diff(line, axis=0), axis=1); assert step.max() < 0.005 and abs(step.sum() - 0.04 * (2 * np.pi - 4 * np.arcsin(0.015 / 0.08))) < 0.01


def test_slide_puts_a_ragged_hole_evenly_on_a_line():
    """also one that crosses itself, turned the other way round than the line; a drawn vertex is never moved"""
    c = Cage(FLAT); a = -np.arange(12) * np.pi / 6 + 0.1; r = 0.05 + 0.012 * (-1.0) ** np.arange(12); a[[4, 5]] = a[[5, 4]]
    h = [c.add(p) for p in np.c_[r * np.cos(a), np.zeros(12), r * np.sin(a)]]; t = np.linspace(0, 2 * np.pi, 200, endpoint=False)
    line = np.c_[0.04 * np.cos(t), np.zeros(200), 0.04 * np.sin(t)]; was = np.array(c.V); c.slide(h, line); P = np.array([c.V[i] for i in h])
    assert np.allclose(np.linalg.norm(P, axis=1), 0.04, atol=1e-4) and np.allclose(np.linalg.norm(np.roll(P, -1, 0) - P, axis=1), 0.08 * np.sin(np.pi / 12), atol=2e-4)
    assert np.linalg.norm(P - was, axis=1).max() < 0.04
    c.pin(h[3])
    with pytest.raises(ValueError, match="pinned"):
        c.slide(h, line)


def test_the_loop_round_closed_lips_is_joined_below_to_below():
    """a muzzle's hole of 28, few of them along its bottom, round the loop of 36 about a slim mouth low in it: the mouth's corners meet the hole's
    lower corners. Matched by size alone they met its flanks, half-way up, and the rings crossed beside the mouth"""
    arc = lambda n, lo, hi: np.linspace(lo, hi, n, endpoint=False)
    right = np.r_[np.c_[arc(3, 0, 0.09), np.zeros(3)], np.c_[np.full(6, 0.12), arc(6, 0.03, 0.14)], np.c_[arc(5, 0.11, 0), np.full(5, 0.18)]]
    A = np.r_[right, [[0, 0.18]], (right * [-1, 1])[:0:-1]]; A = np.c_[A[:, 0], 0 * A[:, 0], A[:, 1]]; x = np.linspace(-0.092, 0.092, 19); assert len(A) == 28
    B = np.r_[np.c_[x, 0.03 - 0.008 * (abs(x) < 0.09)], np.c_[x[-2:0:-1], 0.036 + 0 * x[1:-1]]]; B = np.c_[B[:, 0], 0 * B[:, 0], B[:, 1]]
    order, triple = loops_.match(A, B); side = loops_.beside(A, B, order, triple); ends = side[np.abs(B[order][:, 0]) > 0.091]
    assert len(triple) == 4 and (ends[:, 2] < 0.07).all() and set(triple) == {0, 1, 26, 27}, ends


def test_the_first_rings_can_keep_the_coarse_count():
    c = Cage(FLAT); a, b = circle(c, 8, 0.06), circle(c, 12, 0.02); rings = c.loops(a, b, at=(0.25, 0.5, 0.75), coarse=2); assert [len(r) for r in rings] == [8, 8, 12]
    for r, want in zip(rings, (0.05, 0.04, 0.03)):
        assert np.allclose(np.linalg.norm([c.V[i] for i in r], axis=1), want, atol=1.5e-3)
    e = np.sort([(x, y) for q in c.F for x, y in zip(q, q[1:] + q[:1])], axis=1); n = np.unique(e, axis=0, return_counts=True)[1]; assert n.max() == 2 and (n == 1).sum() == 20                     # open only at a and b
    with pytest.raises(ValueError, match="coarse"):
        c.loops(a, b, at=(0.5,), coarse=2)


def test_even_takes_the_slivers_out_and_moves_nothing_else():
    c = Cage(FLAT); a, b = circle(c, 12, 0.06), circle(c, 12, 0.02); ring, = c.loops(a, b, at=(0.5,)); was = np.array(c.V); c.put(ring[3], was[ring[2]] + 0.2 * (was[ring[3]] - was[ring[2]]))
    c.even(ring, 12); P = np.array(c.V); d = np.linalg.norm(P[ring] - P[np.roll(ring, 1)], axis=1); assert d.max() < 1.15 * d.min()
    assert np.array_equal(P[a + b], was[a + b]); c.pin(ring[0])
    with pytest.raises(ValueError, match="pinned"):
        c.even(ring)


def test_loops_from_a_coarse_loop_are_round():
    """they start on a curve through its points: on its straight edges the first ring came out as an octagon, 2.7 mm in at the sides' middles"""
    c = Cage(FLAT); ring, = c.loops(circle(c, 8, 0.06), circle(c, 16, 0.02), at=(0.1,)); P = np.array([c.V[i] for i in ring])
    assert np.ptp(np.hypot(P[:, 0], P[:, 2])) < 0.002


def test_loops_follow_a_pit_that_is_wider_inside_than_at_its_mouth():
    """the way from ring to ring runs straight down the pit's axis: the plane it is cut by goes through the pit's middle"""
    s = solid(lambda x, y, z: np.maximum(block(x, y, z, (0, 0.03, 0), (0.05, 0.03, 0.05), 0.005), -ball(x, y, z, (0, 0.012, 0), 0.018)), np.array((-0.06, -0.01, -0.06)), (0.06, 0.07, 0.06), 0.002)
    c = Cage(s); r = np.sqrt(0.018 ** 2 - 0.012 ** 2); ring, = c.loops(circle(c, 12, r), circle(c, 12, r, y=0.024), at=(0.5,)); P = np.array([c.V[i] for i in ring])
    assert np.allclose(np.hypot(P[:, 0], P[:, 2]), 0.018, atol=5e-4) and np.allclose(P[:, 1], 0.012, atol=1e-3)


def test_loops_supporting_rings_share_a_short_way():
    c = Cage(FLAT); a, b = circle(c, 12, 0.04), circle(c, 12, 0.03)      # 10 mm of way, 20 asked for
    r = [np.hypot(*np.array([c.V[i] for i in q])[:, [0, 2]].T).mean() for q in c.loops(a, b, at=(), hold=(0.02, 0.002))]
    assert np.allclose(r, [0.035, 0.032], atol=5e-4); between(c, a, b)


def test_loops_are_the_same_on_the_other_side():
    s = sheet(lambda x, z: 4 * (x ** 2 + z ** 2)); M = np.array([-1, 1, 1]); out = []
    for side in (1, -1):
        c = Cage(s); at = lambda n, r, x: [c.add(p * [side, 1, 1]) for p in [s.front(x + r * np.cos(t), r * np.sin(t)) for t in np.arange(n) * 2 * np.pi / n + 0.1]]
        out.append(np.array([c.V[i] for q in c.loops(at(10, 0.03, 0.04), at(12, 0.015, 0.04)) for i in q]))
    assert np.abs(out[0] * M - out[1]).max() < 5e-4


def test_loops_refuses_fractions_and_distances_out_of_order():
    c = Cage(FLAT); a, b = circle(c, 12, 0.06), circle(c, 16, 0.03)
    for k, say in (({"at": (0.6, 0.3)}, "rising"), ({"at": (0, 0.5)}, "between 0 and 1"), ({"at": ()}, "fractions"), ({"hold": (0.002, 0.004)}, "falling"), ({"hold": (0,)}, "falling")):
        with pytest.raises(ValueError, match=say):
            c.loops(a, b, **k)
    with pytest.raises(ValueError, match="the coarser one comes first"):
        c.loops(b, a)
    assert c.F == []


# ---- cut_out
def grid(n=6, flip=lambda i: False):
    c = Cage(FLAT); g = [[c.add((0.01 * i, 0, 0.01 * j)) for j in range(n + 1)] for i in range(n + 1)]
    for i in range(n):
        for j in range(n):
            q = [g[i][j], g[i + 1][j], g[i + 1][j + 1], g[i][j + 1]]; c.quad(*(q[::-1] if flip(i) else q))
    return c, g


def within(x0, x1, z0, z1):
    return lambda p: x0 < p[0] < x1 and z0 < p[2] < z1


@pytest.mark.parametrize("flip", [lambda i: False, lambda i: i > 2])     # the right half drawn the other way round: the press turns it later
def test_cut_out_gives_the_hole_in_order(flip):
    c, g = grid(flip=flip); hole, = c.cut_out(within(0.01, 0.05, 0.02, 0.04)); assert len(c.F) == 36 - 8 and len(set(hole)) == 12
    P = np.array([c.V[i] for i in hole]); assert np.allclose(edges(P, True), 0.01) and np.allclose(P.max(0), [0.05, 0, 0.04])
    with pytest.raises(ValueError, match="no face lies there"):
        c.cut_out(within(1, 2, 1, 2))


def test_cut_out_by_vertices_takes_the_faces_that_touch_them():
    c, g = grid(); hole, = c.cut_out({g[3][3]}); assert len(c.F) == 32 and set(hole) == {g[i][j] for i in (2, 3, 4) for j in (2, 3, 4)} - {g[3][3]}


def test_cut_out_gives_every_loop_the_longest_first():
    c, g = grid(); outer, inner = c.cut_out(lambda p: within(0.01, 0.05, 0.01, 0.05)(p) and not within(0.02, 0.04, 0.02, 0.04)(p))
    assert (len(outer), len(inner)) == (16, 8) and any(set(q) <= set(inner) | {g[3][3]} for q in c.F)         # an island stays inside
    c, g = grid(); a, b = c.cut_out(lambda p: within(0, 0.01, 0.01, 0.02)(p) or within(0.03, 0.05, 0.03, 0.05)(p)); assert (len(a), len(b)) == (8, 4)


def test_cut_out_at_the_meshs_border_runs_along_the_border():
    c, g = grid(); hole, = c.cut_out(within(0, 0.02, 0.01, 0.03)); assert len(hole) == 8 and g[0][2] in hole
    assert np.allclose(edges([c.V[i] for i in hole], True), 0.01)
    c, g = grid(); assert c.cut_out(lambda p: True) == [] and c.F == []  # nothing left: no hole in anything


def test_cut_out_refuses_two_holes_that_touch_at_a_corner_and_changes_nothing():
    c, g = grid()
    with pytest.raises(ValueError, match="touches itself"):
        c.cut_out(lambda p: within(0.01, 0.02, 0.01, 0.02)(p) or within(0.02, 0.03, 0.02, 0.03)(p))
    assert len(c.F) == 36


# ---- land
def _cube(c, n=4, h=0.05):
    at = np.linspace(-h, h, n + 1); ids = {}; v = lambda k: ids[k] if k in ids else ids.setdefault(k, c.add(at[list(k)]))
    for ax in range(3):
        for end in (0, n):
            for i in range(n):
                for j in range(n):
                    q = [v(tuple(int(t) for t in np.insert([a, b], ax, end))) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                    c.quad(*(q if (end > 0) != (ax == 1) else q[::-1]))
    return ids


@pytest.mark.parametrize("some_backwards", [False, True])
def test_landed_vertices_come_out_where_they_were_drawn(tmp_path, some_backwards):
    """a bump of one vertex on a cube's side: smoothed, it comes out 3 mm lower; landed, where it was drawn"""
    c = Cage(None); ids = _cube(c); top = ids[2, 2, 4]; c.put(top, [0, 0, 0.055]); c.pin(list(ids.values())); goal = c.V[top].copy()
    if some_backwards:
        c.F[::3] = [q[::-1] for q in c.F[::3]]
    out = lambda V, F: lines.smoothed(V, land._wound(F))[0]
    V, F = c.save(tmp_path / "cage.ply"); k = np.linalg.norm(V - goal, axis=1).argmin(); assert goal[2] - out(V, F)[k][2] > 0.003
    c.land([top]); V, F = c.save(tmp_path / "cage.ply"); P = out(V, F)
    assert np.linalg.norm(P[k] - goal) < 5e-4 and max(c.landed.values()) < 0.5 and c.notes == [] and np.array_equal(c.V[top], goal)
    c.land(top); W, _ = c.save(tmp_path / "cage.ply"); assert np.array_equal(V, W)         # asked and saved again: moved out once, not twice


def test_land_allows_for_the_levels_the_cage_is_pressed_with(tmp_path):
    """a cage as fine as the pressed mesh is to be is smoothed once, not twice: landed for twice, the rim came out proud of its line"""
    c = Cage(None); ids = _cube(c); top = ids[2, 2, 4]; c.put(top, [0, 0, 0.055]); c.pin(list(ids.values())); c.land(top); V = {}
    for c.levels in (0, 1, 2):
        V[c.levels], F = c.save(tmp_path / "cage.ply"); P = lines.smoothed(V[c.levels], land._wound(F), c.levels + 1)[0]
        assert np.linalg.norm(P - c.V[top], axis=1).min() < 5e-4 and max(c.landed.values()) < 0.5
    assert V[0][:, 2].max() < V[1][:, 2].max() - 5e-4


@pytest.mark.parametrize("some_backwards", [False, True])
def test_land_counts_what_the_press_does_to_the_skin_beside(tmp_path, some_backwards):
    """a ridge drawn 1 cm off a flat side, its neighbours free and drawn off the skin: they are pressed onto it first"""
    s = solid(lambda x, y, z: block(x, y, z, (0, 0, 0), (0.05, 0.05, 0.05), 0.004), np.full(3, -0.06), (0.06,) * 3)
    c = Cage(s); ids = _cube(c, 6); row = [ids[i, 3, 6] for i in range(1, 6)]
    for i in range(1, 6):
        for j in range(1, 6):
            c.V[ids[i, j, 6]][2] += 0.01 if j == 3 else 0.006
    if some_backwards:                                                  # every other square: round each corner their normals cancel out
        c.F = [q[::-1] if (k // 6 + k % 6) % 2 else q for k, q in enumerate(c.F)]
    c.pin(row); c.land(row); goal = np.array([c.V[i] for i in row]); V, F = c.save(tmp_path / "cage.ply"); free = np.ones(len(V)); at = [sorted(ids.values()).index(i) for i in row]
    free[at] = 0; P, G, _ = land.pressed(V, land._wound(F), free, s.m); P = lines.smoothed(P, G, 1)[0]
    assert np.linalg.norm(P[at] - goal, axis=1).max() < 0.001 and c.notes == []


def test_land_tells_what_it_cannot_reach_and_refuses_a_free_vertex(tmp_path):
    c = Cage(None); ids = _cube(c, 2); top = ids[1, 1, 2]
    with pytest.raises(ValueError, match="isn't pinned"):
        c.land(top)
    c.put(top, [0, 0, 0.25]); c.pin(list(ids.values())); c.land(top); c.save(tmp_path / "cage.ply")        # a spike: needs far more than FAR
    note, = c.notes; assert "land: 1 of 1 vertices" in note and max(c.landed.values()) > 5


def test_a_vertex_between_two_takes_their_groups():
    """a smooth group: its share. head_only: only between two that are in it. A designed group: not at all, unless what is drawn is part of it"""
    from types import SimpleNamespace
    from hifipushie.artretopo_loops import _hand_on
    c = SimpleNamespace(groups={"jaw": {0: 1.0}, "head_only": {0, 1}, "lid": {0, 1}})
    _hand_on(c, 5, [(0, 0.25), (1, 0.75)]); _hand_on(c, 6, [(1, 0.5), (2, 0.5)]); _hand_on(c, 7, [(0, 0.5), (1, 0.5)], designed=True)
    _hand_on(c, 8, [(1, 0.5), (2, 0.5)], designed=True)
    assert c.groups["jaw"] == {0: 1.0, 5: 0.25, 7: 0.5} and set(c.groups["head_only"]) == {0, 1, 5, 7} and set(c.groups["lid"]) == {0, 1, 7}
