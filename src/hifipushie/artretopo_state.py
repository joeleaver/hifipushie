"""Artist retopo: which sculpt a character's run stands on. Nothing is ever overwritten.

FILES (a character lives in `<HIFIPUSHIE_HOME>/retopo/<name>/`, or any folder given as `name` with a "/"):
  state.json          THE record, the only file that says what is current:
                        {"layout": 2, "current": id, "concept": file name | null,
                         "four_legged": true | false (absent: not said),
                         "sculpts": {id: {"by": "start" | "align" | "clean" | "repose", "from": id | null,
                                          "how": {the call's numbers}, "report": {what it did}}}}
  concept-<hash>.*    the concept image
  <id>/               one folder per sculpt; id = the first 16 hex digits of the sha256 of its high.ply
    high.ply          the sculpt itself, read-only, never written again
    ...               EVERYTHING made from it (props, cage, press, bake, rig, rom, study pictures, made.json)

RULES
- A step that makes a sculpt (retopo_start, retopo_clean, retopo_repose) writes `<new id>/high.ply` (whole or not at
  all), then switches: ONE atomic replace of state.json (`Run.switch`), its last write. Killed before that: the old
  state, and at most a folder no record names. Killed after: the new one. There is nothing in between.
- What was made from a sculpt lies in that sculpt's folder, so it cannot carry over to another; going back to a
  sculpt (retopo_start with its file, or the same call again: the same content is the same id) finds its props, cages
  and passes as they were. Inside a folder, `made.json` (artretopo_made) ties cage -> press -> bake -> fill -> rig -> rom.
- What a sculpt IS is read from the record, never worked out from which files exist. A high.ply whose content is no
  longer its id's is refused (Run.open).
- A clean starts from the sculpt as it came (`origin`), a repose from the sculpt its last repose started from
  (`unturned`): neither is ever applied twice.
- A folder from before this layout (high.ply at the top, no state.json) is refused with what to do, and not touched.

WHO READS IT: every tool opens `Run.open(name)` (or `work(name)`, its current sculpt's folder) and hands that folder
to the Blender steps as "dir": artretopo_run (props, cage), artretopo_steps (framing, press, bake, fill, assemble,
compare, rig, rom, lod, check), artretopo_study (look, slices), artretopo_report, tools_retopo (measure, fit,
fit_cylinder, check input). Who reads the repose: the cage code's `repose` and the rig's bind, both from the current
sculpt's own entry."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

LAYOUT = 2


def folder(name: str) -> Path:
    if "/" in name:
        return Path(name)
    from . import store
    return store.HOME / "retopo" / name


def sha(f: Path) -> str:
    with open(f, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _beside(f: Path) -> Path:
    """a name of its own for a file being written (two calls at once never share one)"""
    return f.with_name(f"{f.name}.{uuid.uuid4().hex[:8]}.part")


def write_json(f: Path, value):
    """whole or not at all: on disk under another name first, then one rename"""
    tmp = _beside(f)
    with open(tmp, "w") as fh:
        fh.write(json.dumps(value, indent=1)); fh.flush(); os.fsync(fh.fileno())
    tmp.replace(f)


def _read(d: Path) -> dict:
    """the record; an empty one for a folder not started yet; an old layout or a newer one is refused"""
    f = d / "state.json"
    if f.exists():
        st = json.loads(f.read_text())
        if st.get("layout") != LAYOUT:
            raise ValueError(f"{d}: state.json is layout {st.get('layout')!r}, this version reads {LAYOUT}")
        return st
    if (d / "high.ply").exists():
        raise ValueError(
            f"{d} was made before sculpts were recorded (high.ply at its top, no state.json), so nothing says whether "
            "that high.ply is the sculpt as it came, cleaned or turned. It is left untouched and not read. Go on under "
            "a NEW name: retopo_start(name=<new>, mesh=<the PLY you know to be the sculpt>); its cage.py runs again "
            "with retopo_cage, its props.json numbers go to retopo_primitives, its joints.json to retopo_armature")
    return {"layout": LAYOUT, "current": None, "concept": None, "sculpts": {}}


class Run:
    """a character's folder with its record as read: `cur` the current id, `entry` its record, `w` its folder"""

    def __init__(self, d: Path):
        self.d = d; self.state = _read(d); self.cur = self.state["current"]
        self.entry = self.state["sculpts"].get(self.cur); self.w = d / self.cur if self.cur else None

    @classmethod
    def open(cls, name: str) -> "Run":
        r = cls(folder(name))
        if r.cur is None:
            raise ValueError(f"{r.d}: no sculpt yet; retopo_start(name, mesh) first (guide(topic=\"retopo\"))")
        r.high(r.cur); return r

    def high(self, i: str) -> Path:
        """sculpt i's file, checked to be what its name says"""
        f = self.d / i / "high.ply"
        if not f.exists():
            raise ValueError(f"{f} is missing: retopo_start with the sculpt again")
        if sha(f)[:16] != i:
            raise ValueError(f"{f} was changed by hand: a sculpt is never edited in place. To use the changed mesh, "
                             "retopo_start(name, mesh=<that file>): it becomes a sculpt of its own")
        return f

    def origin(self) -> str:
        """the sculpt as it came (after start's alignment): what a clean starts from"""
        i = self.cur
        while self.state["sculpts"][i]["by"] in ("clean", "repose"):
            i = self.state["sculpts"][i]["from"]
        return i

    def unturned(self) -> str:
        """what a repose starts from: the current sculpt, or the one it was turned from"""
        return self.entry["from"] if self.entry["by"] == "repose" else self.cur

    def add(self, write) -> str:
        """a new sculpt's file: write(path) makes it; returns its id. Not current until `switch`"""
        self.d.mkdir(parents=True, exist_ok=True)
        tmp = _beside(self.d / "sculpt")
        write(tmp); i = sha(tmp)[:16]; f = self.d / i / "high.ply"
        if f.exists() and sha(f)[:16] == i:
            tmp.unlink(); return i
        f.parent.mkdir(exist_ok=True); tmp.chmod(0o444); tmp.replace(f)
        return i

    def add_concept(self, src: Path) -> str:
        self.d.mkdir(parents=True, exist_ok=True)
        f = self.d / f"concept-{sha(src)[:8]}{src.suffix.lower()}"
        if not f.exists():
            tmp = _beside(f); shutil.copyfile(src, tmp); tmp.replace(f)
        return f.name

    def switch(self, entries: dict, current: str, concept: str | None = None, four_legged: bool | None = None):
        """record `entries` {id: entry} and make `current` current, in one atomic write. Refused when another call
        switched since this one read the record. A sculpt already known keeps its entry, unless the same step made it
        again from the same sculpt (other numbers, the same mesh: the last call's count), or it was only known as given
        (by start) and now has a history"""
        with locked(self.d):
            st = _read(self.d)
            if st["current"] != self.cur:
                raise ValueError(f"{self.d}: another call changed the current sculpt while this one ran; nothing was "
                                 "switched. Look (retopo_look), then call again if you still want this")
            known = st["sculpts"]
            for i, e in entries.items():
                again = i in known and (known[i]["by"], known[i]["from"]) == (e["by"], e["from"])
                if i not in known or again or (known[i]["by"] == "start" and e["by"] != "start" and i not in _line(known, e["from"])):
                    known[i] = e
            st["current"] = current; st["concept"] = concept or st["concept"]
            if four_legged is not None:
                st["four_legged"] = four_legged
            write_json(self.d / "state.json", st)
        self.__init__(self.d)

    def left_behind(self, old: str | None) -> dict:
        """what a step that switched sculpts tells the caller about the one it came from"""
        from . import artretopo_made as made
        if old in (None, self.cur):
            return {}
        steps = sorted(made.read(self.d / old)["steps"])
        return {"previous_sculpt": f"{self.d / old / 'high.ply'} is untouched"
                + (f"; its {', '.join(steps)} stay with it: make them again on this one" if steps else "")
                + " (retopo_start with that file goes back to it)"}


def four_legged(w: Path) -> bool:
    """was the character of this sculpt folder said to stand on four legs (retopo_start)"""
    f = w.parent / "state.json"; return f.exists() and bool(_read(w.parent).get("four_legged"))


def _line(known: dict, i: str | None) -> list:
    out = []
    while i:
        out.append(i); i = known[i]["from"] if i in known else None
    return out


@contextlib.contextmanager
def locked(d: Path):
    with open(d / ".lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX); yield


def work(name: str) -> Path:
    """the current sculpt's folder"""
    return Run.open(name).w


def need(d: Path, *files):
    for f in files:
        if not (d / f).exists():
            raise ValueError(f"{d}: {f} is missing; run the step that makes it first (guide(topic=\"retopo\"))")
