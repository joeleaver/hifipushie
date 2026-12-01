"""The disk policy: how much of what is derived may stay in a home, and what is evicted (least recently used first).
Every cache writer calls `wrote(kind)` after a write and `touch(path)` on a hit. disk_kinds: what is derived;
disk_protect and disk_refs: what never goes; disk_evict: the deleting; disk_lists: written lists and their approval;
disk_scratch: temp folders; disk_runs: the run folders on the data disk. bin/disk (disk_cli) is the command.

Budgets are for the whole home (the caches were bounded per model and nobody opened the scratch models again: 25 GB
in 100 models). A home deletes nothing until `bin/disk arm` has written <home>/_disk/policy.json for that very folder;
until then `wrote` says what is over budget. "budgets" in policy.json overrides a kind's.

Evicting costs time, never content: a kind lists only what its writer rebuilds (the writer's own `exists()` check)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import disk_evict, disk_lists, disk_protect
from .disk_evict import home_dir, holds_model, using
from .disk_kinds import KINDS, STAGES, Entry, named, stage_clean, stage_synced
from .disk_match import mentions
from .disk_protect import Refused

__all__ = ["KINDS", "STAGES", "Entry", "holds_model", "stage_clean", "stage_synced", "using"]
GB = 1e9
DAY = 86400.0
CHECK_S = 600.0  # a kind's total is measured at most this often per home
SWEEP_S = DAY  # ... and a home swept of it at most this often (the survey of what names its files takes minutes)


@dataclass
class Sweep:
    kind: str
    total: int
    budget: float
    go: list = field(default_factory=list)
    kept: dict = field(default_factory=dict)  # reason -> bytes
    freed: int = 0


def _policy_file(home) -> Path:
    return Path(home) / "_disk" / "policy.json"


def policy(home) -> dict:
    """policy.json, checked: one that can't be read as a policy refuses, it is never taken for no policy."""
    f = _policy_file(home)
    p = disk_lists.read_json(f, "the disk policy")
    b = p.get("budgets", {})
    if not isinstance(b, dict) or not all(type(v) in (int, float) and 0 <= v < 1e6 for v in b.values()):
        raise Refused(f"the disk policy {f}: budgets is not kind: GB")
    return p


def set_policy(home, on: bool, by: str | None, budgets: dict) -> None:
    f = _policy_file(home)
    try:
        p = policy(home)
    except Refused:
        if on:
            raise
        p = {}  # (disarming always works)
    p.update(armed=on, by=by or p.get("by"), date=time.strftime("%Y-%m-%d %H:%M"), home=disk_lists.identity(home))
    p["budgets"] = {**p.get("budgets", {}), **budgets}
    disk_lists.write_json(f, p)


def armed(home) -> bool:
    """Armed, and for this folder: a copy of a home (cp -a) is another home."""
    p = policy(home)
    return p.get("armed") is True and p.get("home") == disk_lists.identity(home)


def budget(home, kind: str) -> float:
    return float(policy(home).get("budgets", {}).get(kind, KINDS[kind].budget_gb)) * GB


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


def plan(home=None, kinds=None, guard=None, budgets: dict | None = None) -> list:
    """What a sweep of these kinds (default: the automatic ones) would delete, and why the rest over budget stays."""
    home = Path(home or home_dir())
    ks = [KINDS[k] for k in (kinds or [n for n, k in KINDS.items() if k.auto])]
    cap = {k.name: float((budgets or {})[k.name]) * GB if k.name in (budgets or {}) else budget(home, k.name) for k in ks}
    listed = {k.name: k.entries(home) for k in ks}
    need = [k for k in ks if sum(e.bytes for e in listed[k.name]) > cap[k.name]]
    if guard is None and any(k.deletable for k in need):
        guard = disk_protect.Guard(home)
    out = []
    for k in ks:
        sw = Sweep(k.name, sum(e.bytes for e in listed[k.name]), cap[k.name])
        if k in need and not k.deletable:
            sw.kept = {"report only: nothing can rebuild them": sw.total}
        elif k in need:
            es = [e.without(guard.refs) if k.name in BY_FILE else e for e in listed[k.name]]
            named = sw.total - sum(e.bytes for e in es)
            sw.go, sw.kept = choose(es, sw.budget, lambda e, k=k: _why(guard, k.name, e), idle_s=k.idle_s)
            if named:
                sw.kept["named in a spec, history, note or saved scene"] = \
                    sw.kept.get("named in a spec, history, note or saved scene", 0) + named
        out.append(sw)
    return out


BY_FILE = ("scene_cache", "stages", "retired_stages")  # a file of these that is named stays alone


def _why(guard, kind: str, e: Entry) -> str | None:
    """Why an entry stays, with what is known now; None when it may go."""
    if e.why:
        return e.why
    if not e.files:
        return "nothing in it may go"
    model = os.path.relpath(os.path.realpath(e.path), guard.home).split("/")[0]
    if kind in ("stages", "retired_stages"):
        if guard.stage_approved(model):
            return "approved"
        if mentions(guard.refs, model):
            return "named in a spec, history, note or saved scene"
    if kind == "scene_cache" and model in guard.named:
        return "approved"
    if kind not in BY_FILE and any(named(f, guard.refs) for f in [e.path, *e.files]):
        return "named in a spec, history, note or saved scene"
    for p in [e.path, *e.files]:
        r = guard.why(p)
        if r:
            return r
    return None


def sweep(home=None, kinds=None, log=None) -> list:
    """Plan and carry out, in an armed home only (a list of what went is written first: <home>/_disk/)."""
    home = Path(os.path.realpath(home or home_dir()))
    if not armed(home):
        raise Refused(f"{home} is not armed: bin/disk report, then bin/disk arm (Joe or the coordinator)")
    ks = list(kinds or [n for n, k in KINDS.items() if k.auto])
    if not all(KINDS[k].auto for k in ks):
        raise Refused("only the automatic kinds are swept; the others go by a list (bin/disk plan, approve, apply)")
    with _lock(home) as held:
        if not held:
            return []
        _recover(home, log)
        over = [k for k in ks if sum(e.bytes for e in KINDS[k].entries(home)) > budget(home, k)]
        if not over:
            return []
        guard = disk_protect.Guard(home)
        sweeps = plan(home, over, guard)
        if any(s.go for s in sweeps):
            disk_lists.write(home, sweeps)
        freed = disk_evict.evict(home, sweeps, guard, _why, log)
        if log and freed:
            log(f"disk: {freed / GB:.2f} GB of {', '.join(s.kind for s in sweeps if s.freed)} evicted")
        return sweeps


def _recover(home, log, sha: str | None = None) -> list:
    """Under the sweep lock. Deletes only what was decided, and only in a home that is armed now, or (sha) what the
    approved list now being applied decided."""
    disk_evict.refuse_links(home)
    try:
        on = armed(home)
    except Refused:
        on = False
    out = disk_evict.recover(home, finish=on, sha=sha)
    for ln in out:
        (log or _stderr)(ln)
    return out


def recover(home=None, log=lambda s: None) -> list | None:
    """What an interrupted sweep left goes back; no arming needed. What it did, as text; None: a sweep is running."""
    home = Path(os.path.realpath(home or home_dir()))
    if not disk_evict.has_trash(home):
        return []
    disk_evict.refuse_links(home)
    with _lock(home) as held:
        return _recover(home, log) if held else None


BOUNDED = "HIFIPUSHIE_DISK_BOUNDED"  # (in a background sweep's environment)


def bound_process() -> None:
    """A background sweep's bounds. (Not bin/capped: its gate refuses on a full disk, which is when a sweep is needed.)"""
    import resource
    from . import disk_refs
    os.nice(19)
    n = 8 << 30
    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    n = n if hard == resource.RLIM_INFINITY else min(n, hard)
    resource.setrlimit(resource.RLIMIT_AS, (n, hard))
    disk_refs.WORKERS = 4


def _stderr(s: str) -> None:
    print(s, file=sys.stderr, flush=True)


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


def apply_list(f) -> int:
    """Delete what an approved list names and nothing else: an entry used, changed or protected since is left."""
    d, sha = disk_lists.needs_approval(f)
    home = Path(d["home"]["path"])
    if bad := [k["kind"] for k in d["kinds"] if k["kind"] not in KINDS or not KINDS[k["kind"]].deletable and k["entries"]]:
        raise Refused(f"{f} lists {', '.join(bad)}: never deleted")
    with _lock(home) as held:
        if not held:
            raise Refused("another sweep of this home is running")
        _recover(home, None, sha)
        guard = disk_protect.Guard(home)
        sweeps = []
        for k in d["kinds"]:
            now = {os.path.relpath(e.path, home): e for e in KINDS[k["kind"]].entries(home)}
            sw = Sweep(k["kind"], k["total"], k["budget"])
            for x in k["entries"]:
                e = now.get(x["path"])
                if e and k["kind"] in BY_FILE:
                    e = e.without(guard.refs)
                if e and e.used <= x["used"] + 0.001 and e.bytes <= x["bytes"]:
                    sw.go.append(e)
            sweeps.append(sw)
        freed = disk_evict.evict(home, sweeps, guard, _why, _stderr, sha)
        disk_lists.applied(d, sha)
    return freed


_CHECKED: dict = {}


def touch(path) -> bool:
    """A cache hit: last use is the file's (or folder's) mtime. False: it is not there any more (a miss after all)."""
    try:
        os.utime(path)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return os.path.exists(path)


def wrote(kind: str, home=None, log=None) -> None:
    """Every cache writer, after a write: at most every CHECK_S the kind's total is measured, and past its budget the
    home is swept of it by a process of its own (armed) or said to be over (not armed). What went wrong with the last
    sweep is said here, and what a killed one left in the trash goes back (armed or not). Never fails the write it follows."""
    if os.environ.get("HIFIPUSHIE_DISK") == "0":  # (the test suite's, whose HOME may be a person's workspace)
        return
    log = log or _stderr
    try:
        home = Path(home or home_dir())
        now = time.time()
        t = ("trash", str(home))
        if now - _CHECKED.get(t, 0.0) >= CHECK_S and disk_evict.has_trash(home):
            _CHECKED[t] = now
            recover(home, log)
        k = (kind, str(home))
        if now - _CHECKED.get(k, 0.0) < CHECK_S:
            return
        _CHECKED[k] = now
        failed = _failure(home, kind)
        if failed:
            log(f"disk: the last sweep of {kind} failed: {failed} ({_log_file(home, kind)})")
        stamp = home / "_disk" / f"{kind}.checked"
        if stamp.exists() and now - stamp.stat().st_mtime < SWEEP_S:
            return
        on, cap = armed(home), budget(home, kind)
        total = sum(e.bytes for e in KINDS[kind].entries(home))
        if total <= cap:
            return
        stamp.parent.mkdir(exist_ok=True)
        stamp.touch()
        if not on:
            log(f"disk: {kind} is {total / GB:.1f} GB, over its {cap / GB:g} GB; nothing is deleted until "
                f"the home is armed (bin/disk report)")
            return
        with open(_log_file(home, kind), "w") as out:
            subprocess.Popen([sys.executable, "-m", "hifipushie.disk_cli", "sweep", "--home", os.path.realpath(home),
                              "--kind", kind], env={**os.environ, BOUNDED: "1"}, start_new_session=True, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
    except Exception as e:  # noqa: BLE001 (whatever it is, the write it follows is done and stands)
        log(f"disk: {kind} not swept: {e!r}")


DONE = "disk: sweep done"  # a sweep's last line


def _log_file(home, kind: str) -> Path:
    return Path(home) / "_disk" / f"sweep-{kind}.log"


def _failure(home, kind: str) -> str | None:
    """The last line of the kind's last background sweep, when it was not DONE and none is running."""
    try:
        text = _log_file(home, kind).read_text(errors="replace").strip()
    except FileNotFoundError:
        return None
    if text.endswith(DONE):
        return None
    with _lock(home) as free:
        return (text.splitlines() or ["it ended without a word (killed?)"])[-1][:300] if free else None
