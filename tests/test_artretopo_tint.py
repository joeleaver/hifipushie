"""Which colour skin takes that the sculpt never shows: a lid under a brow, the mouth's inside. Made-up shapes."""
import json

import numpy as np
import pytest

from hifipushie import artretopo_tint as tint
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_land import _normals
from hifipushie.artretopo_mesh import Mesh
from hifipushie.artretopo_sculpt import Sculpt
from test_artretopo_mouth_lids import HEAD, _ball, _head, _mouth, _out

NONE = [np.nan] * 3
DARK, PALE, ORANGE = [0.05, 0.02, 0.02], [0.9, 0.8, 0.6], [0.9, 0.4, 0.05]


def _patch(rows=6, cols=10):
    """a lid as a flat patch: row 0 is its front edge, the last its root; x along the edge"""
    return np.array([[x * 0.01, 0, z * 0.01] for z in range(rows) for x in range(cols)])


def test_a_lid_under_a_brow_takes_the_brow_above_it():
    """its one peeping corner is pale; over the rest the brow is dark on one side and orange on the other; nothing lies over its edge"""
    P = _patch(); own = np.full((60, 3), np.nan); own[0] = PALE
    above = np.array([NONE if z == 0 else (DARK if x < 0.045 else ORANGE) for x, _, z in P])
    got = tint.lid(P, np.ones(60, bool), own, above)
    assert np.allclose(got, [DARK if x < 0.045 else ORANGE for x, _, z in P])


RED, WHITE = (0.4, 0.02, 0.02), (0.9, 0.9, 0.9)


@pytest.mark.parametrize("low", (False, True))
@pytest.mark.parametrize("axis", (None, (0.9, -0.436, 0.0), (0.94, 0.0, 0.342)), ids=["level", "outward", "aslant"])
def test_a_hidden_lid_takes_the_colour_at_the_brows_edge(axis, low):
    """a brow from 20 degrees round the hinge on, red as far as 35 and white from there, with a nick of 2 degrees in the red: every point of the lid under it is red"""
    frame = h, f, up = tint.across([0.3, -1, 0], axis); s = -1 if low else 1; at = lambda x, a: x * h + np.cos(np.radians(a)) * f + s * np.sin(np.radians(a)) * up

    def over(w):
        a = s * np.degrees(np.arctan2(w @ up, w @ f)); return None if a < 20 or 31.5 < a < 33.5 else RED if a < 35 else WHITE
    for x in (-0.6, 0.0, 0.6):
        assert [tint.under_edge(at(x, a), frame, over, s * 23, low) for a in (23, 34, 60, 110)] == [RED] * 4
        assert tint.under_edge(at(x, 5), frame, over, s * 23, low) is None                                  # bare: nothing over it
    chin = lambda w: None if s * tint.turned(w, frame) < -40 else WHITE
    assert tint.under_edge(at(0, 60), frame, chin, s * 23, low) is None                                  # beside the eye: the skin's next edge is no brow's
    assert tint.under_edge(at(0, 60), frame, lambda w: WHITE, s * 23, low) is None                              # skin all round: no edge
    assert tint.under_edge(at(0, 60), frame, lambda w: over(w) and (np.nan,) * 3, s * 23, low) is None          # the other half of the face


def test_a_lid_that_shows_goes_on_with_what_shows_of_it():
    P = _patch(); own = np.array([DARK if z < 0.015 else NONE for *_, z in P]); above = np.tile(PALE, (60, 1))
    assert np.allclose(tint.lid(P, np.ones(60, bool), own, above), DARK)


def test_a_hidden_lid_with_nothing_over_it_still_gets_a_colour():
    P = _patch(); own = np.full((60, 3), np.nan); own[3] = DARK
    assert np.allclose(tint.lid(P, np.ones(60, bool), own, np.full((60, 3), np.nan)), DARK)
    assert np.isnan(tint.lid(P, np.ones(60, bool), np.full((60, 3), np.nan), np.full((60, 3), np.nan))).all()


def test_the_mouth_is_dark_from_behind_the_lips_on():
    """a bag as a chain: support, lip, roll, two rings, the back; beside it a drawn eye pocket that no edge joins to it"""
    depth = [0, 0.0005, 0.003, 0.018, 0.04, 0.045, 0.03]; edges = [(k, k + 1) for k in range(5)]
    got = tint.mouth({5: 1.0, 0: 0.0}, {1, 2, 3, 4, 5, 6}, edges, depth, lambda i: False)[0]
    assert got[3] == got[4] == got[5] == 1 and 0.3 < got[2] < 0.7 and not {0, 1, 6} & set(got)
    assert 3 not in tint.mouth({5: 1.0}, {1, 2, 5}, edges, depth, lambda i: False)[0]          # skin the press moved is the sculpt's, not the bag's


def _shut(tmp_path, back):
    """a head with shut lips, all of it drawn and 10 mm off its sculpt, so that only sight tells the bag from the skin round the lips.
    back: the vertices of the bag that are dark to begin with. Returns ({vertex: how dark}, points, normals, the mesh, the vertices round the mouth)"""
    c = Cage(_head("smile")); _mouth(c, "smile"); Q, H, at, _ = _out(c, tmp_path); H = H if (_normals(Q, H) * Q).sum(1).mean() > 0 else H[:, ::-1]
    m = Mesh(Q, np.vstack([H[:, [0, 1, 2]], H[:, [0, 2, 3]]]), weld=False); N = _normals(Q, H); E = {tuple(sorted(e)) for q in H.tolist() for e in zip(q, q[1:] + q[:1])}
    near = np.flatnonzero(np.linalg.norm(Q - np.mean([Q[at[i]] for i in c.groups["mouth_inside"]], 0), axis=1) < 0.075)
    seen = lambda i: tint.sight(Q[i], N[i], lambda o, d: len(m.rays(o, d)) > 0)
    return tint.mouth({at[i]: 1.0 for i in back(c)}, set(near.tolist()), E, np.full(len(Q), 0.01), seen)[0], Q, N, m, near


def test_no_skin_outside_shut_lips_goes_dark(tmp_path, monkeypatch):
    """drawn lips stand several mm off the sculpt, as the bag does: by distance alone the dark ran out over the whole face"""
    monkeypatch.setattr(tint, "RAYS", 24)                     # numpy's rays are slow, and these lips have no slit
    got, Q, N, m, near = _shut(tmp_path, lambda c: c.groups["mouth_inside"]); r = np.linalg.norm(Q, axis=1)
    deep = [i for i in near if r[i] < HEAD - 0.006]; assert len(deep) > 50 and set(deep) <= set(got)          # the whole bag
    front = [np.array([np.sin(y) * np.cos(p), -np.cos(y) * np.cos(p), np.sin(p)]) for y in (-0.6, 0, 0.6) for p in (-0.35, 0, 0.35)]
    shows = lambda i: any(N[i] @ d > 0.1 and not len(m.rays(Q[i] + 1e-4 * N[i], d)) for d in front)
    assert sum(shows(i) for i in near[::5]) > 20 and not [i for i in got if shows(i)]                             # and nothing that shows


def test_sight_finds_one_narrow_way_out():
    up = [0, 0, 1.0]; assert tint.sight([0, 0, 0], up, lambda o, d: False) and not tint.sight([0, 0, 0], up, lambda o, d: True)
    assert not tint.sight([0, 0, 0], up, lambda o, d: d[2] > 0)                      # what is behind the skin doesn't count
    assert tint.sight([0, 0, 0], up, lambda o, d: d[0] < 0.97)                       # a hole 28 degrees across


def test_an_open_mouths_bag_is_dark_where_the_cage_says_it_is_one():
    """lips 6 mm apart: the bag's walls show between them, and none of them went dark; nor where the sculpt is hollow behind the lips and the walls
    lie on its skin. Without the cage's word lips and walls look alike, and that is said"""
    chain = [0, 0.0005, 0.003, 0.018, 0.04, 0.045]; edges = [(k, k + 1) for k in range(5)]; drawn = {1, 2, 3, 4, 5}; at = np.c_[np.zeros(6), chain, np.zeros(6)]
    bag = tint.behind(at, [1], [2, 3, 4, 5]); assert np.allclose(bag[3], 0.0175)
    for depth, shows in ((chain, {0, 1, 2, 3, 4}), ([0, 0.0005, 0.0008, 0.0009, 0.0005, 0.02], {0, 1})):
        got, kept = tint.mouth({5: 1.0}, drawn, edges, depth, lambda i: i in shows, bag); assert got[3] == got[4] == 1 and 0.2 < got[2] < 0.6 and not {0, 1} & set(got) and not kept
    got, kept = tint.mouth({5: 1.0}, drawn, edges, chain, lambda i: i < 5); assert set(got) == {5} and kept == [4]
    assert "show from outside" in tint.notes(kept, at)[0] and "c.bag" in tint.notes(kept, at)[0]
    assert tint.notes(tint.mouth({5: 1.0}, drawn, edges, chain, lambda i: i < 2)[1], at) == []           # shut: nothing to say


def test_shut_lips_over_a_solid_sculpt_are_painted_as_before():
    chain = [0, 0.0005, 0.003, 0.018, 0.04, 0.045]; edges = [(k, k + 1) for k in range(5)]; depth = [0, 0.0005, 0.002, 0.004, 0.02, 0.02]; at = np.c_[np.zeros(6), chain, np.zeros(6)]
    ask = lambda *bag: tint.mouth({5: 1.0}, {1, 2, 3, 4, 5}, edges, depth, lambda i: i < 2, *bag)[0]
    assert ask() == ask(tint.behind(at, [1], [2, 3, 4, 5])) and ask()[3] < 1


def test_the_lips_own_skin_is_their_line_and_what_is_drawn_outside_it():
    """a row of skin: 0 1 the sculpt's, 2 3 drawn, 4 the line, 5 6 the bag behind it, and 8 drawn too, beside an eye"""
    row = [(i, i + 1) for i in range(8)]; assert tint.lips({2, 3, 4, 5, 6, 8}, row, [4], [5, 6]) == {2, 3, 4}
    assert tint.lips({2, 3}, row, [], []) == set()


def test_a_nostrils_bag_says_nothing_about_the_mouth():
    """only the bag the group mouth_inside lies in is the mouth's: a nostril's that shows must not have the mouth painted as an open one"""
    edges = [(k, k + 1) for k in range(5)] + [(6, 7)]; depth = [0, 0.0005, 0.002, 0.004, 0.02, 0.02, 0.0, 0.02]
    ask = lambda bag: tint.mouth({5: 1.0}, {1, 2, 3, 4, 5, 7}, edges, depth, lambda i: i in (0, 1, 7), bag); far = {2: 0.0025, 3: 0.0175, 4: 0.04, 5: 0.045}
    assert ask({**far, 7: 0.02}) == ask(far) and ask({7: 0.02}) == ask({}) and 7 not in ask({**far, 7: 0.02})[0]


def test_the_cage_says_which_vertices_are_the_bag(tmp_path):
    """by each call that makes one; an opening's own loop is never bag, and a cage without one leaves no word of an older one"""
    s = Sculpt(_ball(HEAD, n=60)); x = np.linspace(-0.05, 0.05, 21); line = np.array([[a, -np.sqrt(HEAD ** 2 - a * a - 0.0009), -0.03] for a in x])
    c = Cage(s); L = c.lips(line); c.save(tmp_path / "cage.ply"); told = json.loads((tmp_path / "cage_bag.json").read_text())
    at = {i: n for n, i in enumerate(sorted({i for q in c.F for i in q}))}
    assert told["lips"] == sorted(at[i] for i in L["mouth"]) and {at[i] for i in c.groups["mouth_inside"]} <= set(told["bag"])
    assert {at[i] for i in c.pinned} == set(told["bag"]) | set(told["lips"])                       # all but the loop round the lips
    c = Cage(s); hole = [c.add(p) for p in line[::4]] + [c.add(p + [0, 0, 0.01]) for p in line[-5:0:-4]]; rings, cap = c.bag(hole); c.save(tmp_path / "cage.ply")
    told = json.loads((tmp_path / "cage_bag.json").read_text()); assert len(told["lips"]) == len(hole) and len(told["bag"]) == len({i for r in rings for i in r} | set(cap.values()))
    c = Cage(s); c.F.append([c.add(p) for p in ([0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0])]); c.save(tmp_path / "cage.ply"); assert not (tmp_path / "cage_bag.json").exists()
