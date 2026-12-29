"""The upper lid's fold in GNM's parameters (gnm_fold)."""
import numpy as np
import pytest

from hifipushie import gnm_controls as gcm
from hifipushie import gnm_fold_design

pytestmark = pytest.mark.skipif(not gcm.DATA.exists(), reason="gnm_controls.npz not built")


def test_crisp_fold_at_a_chosen_height():
    r = gnm_fold_design.fold(np.zeros(170), crease=4.7)
    a = r["after"]
    assert a["turn_mean"] > 40 and 3.3 < a["h_mean"] < 5.2            # the population's largest at >= 4 mm is ~36 deg
    assert a["hang_max"] < 0.1                                        # no overhang survives the hold
    assert r["dc"] < 18 and r["held_rms"] < 0.7
