"""The pattern check before a cloth sim (owner's rule C38: validate the pattern before simulating; what is not measured
blocks unless waived by name with a reason).

`pattern_gate(model, garment)` drafts and fits the garment (pattern_form.on_form, no sim; or takes that result as
`res`), measures the flat pattern and the fitted start, and writes the record cloth_job.require_pattern_gate looks up
before any solver runs, under that fit's own keys (res["gate_keys"]). Rows: {"id", "status", "ours", "target", "why"}:
  PASS / FAIL   measured. FAIL blocks
  UNMEASURED    could not be read, or needs a reference reading (`refs`) nobody gave. Blocks
  WARN          measured, off its band, but it can be built and simulated: advice, never blocks
  SIM           only the settled garment shows it: judged there, beside the reference
  INFO          a fact with no target
Row families: pattern_gate_flat.py (complete, details, closed, seams, truing, girth_*), pattern_gate_lengths.py
(body_length, sleeve_end, shoulder_width, target:*), pattern_gate_start.py (start_*), and `reading_rows` here (the
checklist's items for this kind). The drafting tools' own flat gate (draft_own_gate) is another thing: it checks a
FreeSewing draft against its step-1 declarations and writes no record.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np

from . import cloth_check as cc
from .pattern_gate_flat import flat_rows, row
from .pattern_gate_lengths import LENGTHS
from .pattern_gate_start import start_rows


# ------------------------------------------------------------------ the reference's items


def reading_rows(kind: str, design: dict | None, g: dict, targets: dict | None) -> list:
    """The checklist's items for this kind. A choice the pattern makes (collar, cuff, closure, what it is worn over,
    cloth) is compared with the reference reading, UNMEASURED without one. The lengths have their own rows
    (pattern_gate_lengths.py). The rest shows only on the settled garment."""
    from .design_targets import CHECKLIST_PATH
    chosen = {d: i["choice"] for d, i in ((design or {}).get("details") or {}).items()}
    fab = g.get("fabric")
    fab = (fab.get("kb") or fab.get("preset")) if isinstance(fab, dict) else fab
    out = []
    for it in json.loads(CHECKLIST_PATH.read_text())["items"]:
        if "*" not in it["kinds"] and kind not in it["kinds"]:
            continue
        i, m = it["id"], it.get("measure")
        if i in LENGTHS and (i != "back_length" or ((targets or {}).get(i) or {}).get("visible")):
            continue
        if m not in ("detail_choice", "over", "fabric", "placket_finish", "button_count", "has_belt"):
            out.append(row(i, "SIM", None, None, "judged on the settled garment beside the reference"))
            continue
        ours = {"over": g.get("over") or "none", "fabric": fab}.get(m, chosen.get(i, "none"))
        ref = (targets or {}).get(i) or {}
        if m in ("button_count", "has_belt"):
            out.append(row(i, "UNMEASURED", None, ref.get("value"), "not counted on a pattern: count them in the picture"))
        elif not ref.get("visible"):
            out.append(row(i, "UNMEASURED", ours, None, "the reference does not show it" if ref else
                            "no reference reading given (refs)"))
        else:
            ok = str(ref.get("value")) == str(ours)
            out.append(row(i, "PASS" if ok else "FAIL", ours, ref.get("value"), "" if ok else "not what the reference shows"))
    return out


# ------------------------------------------------------------------ the record


def _check_keys(res: dict, Bp: dict, g: dict, name: str) -> dict:
    """The fit's gate keys, once they are shown to be this garment's, pattern's and body's: a record written for anything
    else would let an unmeasured pattern through."""
    from . import cloth
    keys = res.get("gate_keys") or {}
    if not keys.get("pattern") or not keys.get("body"):
        raise ValueError("pattern_gate: this fit has no pattern keys (a garment drafted from no pattern has nothing to gate)")
    if keys.get("name") != name:  # (it would be judged by another garment's sheet and references)
        raise ValueError(f"pattern_gate: this fit is {keys.get('name')}, not {name}: no record written")
    if cc.pattern_hash(Bp) != keys["pattern"]:
        raise ValueError(f"pattern_gate: the pieces measured ({cc.pattern_hash(Bp)}) are not the ones the solver's job is "
                         f"keyed on ({keys['pattern']}): fit the garment again, no record written")
    b = res["body"]
    # (over another garment, or padded by a support, its own or its design table's, as cloth._build reads it: the fit's
    # body is not the source the key was made from)
    table = cloth.designs().get((g.get("pattern") or {}).get("from") or "") or {}
    plain = res.get("under") is None and res.get("form_under") is None and not g.get("support", table.get("support"))
    if plain and hasattr(b, "_faces") and cc.body_hash({"V": b.V, "F": b._faces}) != keys["body"]:
        raise ValueError("pattern_gate: this fit's body is not the one its keys name: fit the garment again, no record written")
    return keys


def pattern_gate(model: str, garment: str, spec: dict | None = None, waive: dict | None = None, res: dict | None = None,
                 refs: dict | str | Path | None = None, lifts: bool = False, log=print) -> dict:
    """Measure the garment's pattern and fitted start, write the record the solver path asks for, return it
    ("status": PASS | PASS_WAIVED | FAIL; "rows"; cloth_check.blocking(record) names what blocks). No sim, no render.
    waive: {row id: reason} for a FAIL / UNMEASURED row accepted by name; a row that can't be built stays FAIL
    (cloth_check.cannot_waive). res: pattern_form.on_form's result when you
    already have it (fitting takes minutes). refs: a reference reading, {"targets": {garment: {item: {"value",
    "visible"}}}} or its file. lifts: see start_rows; a record that holds only because of
    it ("needs_lift") opens the solver only for a job that carries releaseIdx."""
    from . import cloth, garment_design, pattern_form, store
    waive = dict(waive or {})
    for k, v in waive.items():
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"pattern_gate: waiving {k!r} needs its reason in words")
    spec = spec or store.load(model)
    g = cloth.expanded(spec["cloth"][garment])
    sheet = spec["cloth"][garment].get("design")
    design = garment_design.resolve(sheet) if sheet else None
    kind = design["kind"] if design else ""
    if isinstance(refs, (str, Path)):
        refs = json.loads(Path(refs).read_text())
    res = res if res is not None else pattern_form.on_form(model, garment, spec)
    Bp = res.get("pieces_full") or res["pieces"]
    keys = _check_keys(res, Bp, g, f"{model}:{garment}")
    knit = cloth.strain_limit_of({k: v for k, v in g.items() if k != "zozo"}) > pattern_form.KNIT_LIMIT
    readings = ((refs or {}).get("targets") or {}).get(garment)
    rows = flat_rows(Bp, res["body"], kind, design, knit, dict(g, design=sheet), readings) + start_rows(res, g, lifts)
    rows += reading_rows(kind, design, g, readings)
    unknown = sorted(set(waive) - {r["id"] for r in rows})
    if unknown:
        raise ValueError(f"pattern_gate: no row named {', '.join(unknown)} to waive (rows: {', '.join(r['id'] for r in rows)})")
    old = cc.read_record(keys["pattern"], keys["body"]) or {}
    rec = {"version": cc.GATE_VERSION, "model": model, "garment": garment, "kind": kind, "pattern": keys["pattern"],
           "body": keys["body"], "time": time.strftime("%Y-%m-%d %H:%M:%S"), "status": cc.verdict(rows, waive), "rows": rows,
           "waived": waive, "refs": bool(refs),
           "needs_lift": any(r["id"] == "start_stretch" and r["status"] == "WARN" for r in rows),
           "overrides": old.get("overrides", []),
           "start": hashlib.sha1(np.round(np.asarray(res["A"], float), 5).tobytes()).hexdigest()[:20]}
    path = cc.write_record(rec)
    log(f"pattern gate {model}:{garment}: {rec['status']} ({path})")
    for r in rows:
        if r["status"] in ("FAIL", "UNMEASURED", "WARN"):
            log(f"  {'waived ' if r['id'] in waive else ''}{r['status']} {r['id']}: {r['ours']}; wanted {r['target']}. {r['why']}")
    return rec
