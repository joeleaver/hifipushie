"""Artist retopo: the run's report (the blind-run kit's required output, docs/blind/artist_retopo.md).

report/ holds: final.glb, rigged.glb, rom_sheet.jpg, close_rom.jpg (+ close_mouth.jpg), final_cmp.jpg, wire_sheet.jpg,
rom.json, press.json, bake.json, lod1_rigged.glb, cage_check.json, input_check.json (the sculpt as it came), sculpt.json
(how the current one was made from it), joints.json, props.json (if any), every cage_v<N>.py, decisions.md (the artist's
own log) and report.md (what of the sculpt was left out, if anything; numbers; the file list)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import artretopo_leftout as leftout
from . import artretopo_made as made
from .artretopo_state import Run

FILES = ("final.glb", "rigged.glb", "lod1_rigged.glb", "bake_sheet.jpg", "close_custom.jpg", "rom_sheet.jpg",
         "close_rom.jpg", "close_mouth.jpg", "close_lids.jpg", "final_cmp.jpg", "wire_sheet.jpg",
         "rom.json", "rom_final.txt", "press.json", "bake.json", "cage_check.json", "joints.json",
         "props.json", "cage.py", "painted.glb")
NEED = ("final.glb", "rigged.glb", "lod1_rigged.glb", "rom_sheet.jpg", "final_cmp.jpg", "rom.json")


def write(name: str, decisions: str, out_dir: str | None = None) -> str:
    r = Run.open(name); d = r.w; out = Path(out_dir) if out_dir else d / "report"
    rigged = json.loads((d / "rig.json").read_text()) if (d / "rig.json").exists() else {}; lod = not rigged or bool(rigged.get("lods"))       # (pressed with after=0 there is none)
    miss = [f for f in NEED if not (d / f).exists() and (lod or f != "lod1_rigged.glb")]
    if miss:
        raise ValueError(f"not finished: {miss} missing (press, bake, fill, assemble, compare, rig, rom, lod first)")
    from .artretopo_steps import left_out, shipped_rig
    shipped_rig(d); made.require(d, "final", "rom", *(["lod"] if lod else []), strict=True)      # one character: every file of the same cage
    if len(decisions.strip()) < 200:
        raise ValueError("decisions: write the log (what you read off the sculpt, every loop decision and why, what "
                         "you changed after each look, what is still wrong): a few paragraphs at least")
    out.mkdir(parents=True, exist_ok=True)
    copied = []
    for f in [f for f in FILES if lod or f != "lod1_rigged.glb"] + list(p.name for p in sorted(d.glob("cage_v*.py"))):
        if (d / f).exists():
            shutil.copy(d / f, out / f); copied.append(f)
    first = r.state["sculpts"][r.origin()]          # the check of the sculpt as it came, and how this one was made from it
    (out / "input_check.json").write_text(json.dumps(first["report"], indent=1))
    (out / "sculpt.json").write_text(json.dumps({"id": r.cur, **r.entry}, indent=1)); copied += ["input_check.json", "sculpt.json"]
    (out / "decisions.md").write_text(decisions.strip() + "\n")
    J = lambda f: json.loads((d / f).read_text()) if (d / f).exists() else {}
    rom, press, bake, cage = J("rom.json"), J("press.json"), J("bake.json"), J("cage_check.json")
    reached = {k: bake[k] for k in ("extrusion", "reach") if k in bake}             # what the bake really reached; one of before 12-23 doesn't say
    lost = leftout.left_out_text(left_out(d, **reached), assumed=len(reached) < 2)
    L = [f"# {r.d.name}: artist retopo report", "", *([lost] if lost else []),
         f"- cage: {cage.get('quads')} quads, {cage.get('vertices')} verts, version {cage.get('version')} "
         f"({len(list(d.glob('cage_v*.py')))} versions), pinned {cage.get('pinned')}, seam edges {cage.get('seam_edges')}",
         f"- low: {press.get('low_faces')} quads, folds {press.get('folded')}, LOD1 {press.get('lod1_faces')} quads, "
         f"out of the sculpt's reach {press.get('unreached', '-')}",
         f"- bake: invented verts {bake.get('invented_verts')}, thin verts {bake.get('thin_verts')}, props {bake.get('props')}",
         f"- rig: {rom.get('rig', {}).get('bones')} bones, helpers {rom.get('rig', {}).get('helpers')}, jaw verts "
         f"{rom.get('rig', {}).get('jaw_verts')}, props on {rom.get('rig', {}).get('props')}", *([] if lod else ["- no LOD1: the rig has none"]),
         *(f"- range of motion not run: {s}" for s in rom.get("skipped", [])), "",
         "| pose | turned over (seen; LOD1) | folds | squashed < 0.5 | stretched > 1.8 | min | max | seam gap mm (LOD1) |", "|---|---|---|---|---|---|---|---|"]
    for k, v in rom.get("poses", {}).items():
        L.append(f"| {k} | {v.get('turned_over', '-')} ({v.get('turned_over_seen', '-')}; {v.get('lod1_turned_over', '-')}) | {v['folds']} | {v['squashed']} | {v['stretched']} | {v['min_ratio']} | {v['max_ratio']} | {v.get('seam_gap_mm', '-')} ({v.get('lod1_seam_gap_mm', '-')}) |")
    L += ["", "Files: " + ", ".join(copied + ["decisions.md"])]
    (out / "report.md").write_text("\n".join(L) + "\n")
    return f"report written to {out}:\n" + "\n".join(L)
