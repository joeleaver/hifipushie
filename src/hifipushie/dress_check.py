"""DRESS CHECK: what dress_build refuses before anything is saved or started.

    checked(model, garment, garment_spec) -> (spec, spec with it merged in, resolved design)     reasons(waive) -> {row id: why}

Whatever this route can't build, reads nowhere, or would silently change (an option cut to its range, a word where a number
belongs) is refused here in the caller's terms, naming the valid choices. The design sheet's own checks do the names
(design_schema, garment_design); this adds the ranges, the types and the keys the settle reads."""
from __future__ import annotations

import json

from . import store

KINDS = ("tee", "shirt")
ONLY = "dress_build makes tees and shirt bodies without a collar only, so far"
OTHERS = 'any other garment starts at garment_plan (guide(topic="cloth"))'
DESIGNS = 'guide(topic="tee") has a whole design for a tee and a shirt'
TAKES = '{"design": {...}, "color": "#rrggbb"}'
# the solver options a one-stage free settle reads (cloth_zozo; the rest belong to hangs, hangers and carried pieces)
ZOZO_KEYS = ("air_friction", "bend", "body_offset", "contact_gap", "dt", "poisson", "shear_model", "stitch_gap", "stitch_stiffness",
             "strain_limit", "young_mod")
NO_REFERENCE = "no_reference"
ROWS = ("complete", "closed", "seams", "truing", "details", "over_garment", "body_length", "back_length", "sleeve_end", "shoulder_width")
ROW_FAMILIES = ("start_", "girth_", "target:")


def checked(name: str, garment: str, garment_spec: dict | None) -> tuple[dict, dict, dict]:
    from . import design_schema, garment_design
    spec = store.load(name)
    if not spec.get("base"):
        raise ValueError(f"{name} has no realistic body (base) to dress: {ONLY}, on a human body (call_tool(\"human\", ...))")
    have = spec.get("cloth") or {}
    if garment not in have and not garment_spec:
        raise ValueError(f"no garment {garment!r} on {name} (have {', '.join(have) or 'none'}): give garment_spec={{\"design\": "
                         f"{{\"kind\": \"tee\", ...}}}}; {DESIGNS}")
    if garment_spec:
        _entry_keys(garment, garment_spec)
    new = store.edit(spec, [{"op": "set", "kind": "cloth", "name": garment, "value": garment_spec}]) if garment_spec else spec
    g = new["cloth"][garment]
    sheet = g.get("design")
    if not sheet:
        raise ValueError(f"{garment} has no \"design\": dress_build drafts from a design sheet ({DESIGNS}); {OTHERS}")
    if sheet.get("kind") not in KINDS:
        raise ValueError(f"{garment} is a {sheet.get('kind')}: {ONLY}; {OTHERS}")
    if g.get("over") or sheet.get("over"):
        raise ValueError(f"{garment} is worn over another garment: {ONLY}, next to the skin; {OTHERS}")
    design_schema.check_sheet(sheet, f"{garment} design")  # (refuses options this design's own route would never read)
    _values(garment, sheet)
    design = garment_design.resolve(sheet)
    if design["problems"]:
        raise ValueError(f"{garment}: this design can't be drafted: " + "; ".join(design["problems"]))
    collar = design["details"].get("collar", {}).get("choice", "none")
    if sheet["kind"] == "shirt" and collar != "none":
        raise ValueError(f"{garment}: the shirt has a collar ({collar}): {ONLY}. Set design.details.collar \"none\"; the collar "
                         "and its stand can't be added by this tool yet")
    return spec, new, design


def _entry_keys(garment: str, entry: dict) -> None:
    from . import cloth, garment_design
    bad = sorted(k for k in set(entry) - cloth.GARMENT_KEYS if not k.endswith("_source"))
    if inside := sorted(set(bad) & garment_design.SHEET_KEYS):
        raise ValueError(f"{garment}: {', '.join(inside)}: these belong inside \"design\". garment_spec is {TAKES}")
    if bad:
        raise ValueError(f"{garment}: garment_spec has no key {', '.join(bad)}; it is {TAKES}")
    zz = entry.get("zozo")
    if zz is not None:
        if not isinstance(zz, dict) or (odd := sorted(set(zz) - set(ZOZO_KEYS))):
            raise ValueError(f"{garment}: zozo (solver options) " + ("is an object" if not isinstance(zz, dict) else f"has no {', '.join(odd)}")
                             + f"; it takes {', '.join(ZOZO_KEYS)}. A garment needs none of them")
        for k, v in zz.items():
            if k != "shear_model" and not _number(v):
                raise ValueError(f"{garment}: zozo {k} is a number, got {v!r}")


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _values(garment: str, sheet: dict) -> None:
    """A number where the draft takes one, and a FreeSewing option inside the range the draft would cut it to."""
    from . import design_schema as ds, garment_design
    pat = garment_design.compile_sheet(sheet).get("pattern") or {}
    if pat.get("from") == "draft":
        block = ds.block_options(pat.get("block") or "bodice")
        for k, v in (sheet.get("block_options") or {}).items():
            if _number(block.get(k)) and not _number(v):
                raise ValueError(f"{garment} design block_options.{k} is a number ({ds.BLOCK_DOC.get(k) or f'default {block[k]}'}), got {v!r}")
        for i, op in enumerate(sheet.get("ops") or []):
            params = ds.op_table()[op["op"]]["params"]
            for k, v in op.items():
                if k in params and _number(params[k]["default"]) and not _number(v):
                    raise ValueError(f"{garment} design ops[{i}] ({op['op']}): {k} is a number, got {v!r}; {ds.takes(op['op'])}")
        return
    T = ds.fs_options(pat.get("from")) or {}
    for k, v in ((sheet.get("pattern") or {}).get("options") or {}).items():
        lo, hi = (T.get(k) or {}).get("min"), (T.get(k) or {}).get("max")
        if _number(v) and _number(lo) and _number(hi) and not lo <= v <= hi:
            raise ValueError(f"{garment} design pattern.options.{k} {v:g} is outside {lo:g}..{hi:g}: {ds._fs_doc(k, T[k])}")


def reading_ids() -> list:
    """The rows that compare a choice with a reference picture (the clothes checklist, without the lengths)."""
    from .design_targets import CHECKLIST_PATH
    from .pattern_gate_lengths import LENGTHS
    return [i["id"] for i in json.loads(CHECKLIST_PATH.read_text())["items"] if i["id"] not in LENGTHS]


def reasons(waive) -> dict:
    """The waivers, each a known row's id with a reason in words; "no_reference" stands for every choice nobody compared."""
    waive = waive or {}
    if not isinstance(waive, dict) or not all(isinstance(v, str) and v.strip() and not v.strip().startswith("<") for v in waive.values()):
        raise ValueError("waive: {row id: why you accept it}, each reason a sentence of your own")
    known = {*ROWS, *reading_ids(), NO_REFERENCE}
    if bad := sorted(k for k in waive if k not in known and not str(k).startswith(ROW_FAMILIES)):
        raise ValueError(f"waive: no check has a row {', '.join(map(str, bad))}. The rows a design stopped on are named in dress_build's "
                         f"answer; \"{NO_REFERENCE}\" accepts every choice there is no picture to compare with")
    return {str(k): v.strip() for k, v in waive.items()}


def by_row(waive: dict, rows: list) -> dict:
    """The waivers row by row: "no_reference" given to every choice of these rows that was not measured."""
    out = {k: v for k, v in waive.items() if k != NO_REFERENCE}
    if why := waive.get(NO_REFERENCE):
        ids = set(reading_ids())
        out = {**{r["id"]: why for r in rows if r["status"] == "UNMEASURED" and r["id"] in ids}, **out}
    return out
