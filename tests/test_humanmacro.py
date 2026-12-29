"""Macro sliders as calibrated directions in GNM's identity space (humanmacro.py). Needs the gnm pack; the first call
calibrates the macros (a minute, cached in <HOME>/_cache)."""
import numpy as np

from hifipushie import assets, humanmacro as hm


def have(mh=False):
    try:
        assets.path("gnm", "gnm/shape/data/versions/v3_0/gnm_head.npz")
        if mh:
            from hifipushie import makehuman
            makehuman.body({"age": 25, "sex": 0.5})
        return True
    except Exception as err:
        print("skipped:", str(err)[:80])
        return False


def test_solve_meets_asked_macros():
    c = np.random.default_rng(4).normal(0, 0.6, hm.K)
    c1, rep = hm.solve(c, {"jaw_square": 1.5, "chin_projection": 1.0, "nose_upturn": 1.0})
    z = hm.read(c1)
    assert abs(z["jaw_square"] - 1.5) < 0.12 and abs(z["chin_projection"] - 1.0) < 0.12 and abs(z["nose_upturn"] - 1.0) < 0.12, rep["asked"]
    z0 = hm.read(c)
    moved = [abs(z[k] - z0[k]) for k in hm.NAMES if k not in ("jaw_square", "chin_projection", "nose_upturn", "chin_cleft")]
    assert np.median(moved) < 0.3, np.median(moved)
    assert hm.soundness(c1)["flipped"] == 0
    assert hm.from_identity(hm.identity_dict(c1)).round(3).tolist() == np.round(c1, 4).round(3).tolist()
