"""The disk policy: what in a home is derived, how much of it may stay, and what is evicted (least recently used
first). The only module that deletes a cache: every cache writer calls `wrote(kind)` after a write and `touch(path)`
on a hit; disk_protect says what never goes; disk_scratch owns temp folders; disk_runs the run folders on the data
disk. bin/disk reports, plans, deletes a written plan, and arms.

Budgets are for the whole home (the caches were bounded per model and nobody opened the scratch models again: 25 GB
in 100 models). A home deletes nothing until `bin/disk arm` has written <home>/_disk/policy.json; until then `wrote`
says what is over budget. KINDS is the table; "budgets" in policy.json overrides a budget.

Evicting costs time, never content: a kind is listed only if its writer rebuilds it from the spec (the writer's own
`exists()` check). Kinds with auto=False are reported and planned by name only (`bin/disk plan --kind`)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import disk_protect

GB = 1e9
DAY = 86400.0
CHECK_S = 600.0  # a kind's total is measured at most this often per home
REFS_S = DAY  # ... and a kind that needs the reference scan (a minute or two) swept at most this often
STAGES = {"_skin_": "skin_look.key", "_sr_": "sr_stage.key"}  # a live stage writer's prefix and its mark file
RETIRED_STAGES = ("_g3_", "_meb_", "_lb_")  # no writer left in src: nothing rebuilds one
IMAGE_MAPS = ("mk_",)  # named by a hash of what draws them (the other derived images come to 0.1 GB)


@dataclass
class Entry:
    """One thing evicted whole. files: what goes (never a kept file); used: last use (epoch s)."""
    path: Path
    files: list
    bytes: int
    used: float
    why: str | None = None  # the kind's own reason it stays


@dataclass
class Kind:
    name: str
    budget_gb: float
    entries: Callable
    note: str
    idle_s: float = DAY  # never one used within this
    refs: bool = False  # needs the reference scan (names in specs, history, notes, saved scenes)
    auto: bool = True


@dataclass
class Sweep:
    kind: str
    total: int
    budget: float
    go: list = field(default_factory=list)
    kept: dict = field(default_factory=dict)  # reason -> bytes
    freed: int = 0


def home_dir() -> Path:
    from . import store
    return Path(store.HOME)


def _stat(f) -> tuple:
    st = os.stat(f, follow_symlinks=False)
    return st.st_size, st.st_mtime


def _files(d) -> list:
    """The regular files under d that may go (links and kept files stay), with sizes and times."""
    out = []
    for e, is_link in disk_protect.walk(d):
        if not is_link and not disk_protect.kept(os.path.relpath(e.path, d)):
            try:
                st = e.stat(follow_symlinks=False)
                out.append((Path(e.path), st.st_size, st.st_mtime))
            except FileNotFoundError:
                continue
    return out


def _entry(path: Path, files: list, used: float | None = None, why: str | None = None) -> Entry:
    return Entry(path, [f for f, _, _ in files], sum(s for _, s, _ in files),
                 max([t for _, _, t in files] + [used or 0.0]), why)


def _is_stage(name: str) -> bool:
    return name.startswith((*STAGES, *RETIRED_STAGES))


def _dirs(home: Path):
    try:
        return [Path(e.path) for e in os.scandir(home) if e.is_dir(follow_symlinks=False)]
    except FileNotFoundError:
        return []


def scene_caches(home: Path) -> list:
    """Each model's scene_cache, whole: its files name each other (inputs_state.json), so it goes or stays together."""
    out = []
    for m in _dirs(home):
        d = m / "scene_cache"
        if d.is_dir() and not d.is_symlink() and not _is_stage(m.name):
            out.append(_entry(d, _files(d), d.stat().st_mtime))
    return out


def stages(home: Path) -> list:
    """The live writers' stage models: a synced scene each, rebuilt when its mark is missing. spec.json stays; so does
    the stage whose scene was saved after its mark was last touched (someone worked in it)."""
    out = []
    for m in _dirs(home):
        pre = next((p for p in STAGES if m.name.startswith(p)), None)
        if pre is None:
            continue
        mark, blend = m / STAGES[pre], m / "scene.blend"
        files = _files(m)
        why = None if mark.exists() else "no mark: not (or not yet) its writer's"
        if blend.exists() and not blend.is_symlink():
            s, t = _stat(blend)
            files.append((blend, s, t))
            if mark.exists() and t > mark.stat().st_mtime + 2:
                why = "its scene was saved after its last use: hand work"
        out.append(_entry(m, files, m.stat().st_mtime, why))
    return out


def retired_stages(home: Path) -> list:
    return [_entry(m, _files(m), m.stat().st_mtime)
            for m in _dirs(home) if m.name.startswith(RETIRED_STAGES)]


def image_maps(home: Path) -> list:
    """The skin maps drawn from a spec and kept in _images: a .png with its .json is one entry."""
    groups: dict = {}
    for f, s, t in _listed(home / "_images"):
        if f.name.startswith(IMAGE_MAPS) and re.search(r"[0-9a-f]{8,}", f.name):
            groups.setdefault(f.stem, []).append((f, s, t))
    return [_entry(home / "_images" / g[0][0].name, g) for g in groups.values()]


def image_orphans(home: Path) -> list:
    """Content-id images: sources, kept while anything names them (Kind.refs). One nothing names is an old bake."""
    return [_entry(f, [(f, s, t)]) for f, s, t in _listed(home / "_images") if re.fullmatch(r"[0-9a-f]{16}\.png", f.name)]


def _listed(d: Path) -> list:
    try:
        return [(Path(e.path), *_stat(e.path)) for e in os.scandir(d) if e.is_file(follow_symlinks=False)]
    except FileNotFoundError:
        return []


def cloth_pre(home: Path) -> list:
    """Finished garments under their pre-placement key, which hashes every source file: after any code change the old
    ones are never read again. (.miss: the key of the sim that was missing.) The sims, <key>.npz, are not in any kind."""
    return [_entry(f, [(f, s, t)]) for f, s, t in _listed(home / "_cache" / "cloth")
            if re.fullmatch(r"pre_[0-9a-f]+\.(pkl|miss)", f.name)]


def cloth_jobs(home: Path) -> list:
    """Job folders: the solver's input and raw output. One goes when its sim is cached and its inputs indexed (that is
    all that still reads it), or when it has no sim and nothing touched it for a month (a dead run)."""
    c = home / "_cache" / "cloth"
    out = []
    for d in _dirs(c):
        if not re.fullmatch(r"job_[0-9a-f]+", d.name):
            continue
        files = _files(d)
        e = _entry(d, files, d.stat().st_mtime)
        jobs = [f.parent for f, _, _ in files if f.name == "job.json"]
        sim = (c / f"{d.name[4:]}.npz").exists()
        if sim and not all((j / "inputs_hash").exists() for j in jobs):
            e.why = "its inputs are not indexed yet"
        elif not sim and time.time() - e.used < 30 * DAY:
            e.why = "its sim is not cached: kept a month"
        out.append(e)
    return out


KINDS = {k.name: k for k in (
    Kind("scene_cache", 8, scene_caches, "models' meshed objects and measured inputs; rebuilt by a sync"),
    Kind("stages", 8, stages, "look_skin / skin_read stage models; rebuilt by their writers"),
    Kind("image_maps", 4, image_maps, "skin mark maps in _images; redrawn from the spec", refs=True),
    Kind("image_orphans", 2, image_orphans, "content-id images nothing names", idle_s=14 * DAY, refs=True),
    Kind("cloth_pre", 1, cloth_pre, "finished garments by pre-placement key (dead after any code change)"),
    Kind("cloth_jobs", 1, cloth_jobs, "cloth job folders whose sim is cached", idle_s=7 * DAY, refs=True),
    Kind("retired_stages", 0, retired_stages, "stage models of deleted routes", auto=False),
)}


def policy(home) -> dict:
    try:
        return json.loads((Path(home) / "_disk" / "policy.json").read_text())
    except FileNotFoundError:
        return {}


def set_policy(home, on: bool, by: str | None, budgets: dict) -> None:
    f = Path(home) / "_disk" / "policy.json"
    f.parent.mkdir(exist_ok=True)
    p = policy(home)
    p.update(armed=on, by=by or p.get("by"), date=time.strftime("%Y-%m-%d %H:%M"))
    p["budgets"] = {**(p.get("budgets") or {}), **budgets}
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(p, indent=1))
    os.replace(tmp, f)


def armed(home) -> bool:
    return policy(home).get("armed") is True


def budget(home, kind: str) -> float:
    return float((policy(home).get("budgets") or {}).get(kind, KINDS[kind].budget_gb)) * GB


def choose(entries: list, cap: float, why: Callable, keep=(), idle_s: float = 0.0, now: float | None = None) -> tuple:
    """(entries to evict, {reason: bytes kept}): the least recently used first until the total is under `cap`; never
    one in `keep`, used within idle_s, or with a reason to stay. The one eviction rule (terrain_cache uses it too)."""
    now = time.time() if now is None else now
    total = sum(e.bytes for e in entries)
    keep = {os.path.realpath(k) for k in keep}
    go, held = [], {}
    for e in sorted(entries, key=lambda e: e.used):
        if total <= cap:
            break
        reason = "just written" if os.path.realpath(e.path) in keep else "used recently" if now - e.used < idle_s \
            else why(e)
        if reason:
            held[reason] = held.get(reason, 0) + e.bytes
            continue
        go.append(e)
        total -= e.bytes
    return go, held


def remove(e: Entry) -> int:
    """Delete an entry's files, as long as none was used since it was listed, then the folders that left empty.
    Returns the bytes freed."""
    try:
        if any(_stat(f)[1] > e.used + 1 for f in e.files if os.path.lexists(f)):
            return 0
    except OSError:
        return 0
    freed = 0
    for f in sorted(e.files, key=lambda f: f.name not in STAGES.values()):  # (the mark first: a stage half gone is redone)
        try:
            s, _ = _stat(f)
            f.unlink()
            freed += s
        except FileNotFoundError:
            continue
    if e.path.is_dir():
        for d, _, _ in os.walk(e.path, topdown=False):
            try:
                os.rmdir(d)
            except OSError:
                pass  # (kept files or links are still in it)
    return freed


def plan(home=None, kinds=None, keep=(), guard=None, budgets: dict | None = None) -> list:
    """What a sweep of these kinds (default: the automatic ones) would delete, and why the rest over budget stays."""
    home = Path(home or home_dir())
    ks = [KINDS[k] for k in (kinds or [n for n, k in KINDS.items() if k.auto])]
    cap = {k.name: float((budgets or {})[k.name]) * GB if k.name in (budgets or {}) else budget(home, k.name) for k in ks}
    listed = {k.name: k.entries(home) for k in ks}
    need = [k for k in ks if sum(e.bytes for e in listed[k.name]) > cap[k.name]]
    if need and guard is None:
        guard = disk_protect.Guard(home, refs=any(k.refs for k in need))
    out = []
    for k in ks:
        sw = Sweep(k.name, sum(e.bytes for e in listed[k.name]), cap[k.name])
        if k in need:
            sw.go, sw.kept = choose(listed[k.name], sw.budget, lambda e, k=k: _why(guard, k, e), keep, k.idle_s)
        out.append(sw)
    return out


def _why(guard, kind: Kind, e: Entry) -> str | None:
    if e.why and kind.auto:  # (a kind that isn't automatic is asked for by name: that is the decision)
        return e.why
    if kind.name == "stages":
        pre = next(p for p in STAGES if e.path.name.startswith(p))
        if guard.stage_approved(pre, e.path.name):
            return "approved"
    if kind.name == "scene_cache" and e.path.parent.name in guard.approved:
        return "approved"
    if kind.refs and ({f.stem for f in e.files} | {e.path.name, e.path.stem}) & guard.refs:
        return "named in a spec, history, note or saved scene"
    for p in [e.path, *([] if kind.name in ("scene_cache", "stages", "cloth_jobs") else e.files)]:
        r = guard.why(p)
        if r:
            return r
    return None


def carry_out(sweeps: list, guard, log=None) -> int:
    """Delete what `plan` chose, each entry's protection asked again just before it goes."""
    guard.recheck()
    for sw in sweeps:
        for e in sw.go:
            if _why(guard, KINDS[sw.kind], e) is None:
                sw.freed += remove(e)
    freed = sum(s.freed for s in sweeps)
    if log and freed:
        log(f"disk: {freed / GB:.2f} GB of {', '.join(s.kind for s in sweeps if s.freed)} evicted")
    return freed


def sweep(home=None, kinds=None, keep=(), log=None) -> list:
    """Plan and carry out, in an armed home only (a list of what went is written first: <home>/_disk/)."""
    home = Path(home or home_dir())
    if not armed(home):
        raise disk_protect.Refused(f"{home} is not armed: bin/disk report, then bin/disk arm (Joe or the coordinator)")
    with _lock(home) as held:
        if not held:
            return []
        ks = list(kinds or [n for n, k in KINDS.items() if k.auto])
        over = [k for k in ks if sum(e.bytes for e in KINDS[k].entries(home)) > budget(home, k)]
        if not over:
            return []
        guard = disk_protect.Guard(home, refs=any(KINDS[k].refs for k in over))
        sweeps = plan(home, over, keep, guard)
        if any(s.go for s in sweeps):
            write_list(home, sweeps)
        carry_out(sweeps, guard, log)
        return sweeps


class _lock:
    """One sweep of a home at a time, across processes; a second caller doesn't wait."""

    def __init__(self, home):
        self.f = Path(home) / "_disk" / "sweep.lock"

    def __enter__(self):
        import fcntl
        self.f.parent.mkdir(exist_ok=True)
        self.fh = open(self.f, "w")
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def __exit__(self, *a):
        self.fh.close()


def write_list(home, sweeps: list) -> Path:
    """The list of what is to go, written before anything does: <home>/_disk/<time>.json."""
    d = Path(home) / "_disk"
    d.mkdir(exist_ok=True)
    f = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.json"
    f.write_text(json.dumps({"home": os.path.realpath(home), "made": time.time(), "kinds": [
        {"kind": s.kind, "total": s.total, "budget": s.budget, "kept": s.kept,
         "entries": [{"path": os.path.relpath(e.path, home), "bytes": e.bytes, "used": e.used} for e in s.go]}
        for s in sweeps]}, indent=1))
    return f


def apply_list(f) -> int:
    """Delete what a written plan lists and nothing else: an entry used, changed or protected since is left."""
    d = json.loads(Path(f).read_text())
    home = Path(d["home"])
    with _lock(home) as held:
        if not held:
            raise disk_protect.Refused("another sweep of this home is running")
        guard = disk_protect.Guard(home, refs=any(KINDS[k["kind"]].refs for k in d["kinds"]))
        sweeps = []
        for k in d["kinds"]:
            kind = KINDS[k["kind"]]
            now = {os.path.relpath(e.path, home): e for e in kind.entries(home)}
            sw = Sweep(kind.name, k["total"], k["budget"])
            for x in k["entries"]:
                e = now.get(x["path"])
                if e and e.used <= x["used"] + 1:
                    sw.go.append(e)
            sweeps.append(sw)
        carry_out(sweeps, guard)
    return sum(s.freed for s in sweeps)


_CHECKED: dict = {}


def touch(path) -> None:
    """A cache hit: last use is the file's (or folder's) mtime."""
    try:
        os.utime(path)
    except OSError:
        pass


def wrote(kind: str, keep=(), home=None, log=None) -> None:
    """Every cache writer, after a write: at most every CHECK_S the kind's total is measured, and past its budget the
    home is swept of it (armed; a kind that needs the reference scan in its own process), or said to be over (not armed). Never fails the write it follows."""
    if os.environ.get("HIFIPUSHIE_DISK") == "0":  # (the test suite's, whose HOME may be a person's workspace)
        return
    home = Path(home or home_dir())
    k = (kind, str(home))
    now = time.time()
    if now - _CHECKED.get(k, 0.0) < CHECK_S:
        return
    _CHECKED[k] = now
    log = log or (lambda s: print(s, file=sys.stderr, flush=True))
    try:
        stamp = home / "_disk" / f"{kind}.checked"
        every = REFS_S if KINDS[kind].refs else CHECK_S
        if stamp.exists() and now - stamp.stat().st_mtime < every:
            return
        total = sum(e.bytes for e in KINDS[kind].entries(home))
        if total <= budget(home, kind):
            return
        stamp.parent.mkdir(exist_ok=True)
        stamp.touch()
        if armed(home) and KINDS[kind].refs:  # (the scan reads every scene once: minutes, nothing to wait for)
            subprocess.Popen([sys.executable, "-m", "hifipushie.disk_cli", "sweep", "--home", os.path.realpath(home),
                              "--kind", kind], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif armed(home):
            sweep(home, [kind], keep, log)
        else:
            log(f"disk: {kind} is {total / GB:.1f} GB, over its {budget(home, kind) / GB:g} GB; nothing is deleted until "
                f"the home is armed (bin/disk report)")
    except (OSError, ValueError, disk_protect.Refused) as e:
        log(f"disk: {kind} not swept: {e}")
