"""GNM's control atlas (gnm_controls), its sampler decoders (gnm_sampler) and the block-in's sculpt move."""
import numpy as np
import pytest

from hifipushie import gnm_controls as gcm
from hifipushie import gnm_controls_sculpt, gnm_controls_table

pytestmark = pytest.mark.skipif(not gcm.DATA.exists(), reason="gnm_controls.npz not built")


def test_zones_named_and_symmetric():
    Z = gcm.zones()
    assert set(Z) == set(gcm.ZONES)
    T = gcm.gnm()["T"]
    for k in ("alar_crease", "bridge_walls", "jowls", "nasolabial", "lid_fold", "vermilion_border_upper"):
        idx = Z[k]
        assert len(idx) >= 6, k
        x = T[idx, 0]
        assert (x > 0.002).sum() > 0 and (x < -0.002).sum() > 0, f"{k} has both sides"


def test_query_finds_the_feature():
    assert gnm_controls_table.match_zones("alar crease") == ["alar_crease"]
    assert set(gnm_controls_table.match_zones("lip border")) == {"vermilion_border_upper", "vermilion_border_lower"}
    r = gnm_controls_table.query("jowl", top=5)
    assert r["zones"] == ["jowls"] and len(r["rows"]) == 5
    assert all(row["family"] in gcm.SHAPE_FAMILIES for row in r["rows"])
    d = gnm_controls_table.describe("bridge_height")
    assert d["macros"]["bridge_height"] == pytest.approx(1.0, abs=0.05)   # a block-in macro moves its own measure 1 sd
    assert "sheet" in d and d["sheet"].startswith("gnm_atlas/")


def test_sculpt_holds_the_macros_and_moves_the_zone():
    sc = gnm_controls_sculpt.sculpt("bridge_walls", hold_zones=("dorsum",))
    dc = sc["dc"]
    assert gnm_controls_sculpt.zone_row("bridge_walls") @ dc == pytest.approx(1.0, abs=1e-6)
    assert gnm_controls_sculpt.zone_row("dorsum") @ dc == pytest.approx(0.0, abs=1e-6)
    MJ = gnm_controls_sculpt._macro_jac()
    assert np.abs(MJ @ dc).max() < 1e-6          # every macro held
    assert 1.0 < sc["cost"] < 6.0
    from hifipushie import blockin as bi
    assert np.allclose(bi.direction("sculpt:bridge_walls|hold=dorsum"), dc)
    assert np.allclose(bi.direction("gnm:head_007")[7], 1.0)
