"""The hair READER (hair_read.py; the hair_from_reference tool): a part is found on a synthetic picture, and the START it
sets is a valid groom. No Blender, no face-parsing nets. `uv run pytest tests/test_hair_read.py`."""

import numpy as np

from hifipushie import hair_read as hr
from hifipushie import hair_read_measures, hair_read_start
from hifipushie import hair_spec


def test_parting_found_where_strands_flip_and_scalp_shows():
    from PIL import Image
    n, mm = 500, 0.2
    y, x = np.mgrid[:n, :n].astype(float)
    xc = 250.0
    left = np.sin((x + y) * 0.9)    # strands along "/" ... (stripes run along x + y = const)
    right = np.sin((x - y) * 0.9)   # ... and "\"
    L = np.where(x < xc, left, right) * 40 + 90
    solid = np.ones((n, n), bool)
    a_skin = np.ones((n, n))
    a_skin[:, int(xc) - 3:int(xc) + 3] = 0.0  # a thin line of scalp along the part
    L[:, int(xc) - 3:int(xc) + 3] = 180
    img = Image.fromarray(np.stack([L] * 3, -1).clip(0, 255).astype(np.uint8))
    p = hair_read_measures.parting(img, solid, a_skin, mm, top_px=0, hairline_px=n - 1, c=np.array([xc, 450.0]))
    assert p["seen"], p
    assert abs(p["x_px"] - xc) < 25
    # strands leaning one way everywhere, no scalp line: no part
    img2 = Image.fromarray(np.stack([left * 40 + 90] * 3, -1).clip(0, 255).astype(np.uint8))
    p2 = hair_read_measures.parting(img2, solid, np.ones((n, n)), mm, top_px=0, hairline_px=n - 1, c=np.array([xc, 450.0]))
    assert not p2["seen"], p2


def _fake_read():
    s = {"standoff": {"front": 13.0, "top": 12.0, "crown": 11.0, "sides": 10.0, "back": 12.0, "nape": 3.0},
         "halo": {}, "halo_all": 0.07, "rough_mm": 0.5, "wisps_per_10cm": 1.7,
         "hairline": [[2.5, 1.741, 34.0, 50], [27.5, 1.748, 42.0, 40], [42.5, 1.744, 39.0, 30], [57.5, 1.71, 13.0, 30]],
         "hairline_softness_mm": {"front": 3.5}, "baby_per_cm": 2.0,
         "parting": {"seen": False, "sweep": 0.2, "x_m": 0.005},
         "colour": {"bands": {"variation": {"strand_sd": 6.8}}, "light_share": 0.45, "seen": "#635b55", "grey": "#7d7773",
                    "dark_L": 35.0},
         "colour_view": 0, "light_share_by_region": {"front": 0.23, "top": 0.2, "sides": 0.59, "back": 0.43, "crown": 0.56}}
    return {"summary": s, "views": [], "authority": 0}


def test_start_is_a_valid_short_cut_groom():
    st = hair_read_start.start(_fake_read(), {})
    h = st["hair"]
    assert st["short"]
    spec = {"hair": {"style": h["style"], "groom": h["groom"], "strands": h["strands"], "look": h["look"]}}
    hair_spec.validate(spec)  # every key known
    g = h["groom"]
    assert g["parting"] == {"side": "none"}  # not seen: no part invented
    assert g["hairline"]["front_points"][0][0] == 2.5
    assert abs(g["loose"]["lift"]["top"] - (0.012 - hr.LIFT_SPREAD)) < 1e-6  # (loose hair: lift, not volume)
    assert "volume" not in g
    ln = g["loose"]["length"]
    assert ln["top"] > 2 * ln["sides"] and ln["nape"] < ln["back"]  # longer on top, a taper to the nape
    assert g["loose"]["thickness"] <= 0.003  # thin laid locks: thick ones sink into the skin and crumple
    assert h["look"]["grey_amount"] == 0.2 and g["grey"]["sides"] > 0.4
    assert "crown" not in g["grey"]
    keys = [k for k, _, _ in st["rows"]]
    assert "groom.loose.length" in keys
    why = dict((k, w) for k, _, w in st["rows"])
    assert "INFERRED" in why["groom.loose.length"] and "MEASURED" in why["look.seen"] and "view 0" in why["look.seen"]
