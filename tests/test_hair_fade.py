"""hair_fade: the short hair's edge fade painted into the head's skin (sh7 / sh8)."""
import numpy as np

from hifipushie import hair_fade as hf
from hifipushie.hair_head import Scalp

C = np.array([0.0, 0.01, 1.62])
FADE = {"edge": [[0, -20.0], [180, -20.0]], "fade_mm": [[0, 20.0], [180, 20.0]], "fa_min": 55, "seed": 3}


def _scalp(az_term=0.0):
    A = np.arange(0.0, 360.0, Scalp.STEP)
    E = np.arange(Scalp.EL[0], Scalp.EL[1] + 1e-6, Scalp.STEP)
    R = 0.09 + 0.0002 * E[None, :] + az_term * np.cos(np.radians(A))[:, None] + 0 * A[:, None]
    return Scalp(C, R, {})


def _pt(az, el, r):
    a, e = np.radians(az), np.radians(el)
    return C + r * np.array([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)])


def test_bake_into_mixes_in_linear_light():
    rgba = np.zeros((1200, 3600, 4), np.float32)
    rgba[700:760, 1750:1850] = [0.5, 0.5, 0.5, 1.0]
    fm = {"rgba": rgba, "skull": np.full((1200, 3600), 0.09), "el": [hf.EL0, hf.EL1], "C": list(C)}
    lin = np.array([[0.6, 0.4, 0.3], [0.6, 0.4, 0.3]])
    new, a = hf.bake_into(lin, np.stack([_pt(180, -28, 0.089), _pt(90, 0, 0.089)]), fm)
    assert np.allclose(new[0], 0.21404, atol=1e-4) and a[0] == 1.0  # sRGB 0.5 decoded
    assert np.allclose(new[1], lin[1]) and a[1] == 0.0


def test_density_is_half_at_the_edge_and_none_at_the_face():
    fm = hf.build(_scalp(), FADE)
    W = fm["density"].shape[1]
    row = int(round((hf.EL1 - (-20.0)) / hf.RES - 0.5))
    assert abs(float(fm["density"][row, W // 2]) - 0.5) < 0.03
    assert float(fm["density"][:, :int(40 / hf.RES)].max()) == 0.0  # 0..40 deg from the front: never painted
    assert float(fm["density"][int(10 / hf.RES), W // 2]) > 0.99  # well above the edge: full (under the cap)
    assert fm["hairs"] > 1000
