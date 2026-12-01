"""The table of what in a home is derived (KINDS) and how each kind's entries are found. disk.py evicts them.

An entry lists only files whose names current code writes (a whitelist, never "everything in the folder"): a
scene_cache also holds atlases of a deleted writer that saved scenes load, and a stage folder people's renders."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import disk_protect
from .disk_match import mentions
from .disk_names import HASHED, STATES

DAY = 86400.0
STAGES = {"_skin_": "skin_look.key", "_sr_": "sr_stage.key"}  # a live stage writer's prefix and its mark file
RETIRED_STAGES = ("_g3_", "_meb_", "_lb_")  # no writer left in src (_g3_: spikes/garrett3/stage.py still writes it)
SYNCED = "scene.synced.json"  # a stage's record of the scene its writer saved (stage_synced)
H = r"[0-9a-f]{8,40}"
# scene_objects (meshes, _hide_), scene_inputs (_in_, _field_, _masks_, rt/, the two states), lashes.scene_job. Its
# lashes_*_atlas.png had a writer once: not here, so they stay.
SCENE_FILE = re.compile(rf"{H}(_hide_{H})?\.npz|{H}(:{H})?_(in|field|masks)_{H}\.npz|lashes_{H}\.npz"
                        r"|rt/[^/]+\.npz|rt_state\.json|inputs_state\.json|used\.json")
# (.<pid>.tmp.png: what a writer killed while saving left)
MAP_FILE = re.compile(r"mk_[a-z]+_[0-9a-f]{16}(\.\d+\.tmp)?\.(png|json|npz|npy)")  # (the other derived images come to 0.1 GB)
STRANDS_FILE = re.compile(rf"(groom|tiles)_{H}_{H}\.npz")
FACE_FILES = {"likeness": re.compile(rf"mp2_{H}\.json"), "faceparse": re.compile(rf"(mediapipe|bisenet)_{H}\.npz"),
              "facenormals": re.compile(rf"sapiens03_{H}\.npz"), "surfaceread": re.compile(rf"moge2_{H}\.npy")}
JOB = re.compile(r"job_[0-9a-f]+")
FIRST = {*STAGES.values(), "job.json"}  # moved away first and put back last: without it the rest reads as nothing


def named(f: Path, names: set) -> bool:
    """A file is named by its name, with or without its extension (disk_match). One whose name every model (used.json)
    or every cloth job (job.json) has, by the model's or the job folder's too. A name without a key in it is a common
    word's (a mesh in rt/: body.npz; a stage's scene.blend and mark): that counts only as a whole piece of a path, and
    the mesh's with its extension whatever is around it. (A stage's files stay with it: by its name.)"""
    job = next((p for p in f.parts[:-1] if JOB.fullmatch(p)), None)
    if job and not HASHED.search(f.name):
        return mentions(names, job)
    if f.name in STATES:
        return mentions(names, "/".join(f.parts[-3:]))
    if HASHED.search(f.name) or f.name.startswith("pre_"):
        return mentions(names, f.stem)  # (a text that holds its name holds its stem: no shorter than a key)
    return f.name in names or f.stem in names or f.parent.name == "rt" and mentions(names, f.name)


@dataclass
class Entry:
    """One thing evicted whole. files: what goes (never a kept file); used: last use (epoch s); stamp: what was there
    when it was listed ({path: size, mtime, inode}, the entry's own path too): anything else since, and it stays."""
    path: Path
    files: list
    bytes: int
    used: float
    why: str | None = None  # the kind's own reason it stays
    stamp: dict = field(default_factory=dict)
    sizes: dict = field(default_factory=dict)

    def without(self, names: set) -> "Entry":
        """Itself less the files that are named somewhere."""
        fs = [f for f in self.files if not named(f, names)]
        return self if len(fs) == len(self.files) else \
            Entry(self.path, fs, sum(self.sizes[f] for f in fs), self.used, self.why, self.stamp, self.sizes)


@dataclass
class Kind:
    name: str
    budget_gb: float
    entries: Callable
    note: str
    idle_s: float = DAY  # never one used within this
    auto: bool = True  # False: planned by name only
    deletable: bool = True  # False: counted, and no list may name one


def look(f) -> tuple:
    st = os.stat(f, follow_symlinks=False)
    return st.st_size, st.st_mtime_ns, st.st_ino


def _entry(path: Path, files: list, why: str | None = None, watch=()) -> Entry:
    """files: paths; one gone meanwhile is left out. watch: folders whose mtime is a use too."""
    sizes, stamp, used = {}, {}, 0.0
    for f in [*files, path, *watch]:
        try:
            stamp[f] = look(f)
        except FileNotFoundError:
            continue
        used = max(used, stamp[f][1] / 1e9)
    for f in files:
        if f in stamp:
            sizes[f] = stamp[f][0]
    return Entry(path, list(sizes), sum(sizes.values()), used, why, stamp, sizes)


def _dirs(home: Path) -> list:
    try:
        return [Path(e.path) for e in os.scandir(home) if e.is_dir(follow_symlinks=False)]
    except FileNotFoundError:
        return []


def _named(d: Path, pattern) -> list:
    """The regular files in d (no deeper) whose whole name is the pattern's."""
    try:
        return [Path(e.path) for e in os.scandir(d) if e.is_file(follow_symlinks=False) and pattern.fullmatch(e.name)]
    except (FileNotFoundError, NotADirectoryError):
        return []


def _under(d: Path) -> list:
    """The regular files under d that may go (links and kept files stay)."""
    return [Path(e.path) for e, is_link in disk_protect.walk(d)
            if not is_link and not disk_protect.kept(os.path.relpath(e.path, d))]


def _scene_files(d: Path) -> list:
    return [] if d.is_symlink() or not d.is_dir() else [f for f in _under(d) if SCENE_FILE.fullmatch(str(f.relative_to(d)))]


def scene_caches(home: Path) -> list:
    """Each model's scene_cache, whole: its files name each other (inputs_state.json), so it goes or stays together
    (a file that is named anywhere stays by itself: the others are rebuilt beside it)."""
    return [_entry(m / "scene_cache", fs) for m in _dirs(home)
            if not m.name.startswith((*STAGES, *RETIRED_STAGES)) and (fs := _scene_files(m / "scene_cache"))]


def _recorded(d: Path) -> bool:
    """The stage's scene.blend is the one its writer saved, to the byte count and the nanosecond."""
    try:
        r = json.loads((d / SYNCED).read_text())
        return tuple(r["blend"]) == look(d / "scene.blend")[:2]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def stage_clean(d: Path, live: bool = False) -> bool:
    """Asked by a stage writer before it syncs: no scene there yet, or exactly the one it saved. A scene somebody
    worked in is synced into, not replaced, so it must not be recorded as the writer's own."""
    return not live and (not os.path.lexists(d / "scene.blend") or _recorded(d))


def stage_synced(d: Path, clean: bool) -> None:
    """After the sync, with stage_clean's answer from before it (and no live Blender session): record the scene."""
    f = d / SYNCED
    f.unlink(missing_ok=True)
    if clean and (d / "scene.blend").exists():
        tmp = f.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"blend": look(d / "scene.blend")[:2]}))
        os.replace(tmp, f)


def stages(home: Path) -> list:
    """The live writers' stage models: a synced scene each, rebuilt when its mark is missing. spec.json stays, and so
    does the stage whose scene is not the one its writer recorded (a person's work, or from before the record)."""
    out = []
    for m in _dirs(home):
        pre = next((p for p in STAGES if m.name.startswith(p)), None)
        if pre is None:
            continue
        own = [f for f in (m / STAGES[pre], m / SYNCED, m / "scene.blend") if f.is_file() and not f.is_symlink()]
        why = "no mark: not (or not yet) its writer's" if not (m / STAGES[pre]).exists() else \
            None if _recorded(m) else "its scene is not the one its writer recorded"
        out.append(_entry(m, own + _scene_files(m / "scene_cache"), why, [m / "scene_cache"]))
    return out


def retired_stages(home: Path) -> list:
    """Their scene_cache only: never the scene, never what else is in the folder."""
    return [_entry(m / "scene_cache", fs) for m in _dirs(home)
            if m.name.startswith(RETIRED_STAGES) and (fs := _scene_files(m / "scene_cache"))]


def image_maps(home: Path) -> list:
    """The skin maps drawn from a spec and kept in _images: a .png with its .json is one entry."""
    groups: dict = {}
    for f in _named(home / "_images", MAP_FILE):
        groups.setdefault(f.stem, []).append(f)
    return [_entry(sorted(g)[-1], g) for g in groups.values()]  # (the .png, which a hit touches)


def image_ids(home: Path) -> list:
    """Content-id images: people's pictures and bakes. Nothing rebuilds an ingested picture, so they are only counted."""
    return [_entry(f, [f]) for f in _named(home / "_images", re.compile(r"[0-9a-f]{16}\.png"))]


def cloth_pre(home: Path) -> list:
    """Finished garments under their pre-placement key, which hashes every source file: after any code change the old
    ones are never read again. (.miss: the key of the sim that was missing.) The sims, <key>.npz, are not in any kind."""
    return [_entry(f, [f]) for f in _named(home / "_cache" / "cloth", re.compile(r"pre_[0-9a-f]+\.(pkl|miss)"))]


def cloth_jobs(home: Path) -> list:
    """Job folders: the solver's input and raw output. One goes when its sim is cached and its inputs indexed (that is
    all that still reads it), or when it has no sim and nothing touched it for a month (a dead run)."""
    c = home / "_cache" / "cloth"
    out = []
    for d in _dirs(c):
        if not JOB.fullmatch(d.name):
            continue
        fs = _under(d)
        e = _entry(d, fs, None, {f.parent for f in fs} - {d})
        if not e.files:
            continue  # (an emptied one)
        jobs = [f.parent for f in e.files if f.name == "job.json"]
        sim = (c / f"{d.name[4:]}.npz").exists()
        if sim and not (jobs and all((j / "inputs_hash").exists() for j in jobs)):
            e.why = "its inputs are not indexed yet"
        elif not sim and time.time() - e.used < 30 * DAY:
            e.why = "its sim is not cached: kept a month"
        out.append(e)
    return out


def hair_strands(home: Path) -> list:
    """Evaluated grooms and tile strands (hair_strands_eval: keyed by the job and the code, evaluated again)."""
    return [_entry(f, [f]) for f in _named(home / "_cache" / "hair_strands", STRANDS_FILE)]


def face_reads(home: Path) -> list:
    """What the readers' nets saw in a picture, keyed by its bytes (likeness_detect, faceparse, facenormals,
    surfaceread: read again). The nets' weights are elsewhere and in no kind."""
    return [_entry(f, [f]) for d, p in FACE_FILES.items() for f in _named(home / "_cache" / d, p)]


KINDS = {k.name: k for k in (
    Kind("scene_cache", 8, scene_caches, "models' meshed objects and measured inputs; rebuilt by a sync"),
    Kind("stages", 8, stages, "look_skin / skin_read stage models; rebuilt by their writers"),
    Kind("image_maps", 4, image_maps, "skin mark maps in _images; redrawn from the spec"),
    Kind("cloth_pre", 1, cloth_pre, "finished garments by pre-placement key (dead after any code change)"),
    Kind("cloth_jobs", 1, cloth_jobs, "cloth job folders whose sim is cached", idle_s=7 * DAY),
    Kind("hair_strands", 1, hair_strands, "evaluated hair strands"),
    Kind("face_reads", 1, face_reads, "landmarks, face parses and normals read from pictures"),
    Kind("retired_stages", 0, retired_stages, "scene caches of deleted routes' stages", auto=False),
    Kind("image_ids", 2, image_ids, "content-id images: report only", auto=False, deletable=False),
)}
