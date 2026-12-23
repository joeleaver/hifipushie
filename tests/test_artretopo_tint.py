"""Which colour skin takes that the sculpt never shows: a lid under a brow, the mouth's inside. Made-up shapes."""
import numpy as np

from hifipushie import artretopo_tint as tint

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
    got = tint.mouth({5: 1.0, 0: 0.0}, {1, 2, 3, 4, 5, 6}, edges, depth)
    assert got[3] == got[4] == got[5] == 1 and 0.3 < got[2] < 0.7 and not {0, 1, 6} & set(got)
    assert 3 not in tint.mouth({5: 1.0}, {1, 2, 5}, edges, depth)          # skin the press moved is the sculpt's, not the bag's
