"""DRESS ANSWER: dress_build's words. `text(model, garment, status, record, key, waive)`: the stage and its seconds,
which sim of the garment this is, what the check stopped on (each row: built, asked, why, what to change) or what the
settled cloth measures (the previous build's numbers beside), the waivers in the caller's own words, one "next:" line."""
from __future__ import annotations

import json
import re

from . import chain_jobs as cj, dress_facts, dress_job
from .dress_check import NO_REFERENCE, by_row, reading_ids

SAYS = {"queued": "starting", "drafting": "drafting the flat pattern on the body", "fitting": "fitting the pieces on the body",
        "checking": "checking the fitted start", "settling": "settling under gravity (one sim)", "reading": "measuring the settled cloth",
        "done": "settled"}
SIMON_GIRTH = {"girth_chest": "chestEase", "girth_waist": "waistEase", "girth_hips": "hipsEase"}
NO_EXPORT = ("A garment made by dress_build can't be exported yet: this drape and its pictures are where the route ends so far; "
             "export_garment and the other clothes steps know only garments built by chain_garment")
BLOCK_GIRTH = {"girth_chest": "chest_ease", "girth_waist": "chest_ease", "girth_hips": "hips_ease"}


def call(model: str, garment: str, tool: str = "dress_build", **more) -> str:
    """An example call; a "<...>" value is for the caller to fill in."""
    return f'call_tool("{tool}", {json.dumps(dict(name=model, garment=garment, **more))})'


# ------------------------------------------------------------------ what to change


def _off(r: dict) -> float | None:
    """mm the row's built number must grow by to reach what was asked."""
    m = re.search(r"(-?\d+(?:\.\d+)?) \+- ", str(r.get("target") or ""))
    ours = [v for v in (r.get("ours") or {}).values() if isinstance(v, (int, float))] if isinstance(r.get("ours"), dict) else []
    return float(m.group(1)) - sum(ours) / len(ours) if m and ours else None


def _more(by: float, unit: str = "") -> str:
    return f"{abs(by):.3f}{unit} {'higher' if by > 0 else 'lower'} than now"


def change(r: dict, design: dict, tape: dict) -> str:
    """What the design changes to move this row. A length's own option is worked out from the body's tape: the options
    are fractions of it, so the number is a first step, good to about a centimetre."""
    i, off = r["id"], _off(r)
    simon = (design or {}).get("from") == "simon" or (design or {}).get("kind") == "shirt" and not (design or {}).get("from")
    mm = tape or {}
    if r["status"] == "UNMEASURED":
        if r.get("ours") and i in ("sleeve_end", "body_length", "shoulder_width"):
            return 'say what it should be in design.targets ("sleeve_length": "long", "body_length": "hips", ...)'
        return "you compare it with your reference and waive it saying what you saw, or that there is no reference"
    if i == "body_length" and off is not None:
        if not simon:
            return f'design.targets.body_length: a level ("hips", or {{"to": "hips", "below": metres}}); it is {-off:+.0f} mm off now'
        if mm.get("hpsToWaistBack") and mm.get("waistToHips"):
            return f"design.pattern.options.lengthBonus {_more(off / (mm['hpsToWaistBack'] + mm['waistToHips']))}"
    if i == "sleeve_end" and off is not None:
        if not simon:
            asked = (sum(v for v in r["ours"].values()) / len(r["ours"]) + off) / 1000
            return f'the sleeve\'s own length: design.ops [{{"op": "sleeve", "length": {asked:.3f}}}], the target left as it is'
        if mm.get("shoulderToWrist"):
            return f"design.pattern.options.sleeveLengthBonus {_more(off / mm['shoulderToWrist'])}"
    if i == "shoulder_width" and off is not None and not simon and mm.get("hpsToShoulder"):
        return f"design.block_options.shoulder_ease {_more(off / (2 * mm['hpsToShoulder']))}; or targets.shoulder \"dropped\" if it should hang"
    if i == "target:neckline.depth" and not simon:
        try:
            deeper = (r["target"][0] + r["target"][1]) / 2 - float(r["ours"])
            return f'design.ops [{{"op": "neckline", "front": metres}}], {_more(deeper, " m")} (0 when there is none), the target left as it is'
        except (TypeError, ValueError, IndexError):
            pass
    if i in SIMON_GIRTH:
        k = f"design.pattern.options.{SIMON_GIRTH[i]}" if simon else f"design.block_options.{BLOCK_GIRTH[i]}"
        return f"{k} (a fraction of the body's girth), or another design.fit"
    if i.startswith("girth_upper_arm"):
        return "design.pattern.options.bicepsEase" if simon else 'the sleeve\'s biceps_ease (design.ops, {"op": "sleeve", "biceps_ease": ...})'
    if i == "seams":
        return ("two edges sewn together differ in length. The sleeve cap and its armhole: "
                + ("design.pattern.options.sleevecapEase" if simon else "design.targets.cap_ease, or the shoulder's width (block_options.shoulder_ease), which moves the armhole"))
    if i == "truing":
        return 'design.auto_true: true'
    if i.startswith("start_"):
        return "the pieces as fitted on the body can't start a sim there; another length or ease gives another fit: " + _pieces_options(r, simon)
    return "the row's reason says where"


def _pieces_options(r: dict, simon: bool) -> str:
    """The options that move the pieces a start row names, with their ranges."""
    ours = r.get("ours") if isinstance(r.get("ours"), dict) else {}
    named = " ".join(ours.get("pieces") or []) if isinstance(ours.get("pieces"), list) else ""
    named += r["id"].removeprefix("start_band_") if r["id"].startswith("start_band_") else ""
    if not simon:
        body = "targets.body_length, targets.chest_ease"
        sleeve = 'design.ops [{"op": "sleeve", "length": metres, "biceps_ease": fraction}] (a centimetre longer or shorter)'
        return "; ".join(([sleeve] if "sleeve" in named or not named else []) + ([body] if "sleeve" not in named else []))
    from . import design_schema as ds
    T = ds.fs_options("simon") or {}
    keys = (["cuffEase", "cuffLength", "sleeveLengthBonus"] if "cuff" in named else ["sleeveLengthBonus", "bicepsEase"] if "sleeve" in named
            else ["chestEase", "lengthBonus", "sleeveLengthBonus"])
    return "design.pattern.options " + ", ".join(f"{k} ({T[k]['min']:g}..{T[k]['max']:g}, {T[k]['default']:g} when not given)" if k in T else k for k in keys)


def row_text(r: dict, design: dict, tape: dict) -> str:
    from .cloth_check import cannot_waive
    ours = json.dumps(r["ours"], default=str) if isinstance(r.get("ours"), (dict, list)) else r.get("ours")
    out = f"  {r['status']} {r['id']}: built {ours if ours is not None else 'nothing to read'}; asked {r.get('target') or 'nothing'}"
    out += f". {r['why']}" if r.get("why") else ""
    return out[:700] + f"\n    change: {change(r, design, tape)}" + (" (can't be waived: it can't be built)" if cannot_waive(r) else "")


# ------------------------------------------------------------------ the answer


def _sims(rec: dict, key: str) -> str:
    c = dress_job.counts(rec, key)
    total = f"{c['finished']} finished, {c['failed']} failed"
    return f"sim {c['n']} of this garment ({total})" if c["n"] else f"no sim of this design yet (this garment's sims: {total})"


def _waived(waive: dict) -> list:
    return ["waived, in your words: " + "; ".join(f"{k}: {v}" for k, v in waive.items())] if waive else []


def _gate_text(model, garment, st, waive, design) -> list:
    from .cloth_check import _waived as is_waived, cannot_waive
    ours = by_row(waive, st["rows"])
    rows = [r for r in st["rows"] if r["status"] in ("FAIL", "UNMEASURED") and not is_waived(r, ours)]
    wrong, unread = ([r for r in rows if (r["status"] == "FAIL") == f] for f in (True, False))
    out = [f"stopped before the sim by {st['stopped_by']}: {len(wrong)} rows fail, {len(unread)} were never compared with anything"]
    out += [row_text(r, design, st.get("tape")) for r in wrong + unread]
    ok = [r["id"] for r in st["rows"] if r["status"] == "PASS"]
    out.append(f"  pass: {', '.join(ok) or 'none'}")
    out += [f"  worth knowing: {r['id']}: {r['why']}" for r in st["rows"] if r["status"] == "WARN"]
    can = [r["id"] for r in rows if not cannot_waive(r)]
    if st["stopped_by"] == "the flat pattern":
        out.append("  the fitted start isn't checked yet: its rows (start_...) come after the fit")
    out += _waived(waive)
    picture = [i for i in can if i in reading_ids()]
    if len(picture) > 1:  # (one sentence for all of them, when there is no picture)
        out.append(f"  no picture to compare with? waive {{\"{NO_REFERENCE}\": why}} accepts {', '.join(picture)} at once")
    ask = {i: "<why, in your own words>" for i in ([NO_REFERENCE] + [c for c in can if c not in picture] if len(picture) > 1 else can)}
    form = call(model, garment, waive=dict(waive, **ask))
    nxt = "change the design where rows FAIL (garment_spec={\"design\": the whole design again})" if wrong else ""
    if can:
        nxt += ("; " if nxt else "") + f"accept what is meant or can't be compared: {form}"
    return out + ["next: " + nxt]


TANGLED = ("next: the solver found cloth through cloth that the check of the start passed. The same call would end the same way: change "
           "the design a little (a centimetre on a sleeve or a cuff's ease) and dress_build again; report the text above, the check should have named it")


def text(model: str, garment: str, st: dict, rec: dict, key: str, waive: dict | None = None, design: dict | None = None) -> str:
    stage, waive = st.get("stage", "queued"), waive or {}
    head, again = f"{model}:{garment}: ", "the same call"
    if stage == "gate_failed":
        g = _gate_text(model, garment, st, waive, design or {})
        return "\n".join([head + g[0] + f"; {_sims(rec, key)}"] + g[1:])
    if stage == "refused":
        return "\n".join([head + f"can't be built: {st.get('refused')}"] + _waived(waive) + ["next: change that, then dress_build again"])
    if stage == "failed":
        return "\n".join([head + f"the job failed while {st.get('at_stage') or 'working'} after {st.get('seconds', '?')} s; {_sims(rec, key)}: {st.get('error')}"]
                         + _waived(waive) + [TANGLED if "ntersection detected" in str(st.get("error")) else f"next: this is the tool's fault or the machine's, not the design's. {again} tries once more; if it "
                                             "fails the same way, report the text above"])
    if stage == "superseded":
        return head + f"stopped before its sim, because another design of this garment was asked for since.\nnext: {again} starts it again"
    out = [head + f"{SAYS.get(stage, stage)}" + (f", {st.get('seconds', cj.elapsed(st))} s in all, {st.get('sim_seconds')} s of it the sim and its wait for the machine"
                                               if stage == "done" else f" ({cj.elapsed(st)} s so far)") + f"; {_sims(rec, key)}"]
    if stage != "done":
        out += [f"  {st['note']}"] if st.get("note") else []
        out += _waived(waive)
        look = f"; {call(model, garment, 'dress_look')} already shows the fitted start" if stage in ("settling", "reading") else ""
        return "\n".join(out + [f"next: {again} again to wait for it (the flat pattern takes half a minute, the fit with its check 2-6 minutes, the sim about 2, more in a queue){look}"])
    prev = dress_job.previous(rec, key)
    out += ["  " + ln for ln in dress_facts.lines(st["facts"], prev and prev["facts"])]
    out += _opened(st.get("rows") or [])
    if prev:
        out.append(f"  (was: the garment's build of {prev['time']})")
    out += [f"  a reading, not a verdict: {r}" for r in dress_facts.readings(st["facts"], (design or {}).get("kind", ""))]
    return "\n".join(out + _waived(waive) + [NO_EXPORT, f"next: {call(model, garment, 'dress_look')} and judge the picture beside your reference: "
                                             "the numbers don't say whether it looks right"])


def _opened(rows: list) -> list:
    """What was changed in the fit before the sim: cloth it left through cloth, pulled back out."""
    o = next((r["ours"] for r in rows if r["id"] == "start_opened"), None)
    if not o or not o.get("spots"):
        return []
    return [f"  before the sim, {o['spots']} places where the fit left cloth through or against cloth were opened; cloth moved up to {o['most_mm']} mm"]


def built(model: str, garment: str) -> str | None:
    """What the clothes steps' tools say of a garment that only dress_build has made; None when it made none."""
    root = dress_job.folder(model, garment)
    if not (root / "record.json").exists() or not (key := dress_job.record(root)["current"]):
        return None
    stage = dress_job.live(root / "jobs" / key).get("stage", "queued")
    return (f"{model}:{garment} is made by dress_build (its last build: {SAYS.get(stage, stage.replace('_', ' '))}), not by the clothes steps. "
            f"{NO_EXPORT}.\nnext: {call(model, garment, 'dress_look')}")
