"""Tailored-jacket principles (docs/notes/tailoring_principles.md; pattern_jacket): the rules are RELATIONS that hold at
any size, and a span counts a vertex lying exactly on its level."""
from __future__ import annotations

import pytest

from hifipushie import pattern_jacket as pj

# a generic man's tape (mm; rounded, no person's): graded below to a smaller and a larger man
TAPE = {"ankle": 225, "biceps": 315, "calf": 380, "chest": 970, "chestDepth": 235, "heel": 340, "height": 1770,
        "highBust": 970, "hips": 945, "hpsToArmpitBack": 258, "hpsToBust": 250, "hpsToSeatBack": 710,
        "hpsToSeatFront": 680, "hpsToWaistBack": 515, "inseam": 870, "knee": 355, "napeToWaistBack": 490, "neck": 450,
        "neckHeight": 35, "seat": 960, "shoulderSlope": 11, "shoulderToElbow": 290, "shoulderToShoulder": 480,
        "shoulderToWrist": 555, "upperLeg": 540, "waist": 790, "waistDepth": 200, "waistToArmpit": 237,
        "waistToFloor": 1115, "waistToHips": 152, "waistToKnee": 578, "waistToSeat": 207, "waistToUpperLeg": 245,
        "wrist": 145}
GIRTH = {"neck", "chest", "waist", "hips", "seat", "biceps", "wrist", "highBust", "upperLeg", "knee", "calf", "ankle",
         "heel", "chestDepth", "waistDepth"}


def grade(g, w, l):
    return {k: (v if k == "shoulderSlope" else v * w if k == "waist" else v * g if k in GIRTH
                else v * (g + l) / 2 if k == "shoulderToShoulder" else v * l) for k, v in TAPE.items()}


BODIES = {"small": grade(0.90, 0.92, 0.95), "medium": dict(TAPE), "large": grade(1.16, 1.27, 1.03)}


# ---------------------------------------------------------------- the rules are relations
def test_rules_scale_with_the_body():
    a, b = pj.rules(BODIES["small"]), pj.rules(BODIES["large"])
    for k in ("back_neck_rise",):  # proportional to the neck girth
        assert a[k]["value"] / b[k]["value"] == pytest.approx(BODIES["small"]["neck"] / BODIES["large"]["neck"], rel=1e-6)
    assert all(v["source"].startswith(pj.DOC) for v in a.values())
    # R16 (fit round 2): from the roll line, stand 25-30 mm at any neck, the fall 10 mm deeper (practice)
    for r_ in (a, b):
        st = r_["collar_stand_cb"]["value"] + pj.FALL_FOLD["at"]
        assert 0.025 - 1e-9 <= st <= 0.030 + 1e-9
        assert r_["collar_fall_cb"]["value"] - pj.FALL_FOLD["at"] - st == pytest.approx(0.010)
    # overlap follows the button, not the body (R12)
    assert pj.rules(BODIES["large"], 25.0)["overlap"]["value"] == pytest.approx(0.025)


def test_span_counts_a_vertex_on_the_level():
    """C150 (dress-tess s19): a contour op puts an outline vertex exactly on the waist level; the strict sign test read
    the span 0 there (Tess's coat: chest / waist / hips 0 mm)."""
    import numpy as np
    from hifipushie import pattern_jacket as pj
    sq = np.array([[0.0, 0.0], [0.2, 0.0], [0.2, -0.5], [0.0, -0.5]])
    on = np.array([[0.0, 0.0], [0.2, 0.0], [0.19, -0.25], [0.2, -0.5], [0.0, -0.5]])
    assert abs(pj._span_at(sq, -0.25) - 0.2) < 1e-9
    assert abs(pj._span_at(on, -0.25) - 0.19) < 1e-9
