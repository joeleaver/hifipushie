"""faceatlas: a held attribute stays when a face slider moves as a whole-model direction."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from hifipushie import assets, base, faceatlas  # noqa: E402


def _ok():
    try:
        assets.path("gnm", base.GNM)
        return faceatlas.TABLE.exists()
    except Exception:
        return False


def _attrs(dc):
    return faceatlas.attributes(*faceatlas.head(dc))


def test_hold_keeps_the_named_attribute():
    """eye_setback +1 sd with brow_ridge held: the eyes go back, the brow ridge stays (Tess); free, the brow comes
    with it (r ~ 0.85 in GNM's faces)."""
    if not _ok():
        return
    t = faceatlas.table()
    sd = lambda a: float(t["sd"][t["index"][a]])  # noqa: E731
    a0 = _attrs(np.zeros(faceatlas.K))
    free = _attrs(faceatlas.direction({"eye_setback": sd("eye_setback")}))
    held = _attrs(faceatlas.direction({"eye_setback": sd("eye_setback")}, hold=("brow_ridge",)))
    assert abs((held["eye_setback"] - a0["eye_setback"]) / sd("eye_setback") - 1) < 0.15
    assert abs(held["brow_ridge"] - a0["brow_ridge"]) / sd("brow_ridge") < 0.1
    assert (free["brow_ridge"] - a0["brow_ridge"]) / sd("brow_ridge") > 0.5
