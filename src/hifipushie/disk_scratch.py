"""Scratch folders that cannot outlive their run: each carries a marker naming the process that owns it, is removed
when that process ends (`scratch` / `mkdtemp`: atexit, SIGTERM, SIGHUP), and, when it was killed outright (SIGKILL,
power), by the next scratch made beside it (`sweep_stale`). Only the very folder its marker was written in is ever
removed (path, device, inode and birth time: a copy or a moved one is somebody's, and so is one whose filesystem tells no
birth time); an unmarked suite_home_* of before 2026-12 is bin/disk's to list, never this module's to delete.

A folder nobody uses is first moved aside, to <name>.gone-<the mark's token>, and looked at again: a process that started
in between has its old path in its arguments or environment, or is in it under the new one. In use, or not to be told: it
goes back, never over something new at its path. Otherwise it becomes <name>.dead-<token>, which decides it, and is
emptied, the mark last. The mark is never rewritten, and names all three: whatever a killed sweeper leaves, the next one
puts back (.gone) or finishes (.dead).

Stdlib only and no package imports: bin/suite and tests/conftest.py load this file by path, outside the venv."""

from __future__ import annotations

import atexit
import contextlib
import ctypes
import errno
import fcntl
import json
import os
import re
import shutil
import signal
import struct
import tempfile
import threading
import time
from pathlib import Path

MARK = ".hp_scratch.json"
TOKEN = re.compile("[0-9a-f]{16}")
DEAD = re.compile(r"\.dead-[0-9a-f]{16}$")
_OWN: dict = {}  # path -> (the process that made it, whose(), its real path, its token) (a forked child inherits the dict, and must not delete its parent's)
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


def _image(pid: int) -> list:
    """Where a process' arguments and environment lie: other places after an exec, and 0 in the middle of one."""
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[45:49]


def _proc_names(pid: int) -> tuple:
    p = Path(f"/proc/{pid}")
    try:
        was = _image(pid)
        links = [os.readlink(p / "cwd")]
        for f in os.listdir(p / "fd"):
            try:
                links.append(os.readlink(p / "fd" / f))
            except FileNotFoundError:  # (closed meanwhile)
                continue
        text = (p / "cmdline").read_bytes() + b"\0" + (p / "environ").read_bytes()
        maps = (p / "maps").read_text(errors="replace")
        if _image(pid) != was or was[-1:] in ([], ["0"]):  # (they read as empty until exec has set them, also of one that uses us)
            raise CannotTell(f"process {pid} is ours and just starting: it may be using anything")
        return links, text, maps
    except PermissionError:
        st = dict(ln.split(":", 1) for ln in (p / "status").read_text().splitlines() if ":" in ln)
        if str(os.getuid()) in st["Uid"].split() and not st["State"].strip().startswith("Z") \
                and st["Name"].strip() not in DAEMONS:
            raise CannotTell(f"process {pid} ({st['Name'].strip()}) is ours and cannot be read: it may be using "
                             "anything") from None
        raise


def users(*paths) -> list:
    """Pids working in the folder at any of `paths`: their cwd, an open file or a mapped file is inside it, or its name
    (a mkdtemp's, so nothing else's) is in their arguments or environment, however the way to it is spelled (a suite's
    pytest outlives a killed suite and has the home in its environment, not always open). CannotTell: a process of ours
    that can't be read."""
    names = {str(n) for p in paths for n in (p, os.path.realpath(p))}
    words = {os.path.basename(n).encode() for n in names}
    out = []
    for pid in pids():
        if pid == os.getpid():
            continue
        try:
            links, text, maps = proc_names(pid)
        except OSError:
            continue
        if any(x == n or x.startswith(n + "/") for n in names for x in links) or \
                any(w in text for w in words) or any(n + "/" in maps for n in names):
            out.append(pid)
    return out


# ---- which folder a mark is of, and moving it without replacing anything
def _libc(name: str, *args) -> None:
    try:
        call = getattr(ctypes.CDLL(None, use_errno=True), name)
    except AttributeError:
        raise OSError(errno.ENOSYS, name) from None
    if call(*args):
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))


def _born(fd: int) -> int | None:
    """When the folder was made, ns (statx: Python's stat has no birth time on Linux); None: its filesystem doesn't say."""
    buf = (ctypes.c_ubyte * 256)()
    try:
        _libc("statx", fd, b"", 0x1000, ctypes.c_uint(0x800), buf)  # (AT_EMPTY_PATH, STATX_BTIME)
    except OSError:
        return None
    (mask,), (sec, ns) = struct.unpack_from("=I", buf, 0), struct.unpack_from("=qI", buf, 80)
    return sec * 10**9 + ns if mask & 0x800 else None


def whose(fd: int) -> dict:
    """What tells the folder open as fd from every copy of it, also one that got its path and its inode: no copy is as
    old."""
    st = os.fstat(fd)
    return {"dev": st.st_dev, "ino": st.st_ino, "born": _born(fd)}


def _at(p: Path, fd: int) -> bool:
    """p is the folder open as fd."""
    try:
        st, own = os.stat(p, follow_symlinks=False), os.fstat(fd)
    except FileNotFoundError:
        return False
    return (st.st_dev, st.st_ino) == (own.st_dev, own.st_ino)


def _move(a: Path, b: Path) -> None:
    """Rename, never over anything (os.rename replaces an empty folder). Where that can't be had it is an OSError, and
    nothing is moved or swept there."""
    _libc("renameat2", -100, os.fsencode(a), -100, os.fsencode(b), ctypes.c_uint(1))  # (AT_FDCWD, RENAME_NOREPLACE)


def _write_mark(fd: int, mark: dict) -> None:
    """Into the folder open as fd, whatever its path is now. Once: nothing rewrites a mark."""
    h = os.open(f"{MARK}.tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    with open(h, "w") as f:
        f.write(json.dumps(mark))
    os.rename(f"{MARK}.tmp", MARK, src_dir_fd=fd, dst_dir_fd=fd)


def _read_mark(fd: int) -> dict:
    try:
        with open(os.open(MARK, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


# ---- removing
def _names(home: Path, token: str) -> tuple:
    return home.with_name(f"{home.name}.gone-{token}"), home.with_name(f"{home.name}.dead-{token}")


def _drop(d: Path, ours, used) -> bool:
    """Remove the scratch folder at d, as the module says. ours(fd, its mark, d): (its own path, its token), or None: not
    to be removed. used(*paths): somebody works in it. True: it is gone."""
    d = Path(os.path.realpath(d.parent)) / d.name
    try:
        fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        it = ours(fd, _read_mark(fd), d)
        if it is None:
            return False
        home, (gone, dead) = it[0], _names(*it)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # (one sweeper at a time; a killed one's lock goes with it)
        if not _at(d, fd):
            return False
        if d == dead:
            return not used(dead) and _clear(dead)
        if d == home and used(home):
            return False
        return _set_aside(fd, d, home, gone, dead, used) and _clear(dead)
    except (CannotTell, OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    finally:
        os.close(fd)


def _set_aside(fd: int, d: Path, home: Path, gone: Path, dead: Path, used) -> bool:
    """The folder at `dead`, decided; or (in use, not it, can't tell, interrupted) back at `home`."""
    moved = d == gone
    try:
        if not moved:
            _move(home, gone)
            moved = True
        if not _at(gone, fd) or used(home, gone):
            return False
        _move(gone, dead)
        moved = False
        return _at(dead, fd)
    finally:
        if moved or _at(gone, fd):
            with contextlib.suppress(OSError):  # (something new at its path: it stays aside, and is tried again)
                _move(gone, home)


def _clear(dead: Path) -> bool:
    """Its mark last, so that what a kill leaves is still known."""
    with os.scandir(dead) as there:
        found = list(there)
    for e in found:
        if e.name == MARK:
            continue
        if e.is_dir(follow_symlinks=False):
            shutil.rmtree(e.path, ignore_errors=True)
        else:
            os.unlink(e.path)
    if any(n != MARK for n in os.listdir(dead)):
        return False
    with contextlib.suppress(FileNotFoundError):
        os.unlink(dead / MARK)
    os.rmdir(dead)
    return True


def sweep_stale(root, prefix: str = "") -> list:
    """Remove the marked scratch folders in `root` whose owner is gone and that no process uses. Returns them."""
    swept = []
    for d in list(Path(root).glob(f"{prefix}*")):
        def stale(fd, mark, at):  # (a mark that lacks any of these is none of ours, and stays)
            home, token, who = Path(mark["path"]), mark["token"], whose(fd)
            if who["born"] is None or any(mark[k] != v for k, v in who.items()) or not TOKEN.fullmatch(token) \
                    or os.fstat(fd).st_uid != os.getuid() or alive(mark):
                return None
            return (home, token) if at in (home, *_names(home, token)) else None
        if (d / MARK).is_file():
            if _drop(d, stale, users):
                swept.append(str(d))
        elif DEAD.search(d.name) and not d.is_symlink():  # (emptied, and killed before its last step)
            with contextlib.suppress(OSError):
                os.rmdir(d)
    return swept


def remove(path) -> None:
    """One of this process' own."""
    if _OWN.get(str(path), [None])[0] == (os.getpid(), started("self")):
        _, who, home, token = _OWN.pop(str(path))
        _drop(Path(path), lambda fd, mark, at: (home, token) if whose(fd) == who and at == home else None,
              lambda *paths: False)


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
    home, token = Path(os.path.realpath(d)), os.urandom(8).hex()
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        who = whose(fd)
        _write_mark(fd, {"pid": os.getpid(), "started": started("self"), "boot": _boot(), "ns": namespace(),
                         "made": time.time(), "path": str(home), "token": token, **who})
    finally:
        os.close(fd)
    _OWN[d] = ((os.getpid(), started("self")), who, home, token)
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
