"""dress_build: the job (key, re-call, superseding), the gate before the sim, waivers, refusals, the record of sims and the
settle's job folder. The fit, the gate's measuring and ZOZO are stubbed; no worker process, no renders."""
from __future__ import annotations

import ast
import functools
import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

from hifipushie import cloth_check as cc, cloth_job, dress_answer, dress_facts, dress_job, dress_settle, pattern_form, pattern_gate, server, store
from hifipushie import dress_check, garment_record, settle_start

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
    monkeypatch.setattr(settle_start, "start", lambda res, g: (np.asarray(res["A"], float), {}, {}))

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
    monkeypatch.setattr(settle_start, "start", lambda res, g: (np.asarray(res["A"], float), {}, {}))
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


# ------------------------------------------------------------------ what a build comes from, and its worker


def test_a_changed_tool_is_another_build(tmp_path, monkeypatch):
    """The start's repair changed what the solver got: the same call must not be answered with the cloth from before it."""
    here = tmp_path / "src"
    here.mkdir()
    for f in ("pattern_form.py", "garment_kb.json", "settle_open.py", "render.py"):
        (here / f).write_text("1")
    monkeypatch.setattr(dress_job, "HERE", here)
    spec = {"base": {}, "cloth": {"tee": TEE}}
    keys = lambda: (dress_job.fit_key(spec, "tee"), dress_job.job_key(spec, "tee"))
    was = keys()
    (here / "render.py").write_text("2")
    assert keys() == was
    (here / "settle_open.py").write_text("2")  # (what comes after the fit: the fit is kept)
    assert keys()[0] == was[0] and keys()[1] != was[1]
    for f in ("pattern_form.py", "garment_kb.json"):
        was = keys()
        (here / f).write_text("2")
        assert keys()[0] != was[0] and keys()[1] != was[1], f


def test_every_file_a_build_comes_from_is_there():
    for n in dress_job.FIT_CODE + dress_job.BUILD_CODE:
        assert list(dress_job.HERE.glob(n)), n


def test_a_worker_that_cannot_start_says_so_and_the_next_call_tries_again(home, monkeypatch):
    good = dress_job.spawn

    def broken(*a):
        raise PermissionError("no such worker")
    monkeypatch.setattr(dress_job, "spawn", broken)
    text = _build(garment_spec=TEE)
    assert "no worker could be started" in text and "no such worker" in text
    monkeypatch.setattr(dress_job, "spawn", good)
    assert "starting" in _build() and len(home.spawned) == 1


def test_a_job_whose_caller_died_before_starting_it_is_started(home):
    _build(garment_spec=TEE)
    p = home.root / "jobs" / home.spawned[0] / "status.json"
    st = {k: v for k, v in json.loads(p.read_text()).items() if k not in ("pid", "born")}
    p.write_text(json.dumps(st))
    assert dress_job.live(p.parent)["stage"] == "queued"  # (another process may be starting it this second)
    p.write_text(json.dumps(dict(st, t0=st["t0"] - 60)))
    assert dress_job.live(p.parent)["stage"] == "failed"


def test_another_process_under_the_workers_number_is_not_the_worker(home):
    _build(garment_spec=TEE)
    p = home.root / "jobs" / home.spawned[0] / "status.json"
    st = json.loads(p.read_text())
    assert st["born"] == dress_job.born(os.getpid()) and dress_job.live(p.parent)["stage"] == "queued"
    p.write_text(json.dumps(dict(st, born="1")))
    assert dress_job.live(p.parent)["stage"] == "failed"


def test_the_worker_is_capped(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.delenv("CAP", raising=False)
    monkeypatch.delenv("HIFIPUSHIE_ZOZO_MEM", raising=False)
    monkeypatch.setattr(dress_job.subprocess, "Popen", lambda cmd, env, **k: seen.update(cmd=cmd, env=env) or SimpleNamespace(pid=7))
    assert dress_job.spawn(tmp_path, "m", "tee", "k") == 7
    assert seen["env"]["CAP"] == dress_job.JOB_CAP and seen["env"]["HIFIPUSHIE_ZOZO_MEM"] == dress_job.SIM_CAP
    assert seen["cmd"][-3:] == ["m", "tee", "k"]


def test_the_fit_holds_the_machines_slot_and_the_sim_does_not(home, monkeypatch):
    """(the sim waits for the slot itself: held here too, it would wait for this job)"""
    from contextlib import contextmanager
    from hifipushie import resources
    held, seen = [], {}

    @contextmanager
    def heavy(*a, **k):
        held.append(1)
        yield
        held.pop()
    fit, settle = pattern_form.on_form, dress_settle.settle
    monkeypatch.setattr(resources, "heavy", heavy)
    monkeypatch.setattr(pattern_form, "on_form", lambda *a, **k: seen.update(fit=len(held)) or fit(*a, **k))
    monkeypatch.setattr(dress_settle, "settle", lambda *a, **k: seen.update(sim=len(held)) or settle(*a, **k))
    _build(garment_spec=TEE, waive=WHY)
    assert home.work()["stage"] == "done" and seen == {"fit": 1, "sim": 0}


# ------------------------------------------------------------------ refused before anything is saved; said in the caller's terms


@pytest.mark.parametrize("entry, words", [
    ({"kind": "tee", "fit": "regular"}, ('inside "design"', "fit, kind")),
    ({"zozo": {"young": 3}, **TEE}, ("young", "young_mod")),
    ({"zozo": {"bend": "soft"}, **TEE}, ("bend is a number",)),
    ({"design": dict(TEE["design"], block_options={"shoulder_ease": "narrow"})}, ("shoulder_ease is a number", "'narrow'")),
    ({"design": dict(TEE["design"], ops=[{"op": "neckline", "front": "deep"}])}, ("ops[0]", "front")),
    ({"design": dict(SHIRT["design"], pattern={"options": {"cuffEase": 0.9}})}, ("cuffEase 0.9", "0.1..0.4")),
])
def test_what_the_draft_would_change_or_trip_on_is_refused(home, entry, words):
    with pytest.raises(Exception) as e:
        _build(garment_spec=entry)
    assert all(w in str(e.value) for w in words), str(e.value)
    assert not _saved() and not home.spawned


def test_a_waiver_for_a_row_no_check_has_is_refused_before_saving(home):
    with pytest.raises(ValueError, match="colour_of_socks"):
        _build(garment_spec=TEE, waive={"colour_of_socks": "I like them"})
    assert not _saved()


def test_one_sentence_accepts_every_choice_without_a_picture(home):
    home.flat = FLAT + [_row("collar", "UNMEASURED", "none")]
    _build(garment_spec=TEE)
    home.work()
    assert '"no_reference": "<why' in _build()
    _build(waive={"no_reference": "nothing to compare with"})
    assert home.work()["stage"] == "done"
    rows = [_row("collar", "UNMEASURED"), _row("body_length", "UNMEASURED"), _row("cuff", "FAIL")]
    assert dress_check.by_row({"no_reference": "none"}, rows) == {"collar": "none"}  # (never a length, never a failure)


@pytest.mark.parametrize("piece, simon, option", [("cuff.L", True, "cuffEase (0.1..0.4"), ("sleeve.L", True, "sleeveLengthBonus"), ("sleeve.L", False, '"op": "sleeve"')])
def test_a_start_that_fails_names_the_option_of_its_piece(piece, simon, option):
    assert option in dress_answer._pieces_options(_row("start_crossing", "FAIL", {"tangled": 3, "pieces": [piece]}), simon)


def test_a_solver_that_found_cloth_through_cloth_is_not_the_same_call_again(home, monkeypatch):
    _build(garment_spec=TEE, waive=WHY)

    def crossed(*a):
        raise RuntimeError("zozo cloth job failed: Intersection detected")
    monkeypatch.setattr(dress_settle, "settle", crossed)
    home.work()
    last = _build(waive=WHY).splitlines()[-1]
    assert last.startswith("next:") and "change the design" in last


def test_what_was_opened_before_the_sim_is_said(home):
    home.start = [_row("start_opened", "INFO", {"spots": 40, "left": 0, "vertices": 90, "most_mm": 12.5})]
    _build(garment_spec=TEE, waive=WHY)
    home.work()
    assert "40 places" in (t := _build(waive=WHY)) and "12.5 mm" in t


def test_the_other_clothes_tools_know_a_garment_dress_build_made(home):
    assert dress_answer.built("m", "tee") is None
    _build(garment_spec=TEE, waive=WHY)
    home.work()
    for text in (server.garment_record("m", "tee"), server.look_chain("m", "tee"), server.export_garment("m", "tee"), server.chain_garment("m", "tee")):
        assert "made by dress_build" in (text if isinstance(text, str) else text[-1]) and "can't be exported yet" in str(text)
    assert not garment_record.path("m", "tee").exists()


# ------------------------------------------------------------------ the facts on a shape whose answers are known


def _tube(sleeve_to: float = 0.0, gap: float = 0.0005, wide: float = 1.0) -> dict:
    """A torso tube 400 mm across, closed by one seam `gap` wide, and a sleeve tube each side ending `sleeve_to` past the wrist."""
    n, zs = 48, np.arange(0.90, 1.46, 0.01)
    th = np.linspace(0, 2 * np.pi, n + 1)
    grid = lambda P, r: np.array([[a, a + 1, a + n + 2] for i in range(r - 1) for a in range(i * (n + 1), i * (n + 1) + n)]
                                 + [[a, a + n + 2, a + n + 1] for i in range(r - 1) for a in range(i * (n + 1), i * (n + 1) + n)])
    X = np.array([[0.2 * wide * np.cos(t), 0.12 * np.sin(t) + (gap if k == n else 0), z] for z in zs for k, t in enumerate(th)])
    rest = np.array([[0.2 * np.cos(t), 0.12 * np.sin(t) + (gap if k == n else 0), z] for z in zs for k, t in enumerate(th)])
    F, sew = [grid(X, len(zs))], [[i * (n + 1), i * (n + 1) + n] for i in range(len(zs))]
    piece, P, R, at = [np.zeros(len(X), int)], [X], [rest], len(X)
    ws = np.linspace(1.45, 0.98 - sleeve_to, 40)
    for j, sx in enumerate((1, -1), 1):
        S = np.array([[sx * (0.45 + 0.04 * np.cos(t)), 0.04 * np.sin(t), z] for z in ws for t in th])
        P.append(S), R.append(S), piece.append(np.full(len(S), j)), F.append(grid(S, len(ws)) + at)
        sew += [[at + i * (n + 1), at + i * (n + 1) + n] for i in range(len(ws))]
        at += len(S)
    X = np.concatenate(P)
    return {"X": X, "Vprev": X - [0, 0, 0.006], "rest": np.concatenate(R), "F": np.concatenate(F), "piece": np.concatenate(piece),
            "names": ["front", "sleeve.L", "sleeve.R"], "wraps": {"front": "torso", "sleeve.L": "arm.L", "sleeve.R": "arm.R"},
            "sew": np.array(sew), "stitch": np.zeros((0, 2), int), "made": [], "rows": FLAT, "mm": {},
            "bodyV": np.array([[0, 0, 0], [0, 0, 1.77]], float), "bodyT": np.zeros((0, 3), int),
            "at": {"armpit_z": 1.36, "waist_z": 1.13, "hips_z": 0.96, "elbow.L": np.array([0.45, 0, 1.2]), "wrist.L": np.array([0.45, 0, 0.98])}}


def test_the_facts_of_a_known_shape():
    f = dress_facts.drape_facts(_tube(gap=0.0005))
    assert f["seams"]["max_mm"] == pytest.approx(0.5, abs=0.06)
    assert f["moving_mm"] == pytest.approx(1.0)  # (6 mm in the 6 frames between)
    assert {f["width_mm"][k] for k in ("underarm", "waist", "hips")} == {400}
    assert max(f["stretch_pct"].values()) == pytest.approx(0, abs=0.1)
    assert f["asked"]["body_length"]["built"] == {"centre_back_mm": 646}
    wide = dress_facts.drape_facts(_tube(wide=1.1, gap=0.004))
    assert wide["width_mm"]["waist"] == 440 and wide["seams"]["max_mm"] == pytest.approx(4, abs=0.1)
    assert 8 < wide["stretch_pct"]["front"] < 10.5 and wide["stretch_pct"]["sleeve.L"] == pytest.approx(0, abs=0.1)


@pytest.mark.parametrize("past", [0.02, -0.03])
def test_a_sleeves_end_is_read_from_the_wrist_with_its_sign(past):
    assert dress_facts.sleeve_past_wrist(_tube(sleeve_to=past)) == pytest.approx(1000 * past, abs=1)


def test_the_solver_gets_the_cleared_start_the_knits_limit_and_only_past_the_gate(tmp_path, monkeypatch):
    from hifipushie import cloth
    res = _res()
    cleared = np.asarray(res["A"]) + [0, 0, 0.123]
    monkeypatch.setattr(settle_start, "start", lambda r, g: (cleared, {}, {}))
    monkeypatch.setattr(cloth, "interfacing", lambda Bp, M: np.zeros(4))
    g = {"fabric": "jersey"}
    dress_settle.write_job(tmp_path / "j", res, g, "m:tee")
    assert np.allclose(np.load(tmp_path / "j" / "in.npz")["X"], cleared)
    assert json.loads((tmp_path / "j" / "job.json").read_text())["strain_limit"] == cloth.strain_limit_of(g) > 0.05
    ran = []

    def shut(folder, log=print):
        raise cloth_job.SimNotSubmitted("no PASS record")
    monkeypatch.setattr(cloth_job, "require_pattern_gate", shut)
    monkeypatch.setattr(cloth_job, "run_zozo", lambda *a: ran.append(1))
    with pytest.raises(cloth_job.SimNotSubmitted):
        dress_settle.settle(tmp_path / "k", res, g, "m:tee", print)
    assert not ran


# ------------------------------------------------------------------ every module a build comes from is in its key

SHARED = "the skeleton compiled and meshed: store.BUILD_VERSION, which is in the key, is bumped with it"
FACE = "the features of a face: a change of them bumps base.VERSION or onemesh.VERSION, and base.py and onemesh.py are listed"
OUT = "makes pictures or files of finished cloth; no stage of a build calls it"
QUEUE = "waits, disk room and bookkeeping: when a job runs, not what it makes"
OWN = "checks an agent's own draft when it is written; a build reads the draft that passed"
NOT_BUILD = {  # what the stages can import and a build does not come from: the walk stops here
    "store": SHARED, "spec": SHARED, "sdf": SHARED, "sdf_shapes": SHARED,
    "faceatlas": FACE, "faceslide": FACE, "faceslide_eyes": FACE, "faceslide_fields": FACE, "faceslide_mouth": FACE,
    "gnm_fold_mesh": FACE, "headage": FACE, "lidfold": FACE, "lidrings": FACE, "blockin_lips": FACE,
    "cloth_trims": "belts and loops on finished cloth; a build only asks it whether the entry is well formed",
    "diag_render": OUT, "hair_export": OUT, "render": OUT, "scene": OUT,
    "chain_jobs": QUEUE + " (status.json, whether a process lives)", "disk": QUEUE, "resources": QUEUE,
    "assets": "finds the packs outside the repo; a draft's own cache is keyed by the pack's version",
    "moved": "the message for a name that moved", "validated": "self-tests of the measures: they fail or pass, they change no number",
    "chain_core": OWN, "garment_details": OWN, "tape_geom": OWN,
}
NOT_FIT = {  # part of a build, and of what cloth.py can do after a sim, but not of a fit: a kept fit stays right
    "cloth_zozo": "the solver's runner; cloth.py reads its start stretch only for a refine after a sim",
}


def _uses(name: str) -> tuple[set, set]:
    """(the hifipushie modules this one imports, anywhere in it, the package's data files it names)."""
    here, mods, texts = dress_job.HERE, set(), set()
    for n in ast.walk(ast.parse((here / f"{name}.py").read_text())):
        if isinstance(n, ast.ImportFrom):
            of = f"hifipushie.{n.module or ''}" if n.level else n.module
            if of.split(".")[0] == "hifipushie":
                mods |= {of.split(".")[1]} if of.strip(".") != "hifipushie" else {a.name for a in n.names}
        elif isinstance(n, ast.Import):
            mods |= {a.name.split(".")[1] for a in n.names if a.name.startswith("hifipushie.")}
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):  # (__import__("hifipushie.x"), with_name("x.json"))
            texts.add(n.value)
    mods |= {t.split(".")[1] for t in texts if t.startswith("hifipushie.")}
    return {m for m in mods if (here / f"{m}.py").exists()}, texts & {p.name for p in here.iterdir() if p.is_file()}


@functools.lru_cache(None)
def _reached(roots: tuple, walls: tuple) -> dict:
    """{file: who uses it} from these modules on, stopping at `walls`."""
    out, todo = {f"{r}.py": "a stage" for r in roots}, list(roots)
    while todo:
        by = todo.pop()
        mods, data = _uses(by)
        for f in sorted({f"{m}.py" for m in mods} | {d for d in data if not d.endswith((".py", ".md"))}):
            if f not in out:
                out[f] = by
                if f.endswith(".py") and f[:-3] not in walls:
                    todo.append(f[:-3])
    return out


STAGES = ("dress_job", "dress_settle", "settle_start", "pattern_gate", "pattern_form", "cloth", "garment_design")
FITS = ("pattern_form", "cloth", "garment_design")


def _missing(fit: tuple, build: tuple) -> list:
    """What a build comes from that these lists leave out of its key, or out of its fit's."""
    files = lambda names: {p.name for n in names for p in dress_job.HERE.glob(n)}
    out = []
    for roots, walls, have, key in ((STAGES, NOT_BUILD, files(fit + build), "FIT_CODE or BUILD_CODE"),
                                    (FITS, NOT_BUILD | NOT_FIT, files(fit), "FIT_CODE")):
        out += [f"{f} (used by {by}) is not in dress_job.{key}" for f, by in _reached(roots, tuple(walls)).items()
                if f not in have and f[:-3] not in walls]
    return out


def test_every_module_a_build_reaches_is_in_its_key():
    """List a new module in dress_job.FIT_CODE (the draft, the body, the fit) or BUILD_CODE (after the fit); in NOT_BUILD only
    when no change to it can change the cloth, with the reason."""
    assert not (m := _missing(dress_job.FIT_CODE, dress_job.BUILD_CODE)), "\n".join(m)


@pytest.mark.parametrize("name", [n for n in dress_job.FIT_CODE + dress_job.BUILD_CODE if "/" not in n])
def test_a_file_taken_off_the_lists_is_missed(name):
    lists = dress_job.FIT_CODE, dress_job.BUILD_CODE
    assert set(_missing(*(tuple(n for n in names if n != name) for names in lists))) > set(_missing(*lists))


def test_what_is_left_out_is_still_reached_and_not_listed():
    seen = _reached(STAGES, tuple(NOT_BUILD))
    listed = {p.name for n in dress_job.FIT_CODE + dress_job.BUILD_CODE for p in dress_job.HERE.glob(n)}
    assert not [m for m in NOT_BUILD if f"{m}.py" not in seen or f"{m}.py" in listed]


def test_the_long_clearing_of_the_start_is_said_while_it_runs(home, monkeypatch):
    seen = []

    def start(res, g):
        st = dress_job.cj.status(home.root / "jobs" / home.spawned[0])
        seen.append((st["stage"], st["note"]))
        return np.asarray(res["A"], float), {}, {}
    monkeypatch.setattr(settle_start, "start", start)
    _build(garment_spec={"design": TEE["design"]}, waive=WHY)
    home.work()
    assert seen[0][0] == "checking" and "pulling out" in seen[0][1]


def test_the_answers_times_are_the_guides():
    guide = (dress_job.HERE / "dress_guide.md").read_text()
    answer = dress_answer.text("m", "tee", {"stage": "fitting"}, {"sims": []}, "k")
    assert "two to six minutes" in guide and "2-6 minutes" in answer
    assert "about two minutes" in guide and "sim about 2" in answer
    assert "half a minute" in guide and "half a minute" in answer
