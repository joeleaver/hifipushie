"""Bodies by age (makehuman's growth): adults and the opt-out unchanged; the bust controls. Needs the makehuman pack."""
import numpy as np

from hifipushie import anthro


def test_adults_and_opt_out_unchanged():
    """From 25 years MakeHuman's bodies are what they were; "growth": false gives the old straight-line child."""
    from hifipushie import makehuman
    assert not makehuman.grows({"age": 25}) and not makehuman.grows({"age": 40}) and makehuman.grows({"age": 24.9})
    assert not makehuman.grows({"age": 7, "growth": False})
    old = makehuman.body({"age": 7, "sex": 1.0, "growth": False})
    new = makehuman.body({"age": 7, "sex": 1.0})
    assert abs(float(old["P"][:, 2].max()) - 1.055) < 0.01 and float(new["P"][:, 2].max()) > 1.17
    tall = makehuman.body({"age": 7, "sex": 1.0, "height": 1.3})
    assert abs(float(tall["P"][:, 2].max()) - 1.3) < 1e-6  # a given height wins; the shape is still a 7-year-old's
    m = anthro.measure(tall["P"], tall["J"], float(tall["P"][__import__("hifipushie").headfit.table()["lm68"][8], 2]))
    assert abs(m["heads"] / anthro.heads(7, 1.0) - 1) < 0.03


def test_bust():
    """An adult woman has a chest by default, with a control; children and men none; flattening the nipples under
    cloth leaves the breast (a wide smoothing once scooped a crater out of each: a dented ring)."""
    from hifipushie import humans, makehuman, anthro, headfit
    chin = headfit.table()["lm68"][8]

    def proj(params):
        b = makehuman.body(params)
        P = np.asarray(b["P"], float)
        return anthro.measure(P, b["J"], float(P[chin, 2]))["bust_projection"]
    w = humans.spec(30, 0.0, skin=False)["base"]["body"]
    assert 0.6 < w["bust"] <= 0.8 and w["firmness"] > 0.7 and w["nipples"] == 0.0, w
    assert 0.024 < proj(w) < 0.045, proj(w)
    bare = {k: v for k, v in w.items() if k != "nipples"}
    assert proj(w) > 0.85 * proj(bare), (proj(w), proj(bare))  # no crater
    assert proj({**w, "bust": 1.0}) > proj(w) + 0.015 and proj({**w, "bust": 0.0}) < 0.012
    assert proj({"age": 30, "sex": 0.0}) < 0.022  # MakeHuman's own average cup: small
    for age, sex in ((1, 0.0), (7, 0.0), (10, 0.0), (30, 1.0), (75, 1.0)):
        b = humans.spec(age, sex, skin=False)["base"]["body"]
        assert "bust" not in b and "firmness" not in b, (age, sex, b)
        assert proj(b) < 0.01, (age, sex, proj(b))
    assert humans.spec(16, 0.0, skin=False)["base"]["body"]["bust"] < w["bust"]
    old = humans.spec(75, 0.0, skin=False)["base"]["body"]
    assert old["firmness"] < w["firmness"]
    # without the keys a body is what it was
    a, b = makehuman.body({"age": 30, "sex": 0.0})["P"], makehuman.body({"age": 30, "sex": 0.0, "bust": 0.5, "firmness": 0.5})["P"]
    assert np.abs(np.asarray(a) - np.asarray(b)).max() == 0.0
