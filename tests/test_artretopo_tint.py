"""Which colour skin takes that the sculpt never shows: a lid under a brow, the mouth's inside. Made-up shapes."""
import numpy as np

from hifipushie import artretopo_tint as tint
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_land import _normals
from hifipushie.artretopo_mesh import Mesh
from test_artretopo_mouth_lids import HEAD, _head, _mouth, _out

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
    got = tint.mouth({5: 1.0, 0: 0.0}, {1, 2, 3, 4, 5, 6}, edges, depth, lambda i: False)
    assert got[3] == got[4] == got[5] == 1 and 0.3 < got[2] < 0.7 and not {0, 1, 6} & set(got)
    assert 3 not in tint.mouth({5: 1.0}, {1, 2, 5}, edges, depth, lambda i: False)          # skin the press moved is the sculpt's, not the bag's


def _shut(tmp_path, back):
    """a head with shut lips, all of it drawn and 10 mm off its sculpt, so that only sight tells the bag from the skin round the lips.
    back: the vertices of the bag that are dark to begin with. Returns ({vertex: how dark}, points, normals, the mesh, the vertices round the mouth)"""
    c = Cage(_head("smile")); _mouth(c, "smile"); Q, H, at, _ = _out(c, tmp_path); H = H if (_normals(Q, H) * Q).sum(1).mean() > 0 else H[:, ::-1]
    m = Mesh(Q, np.vstack([H[:, [0, 1, 2]], H[:, [0, 2, 3]]]), weld=False); N = _normals(Q, H); E = {tuple(sorted(e)) for q in H.tolist() for e in zip(q, q[1:] + q[:1])}
    near = np.flatnonzero(np.linalg.norm(Q - np.mean([Q[at[i]] for i in c.groups["mouth_inside"]], 0), axis=1) < 0.075)
    seen = lambda i: tint.sight(Q[i], N[i], lambda o, d: len(m.rays(o, d)) > 0)
    return tint.mouth({at[i]: 1.0 for i in back(c)}, set(near.tolist()), E, np.full(len(Q), 0.01), seen), Q, N, m, near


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
