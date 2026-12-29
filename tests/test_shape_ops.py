"""Shape is an op, not a hack; a kind's defaults are makeable (C240; trials.md lessons 6 and 7).

Blind trial agents lost 7 rounds to a shirttail they couldn't make (Simon's hemStyle crashed the seams) and 4 to a
dropped shoulder hand-built from reshapes (an armhole ear, S-waves, a gate that refused a real drop). These are the
general ops (hem_shape, drop_shoulder) on any drafted piece set, the design table following a draft's own style
option (Simon hemStyle), and every kind's defaults drafted on the average body."""


import numpy as np
import pytest

from hifipushie import pattern, pattern_draft as pd, pattern_styles as ps

from test_pattern_draft import MM


def _bad(D, before=()):
    return [t for ok, t in pd.consistency(D) if not ok and t not in before]


def _hem(D, en):
    out = []
    for spec in D["edges"][en]:
        pn, arc = spec.split(":", 1)
        out.append(D["pieces"][pn]["P"][pattern.arc_indices(D["pieces"][pn], arc)])
    return out


def _pt(D, piece, name):
    pc = D["pieces"][piece]
    return pc["P"][pc["names"][name]]


def test_hem_shape_on_any_block_keeps_every_seam_matched():
    """A shirttail on a knit block: the side point 60 mm up its side seam on front and back alike, the centre where
    it was, level for the middle 40 %, square at centre and side; a high-low curved hem on a bodice; a shirttail on a
    darted bodice and across a princess panel seam; a skirt. Every seam that was matched stays matched."""
    assert "hem_shape" in pd.OPS
    D = pd.start("knit", MM, {"length": {"to": "hips"}})
    y_side, y_c = _pt(D, "front", "hem")[1], _pt(D, "front", "cfHem")[1]
    pd.apply(D, [{"op": "hem_shape"}])
    assert not _bad(D)
    for w, c in (("front", "cfHem"), ("back", "cbHem")):
        assert abs(_pt(D, w, "hem")[1] - (y_side + 0.06)) < 0.002 and abs(_pt(D, w, c)[1] - y_c) < 1e-6
        H = _hem(D, f"hem_{w}")[0]  # side -> centre
        assert abs(H[1, 1] - H[0, 1]) < 0.15 * np.linalg.norm(H[1] - H[0])  # square to the (vertical) side seam
        assert abs(H[-1, 1] - H[-2, 1]) < 0.02 * np.linalg.norm(H[-1] - H[-2])  # square to the centre fold
        assert np.all(np.abs(H[H[:, 0] < 0.4 * H[0, 0], 1] - y_c) < 1e-3)  # the middle 40 % level
    assert D["meta"]["hem_shape"]["shape"] == "shirttail"
    # high-low: the back 60 mm longer at the centre, the side shared
    D = pd.start("bodice", MM)
    yc = _pt(D, "back", "cbHem")[1]
    pd.apply(D, [{"op": "hem_shape", "shape": "curved", "rise": 0.02, "back_drop": 0.06}])
    assert not _bad(D) and abs(_pt(D, "back", "cbHem")[1] - (yc - 0.06)) < 1e-6
    assert abs(_pt(D, "front", "hem")[1] - _pt(D, "back", "hem")[1]) < 1e-6
    for opts, ops in (({"fitted": True, "darts": True}, []),
                      (None, [{"op": "style_line", "piece": "front", "name": "princessF", "from": {"edge": "hps>shoulder", "t": 0.5},
                               "to": {"edge": "hem>cfHem", "t": 0.45}, "via": ["bust"], "names": ["front", "side_front"]}])):
        D = pd.start("bodice", MM, opts)
        pd.apply(D, ops + [{"op": "hem_shape", "shape": "shirttail", "rise": 0.07, "front_drop": 0.02}])
        assert not _bad(D), _bad(D)
    D = pd.start("skirt", MM)
    pre = [t for ok, t in pd.consistency(D) if not ok]  # (the skirt block's own dart legs differ 2 mm: not this op's)
    pd.apply(D, [{"op": "hem_shape", "shape": "curved", "back_drop": 0.1}])
    assert not _bad(D, pre)


def test_hem_shape_refuses_what_it_cant_do():
    D = pd.start("knit", MM, {"length": {"to": "hips"}})
    for op, word in (({"op": "hem_shape", "shape": "tulip"}, "shirttail"), ({"op": "hem_shape", "rize": 0.05}, "unknown key"),
                     ({"op": "hem_shape", "edges": ["hem_sleeve"]}, "no edge"),
                     ({"op": "hem_shape", "rise": 0.2}, "passes the point")):
        with pytest.raises(pd.DraftError, match=word):
            pd.apply(pd.start("knit", MM, {"length": {"to": "hips"}}), [op])
    assert D["pieces"]  # (a refused op saves nothing: each try above drafted its own)


def _one_bend(D, which):
    return ps._one_bend(_hem_like(D, f"armhole_{which}"))


def _hem_like(D, en):
    return np.concatenate(_hem(D, en))
