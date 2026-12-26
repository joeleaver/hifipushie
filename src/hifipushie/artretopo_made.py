"""Artist retopo: what was made from what, inside one sculpt's folder (artretopo_state), by content.

made.json, always replaced whole: {"steps": {step: {"id": hash of its files, "of": {step it was made from: that id}}},
  "passed": [version, ...]                closed body cages, in order
  "attached": true | false}               a rig of one of them has moved its limbs: arms and a knee, or an animal's legs (retopo_rom)
Steps: props; cage -> low (press) -> bake -> fill -> final (assemble) -> rig (of final, bake, or low: the early rig; or of painted: the
finished body with its paint or its frame changed since, given to retopo_armature) -> rom, lod; part cages the same way (cage:<part> -> low:<part>), both also of the body (low) when the cage was clipped to it.

A step first drops its own mark (`begin`), writes its files, then sets the mark (`done`). Killed in between, its files
have no mark and whoever needs them is told to run it again: half-written files are never taken for finished ones (a
step also writes files FILES does not list, a prop's maps: only the missing mark tells of those). `require` refuses a step whose files
changed since or whose source was made again. (No dates anywhere: a copied or touched file is what its content is.)"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .artretopo_state import locked, write_json

FILES = {"props": ("props.json", "high_body.ply"), "cage": ("cage.ply", "cage_pinned.json", "cage_seams.json", "cage_groups.json", "cage_lines.json", "cage_drawn.json", "cage_bag.json"),
         "low": ("low.ply", "low_seams.json", "low_groups.json", "low_invented.json", "lod1.ply", "lod1_seams.json", "lod1_groups.json", "low_bag.json"),
         "bake": ("low_uv.glb", "color.png", "normal.png"), "fill": ("filled/",), "final": ("final.glb",), "painted": ("painted.glb",), "rig": ("rigged.blend", "rigged.glb", "rig.json"),
         "rom": ("rom.json",), "lod": ("lod1_rigged.glb",)}
TOOL = {"props": "retopo_primitives", "cage": "retopo_cage", "low": "retopo_press", "bake": "retopo_bake",
        "fill": "retopo_fill", "final": "retopo_assemble", "painted": "retopo_armature", "rig": "retopo_armature", "rom": "retopo_rom", "lod": "retopo_lod"}


def files(step: str) -> tuple:
    """a step's files; "x/" stands for every file in x"""
    kind, _, part = step.partition(":")
    if not part:
        return FILES[kind]
    stem = f"part_{part}_cage" if kind == "cage" else f"part_{part}_low"
    return tuple(f"{stem}{e}" for e in (".ply", "_pinned.json", "_seams.json", "_groups.json", "_invented.json", "_lines.json", "_drawn.json"))


def read(w: Path) -> dict:
    f = w / "made.json"
    return json.loads(f.read_text()) if f.exists() else {"steps": {}, "passed": [], "attached": False}


def ident(w: Path, step: str) -> str:
    h = hashlib.sha256()
    for f in files(step):
        for p in sorted((w / f).glob("*")) if f.endswith("/") else [w / f]:
            if p.exists():
                h.update(str(p.relative_to(w)).encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()[:16]


def begin(w: Path, step: str, *of) -> dict:
    """before a step writes: its sources must be good; its own mark goes. Returns the sources' ids, for `done`"""
    require(w, *of)
    with locked(w):
        m = read(w); src = {s: m["steps"][s]["id"] for s in of}
        if m["steps"].pop(step, None):
            write_json(w / "made.json", m)
    return src


def done(w: Path, step: str, of: dict, passed: int | None = None):
    """after its last file: of = what `begin` returned; passed: a closed body cage's version"""
    i = ident(w, step)
    with locked(w):
        m = read(w); m["steps"][step] = {"id": i, "of": of}
        if passed is not None:
            m["passed"].append(passed)
        write_json(w / "made.json", m)


def fault(w: Path, step: str, strict: bool = False) -> str | None:
    """why this step's files can't be used, or None. strict: its cage must also still be the current one"""
    m = read(w)["steps"]; tool = TOOL[step.partition(":")[0]]
    if step not in m:
        return f"{files(step)[0]} is not there, was not finished or had faults: run {tool}"
    if ident(w, step) != m[step]["id"]:
        return f"{files(step)[0]} (or a file beside it) changed since {tool} wrote it: run {tool} again"
    for src, i in m[step]["of"].items():
        if src.startswith("cage") and not strict:        # a newer cage, not pressed yet, takes nothing from the last press
            continue
        if src == "low" and src not in m:                                        # the body's press was killed or is due
            return fault(w, src, strict)
        if src == "low" and ":" in step and m[src]["id"] != i:
            p = step.partition(":")[2]
            return (f"the part {p} was clipped to another body than the low.ply here now: run retopo_cage(part=\"{p}\") and "
                    f"retopo_press(part=\"{p}\") again")
        if src not in m or m[src]["id"] != i:
            return f"{files(step)[0]} was made from another {files(src)[0]} than the one here now: run {tool} again"
        why = fault(w, src, strict)
        if why:
            return why
    return None


def require(w: Path, *steps, strict: bool = False):
    for s in steps:
        why = fault(w, s, strict)
        if why:
            raise ValueError(f"{w.parent.name}: {why}")


def props(w: Path) -> dict | None:
    """props.json, or None when no props were cut; a half-cut one is refused"""
    if not (w / "props.json").exists() and "props" not in read(w)["steps"]:
        return None
    require(w, "props"); return json.loads((w / "props.json").read_text())


def attached(w: Path):
    with locked(w):
        m = read(w); m["attached"] = True; write_json(w / "made.json", m)


def gate_shut(w: Path, limit: int) -> list:
    """the versions of the closed body cages when there are `limit` or more and no rig of one has moved yet; else []"""
    m = read(w)
    return m["passed"] if len(m["passed"]) >= limit and not m["attached"] else []
