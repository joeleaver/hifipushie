"""The GNM-native head as the DEFAULT start (nativedefault, 2026-10-12): block_in_start's defaults and what it drops,
the steps a native head refuses, cameras that belong to another head, the neck's girth in the solve, the head's size.
Needs the gnm / makehuman packs and the workspace model tess_a1 (read only; skipped without them).
uv run python -m pytest -q tests/test_nativedefault.py"""
import json
import shutil

import numpy as np
import pytest

from hifipushie import assets, blockin as bi, onemesh, solve_report as sr, store
from hifipushie import onemesh_head, onemesh_native
from hifipushie import blockin_models, blockin_steps

REF = "tess_a1"


def _have():
    try:
        assets.path("gnm", "gnm/shape/data/versions/v3_0/gnm_head.npz")
        from hifipushie import makehuman
        makehuman.body({"age": 25, "sex": 0.5})
        return True
    except Exception as err:  # the packs aren't in the repo
        print("skipped:", str(err)[:80])
        return False


need = pytest.mark.skipif(not _have(), reason="gnm / makehuman packs not present")
need_ref = pytest.mark.skipif(not (_have() and (store.HOME / REF / "human_refs.json").exists()), reason=f"workspace model {REF} not present")


def _rm(*names):
    for n in names:
        shutil.rmtree(store.HOME / n, ignore_errors=True)


def _dressed_ref(r):
    """A copy of REF carrying what a refs model may carry: sculpt strokes, a fold layer, wrinkles, head style sliders."""
    shutil.copytree(store.HOME / REF, store.HOME / r)
    p = store.HOME / r / "spec.json"
    sp = json.loads(p.read_text())
    sp["strokes"] = {"nasolabial.L": {"path": [], "kind": "crease"}, "brow_ridge.L": {"path": [], "kind": "clay"}}
    sp["skin"]["folds"] = {"nasolabial": 1.2, "lid_fold": 0.6}
    sp["skin"]["fold_expressions"] = {"smile": 0.5}
    sp["skin"]["wrinkles"] = {"amount": 0.8, "glabella": 1.4}
    sp["base"].setdefault("style", {}).setdefault("human", {}).update({"head_size": 0.95, "jaw": 0.1})
    p.write_text(json.dumps(sp))
    return sp


@need_ref
def test_start_is_native_and_carries_nothing_of_ours():
    """THE DEFAULT START: GNM's true base, native attach, GNM's own parts; the refs model's strokes, folds and wrinkle
    relief are NOT carried and the entry names them; the cameras are carried onto the head's new size and place;
    carry=True / attach="body" keep the old behaviour; gnm_base on a native start is refused."""
    a, b, c, r = "nd_test_a", "nd_test_b", "nd_test_c", "nd_test_ref"
    _rm(a, b, c, r)
    try:
        src = _dressed_ref(r)
        e = blockin_models.start(a, r, sex="female", start_from="mean")
        sp = store.load(a)
        h = sp["base"]["head"]
        assert h["attach"] == "native" and h["gnm_base"] == 1.0 and h["dimorphism"] == 0.0 and h["eyes"] == 1.0
        assert onemesh.native(sp["base"])
        assert not any(k in h for k in ("eye_radius", "interior", "mouth", "scale", "sliders", "warp", "shape", "pose"))
        hs = sp["base"]["style"]["human"]
        assert "head_size" not in hs and "jaw" not in hs and hs["legs"] == src["base"]["style"]["human"]["legs"]
        assert not sp.get("strokes") and "folds" not in sp["skin"] and "fold_expressions" not in sp["skin"]
        assert sp["skin"]["wrinkles"] == {"amount": 0.0}
        d = " | ".join(e["start"]["dropped"])
        for word in ("strokes (2", "nasolabial.L", "skin.folds", "skin.fold_expressions", "skin.wrinkles", "head_size", "jaw"):
            assert word in d, (word, d)
        assert e["start"]["attach"] == "native" and e["start"]["cameras"].startswith("carried")
        rj = blockin_models._refs(a)
        assert rj["blockin"]["cam_carried"] and not blockin_models.cameras_fit(sp["base"], rj)["stale"]
        assert blockin_models.cameras_fit(sp["base"], {**rj, "cameras": blockin_models._refs(r)["cameras"]})["stale"]   # the old ones do not fit it
        assert np.allclose(bi.identity(sp), bi.data()["m_f"], atol=1e-4)
        # the old behaviour, by an explicit argument each
        blockin_models.start(b, r, sex="female", start_from="mean", carry=True)
        sb = store.load(b)
        assert len(sb["strokes"]) == 2 and sb["skin"]["folds"] and sb["skin"]["wrinkles"]["glabella"] == 1.4
        e = blockin_models.start(c, r, sex="female", start_from="mean", attach="body")
        hc = store.load(c)["base"]
        assert "attach" not in hc["head"] and hc["head"]["gnm_base"] == bi.default_gnm_base(22.0)
        assert hc["style"]["human"]["head_size"] == 0.95 and e["start"]["cameras"] == "kept"
        with pytest.raises(ValueError, match="means nothing on a GNM-native head"):
            blockin_models.start("nd_test_x", r, sex="female", start_from="mean", gnm_base=0.5)
    finally:
        _rm(a, b, c, r, "nd_test_x")


@need_ref
def test_native_head_refuses_dead_steps_and_stale_cameras():
    """On a native head head_scale / gnm_base / dimorphism / eye_size are REFUSED with their reason (they were silently
    ignored); a model switched to native by an edit has cameras of another head: block_in_solve refuses and names the
    step, and that step carries them."""
    a, b, c, d = "nd_test_r0", "nd_test_r1", "nd_test_r2", "nd_test_r3"
    _rm(a, b, c, d)
    try:
        blockin_models.start(a, REF, sex="female", start_from="mean")
        for k, v, why in (("head_scale", 1.05, "GNM's own size"), ("gnm_base", 0.5, "true base"), ("dimorphism", 0.8, "MakeHuman"),
                          ("eye_size", 1.05, "own eyeball")):
            with pytest.raises(ValueError, match="REFUSED on a GNM-native head") as ei:
                blockin_steps.step(a, {k: v}, out=b)
            assert why in str(ei.value), (k, str(ei.value))
        assert not (store.HOME / b / "spec.json").exists()
        # the old path still takes them
        blockin_models.start(b, REF, sex="female", start_from="mean", attach="body")
        blockin_steps.step(b, {"dimorphism": 0.5}, out=c)
        assert store.load(c)["base"]["head"]["dimorphism"] == 0.5
        # switched by an edit: stale cameras, measured
        p = store.HOME / c / "spec.json"
        sp = json.loads(p.read_text())
        sp["base"]["head"]["attach"] = "native"
        p.write_text(json.dumps(sp))
        assert blockin_models.cameras_fit(store.load(c)["base"], blockin_models._refs(c))["stale"]
        with pytest.raises(ValueError, match=r'"attach": "native"'):
            blockin_steps.solve_step(c, out=d)
        r = blockin_models.native_step(c, out=d)
        sd, rj = store.load(d), blockin_models._refs(d)
        assert 1.1 < r["scale"] < 1.3 and not blockin_models.cameras_fit(sd["base"], rj)["stale"] and rj["blockin"]["cam_carried"]
        assert sd["base"]["head"]["gnm_base"] == 1.0 and sd["base"]["head"]["dimorphism"] == 0.0
        assert "head_size" not in sd["base"]["style"]["human"] and any("head_size" in x for x in r["dropped"])
        assert blockin_models.log(d)[-1]["moves"] == {"attach": "native"}
        with pytest.raises(ValueError, match="already"):
            blockin_models.native_step(d, out="nd_test_r4")
    finally:
        _rm(a, b, c, d, "nd_test_r4")


@need
def test_neck_girth_row_and_move():
    """solve_report's neck: the girth at GNM's narrowest neck ring and its exact gradient; GNM's class means (women
    365, men 385 mm: ANSUR 330 / 398); neck_move brings it to a target with the head's size and the face's measures
    held; neck_row is the solve's hold."""
    D = bi.data()
    Lf, kf, g = sr.neck_girth(D["m_f"])
    Lm = sr.neck_girth(D["m_m"])[0]
    assert 0.355 < Lf < 0.375 and 0.375 < Lm < 0.395, (Lf, Lm)
    for i in (0, 1, 4):
        e = np.zeros(170)
        e[i] = 1e-3
        assert abs((sr.neck_girth(np.asarray(D["m_f"]) + e)[0] - Lf) / 1e-3 - g[i]) < 2e-5, i
    assert 0.030 < np.linalg.norm(g) < 0.042              # ~36 mm per sd over GNM's prior: the reason for the hold
    m = sr.neck_move(D["m_f"], 0.330)
    assert abs(m["girth"] - 0.330) < 2e-4 and abs(float(sr.size_row()["J"] @ m["dc"])) < 1e-9
    rw = sr.rows()
    mv = rw["R"] @ m["dc"]
    face = [i for i, n in enumerate(rw["names"]) if "neck" not in n and "skull" not in n]
    assert np.abs(mv[face] / rw["sd"][face]).max() < 0.2, np.abs(mv[face] / rw["sd"][face]).max()
    r = sr.neck_row(D["m_f"], 0.330)
    assert r["name"] == "hold_neck" and abs(r["o"] - (0.330 - Lf)) < 1e-12 and abs(r["sig"] - 0.0033) < 1e-9


@need
def test_native_size_and_neck_target():
    """onemesh_native.native_size: the head goes with the stature by ANSUR's allometry (1.000 at the sex's mean stature), a
    given base.head.size wins; the neck ANSUR expects for the sex and stature."""
    def b(sex, h, **hd):
        return {"body": {"source": "human", "age": 30.0, "sex": sex, "height": h}, "head": {"attach": "native", **hd}}
    f, m = onemesh_native.native_size(b(0.0, 1.627)), onemesh_native.native_size(b(1.0, 1.755))
    assert abs(f["size"] - 1) < 1e-9 and abs(m["size"] - 1) < 1e-9 and f["allometric"]
    assert abs(f["neck"] - 0.3292) < 1e-6 and abs(m["neck"] - 0.3968) < 1e-6
    t = onemesh_native.native_size(b(1.0, 1.95))
    assert 1.02 < t["size"] < 1.03 and t["neck"] > m["neck"]
    assert 0.97 < onemesh_native.native_size(b(0.0, 1.50))["size"] < 0.98
    g = onemesh_native.native_size(b(0.0, 1.627, size=0.9))
    assert g["size"] == 0.9 and not g["allometric"]
    # ... and it is the size the build uses
    bb = b(0.0, 1.70, identity={"head_000": 0.5})
    assert abs(onemesh_head.head_desc(bb)["bound"]["native"]["size"] - onemesh_native.native_size(bb)["size"]) < 1e-9
