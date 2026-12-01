"""Scratch folders that cannot outlive their run: each carries a marker naming the process that owns it, is removed
when that process ends (`scratch` / `mkdtemp`: atexit, SIGTERM, SIGHUP), and, when it was killed outright (SIGKILL,
power), by the next scratch made beside it (`sweep_stale`). Only folders carrying the marker are ever removed: an
unmarked suite_home_* of before 2026-12 is bin/disk's to list, never this module's to delete.

Stdlib only and no package imports: bin/suite and tests/conftest.py load this file by path, outside the venv."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import signal
import tempfile
import threading
import time
from pathlib import Path

MARK = ".hp_scratch.json"
_OWN: dict = {}  # path -> the pid that made it (a forked child inherits the dict, and must not delete its parent's)
_HOOKED: set = set()
_PROCESS: dict = {}
_LOCK = threading.Lock()


def started(pid: int) -> str | None:
    """The process' start time in ticks (a reused pid has another); None when there is no such process."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def _boot() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def alive(mark: dict) -> bool:
    return mark["boot"] == _boot() and started(mark["pid"]) == mark["started"]  # (a KeyError: not a mark of ours)


def users(path) -> list:
    """Pids working in `path`: their cwd, an open file, a mapped file, an argument or an environment value is inside
    it (a suite's pytest outlives a killed suite and has the home in its environment, not always open)."""
    root = os.path.realpath(path)
    names = {str(path), root}
    out = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == os.getpid():
            continue
        try:
            links = [os.readlink(p / "cwd")] + [os.readlink(p / "fd" / f) for f in os.listdir(p / "fd")]
            text = (p / "cmdline").read_bytes() + b"\0" + (p / "environ").read_bytes()
            maps = (p / "maps").read_text(errors="replace")
        except OSError:
            continue
        if any(x == n or x.startswith(n + "/") for n in names for x in links) or \
                any(n.encode() in text or n + "/" in maps for n in names):
            out.append(int(p.name))
    return out


def sweep_stale(root, prefix: str = "") -> list:
    """Remove the marked scratch folders in `root` whose owner is gone and that no process uses. Returns them."""
    gone = []
    for d in Path(root).glob(f"{prefix}*"):
        try:
            if d.is_symlink() or d.stat().st_uid != os.getuid():
                continue
            mark = json.loads((d / MARK).read_text())
            if alive(mark) or users(d):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        shutil.rmtree(d, ignore_errors=True)
        gone.append(str(d))
    return gone


def remove(path) -> None:
    if _OWN.get(str(path)) == os.getpid():
        shutil.rmtree(path, ignore_errors=True)
        _OWN.pop(str(path), None)


def _remove_all() -> None:
    for p in list(_OWN):
        remove(p)


def _on_signal(num, frame):
    raise SystemExit(128 + num)  # (the finally blocks and atexit run: children killed, scratch removed)


def _die(num, frame):
    _remove_all()
    signal.signal(num, signal.SIG_DFL)
    os.kill(os.getpid(), num)


def scratch(prefix: str, root=None, signals: str = "") -> str:
    """A new marked folder `<root>/<prefix>xxxx`, the stale ones beside it swept first. signals
    (a program's main only: a library must not take the host's): what SIGTERM and SIGHUP do, "raise" SystemExit (the
    program has its own finally to run) or remove the scratch and "die" (pytest takes a SystemExit for a failed test)."""
    root = Path(root or tempfile.gettempdir())
    sweep_stale(root, prefix)
    d = tempfile.mkdtemp(prefix=prefix, dir=root)
    _OWN[d] = os.getpid()
    (Path(d) / MARK).write_text(json.dumps({"pid": os.getpid(), "started": started(os.getpid()), "boot": _boot(),
                                            "made": time.time()}))
    if "exit" not in _HOOKED:
        _HOOKED.add("exit")
        atexit.register(_remove_all)
    if signals and threading.current_thread() is threading.main_thread():
        for s in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(s, {"raise": _on_signal, "die": _die}[signals])
    return d


def mkdtemp(prefix: str = "t_") -> str:
    """tempfile.mkdtemp for library code: inside one folder per process, which goes when the process does."""
    with _LOCK:
        pid = os.getpid()
        if pid not in _PROCESS or not os.path.isdir(_PROCESS[pid]):
            _PROCESS[pid] = scratch("hp_proc_")
        return tempfile.mkdtemp(prefix=prefix, dir=_PROCESS[pid])
