"""Skin: a description drives its layers, and a stack keeps the lid shade. `uv run python tests/test_skin.py` (no Blender,
no asset packs: a hand-made skeleton stands in for a base body's joints and landmarks; other tests import head_spec)."""

from unittest import mock

import numpy as np

from hifipushie import paint, skin_measure
from hifipushie import skin_marks_pores
from hifipushie import skin_build, skin_params

LM = {"lm_nose_bridge": [0, -0.156, 1.644], "lm_nose_tip": [0, -0.185, 1.591], "lm_nose_base": [0, -0.172, 1.572],
      "lm_chin": [0, -0.158, 1.493], "lm_lip_upper": [0, -0.178, 1.553], "lm_lip_lower": [0, -0.176, 1.533],
      "lm_lip_seam": [0, -0.175, 1.543], "lm_lip_inner_upper": [0, -0.175, 1.543], "lm_lip_inner_lower": [0, -0.175, 1.543],
      "lm_brow_inner.L": [0.014, -0.158, 1.659], "lm_brow_mid.L": [0.046, -0.154, 1.67], "lm_brow_outer.L": [0.08, -0.128, 1.655],
      "lm_eye_inner.L": [0.026, -0.145, 1.633], "lm_eye_outer.L": [0.062, -0.136, 1.636], "lm_lid_upper.L": [0.045, -0.148, 1.644],
      "lm_lid_lower.L": [0.045, -0.146, 1.632], "lm_nostril.L": [0.024, -0.16, 1.572], "lm_mouth_corner.L": [0.036, -0.155, 1.539],
      "lm_lip_peak.L": [0.014, -0.175, 1.553], "lm_lip_upper_side.L": [0.026, -0.167, 1.545],
      "lm_lip_lower_side.L": [0.026, -0.162, 1.535], "lm_lip_lower_mid.L": [0.016, -0.171, 1.533],
      "lm_lip_inner_upper.L": [0.018, -0.169, 1.542], "lm_lip_inner_lower.L": [0.018, -0.169, 1.543],
      "eye_front.L": [0.043, -0.148, 1.64], "eye.L": [0.043, -0.136, 1.64], "head": [0, -0.045, 1.654], "neck": [0, -0.011, 1.5],
      **{f"lm_jaw_{k}.L": [0.106 - 0.012 * k, -0.05 - 0.014 * k, 1.615 - 0.018 * k] for k in range(8)}}


# the pore map is an image no assertion here reads: 56 CPU s to build when the cache is cold
no_pore_map = mock.patch.object(skin_marks_pores, "base_map", lambda *a: ("pores.png", {}, {}))


def head_spec(**sk) -> dict:
    return {"symmetry": True, "joints": {k: {"pos": v, "r": 0.06 if k in ("head", "neck") else 0.005} for k, v in LM.items()},
            "bones": {}, "blobs": {"skull": {"at": "head", "size": [0.09, 0.115, 0.125]},
                               "eye.L": {"at": "eye.L", "size": [0.012, 0.012, 0.012]}}, "skin": sk}


@no_pore_map
def test_description_drives_layers():
    def col(spec, name):
        return np.array(paint.layers(spec)[name]["color"])
    light, dark = head_spec(tone={"fitzpatrick": 1}), head_spec(tone={"fitzpatrick": 6})
    assert col(light, "skin:lips_lower").sum() > col(dark, "skin:lips_lower").sum()
    for s in (light, dark):  # lips and cheeks are redder than the base on any tone
        base = skin_measure.lab(np.array([[skin_params.part_base(s)[1]["color"]]]))[0, 0]
        for n in ("skin:lips_lower", "skin:midface_red"):
            assert skin_measure.lab(np.array([[col(s, n)]]))[0, 0, 1] > base[1], n
    flat = paint.layers(head_spec(tone={"fitzpatrick": 2}, variation=0, detail=0))
    assert "skin:midface_red" not in flat and "skin:micro_pores" not in flat and "skin:lips_lower" in flat
    b = skin_params.part_base(head_spec(tone={"fitzpatrick": 2}, oil=1.0))[1]
    assert b["subsurface"] > 0 and b["coat"] > skin_params.part_base(head_spec(tone={"fitzpatrick": 2}, oil=0.0))[1]["coat"]
    assert skin_params.part_base(head_spec(age=80))[1]["roughness"] > skin_params.part_base(head_spec(age=25))[1]["roughness"]


@no_pore_map
def test_lid_shade_survives_a_stack():
    """A measured stack drops our colour zones (they painted over its base), but lid_shade (off unless asked, the lid's
    measured lever) stays: dropping it made every stacked head's lid_shade a silent no-op (r5, 2026-10-16)."""
    st = {"box": [0.56, 0.65, 1.0, 0.99], "base": [0.86, 0.76, 0.66], "coverage": "c" * 16,
          "layers": [{"name": "pigment", "image": "a" * 16, "opacity": 0.8}]}
    L = skin_build.layers(head_spec(tone={"fitzpatrick": 2}, stack=st, zones={"lid_shade": 0.6, "under_eye": 1.2}))
    assert "skin:lid_shade" in L and "skin:stack_pigment" in L
    assert "skin:under_eye" not in L and "skin:midface_red" not in L
    ks = list(L)   # ... and lies OVER the stack (laid first, stack_base's normal mix at opacity 1 covered it: r6 moved nothing)
    assert ks.index("skin:lid_shade") > max(i for i, k in enumerate(ks) if k.startswith("skin:stack_"))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
