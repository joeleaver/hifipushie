"""dress_build: the job (key, re-call, superseding), the gate before the sim, waivers, refusals, the record of sims and the
settle's job folder. The fit, the gate's measuring and ZOZO are stubbed; no worker process, no renders."""
from __future__ import annotations

import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

from hifipushie import cloth_check as cc, cloth_job, dress_answer, dress_facts, dress_job, dress_settle, pattern_form, pattern_gate, server, store
from hifipushie import settle_start

TEE = {"design": {"kind": "tee", "fit": "regular", "fabric": "jersey", "targets": {"body_length": "hips", "sleeve_length": "short"}}}
SHIRT = {"design": {"kind": "shirt", "from": "simon", "details": {"collar": "none"}, "targets": {"body_length": "seat"}}}
WHY = {"fabric": "no reference picture"}


def _row(i, status, ours=None, target=None, why=""):
    return {"id": i, "status": status, "ours": ours, "target": target, "why": why}


FLAT = [_row("seams", "PASS"), _row("body_length", "PASS", {"centre_back_mm": 646}, "sheet's target: 646 +- 15 mm"),
        _row("fabric", "UNMEASURED", "jersey")]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A workspace with one dressable model; the worker runs in this process when the test says so (`work`)."""
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setenv("HIFIPUSHIE_HOME", str(tmp_path))
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "spec.json").write_text(json.dumps({"base": {"body": {"source": "human"}}, "cloth": {}}))
    calls = SimpleNamespace(spawned=[], fits=0, sims=0, flat=list(FLAT), start=[], sim_fails=False)

    def spawn(d, model, garment, key):
        calls.spawned.append(key)
        return os.getpid()
    monkeypatch.setattr(dress_job, "spawn", spawn)
    monkeypatch.setattr(dress_job, "draft_rows", lambda *a: (list(calls.flat), {"hpsToWaistBack": 480.0, "waistToHips": 150.0}))

    def fit(*a, **k):
        calls.fits += 1
        return _res()
    monkeypatch.setattr(pattern_form, "on_form", fit)

    def gate(model, garment, spec, waive=None, res=None, lifts=False, log=None, **k):
        assert lifts and res is not None
        rows = calls.flat + calls.start
        return {"rows": rows, "status": cc.verdict(rows, waive), "waived": waive}
    monkeypatch.setattr(pattern_gate, "pattern_gate", gate)
    monkeypatch.setattr(settle_start, "clear", lambda M, X, body, g, made=(): (np.asarray(X, float), {}))

    def settle(folder, res, g, label, progress):
        calls.sims += 1
        if calls.sim_fails:
            raise RuntimeError("zozo cloth job failed (exit 1)")
        return {"V": res["A"] - [0, 0, 0.01], "Vprev": res["A"] - [0, 0, 0.0094], "rest": np.c_[res["mesh"]["uv"], np.zeros(4)], "seconds": 3}
    monkeypatch.setattr(dress_settle, "settle", settle)
    monkeypatch.setenv("HIFIPUSHIE_HEAVY_DIR", str(tmp_path / "heavy"))
    calls.root = tmp_path / "m" / "dress" / "tee"
    calls.work = lambda n=-1: dress_job.run("m", "tee", calls.spawned[n])
    return calls


def _res():
    uv = np.array([[0, 0], [0.4, 0], [0.4, 0.4], [0, 0.4]], float)
    X = np.c_[uv[:, 0] - 0.2, np.full(4, -0.2), 1.0 + uv[:, 1]]
    M = {"uv": uv, "F": np.array([[0, 1, 2], [0, 2, 3]]), "piece": np.zeros(4, int), "names": ["front"], "sew": np.zeros((0, 2), int),
         "stitch": np.zeros((0, 2), int), "made": []}
    body = SimpleNamespace(V=np.array([[0, 0, 0], [0.1, 0, 1.0], [0, 0.1, 1.8]], float), T=np.array([[0, 1, 2]]), m={"mm": {"chest": 960}},
                           at={"hps.L": np.array([0.06, 0, 1.55]), "waist_z": 1.13, "hips_z": 0.96, "armpit_z": 1.36})
    return {"A": X, "mesh": M, "pieces": {"pieces": {"front": {"P": uv, "wrap": {"to": "torso"}}}, "seams": [], "interfaced": []}, "body": body,
            "fabric": {"name": "jersey"}, "gate_keys": {"pattern": "p", "body": "b", "name": "m:tee"}}


def _build(**k):
    return server.dress_build("m", "tee", wait=0, **k)


def _saved():
    return store.load("m").get("cloth") or {}


# ------------------------------------------------------------------ the job


def test_the_same_call_finds_the_same_job(home):
    first = _build(garment_spec=TEE)
    assert "tee" in _saved() and "starting" in first and len(home.spawned) == 1
    _build(garment_spec=TEE)
    _build()  # (the garment as saved is the same input)
    assert len(home.spawned) == 1 and len(list((store.HOME / "m" / "history").glob("*.json"))) == 1


def test_changed_inputs_start_a_new_job_and_a_colour_does_not(home):
    _build(garment_spec=TEE)
    _build(garment_spec={"color": "#aa3322"})
    assert len(home.spawned) == 1
    _build(garment_spec={"design": dict(TEE["design"], fit="fitted")})
    _build(waive=WHY)
    assert len(set(home.spawned)) == 3


def test_another_garment_on_the_model_changes_nothing_and_the_body_does():
    spec = {"base": {"h": 1}, "cloth": {"tee": TEE}}
    k = dress_job.job_key(spec, "tee")
    assert k == dress_job.job_key(dict(spec, cloth={"tee": TEE, "jeans": {}}), "tee")
    assert k != dress_job.job_key(dict(spec, base={"h": 2}), "tee") and k != dress_job.job_key(spec, "tee", WHY)


def test_the_build_version_is_part_of_the_key(monkeypatch):
    spec = {"base": {}, "cloth": {"tee": TEE}}
    k = dress_job.job_key(spec, "tee")
    monkeypatch.setattr(store, "BUILD_VERSION", "another")
    assert k != dress_job.job_key(spec, "tee")


# ------------------------------------------------------------------ the gate


def test_a_failing_pattern_stops_before_the_fit_and_the_sim(home):
    home.flat = FLAT[:1] + [_row("body_length", "FAIL", {"centre_back_mm": 709}, "sheet's target: 646 +- 15 mm", "+63 mm off")] + FLAT[2:]
    _build(garment_spec=TEE)
    assert home.work()["stage"] == "gate_failed" and home.fits == home.sims == 0
    text = _build()
    assert "FAIL body_length" in text and "+63 mm off" in text and "change:" in text and "UNMEASURED fabric" in text
    assert '"waive": {' in text and '"fabric": "<why' in text and text.splitlines()[-1].startswith("next:")
    assert len(home.spawned) == 1  # (asked again, told again: not run again)


def test_a_failing_start_stops_before_the_sim_and_a_new_waiver_does_not_fit_again(home):
    home.start = [_row("start_crossing", "FAIL", {"tangled": 3}, "no cloth through cloth", "cloth passes through cloth")]
    _build(garment_spec=TEE, waive=WHY)
    assert home.work()["stage"] == "gate_failed" and (home.fits, home.sims) == (1, 0)
    text = _build(waive=WHY)
    assert "can't be waived" in text and '"start_crossing": "<why' not in text
    _build(waive=dict(WHY, start_crossing="it looks fine to me"))
    assert home.work()["stage"] == "gate_failed" and (home.fits, home.sims) == (1, 0)


def test_a_waiver_passes_through_and_is_printed_in_the_callers_words(home):
    _build(garment_spec=TEE, waive=WHY)
    assert home.work()["stage"] == "done" and home.sims == 1
    text = _build(waive=WHY)
    assert "fabric: no reference picture" in text and "settled" in text and "sim 1 of this garment (1 finished, 0 failed)" in text
    assert "body length: 646 mm" in text and "dress_look" in text.splitlines()[-1]


@pytest.mark.parametrize("rows, waived", [
    ([_row("fabric", "UNMEASURED")], "PASS_WAIVED"), ([_row("shoulder_width", "FAIL")], "PASS_WAIVED"),
    ([_row("start_sewn", "FAIL")], "FAIL"), ([_row("closed", "FAIL")], "FAIL"), ([_row("start_lap_front", "FAIL")], "FAIL"),
    ([_row("girth_chest", "FAIL", {"ease_pct": -6.0})], "FAIL"), ([_row("girth_chest", "FAIL", {"ease_pct": 60.0})], "PASS_WAIVED")])
def test_what_cant_be_built_cant_be_waived(rows, waived):
    waive = {r["id"]: "I like it" for r in rows}
    assert cc.verdict(rows, waive) == waived
    assert bool(cc.blocking({"rows": rows, "waived": waive})) == (waived == "FAIL")


def test_a_waiver_for_no_row_is_refused_before_the_fit(home):
    _build(garment_spec=TEE, waive={"colour": "I like it"})
    assert home.work()["stage"] == "refused" and home.fits == 0
    assert "colour" in _build(waive={"colour": "I like it"})


@pytest.mark.parametrize("waive", [{"fabric": " "}, {"fabric": True}, {"fabric": "<why, in your own words>"}, ["fabric"]])
def test_a_waiver_needs_the_callers_words(home, waive):
    with pytest.raises(Exception, match="own"):
        _build(garment_spec=TEE, waive=waive)
    assert not _saved() and not home.spawned


# ------------------------------------------------------------------ refusals save nothing


@pytest.mark.parametrize("entry, word", [
    ({"desing": TEE["design"]}, "desing"),
    ({"design": dict(TEE["design"], colour="red")}, "colour"),
    ({"design": dict(TEE["design"], fit="snug")}, "fitted"),
    ({"design": dict(TEE["design"], block_options={"shoulder_eas": 1})}, "shoulder_eas"),
    ({"design": dict(TEE["design"], targets={"body_length": "ankle"})}, "hips"),
    ({"design": dict(SHIRT["design"], pattern={"options": {"lengthBonuss": 0.1}})}, "lengthBonus"),
    ({"design": dict(SHIRT["design"], block_options={"chest_ease": 0.1})}, "block"),
    ({"design": dict(SHIRT["design"], details={"collar": "shirt_collar"})}, "collar"),
    ({"design": dict(SHIRT["design"], details={"collar": "shawl"})}, "can't"),
    ({"design": {"kind": "jacket"}}, "tees and shirt bodies"),
    (dict(TEE, over="vest"), "over"),
    ({"color": "#ffffff"}, "design")])
def test_a_bad_key_or_garment_is_refused_and_nothing_is_saved(home, entry, word):
    with pytest.raises(Exception, match=word):
        _build(garment_spec=entry)
    assert not _saved() and not home.spawned and not home.root.exists() and not (store.HOME / "m" / "history").exists()


def test_a_model_without_a_body_and_a_garment_without_a_design(home):
    (store.HOME / "m" / "spec.json").write_text(json.dumps({"joints": {}, "bones": {}, "blobs": {}}))
    with pytest.raises(ValueError, match="no realistic body"):
        _build(garment_spec=TEE)
    with pytest.raises(ValueError, match="wait"):
        server.dress_build("m", "tee", garment_spec=TEE, wait=1000)


def test_a_collarless_shirt_is_a_choice():
    from hifipushie import cloth, garment_design as gd
    assert gd.resolve(SHIRT["design"])["problems"] == []
    assert {"collar", "stand"} <= set(cloth.expanded(SHIRT).get("drop") or [])


# ------------------------------------------------------------------ sims, failures, an older job


def test_sims_are_counted_and_the_last_builds_numbers_stand_beside(home):
    _build(garment_spec=TEE, waive=WHY)
    home.work()
    home.sim_fails = True
    looser = {"design": dict(TEE["design"], fit="relaxed")}
    _build(garment_spec=looser, waive=WHY)
    assert home.work()["stage"] == "failed"
    text = _build(waive=WHY)
    assert "exit 1" in text and "1 finished, 1 failed" in text and len(home.spawned) == 2
    home.sim_fails = False
    _build(waive=WHY)  # (told once: the same call tries again)
    assert len(home.spawned) == 3
    home.flat = [FLAT[0], _row("body_length", "PASS", {"centre_back_mm": 660}, "sheet's target: 646 +- 15 mm"), FLAT[2]]
    assert home.work()["stage"] == "done" and home.fits == 2
    text = _build(waive=WHY)
    assert "sim 3 of this garment (2 finished, 1 failed)" in text and "660 mm" in text and "(was 646 mm)" in text


def test_a_superseded_job_stops_before_its_sim_and_can_be_asked_again(home):
    _build(garment_spec=TEE, waive=WHY)
    _build(garment_spec={"design": dict(TEE["design"], fit="fitted")}, waive=WHY)
    assert home.work(0)["stage"] == "superseded" and home.sims == 0
    assert home.work(1)["stage"] == "done"
    _build(garment_spec=TEE, waive=WHY)
    assert home.spawned[2] == home.spawned[0]


def test_a_worker_that_died_reads_as_failed_and_its_sim_too(home, monkeypatch):
    _build(garment_spec=TEE, waive=WHY)
    key = home.spawned[0]
    dress_job.cj.write_status(home.root / "jobs" / key, stage="settling")
    dress_job._log_sim(home.root, key, result="running")
    assert dress_job.record(home.root)["sims"][0]["result"] == "running"
    monkeypatch.setattr(dress_job.cj, "_alive", lambda pid: False)
    assert "died while settling" in _build(waive=WHY)
    assert dress_job.record(home.root)["sims"][0]["result"] == "failed"


def test_the_job_keeps_what_it_was_asked_with(home):
    _build(garment_spec=TEE)
    _build(garment_spec={"design": dict(TEE["design"], fit="fitted")})
    asked = [json.loads((home.root / "jobs" / k / "input.json").read_text())["spec"]["cloth"]["tee"]["design"]["fit"] for k in home.spawned]
    assert asked == ["regular", "fitted"]


# ------------------------------------------------------------------ the settle's folder


def test_the_settle_job_has_one_free_stage_and_lifts_only_stretched_cloth(tmp_path, monkeypatch):
    from hifipushie import cloth
    res = _res()
    res["A"] = res["A"] * [1.0, 1.0, 1.0] + np.array([[0, 0, 0], [0, 0, 0], [0.2, 0, 0], [0, 0, 0]])
    monkeypatch.setattr(settle_start, "clear", lambda M, X, body, g, made=(): (np.asarray(X, float), {}))
    monkeypatch.setattr(cloth, "interfacing", lambda Bp, M: np.zeros(4))
    monkeypatch.setattr(cloth, "made_pieces", lambda M, stiff: [])
    monkeypatch.setattr(cloth, "declared_pieces", lambda Bp, names: [])
    a = dress_settle.write_job(tmp_path / "z", res, {}, "t")
    job = json.loads((tmp_path / "z" / "job.json").read_text())
    assert [s["name"] for s in job["stages"]] == ["settle"] and job["stages"][0]["fixed"] == [] and job["stages"][0]["gravity"] == 1
    z = np.load(tmp_path / "z" / "in.npz")
    assert len(z["pins"]) == 0 and 2 in z["releaseIdx"] and np.allclose(a["rest"][:, :2], res["mesh"]["uv"])
    assert json.loads((tmp_path / "z" / cloth_job.GATE_FILE).read_text())["name"] == "m:tee"


# ------------------------------------------------------------------ readings


def _facts(**k):
    return dict({"asked": {}, "girths": {}, "stretch_pct": {}, "made": [], "seams": {}, "neckline_mm": {}, "width_mm": {}, "past_wrist_mm": None,
                 "moving_mm": None}, **k)


def test_known_traps_are_readings():
    cut = lambda hips: _facts(girths={"waist": {"garment_mm": 950}, "hips": {"garment_mm": hips}})
    assert "fins" in dress_facts.readings(cut(1100))[0] and not dress_facts.readings(cut(1000))
    assert "2 cm lower" in dress_facts.readings(_facts(past_wrist_mm=-3), "shirt")[0]
    assert not dress_facts.readings(_facts(past_wrist_mm=20), "shirt") and dress_facts.readings(_facts(past_wrist_mm=20), "tee")


@pytest.mark.parametrize("scale", [0.5, 1.0])
def test_the_neckline_is_read_at_a_folded_bands_top_too(scale):
    """A band standing 30 mm off the neck, both its raw edges sewn (folded): its fold is the neckline."""
    th = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    ring = lambda r, z: np.c_[r * np.sin(th), r * np.cos(th), np.full(48, z)]
    X = np.r_[ring(0.091, 1.55), ring(0.09, 1.58), ring(0.2, 1.45)]
    q = np.arange(48)
    F = np.r_[np.c_[q, (q + 1) % 48, q + 48], np.c_[q, (q + 1) % 48, q + 96]]
    at = {"hps.L": [0.06, 0, 1.55], "cf_neck": [0, -0.06, 1.54], "cb_neck": [0, 0.06, 1.56]}
    d = {"X": X * scale, "F": F, "piece": np.zeros(144, int), "names": ["neckband"], "wraps": {"neckband": "neck"}, "sew": np.zeros((0, 2), int),
         "bodyV": ring(0.06, 1.58) * scale, "at": {k: np.array(v) * scale for k, v in at.items()}}
    n = dress_facts.neckline(d)
    assert n["off"] == {k: round(30 * scale) for k in ("back", "sides", "front")}
    assert n["out"]["sides"] == pytest.approx(30 * scale, abs=1.5) and n["out"]["back"] == pytest.approx(30 * scale, abs=1.5)


def test_a_change_names_the_option_and_how_far():
    simon = {"kind": "shirt", "from": "simon"}
    r = _row("body_length", "FAIL", {"centre_back_mm": 775}, "sheet's target: 700 +- 15 mm")
    said = dress_answer.change(r, simon, {"hpsToWaistBack": 479.0, "waistToHips": 152.0})
    assert "lengthBonus 0.119 lower" in said
    r = _row("sleeve_end", "FAIL", {"sleeve.L_mm": 290, "sleeve.R_mm": 290}, "sheet's target: 240 +- 15 mm")
    assert '"length": 0.240' in dress_answer.change(r, {"kind": "tee", "from": "draft"}, {})
