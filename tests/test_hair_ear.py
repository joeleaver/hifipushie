"""The hairline finds the EAR on the head (hair.ear) and passes `ear` m over its top. No Blender.
`uv run pytest tests/test_hair_ear.py`.

hairline() used to guess the ear's top at the outer brow + 4 mm; on ten heads of three bases the real ear was
0.7 - 3.2 cm lower (tesshair6, 2026-10-12: the "shaved temple" of tied hair)."""

import numpy as np

from hifipushie import hair
from hifipushie import hair_groom, hair_head

LM = {"lm_brow_mid.L": [0.03, -0.09, 1.6], "lm_nose_base": [0.0, -0.1, 1.55], "lm_jaw_0.L": [0.075, -0.01, 1.57],
      "lm_brow_outer.L": [0.05, -0.08, 1.6], "lm_nose_bridge": [0.0, -0.095, 1.6]}


def _head(ear_top=-0.03, ear_h=0.055, lm=True):
    """A 9 cm ball with an ear 1.2 cm proud of each side: az 88..108, its top `ear_top` m from the centre's height."""
    C = np.array([0.0, 0.0, 1.6])
    sc = hair_head.Scalp(C, None, dict(LM) if lm else {})
    sc.R = np.full((len(sc.A), len(sc.E)), 0.09)
    if ear_top is not None:
        AA, EE = np.meshgrid(sc.A, sc.E, indexing="ij")
        z = 0.09 * np.sin(np.radians(EE))
        fa = np.abs(((AA + 180) % 360) - 180)
        sc.R = sc.R + 0.012 * ((fa >= 88) & (fa <= 108) & (z <= ear_top) & (z >= ear_top - ear_h))
    return sc


def _z(sc, line, az):
    return float(sc.point(float(az), float(hair_groom._line_at(line, az)), 0.0)[2] - sc.C[2])


def test_the_ear_is_found_where_it_is():
    for top in (-0.012, -0.03, -0.045):
        sc = _head(top)
        e = hair_groom.ear(sc)
        assert e is not None
        assert abs(e["top"] - sc.C[2] - top) < 0.004, (top, e["top"] - sc.C[2])
        assert 85 <= e["front"] <= 89 and 107 <= e["back"] <= 111, (e["front"], e["back"])
        assert e["top"] - e["lobe"] > 0.04
    assert hair_groom.ear(_head(None)) is None  # a ball: no ear, the old rule


def test_the_hairline_passes_just_over_the_found_ear():
    g = hair_groom._merge(hair.GROOM, {})
    for top in (-0.012, -0.03, -0.045):
        sc = _head(top)
        line = hair_groom.hairline(sc, g)
        over = [_z(sc, line, a) - top for a in (92, 98, 104)]
        assert all(0.002 < o < 0.012 for o in over), (top, over)  # default: EAR_OVER above the top, whatever its height
        assert _z(sc, hair_groom.hairline(sc, g), 262) - top < 0.012  # the right ear alike
    # the old guess stood wherever the brow was: 3 cm over a low ear
    sc = _head(-0.045)
    old = hair_groom.hairline(sc, hair_groom._merge(hair.GROOM, {"hairline": {"ear_from": "brow"}}))
    assert _z(sc, old, 98) - (-0.045) > 0.03
    sc0 = _head(None)  # no ear found: the line is the old one, whatever ear_from says
    assert np.allclose(hair_groom.hairline(sc0, g), hair_groom.hairline(sc0, hair_groom._merge(hair.GROOM, {"hairline": {"ear_from": "brow"}})))
