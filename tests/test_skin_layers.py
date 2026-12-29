"""skin_layers: the skin as a stack of layer maps, no Blender (`uv run python tests/test_skin_layers.py`)."""
import numpy as np

from hifipushie import skin_layers as sl
from hifipushie import skin_layers_decompose, skin_layers_stack
from hifipushie import skin_params
from hifipushie.spec import SpecError


def test_stack_layers_and_edit():
    st = {"box": [0.56, 0.65, 1.0, 0.99], "base": [0.86, 0.76, 0.66], "coverage": "c" * 16,
          "layers": [{"name": "pigment", "image": "a" * 16, "opacity": 0.8}, {"name": "redness", "image": "b" * 16, "opacity": 0.8},
                     {"name": "beard", "image": "d" * 16, "opacity": 0.8}]}
    spec = {"skin": {"tone": {"fitzpatrick": 2}, "stack": st}}
    assert skin_params.params(spec)["stack"] is st
    out = {}
    skin_layers_stack.layers(spec, st, out, "body")
    assert list(out) == ["skin:stack_base", "skin:stack_pigment", "skin:stack_redness", "skin:stack_beard"]
    assert out["skin:stack_redness"]["mix"] == "multiply" and out["skin:stack_redness"]["color"] == "image"
    assert out["skin:stack_redness"]["image"]["wrap"] == "uv"
    st2 = {**st, "fine": "f" * 16}
    out3 = {}
    skin_layers_stack.layers({"skin": {"stack": st2}}, st2, out3, "body")
    assert "skin:stack_fine0" in out3 and out3["skin:stack_fine1"]["mask"][1]["image"]["channel"] == "luma" and out3["skin:stack_fine0"]["mix"] == "multiply"   # (fine0: pore grain everywhere; fine1: the mottle, by the map)
    e = skin_layers_stack.edit(spec, "blush", "no_stubble")
    op = {l["name"]: l["opacity"] for l in e["skin"]["stack"]["layers"]}
    assert op["pigment"] == 0.8 and op["redness"] == 1.0 and op["beard"] == 0.0 and 0.7 < op["redness+"] < 0.8   # 2.2 x: a second pass
    out2 = {}
    skin_layers_stack.layers(e, e["skin"]["stack"], out2, "body")
    assert "skin:stack_beard" not in out2 and out2["skin:stack_redness"]["opacity"] == 1.0 and "skin:stack_redness+" in out2
    assert [l["name"] for l in skin_layers_stack.edit(e, "pale")["skin"]["stack"]["layers"]] == ["pigment", "redness", "beard"]   # an edit of an edit starts clean
    assert [l["opacity"] for l in spec["skin"]["stack"]["layers"]] == [0.8, 0.8, 0.8]    # the source is not touched
    # a layer's stored multiplier is exact at the default opacity
    od = np.array([[0.1, 0.2, 0.3]])
    c = skin_layers_decompose._multiplier(od)
    assert np.allclose(1 - sl.P0 + sl.P0 * c, np.exp(-od))
    try:
        skin_params.params({"skin": {"stack": {"layers": "x"}}})
        raise AssertionError("a bad stack was accepted")
    except SpecError:
        pass


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
