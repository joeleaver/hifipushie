"""chain_layers (T9, T12): a garment built over another. The plan's `over` validated, the order refusal (the under
garment's steps 1 + 4 and a build first), an over garment inside an under one refused by name, the collider = the body +
the under's THICKNESS where it covers + its stiff parts and solid details (T12), the under garment pressed inside the over
one with its lengths kept (chain_press). Synthetic meshes only: no build, no render."""
import json
import pickle

import numpy as np
import pytest



from hifipushie import chain_layers as cl, garment_plan as gp, server, store

from test_garment_plan import _parts, _read, _style, home  # noqa: F401  (the fixture: a temporary HOME + reference picture)


def _model(home, cloth=("shirt", "jacket")):
    store._dir("m").mkdir(parents=True, exist_ok=True)
    (store._dir("m") / "spec.json").write_text(json.dumps({"joints": {}, "bones": {}, "cloth": {c: {} for c in cloth}}))
    for g in cloth:
        gp.write("m", g, "read", _read(home), look=False)


def test_plan_over_validated(home):
    _model(home)
    for bad, why in ((["jacket"], "is this garment"), (["coat"], "not a garment of m"), ("shirt", "a list of garment names")):
        with pytest.raises(gp.PlanRefused, match=why):
            gp.write("m", "jacket", "parts", dict(_parts(), over=bad), look=False)
    r = gp.write("m", "jacket", "parts", dict(_parts(), over=["shirt"]), look=False)
    assert cl.worn_over("m", "jacket") == ["shirt"] and "worn over: shirt" in gp.text("m", "jacket", r)
    with pytest.raises(gp.PlanRefused, match="a loop"):  # (the shirt can't then be worn over the jacket)
        gp.write("m", "shirt", "parts", dict(_parts(), over=["jacket"]), look=False)
    assert cl.under_for("m", "shirt") == {}  # (worn over nothing: the body alone, as before)


def test_order_needs_the_under_pattern_and_a_build_not_its_approval(home, monkeypatch):
    _model(home)
    gp.write("m", "jacket", "parts", dict(_parts(), over=["shirt"]), look=False)
    monkeypatch.delenv(cl.SETTING, raising=False)
    with pytest.raises(cl.LayerRefused, match="no build"):
        cl.under_for("m", "jacket")
    txt = server.chain_garment("m", "jacket", wait=0)  # (the tool refuses at once, nothing spawned)
    assert "refused (layering)" in txt and "next:" in txt and '"garment": "shirt"' in txt
    d = cl._under_job("m", "shirt")
    pickle.dump({"X": np.zeros((3, 3)), "M": {"F": [[0, 1, 2]]}}, open(d / "built.pkl", "wb"))
    with pytest.raises(cl.LayerRefused, match="step 1 .*step 4|need not be approved"):  # (its parts + pattern, not approval)
        cl.under_for("m", "jacket")
    monkeypatch.setenv(cl.SETTING, "built")  # (development: an unfinished record, flagged)
    u = cl.under_for("m", "jacket")
    assert u["shirt"]["approved"] is False and u["shirt"]["surface"] == "built"
    assert "UNFINISHED" in cl.answer_line({"wear": {"under": u}})
