"""Scratch folders that cannot outlive their run: each carries a marker naming the process that owns it, is removed
when that process ends (`scratch` / `mkdtemp`: atexit, SIGTERM, SIGHUP), and, when it was killed outright (SIGKILL,
power), by the next scratch made beside it (`sweep_stale`). Only the very folder its marker was written in is ever
removed (path, device and inode: a copy or a moved one is somebody's): an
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
_OWN: dict = {}  # path -> (the process that made it, its device and inode) (a forked child inherits the dict, and must not delete its parent's)
_HOOKED: set = set()
_PROCESS: dict = {}
_LOCK = threading.Lock()


class CannotTell(Exception):
    """A process of ours that cannot be read: it may be using anything."""


def started(pid: int | str) -> str | None:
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


def namespace() -> str:
    """This process' PID namespace; "" when /proc shows another one's pids (then no pid read there can be trusted)."""
    try:
        return os.readlink("/proc/self/ns/pid") if os.readlink("/proc/self") == str(os.getpid()) else ""
    except OSError:
        return ""


def alive(mark: dict) -> bool:
    """False only when its owner is surely gone: the machine was restarted since, or it ran in this PID namespace and
    no such process is there. Another namespace's pids can't be seen from here. (A KeyError: not a mark of ours.)"""
    now, here = _boot(), namespace()
    if not now or not mark["boot"]:
        return True
    if mark["boot"] != now:
        return False
    if not here or mark.get("ns") != here:
        return True
    return started(mark["pid"]) == mark["started"]


# The desktop session's own daemons, which no one may read (not dumpable). None works in our folders; any other
# unreadable process of ours may.
DAEMONS = {"systemd", "(sd-pam)", "ssh-agent", "gpg-agent", "kwin_wayland", "kwin_x11", "polkit-kde-auth", "org_kde_powerde",
           "ksgrd_network_h", "sunshine", "gnome-keyring-d", "kwalletd5", "kwalletd6", "dumpcap"}


def pids() -> list:
    return [int(p) for p in os.listdir("/proc") if p.isdigit()]


LOOKS, APART_S = 8, 0.03


def proc_names(pid: int) -> tuple:
    """(cwd and open files, arguments and environment, maps) of a process. OSError: gone, or another user's;
    CannotTell: ours and unreadable, and still so when looked at again (one that is just starting is, for a moment)."""
    for n in range(LOOKS):
        try:
            return _proc_names(pid)
        except CannotTell:
            if n == LOOKS - 1:
                raise
            time.sleep(APART_S)


def _proc_names(pid: int) -> tuple:
    p = Path(f"/proc/{pid}")
    try:
        links = [os.readlink(p / "cwd")]
        for f in os.listdir(p / "fd"):
            try:
                links.append(os.readlink(p / "fd" / f))
            except FileNotFoundError:  # (closed meanwhile)
                continue
        return links, (p / "cmdline").read_bytes() + b"\0" + (p / "environ").read_bytes(), \
            (p / "maps").read_text(errors="replace")
    except PermissionError:
        st = dict(ln.split(":", 1) for ln in (p / "status").read_text().splitlines() if ":" in ln)
        if str(os.getuid()) in st["Uid"].split() and not st["State"].strip().startswith("Z") \
                and st["Name"].strip() not in DAEMONS:
            raise CannotTell(f"process {pid} ({st['Name'].strip()}) is ours and cannot be read: it may be using "
                             "anything") from None
        raise


def users(path) -> list:
    """Pids working in `path`: their cwd, an open file, a mapped file, an argument or an environment value is inside
    it (a suite's pytest outlives a killed suite and has the home in its environment, not always open). CannotTell:
    a process of ours that can't be read."""
    root = os.path.realpath(path)
    names = {str(path), root}
    out = []
    for pid in pids():
        if pid == os.getpid():
            continue
        try:
            links, text, maps = proc_names(pid)
        except OSError:
            continue
        if any(x == n or x.startswith(n + "/") for n in names for x in links) or \
                any(n.encode() in text or n + "/" in maps for n in names):
            out.append(pid)
    return out


def _id(st) -> tuple:
    return st.st_dev, st.st_ino


def _write_mark(fd: int, mark: dict) -> None:
    """Into the folder open as fd, whatever its path is now."""
    h = os.open(f"{MARK}.tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    with open(h, "w") as f:
        f.write(json.dumps(mark))
    os.rename(f"{MARK}.tmp", MARK, src_dir_fd=fd, dst_dir_fd=fd)


def _drop(d: Path, is_ours, unused) -> bool:
    """Remove the folder at d if it is what is_ours(its stat, its mark) says, and unused(path) still holds once it has
    another name. It is moved aside first, by a name nobody knows, and looked at again there: what came to lie at d
    since it was checked is put back, never removed."""
    d = Path(os.path.realpath(d.parent)) / d.name
    aside = d.with_name(f"{d.name}.gone-{os.getpid()}-{os.urandom(4).hex()}")
    try:
        fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        try:
            with open(os.open(MARK, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)) as f:
                mark = json.load(f)
        except FileNotFoundError:
            mark = {}
        st = os.fstat(fd)
        if not is_ours(st, mark) or not unused(d):
            return False
        _write_mark(fd, {**mark, "path": str(aside)})  # (killed from here on: the next sweep knows it by its new name)
        os.rename(d, aside)
        if _id(os.stat(aside, follow_symlinks=False)) != _id(st) or not unused(aside):
            if not os.path.lexists(d):
                os.rename(aside, d)
            if not os.path.lexists(aside):
                _write_mark(fd, mark)
            return False
        shutil.rmtree(aside, ignore_errors=True)
        return True
    except (CannotTell, OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    finally:
        os.close(fd)


def _unused(p) -> bool:
    return not users(p)


def sweep_stale(root, prefix: str = "") -> list:
    """Remove the marked scratch folders in `root` whose owner is gone and that no process uses. Returns them."""
    gone = []
    for d in Path(root).glob(f"{prefix}*"):
        def stale(st, mark, d=d):  # (a mark without path, dev and ino is older than them, and stays)
            return (mark["path"], mark["dev"], mark["ino"]) == (os.path.realpath(d), *_id(st)) \
                and st.st_uid == os.getuid() and not alive(mark)
        if (d / MARK).is_file() and _drop(d, stale, _unused):
            gone.append(str(d))
    return gone


def remove(path) -> None:
    """One of this process' own."""
    if _OWN.get(str(path), [None])[0] == (os.getpid(), started("self")):
        who = _OWN.pop(str(path))[1]
        _drop(Path(path), lambda st, mark: _id(st) == who, lambda p: True)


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
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        _write_mark(fd, {"pid": os.getpid(), "started": started("self"), "boot": _boot(), "ns": namespace(),
                         "made": time.time(), "path": os.path.realpath(d), "dev": st.st_dev, "ino": st.st_ino})
    finally:
        os.close(fd)
    _OWN[d] = ((os.getpid(), started("self")), _id(st))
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
