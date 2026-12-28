"""Tees and shirt bodies in one step: dress_build (design -> pattern -> check -> one sim) and dress_look (the drape on the
body). The logic: dress_job.py (the job, the record), dress_settle.py (the sim), dress_facts.py, dress_answer.py,
dress_look.py. Every other garment goes by tools_cloth.py's steps."""
from __future__ import annotations

import time
from pathlib import Path

from . import store
from .mcp_app import mcp
from .tool_common import _out, _spec_arg

KINDS = ("tee", "shirt")
ONLY = "dress_build makes tees and shirt bodies without a collar only, so far"
OTHERS = 'any other garment starts at garment_plan (guide(topic="cloth"))'


def _checked(name: str, garment: str, garment_spec: dict | None) -> tuple[dict, dict, dict]:
    """(the model's spec, the same with garment_spec merged in, the resolved design); refuses what this route can't build,
    before anything is saved."""
    from . import design_schema, garment_design
    spec = store.load(name)
    if not spec.get("base"):
        raise ValueError(f"{name} has no realistic body (base) to dress: {ONLY}, on a human body (call_tool(\"human\", ...))")
    have = spec.get("cloth") or {}
    if garment not in have and not garment_spec:
        raise ValueError(f"no garment {garment!r} on {name} (have {', '.join(have) or 'none'}): give garment_spec={{\"design\": "
                         "{\"kind\": \"tee\", ...}}; guide(topic=\"dress_build\") has a whole design for a tee and a shirt")
    new = store.edit(spec, [{"op": "set", "kind": "cloth", "name": garment, "value": garment_spec}]) if garment_spec else spec
    g = new["cloth"][garment]
    sheet = g.get("design")
    if not sheet:
        raise ValueError(f"{garment} has no \"design\": dress_build drafts from a design sheet; {OTHERS}")
    if sheet.get("kind") not in KINDS:
        raise ValueError(f"{garment} is a {sheet.get('kind')}: {ONLY}; {OTHERS}")
    if g.get("over") or sheet.get("over"):
        raise ValueError(f"{garment} is worn over another garment: {ONLY}, next to the skin; {OTHERS}")
    design_schema.check_sheet(sheet, f"{garment} design")  # (refuses options this design's own route would never read)
    design = garment_design.resolve(sheet)
    if design["problems"]:
        raise ValueError(f"{garment}: this design can't be drafted: " + "; ".join(design["problems"]))
    collar = design["details"].get("collar", {}).get("choice", "none")
    if sheet["kind"] == "shirt" and collar != "none":
        raise ValueError(f"{garment}: the shirt has a collar ({collar}): {ONLY}. Set design.details.collar \"none\"; the collar "
                         "and its stand can't be added by this tool yet")
    return spec, new, design


def _reasons(waive) -> dict:
    waive = _spec_arg(waive) or {}
    if not isinstance(waive, dict) or not all(isinstance(v, str) and v.strip() and not v.strip().startswith("<") for v in waive.values()):
        raise ValueError("waive: {row id: why you accept it}, each reason a sentence of your own")
    return {str(k): v.strip() for k, v in waive.items()}


@mcp.tool(structured_output=False)
def dress_build(name: str, garment: str, garment_spec: dict | None = None, waive: dict | None = None, wait: float = 50.0):
    """MAKE A TEE or a SHIRT BODY and dress the character in it: one design in, the sewn garment settled on the body out.
    Tees and shirt bodies without a collar only, so far. garment_spec: {"design": {...}, "color", ...} saved on the model;
    each key you give replaces that whole key, null removes it. A JOB: pattern, its check, the fit on the body, one sim
    under gravity; call again with the same arguments to wait. A failing check stops it before the sim and says what to
    change; waive={row id: why} accepts a row in your own words. Whole designs to start from: guide(topic="dress_build")."""
    from . import dress_answer, dress_job
    if not 0 <= float(wait) <= 280:
        raise ValueError(f"wait {wait}: seconds, 0 .. 280; call again to go on waiting")
    garment_spec = _spec_arg(garment_spec)
    if garment_spec is not None and not isinstance(garment_spec, dict):
        raise ValueError('garment_spec is an object: {"design": {...}, "color": "#rrggbb"}')
    reasons = _reasons(waive)
    old, new, design = _checked(name, garment, garment_spec)
    if new != old:
        store.save(name, new, note=f"dress_build {garment}")
        new = store.load(name)  # (as every later call reads it: the job's key)
    t = time.time()
    d, st = dress_job.ask(name, garment, new, reasons)
    while st.get("stage") in dress_job.RUNNING and time.time() - t < float(wait):
        time.sleep(min(1.0, max(0.05, float(wait) - (time.time() - t))))
        st = dress_job.live(d)
    out = dress_answer.text(name, garment, st, dress_job.record(dress_job.folder(name, garment)), d.name, reasons,
                            {"kind": design["kind"], "from": design["from"]})
    if st.get("stage") == "failed":
        dress_job.told(d)
    return out


@mcp.tool(structured_output=False)
def dress_look(name: str, garment: str, views: list[str] | None = None, focus: str | None = None, compare: str | None = "previous",
               references: list[str] | None = None, size: int = 760, save: str | None = None):
    """Look at a dress_build garment on the body: raw clay, front, side and back in one picture, the previous build under
    it in the same frame. views: front, side, back, side_r; focus: neck, shoulder, sleeve, cuff or hem, close up;
    compare=None leaves the previous build out; references: picture paths, shown between the two. Before a sim has
    finished it shows the fitted start and says so."""
    from . import dress_answer, dress_job, dress_look as dl
    views = list(views or ("front", "side", "back"))
    if bad := [v for v in views if v not in dl.VIEWS]:
        raise ValueError(f"views {bad}: any of {', '.join(dl.VIEWS)}")
    if focus is not None and focus not in dl.FOCUS:
        raise ValueError(f"focus {focus!r}: one of {', '.join(dl.FOCUS)}, or none for the whole garment")
    if compare not in (None, "previous"):
        raise ValueError(f"compare {compare!r}: \"previous\" or null")
    if not 200 <= int(size) <= 1600:
        raise ValueError(f"size {size}: a view's height in pixels, 200 .. 1600")
    if gone := [r for r in references or [] if not Path(r).is_file()]:
        raise ValueError(f"references: no picture at {', '.join(gone)}")
    root = dress_job.folder(name, garment)
    rec = dress_job.record(root)
    key = rec["current"]
    build = dress_answer.call(name, garment)
    if key is None:
        return f"{name}:{garment}: nothing built yet.\nnext: {build}"
    d = root / "jobs" / key
    st = dress_job.live(d)
    if dl.load(d) is None:
        return f"{name}:{garment}: nothing to see yet: the last build is at the stage \"{st.get('stage')}\", before its fit.\nnext: {build}"
    prev = dress_job.previous(rec, key) if compare else None
    im, said = dl.look(d, (root / "jobs" / prev["key"], prev["time"]) if prev else None, views, focus, references or (), int(size))
    stage = st.get("stage")
    txt = [f"{name}:{garment}, {focus or 'whole garment'}, {', '.join(views)}; rows from the top: " + "; ".join(said)]
    if stage != "done":
        txt.append(f"the build is at the stage \"{stage}\": this is not a settled garment")
    if compare and not prev:
        txt.append("no earlier finished build to compare with")
    txt.append(f"next: judge it by eye against your reference; close views: focus={' | '.join(dl.FOCUS)}. A fault: change the design "
               f"and dress_build again" if stage == "done" else f"next: {build}")
    return [_out(im, save), "\n".join(txt)]
