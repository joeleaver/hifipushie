"""The pattern gate's length and target rows (pattern_gate_lengths.py), and its flat rows on drafts other than the tee:
Simon's shirt with and without its collar, a hoodie. No sims, no renders."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from hifipushie import cloth, garment_design, pattern_gate_flat as flat, pattern_gate_lengths as lengths

from test_pattern_gate_check import DESIGN, TAPE, _body

SHIRT = {"design": {"kind": "shirt", "from": "simon", "fabric": "cotton_shirting",
                    "details": {"collar": "shirt_collar", "front_closure": "buttons", "pockets": "none"}}}


def _draft(g):
    try:
        return cloth.pieces(cloth.expanded(g), TAPE)
    except (RuntimeError, FileNotFoundError) as e:  # (no Node / FreeSewing pack and no cached draft)
        pytest.skip(f"FreeSewing unavailable: {e}")


@pytest.fixture(scope="module")
def shirt():
    return _draft(SHIRT)


def _tee(**kw):
    d = dict(DESIGN, **kw)
    return cloth.pieces({"design": d}, TAPE), d


def _rows(Bp, sheet, readings=None):
    return {r["id"]: r for r in lengths.length_rows(Bp, _body(), sheet, readings)}


# ------------------------------------------------------------------ lengths


def test_the_tees_lengths_are_what_its_sheet_says():
    rows = _rows(*_tee())
    assert {k: r["status"] for k, r in rows.items()} == {"body_length": "PASS", "sleeve_end": "PASS", "shoulder_width": "PASS"}
    assert rows["sleeve_end"]["ours"] == {"sleeve.L_mm": 180, "sleeve.R_mm": 180}


def test_a_declared_target_the_draft_misses_fails():
    """M0's sheet with targets, drafted with a 0.9 m sleeve and to the waist."""
    ops = [DESIGN["ops"][0], {"op": "sleeve", "length": 0.9}]
    Bp, d = _tee(ops=ops, block_options=dict(DESIGN["block_options"], length={"to": "waist"}),
                 targets={"sleeve_length": "short", "body_length": "hips"})
    rows = _rows(Bp, d)
    assert rows["sleeve_end"]["status"] == rows["body_length"]["status"] == "FAIL"
    assert "sheet's target" in rows["body_length"]["why"]


def test_a_piece_cut_short_of_the_sheets_own_length_fails():
    Bp, d = _tee()
    for n in ("front", "back"):
        P = Bp["pieces"][n]["P"]
        P[:, 1] = np.maximum(P[:, 1], -0.36)
    r = _rows(Bp, d)["body_length"]
    assert r["status"] == "FAIL" and r["ours"] == {"centre_back_mm": 360}


@pytest.mark.parametrize("t_hem, t_sleeve, status", [(0.28, -0.42, "PASS"), (0.6, 0.9, "FAIL")])
def test_lengths_against_a_reading(t_hem, t_sleeve, status):
    """The hem 0.28 of the way waist -> knee is 645 mm down; the sleeve ends 0.42 of a forearm above the elbow, 180 mm."""
    Bp, _ = _tee()
    reads = {"body_length": {"visible": True, "t": t_hem, "anchor": ["waist", "knee.L"]},
             "sleeve_end": {"visible": True, "t": t_sleeve, "anchor": ["elbow.L", "wrist.L"]}}
    rows = _rows(Bp, None, reads)
    assert rows["body_length"]["status"] == rows["sleeve_end"]["status"] == status, rows
    assert _rows(Bp, DESIGN, reads)["body_length"]["status"] == status  # (the sheet agreeing does not hide the reading)


def test_a_length_nobody_states_or_that_cannot_be_compared_is_unmeasured():
    Bp, _ = _tee()
    rows = _rows(Bp, None)
    assert rows["body_length"]["status"] == rows["sleeve_end"]["status"] == "UNMEASURED"
    odd = _rows(Bp, DESIGN, {"body_length": {"visible": True, "value": "long"}, "sleeve_end": {"visible": True, "value": 0.2}})
    assert odd["body_length"]["status"] == odd["sleeve_end"]["status"] == "UNMEASURED"
    del Bp["pieces"]["back"]["names"]["cbHem"]
    assert _rows(Bp, DESIGN)["body_length"]["status"] == "UNMEASURED"


def test_a_missing_sleeve_and_a_shoulder_that_is_not_the_bodys_fail():
    Bp, d = _tee()
    assert _rows(Bp, d, {"shoulder_width": {"visible": True, "width_m": 0.60}})["shoulder_width"]["status"] == "FAIL"
    for k in ("shoulder", "shoulder.m"):
        for n in ("front", "back"):
            pc = Bp["pieces"][n]
            pc["P"][pc["names"][k]] *= [1.2, 1.0]
    assert _rows(Bp, d)["shoulder_width"]["status"] == "FAIL"
    for n in ("sleeve.L", "sleeve.R"):
        del Bp["pieces"][n]
    assert _rows(Bp, dict(d, targets={"sleeve_length": "short"}))["sleeve_end"]["status"] == "FAIL"


def test_the_other_targets_are_measured():
    tg = {"chest_ease": 0.10, "neckband_width": 0.016, "hem_shape": "straight", "neckline": {"style": "crew", "depth": 0.127},
          "cuff_height": 0.06, "fit": "regular"}
    Bp, d = _tee()
    st = lambda t: {r["id"][7:]: r["status"] for r in lengths.target_rows(Bp, _body(), dict(d, targets=t))}
    assert st(tg) == {"chest_ease": "PASS", "neckband_width": "PASS", "hem_shape": "PASS", "neckline.style": "PASS",
                      "neckline.depth": "PASS", "cuff_height": "UNMEASURED"}
    off = st({"chest_ease": 0.2, "neckband_width": 0.03, "hem_shape": "shirttail", "neckline": {"style": "hood", "depth": 0.2}})
    assert set(off.values()) == {"FAIL"} and len(off) == 5


# ------------------------------------------------------------------ other drafts


def _closed(Bp):
    return [r["status"] for r in (flat.closed_row(Bp), flat.complete_row(Bp))]


def _every_drop_fails(Bp):
    assert _closed(Bp) == ["PASS", "PASS"], flat.closed_row(Bp)["why"]
    for i, s in enumerate(Bp["seams"]):
        assert "FAIL" in _closed(dict(Bp, seams=Bp["seams"][:i] + Bp["seams"][i + 1:])), s


def test_every_seam_of_the_shirt_is_looked_for(shirt):
    """The yoke's seam to the back and the sleeve plackets' slits among them."""
    _every_drop_fails(shirt)
    open_yoke = dict(shirt, seams=[s for s in shirt["seams"] if "cbYoke" not in str(s)])
    assert "armholeYokeSplit" in flat.closed_row(open_yoke)["why"]


def test_a_slit_may_stay_open_only_where_a_fastened_cuff_laps_it(shirt):
    laps = [c for c in shirt["closures"] if c["kind"] == "lap"]
    assert {c["name"] for c in laps} == {"placket.L", "placket.R"}
    for left in ([c for c in shirt["closures"] if c not in laps],                             # nobody says it laps
                 [c for c in shirt["closures"] if not c["over"].startswith("cuff")],          # the cuff has no button
                 [dict(c, state="open", closed=[False] * len(c["closed"])) if c["over"].startswith("cuff") else c
                  for c in shirt["closures"]]):                                              # it is worn undone
        r = flat.closed_row(dict(shirt, closures=left))
        assert r["status"] == "FAIL" and "sleeve.L: cuffLeftCusp" in r["why"], r


def test_every_seam_of_a_hoodie_is_looked_for():
    _every_drop_fails(_draft({"design": {"kind": "hoodie"}}))


def test_the_jackets_centre_back_and_panel_seams_are_looked_for():
    _every_drop_fails(_draft({"pattern": {"from": "jaeger"}}))


def test_the_shirt_drafts_without_its_collar():
    """A dropped piece's seams go with it, before the draft is trued."""
    g = dict(SHIRT, drop=["collar", "stand"])
    Bp = _draft(g)
    assert not {"collar", "stand"} & set(Bp["pieces"])
    _every_drop_fails(Bp)
    rows = {r["id"]: r for r in flat.flat_rows(Bp, _body(), "shirt", garment_design.resolve(SHIRT["design"]), False, g)}
    assert rows["truing"]["status"] == rows["seams"]["status"] == "PASS", rows["truing"]["why"] + rows["seams"]["why"]
    assert rows["details"]["status"] == "WARN"
