"""pattern_gate.pattern_gate: what it measures on a pattern and a fitted start, and the record it writes. No sims, no
renders, never the real gate folder. The door the record opens: test_pattern_gate.py."""
from __future__ import annotations

import copy
import pickle
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from hifipushie import cloth, cloth_check as cc, cloth_job, garment_design, pattern_gate as pg, pattern_gate_flat as flat
from hifipushie import pattern_gate_start as start, validated

M0 = Path("/mnt/data/hifipushie/unjam_m0/start_fit.pkl")  # the tee start ZOZO settled on 2026-12-28
TAPE = {"neck": 406.5, "neckHeight": 35.0, "shoulderSlope": 22.5146, "hpsToShoulder": 169.6, "shoulderToShoulder": 481.6,
        "chest": 967.9, "waist": 783.8, "chestDepth": 233.3, "waistDepth": 203.2, "hips": 901.4, "seat": 960.0,
        "plumbGirth": 995.3, "biceps": 316.8, "wrist": 143.7, "shoulderToElbow": 290.4, "shoulderToWrist": 553.8,
        "hpsToWaistBack": 479.3, "napeToWaistBack": 432.6, "hpsToBust": 240.6, "highBust": 951.7, "hpsToSeatFront": 665.2,
        "hpsToSeatBack": 696.5, "waistToArmpit": 231.0, "hpsToArmpitBack": 246.3, "waistToHips": 129.3, "waistToSeat": 221.7,
        "waistToFloor": 1130.1, "waistToKnee": 593.0, "waistToUpperLeg": 259.7, "inseam": 870.5, "fsHips": 901.4,
        "waistToFsHips": 129.3, "upperLeg": 537.6, "knee": 353.1, "calf": 382.1, "ankle": 226.5, "heel": 340.3,
        "hpsToHipLineBack": 646.2, "hpsToCrotchBack": 741.8, "height": 1770.6}
DESIGN = {"kind": "tee", "fit": "regular", "fabric": "jersey", "block": "knit",
          "details": {"collar": {"type": "rib_neckband", "generate": {"represent": "flush", "height": 0.032, "lean_deg": 58}},
                      "cuff": "hemmed", "hem": "coverstitch"},
          "block_options": {"neckline": "crew", "band_width": 0.016, "length": {"to": "hips"}},
          "ops": [{"op": "neckline", "widen": 0.015, "front": 0.05, "shape": "round"}, {"op": "sleeve", "length": 0.18}]}
SPEC = {"cloth": {"tee": {"design": DESIGN}}}
REFS = {"targets": {"tee": {"collar": {"visible": True, "value": "rib_neckband"}, "cuff": {"visible": True, "value": "hemmed"},
                            "layering": {"visible": True, "value": "none"}, "fabric": {"visible": True, "value": "jersey"}}}}
AT = {"hps.L": np.array([0.066, 0.0, 1.54895]), "armpit_z": 1.362, "chest_z": 1.342, "waist_z": 1.131, "hips_z": 0.9643,
      "seat_z": 0.9093}
QUIET = {"log": lambda *_: None}


def _body(V=None, T=None):
    """An eight-sided stone well away from any cloth, with the tape above; or the given mesh."""
    if V is None:
        V = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float) * 0.1 - [0, 0, 5.0]
        T = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]])
    return SimpleNamespace(V=np.asarray(V, float), T=np.asarray(T), _faces=[list(map(int, t)) for t in T], at=dict(AT),
                           m={"mm": dict(TAPE, hips=942.8)})


@pytest.fixture(scope="module")
def drafted():
    return cloth.pieces({"design": DESIGN}, TAPE)


@pytest.fixture
def tee(drafted):
    return copy.deepcopy(drafted)


@pytest.fixture
def gate(tmp_path, monkeypatch):
    monkeypatch.setenv("HIFIPUSHIE_PATTERN_GATE_DIR", str(tmp_path / "gate"))
    monkeypatch.delenv(cc.GATE_ENV_OVERRIDE, raising=False)
    return tmp_path


def _flat(Bp, body=None, knit=True, design=DESIGN, g=None):
    d = garment_design.resolve(design) if design else None
    return {r["id"]: r for r in flat.flat_rows(Bp, body or _body(), "tee", d, knit, g)}


def _res(Bp, body=None):
    body = body or _body()
    return {"pieces": Bp, "pieces_full": Bp, "body": body, "A": np.zeros((3, 3)), "mesh": {},
            "gate_keys": {"pattern": cc.pattern_hash(Bp), "body": cc.body_hash({"V": body.V, "F": body._faces}), "name": "m:tee"}}


def _gate(res, monkeypatch, **kw):
    """The record on the flat rows alone (the start has its own tests, on real meshes)."""
    monkeypatch.setattr(pg, "start_rows", lambda *a, **k: [])
    return pg.pattern_gate("m", "tee", SPEC, res=res, **{"refs": REFS, **QUIET, **kw})


# ------------------------------------------------------------------ the flat pattern


def test_the_tee_passes_with_its_numbers(tee):
    rows = _flat(tee)
    assert {r["status"] for r in rows.values()} <= {"PASS", "INFO"}, rows
    assert rows["girth_chest"]["ours"] == {"garment_mm": 1064.7, "body_mm": 967.9, "ease_pct": 10.0}
    assert {"complete", "details", "closed", "seams", "truing", "girth_waist", "girth_hips", "girth_upper_arm.L",
            "girth_upper_arm.R"} <= set(rows)


def test_a_shortened_seam_fails(tee):
    P = tee["pieces"]["front"]["P"]
    P[:, 1] = np.where(P[:, 1] < -0.45, P[:, 1] + 0.03, P[:, 1])  # the front hem 3 cm up: its sides too short for the back's
    r = _flat(tee)["seams"]
    assert r["status"] == "FAIL" and "front" in r["why"] and "mm, ease" in r["why"]


def test_notches_apart_fail():
    bp = {"pieces": {"front": cc._panel("front", 0.5, 0.25), "back": cc._panel("back", 0.5, 0.27)},
          "seams": [("front:bl>tl", "back:bl>tl")]}
    r = flat.seam_row(bp)
    assert r["status"] == "FAIL" and "notches apart" in r["why"] and "20" in r["why"]
    bp["pieces"]["back"] = cc._panel("back", 0.5, 0.252)
    assert flat.seam_row(bp)["status"] == "PASS"


def test_an_untrue_seam_end_fails(tee):
    pc = tee["pieces"]["front"]
    i = pc["names"]["cfHem"]
    pc["P"][i] = pc["P"][i] + [0.0, 0.08]  # the front's hem rises to its middle: a corner at each side seam
    assert _flat(tee)["truing"]["status"] == "FAIL"


@pytest.mark.parametrize("gone, row, word", [("back", "closed", "front"), ("sleeve.R", "complete", "0 on the right"),
                                             ("neckband", "details", "rib_neckband")])
def test_a_dropped_piece_fails(tee, gone, row, word):
    """As cloth.pieces drops one: its seams go with it, silently."""
    del tee["pieces"][gone]
    tee["seams"] = [s for s in tee["seams"] if gone not in {n for side in s for n in flat._names(side)}]
    r = _flat(tee)[row]
    assert r["status"] == "FAIL" and word in r["why"], r


def test_a_piece_the_garment_drops_on_purpose_is_said_not_failed(tee):
    del tee["pieces"]["neckband"]
    tee["seams"] = [s for s in tee["seams"] if "neckband" not in str(s)]
    assert _flat(tee, g={"drop": ["neckband"]})["details"]["status"] == "WARN"


def test_a_seam_naming_a_missing_piece_fails_and_does_not_crash(tee):
    del tee["pieces"]["neckband"]
    rows = _flat(tee)
    assert rows["complete"]["status"] == "FAIL" and rows["girths"]["status"] == "UNMEASURED"


def test_every_dropped_seam_fails(tee):
    for i, s in enumerate(tee["seams"]):
        rows = _flat(dict(tee, seams=tee["seams"][:i] + tee["seams"][i + 1:]))
        assert any(r["status"] == "FAIL" for r in rows.values()), s


def test_a_detail_chosen_away_but_still_drafted_fails(tee):
    d = dict(DESIGN, details=dict(DESIGN["details"], collar="none"))
    r = _flat(tee, design=d)["details"]
    assert r["status"] == "FAIL" and "neckband" in r["why"]


def test_no_design_sheet_is_unmeasured(tee):
    assert _flat(tee, design=None)["details"]["status"] == "UNMEASURED"


@pytest.mark.parametrize("chest, knit, status", [(1064.7, False, "WARN"), (1075.0, False, "FAIL"), (1100.0, True, "FAIL")])
def test_chest_against_the_body(tee, chest, knit, status):
    b = _body()
    b.m["mm"]["chest"] = chest
    assert _flat(tee, b, knit)["girth_chest"]["status"] == status


def test_a_fitted_knit_may_be_smaller_than_the_body(tee):
    b = _body()
    b.m["mm"]["chest"] = 1064.7 / 0.97
    fitted = dict(DESIGN, fit="fitted")
    lo = garment_design.resolve(fitted)["fit_bands"]["chest"][0]
    assert lo < -0.03
    assert _flat(tee, b, True, fitted)["girth_chest"]["status"] == "PASS"
    assert _flat(tee, b, False, fitted)["girth_chest"]["status"] == "FAIL"


def test_a_sleeve_smaller_than_the_arm_fails(tee):
    b = _body()
    b.m["mm"]["biceps"] = 345.0
    assert _flat(tee, b)["girth_upper_arm.L"]["status"] == "FAIL"


def test_known_answers():
    names = ["hifipushie.pattern_gate_flat.open_edges", "hifipushie.pattern_gate_flat.grade_girth"]
    assert set(names) <= set(validated.GATE_MEASURES)
    assert validated.run(names) == {n: "ok" for n in names}


# ------------------------------------------------------------------ the fitted start


def _sheets(n=11, dx=0.02):
    """Two flat square panels side by side, sewn along their shared edge: a start with nothing wrong."""
    gx, gy = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    uv = np.c_[gx.ravel(), gy.ravel()] * dx
    q = np.array([[i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1] for i in range(n - 1) for j in range(n - 1)])
    F = np.r_[q[:, [0, 1, 2]], q[:, [0, 2, 3]]]
    w = (n - 1) * dx
    X = np.r_[np.c_[uv, np.zeros(len(uv))], np.c_[uv + [w, 0], np.zeros(len(uv))]]
    sew = np.c_[np.arange(n) + (n - 1) * n, np.arange(n) + n * n]
    P = np.array([[0.0, 0.0], [0.0, w], [w, w], [w, 0.0]])
    pcs = {k: dict(cc._panel(k, w), P=P.copy()) for k in ("front", "back")}
    M = {"names": ["front", "back"], "piece": np.repeat([0, 1], n * n), "F": np.r_[F, F + n * n], "uv": np.r_[uv, uv],
         "sew": sew, "sew_seam": np.zeros(n, int), "stitch": np.zeros((0, 2), int)}
    return {"mesh": M, "pieces": {"pieces": pcs, "seams": [("front:tr>br", "back:tl>bl")], "interfaced": []},
            "body": _body(), "A": X}


def _start(res, **kw):
    return {r["id"]: r for r in start.start_rows(res, {"fabric": "jersey"}, **kw)}


def test_a_flat_start_passes():
    rows = _start(_sheets())
    assert {r["status"] for r in rows.values()} == {"PASS"}, rows


@pytest.mark.parametrize("mm, status", [(0.1, "FAIL"), (0.7, "WARN"), (3.0, "PASS")])
def test_crushed_cloth_is_graded_by_distance(mm, status):
    res = _sheets()
    X, n = res["A"], 11
    k = np.arange(n * n) // n
    top = k > 5  # the front's far part slid back over its near part, `mm` above it and facing the same way
    X[:n * n] = np.c_[np.where(top, (k - 6) * 0.02 + 0.01, k * 0.02), X[:n * n, 1], np.where(top, mm / 1000, 0.0)]
    X[n * n:] += [0.5, 0, 0]
    r = _start(res)["start_crushed"]
    assert r["status"] == status, r


def test_tangled_cloth_fails_away_from_seams_only():
    res = _sheets(n=21, dx=0.02)
    n = 21
    res["A"][n * n:] = np.c_[np.full(n * n, 0.151), res["mesh"]["uv"][n * n:, 1] + 0.003, res["mesh"]["uv"][n * n:, 0] - 0.205]
    r = _start(res)["start_crossing"]
    assert r["status"] == "FAIL" and r["ours"]["tangled"] > 0, r


def test_an_overstretched_start_fails_unless_the_job_lifts_it():
    res = _sheets()
    res["A"] = res["A"] * [1.5, 1.0, 1.0]
    assert _start(res)["start_stretch"]["status"] == "FAIL"
    assert _start(res, lifts=True)["start_stretch"]["status"] == "WARN"
    res["A"] = res["A"] * [1.5, 1.0, 1.0]
    assert _start(res, lifts=True)["start_stretch"]["status"] == "FAIL"


def test_a_seam_or_piece_missing_from_the_mesh_fails():
    res = _sheets()
    res["pieces"]["seams"].append(("front:bl>tl", "back:br>tr"))
    assert _start(res)["start_sewn"]["status"] == "FAIL"


def test_a_layered_garment_is_unmeasured_over_the_one_under_it():
    assert _start(dict(_sheets(), form_under={}))["over_garment"]["status"] == "UNMEASURED"


# ------------------------------------------------------------------ the record


def _submit(tmp, keys):
    jd = cloth_job.write(tmp / "job" / "sim", {"name": "m:tee"}, {"X": np.zeros((3, 3)), "F": np.array([[0, 1, 2]])})
    cloth_job.write_gate_keys(jd, keys)
    cloth_job.require_pattern_gate(jd)


def test_a_pass_opens_the_solver_for_this_pattern_only(gate, tee, monkeypatch):
    res = _res(tee)
    rec = _gate(res, monkeypatch)
    assert rec["status"] == "PASS" and cc.blocking(rec) == []
    _submit(gate, res["gate_keys"])
    with pytest.raises(cloth_job.SimNotSubmitted, match="pattern_gate.pattern_gate"):
        _submit(gate, dict(res["gate_keys"], pattern="another"))


def test_a_failing_rerun_takes_the_pass_back(gate, tee, monkeypatch):
    res = _res(tee)
    _gate(res, monkeypatch)
    res["body"].m["mm"]["chest"] = 1200.0
    assert _gate(res, monkeypatch)["status"] == "FAIL"
    with pytest.raises(cloth_job.SimNotSubmitted, match="girth_chest"):
        _submit(gate, res["gate_keys"])


def test_unmeasured_blocks_until_waived_by_name_with_a_reason(gate, tee, monkeypatch):
    res = _res(tee)
    rec = _gate(res, monkeypatch, refs=None)
    assert rec["status"] == "FAIL" and {"collar", "fabric"} <= {str(b).split(":")[0].split(" ")[-1] if isinstance(b, str)
                                                               else b["id"] for b in cc.blocking(rec)}
    with pytest.raises(cloth_job.SimNotSubmitted):
        _submit(gate, res["gate_keys"])
    names = [r["id"] for r in rec["rows"] if r["status"] == "UNMEASURED"]
    rec = _gate(res, monkeypatch, refs=None, waive={n: "no reference picture" for n in names[1:]})
    assert rec["status"] == "FAIL"
    rec = _gate(res, monkeypatch, refs=None, waive={n: "no reference picture" for n in names})
    assert rec["status"] == "PASS_WAIVED" and rec["waived"][names[0]] == "no reference picture"
    _submit(gate, res["gate_keys"])


@pytest.mark.parametrize("waive", [{"collar": " "}, {"collar": True}, {"no_such_row": "why"}])
def test_a_waiver_needs_a_real_row_and_words(gate, tee, monkeypatch, waive):
    with pytest.raises(ValueError):
        _gate(_res(tee), monkeypatch, waive=waive)
    assert not list(gate.rglob("*.json"))


def test_a_reference_that_disagrees_fails(gate, tee, monkeypatch):
    refs = copy.deepcopy(REFS)
    refs["targets"]["tee"]["collar"]["value"] = "shirt_collar"
    assert [r["status"] for r in _gate(_res(tee), monkeypatch, refs=refs)["rows"] if r["id"] == "collar"] == ["FAIL"]


@pytest.mark.parametrize("key", ["pattern", "body"])
def test_keys_of_something_else_write_nothing(gate, tee, monkeypatch, key):
    res = _res(tee)
    res["gate_keys"][key] = "0" * 20
    with pytest.raises(ValueError, match="no record written"):
        _gate(res, monkeypatch)
    assert not list(gate.rglob("*.json"))


@pytest.mark.skipif(not M0.exists(), reason="the M0 fit is only on the owner's machine")
def test_the_m0_tee_passes_whole(gate):
    d = pickle.loads(M0.read_bytes())
    body = _body(d["bodyV"], d["bodyT"])
    keys = dict(d["gate_keys"], body=cc.body_hash({"V": body.V, "F": body._faces}))
    res = dict(d, A=d["X"], mesh=d["M"], body=body, gate_keys=keys)
    rec = pg.pattern_gate("unjam_tee", "tee", SPEC, res=res, refs=REFS, **QUIET)
    rows = {r["id"]: r for r in rec["rows"]}
    assert rec["status"] == "PASS", cc.blocking(rec)
    assert rows["start_crushed"]["status"] == "WARN" and rows["start_crushed"]["ours"]["pairs"] == 4
    assert rows["start_crossing"]["ours"] == {"tangled": 0, "at_seams": 2, "pieces": []}
