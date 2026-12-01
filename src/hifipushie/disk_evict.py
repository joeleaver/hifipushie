"""Deleting what a sweep chose, in an order that loses nothing when it is wrong or killed:
1. each entry's files are renamed into <home>/_disk/trash-<time>-<pid>/, under its model's lock and only if nothing about it
   changed since it was listed (size, mtime, inode of every file and the folder's own mtime, which a hit touches);
2. the whole survey again (disk_protect.Guard.look): links, names, approvals, open files, as they are now;
3. what turned out protected goes back, never over a file made meanwhile; COMMIT is written; the rest is unlinked.
A sweep killed before COMMIT is undone by the next one, after it finished. Folders are never removed.

A model's lock (<home>/_disk/locks/<model>, flock): `using(name)` is held shared by what writes or reads a scene's
cache (scene_sync.sync, scene_objects.objects, the stage writers) and taken exclusively, without waiting, to rename."""

from __future__ import annotations

import contextlib
import fcntl
import functools
import os
import time
from pathlib import Path

from . import disk_protect
from .disk_kinds import FIRST, Entry, look

COMMIT = "COMMIT"


def home_dir() -> Path:
    from . import store
    return Path(store.HOME)


def _lock_file(home: Path, name: str):
    d = Path(home) / "_disk" / "locks"
    d.mkdir(parents=True, exist_ok=True)
    return open(d / name, "a")


@contextlib.contextmanager
def using(name: str):
    """Held while a model's scene_cache or stage is written or read: no sweep takes anything of it. Where no lock can
    be made (read-only, no room) the work goes on: what it touches or writes changes the stamps a sweep compares."""
    try:
        fh = _lock_file(home_dir(), name)
    except OSError:
        yield
        return
    with fh:
        fcntl.flock(fh, fcntl.LOCK_SH)
        yield


def holds_model(fn):
    """using(name) around a function whose first argument is the model's name."""
    @functools.wraps(fn)
    def held(name, *a, **kw):
        with using(name):
            return fn(name, *a, **kw)
    return held


@contextlib.contextmanager
def _sole(home: Path, name: str):
    with _lock_file(home, name) as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def _same(f: Path, was: tuple) -> bool:
    try:
        return look(f) == was
    except OSError:
        return False


class Trash:
    def __init__(self, home):
        self.home = Path(os.path.realpath(home))
        self.dir = self.home / "_disk" / f"trash-{time.time_ns()}-{os.getpid()}"
        self.moved: list = []  # (entry, [(file, where it is now)])

    def at(self, f: Path) -> Path:
        return self.dir / os.path.relpath(f, self.home)

    def take(self, e: Entry) -> bool:
        """Move an entry aside; all of it, or (changed, in use) nothing."""
        rel = os.path.relpath(e.path, self.home)
        with _sole(self.home, rel.split("/")[0]) as mine:
            if not mine or not all(_same(p, st) for p, st in e.stamp.items()):
                return False
            got: list = []
            self.moved.append((e, got))
            for f in sorted(e.files, key=lambda f: f.name not in FIRST):
                to = self.at(f)
                try:
                    to.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(f, to)
                except OSError:
                    break
                got.append((f, to))
                if not _same(to, e.stamp[f]):  # (written between the look and the rename)
                    break
            else:
                return True
            self.put_back(e)
            return False

    def put_back(self, e: Entry) -> None:
        i = next(i for i, (x, _) in enumerate(self.moved) if x is e)
        for f, to in reversed(self.moved[i][1]):
            restore(f, to)
        del self.moved[i]

    def changed(self, e: Entry, files: list) -> bool:
        return not all(_same(to, e.stamp[f]) for f, to in files)

    def commit(self) -> dict:
        """Delete what is still here. {entry path: bytes}."""
        out: dict = {}
        if not self.moved:
            return out
        tmp = self.dir / f"{COMMIT}.tmp"
        with open(tmp, "w") as fh:
            fh.write("\n".join(str(to) for _, fs in self.moved for _, to in fs))
            fh.flush()
            os.fsync(fh.fileno())
        os.rename(tmp, self.dir / COMMIT)
        moved, self.moved = self.moved, []  # (decided: a failure from here on is the next sweep's to finish, not to undo)
        for e, fs in moved:
            for f, to in fs:
                to.unlink(missing_ok=True)
                out[e.path] = out.get(e.path, 0) + e.sizes[f]
        return out

    def close(self) -> None:
        """Whatever was not decided goes back; the empty folders of the trash go."""
        for e, _ in list(self.moved):
            self.put_back(e)
        if not (self.dir / COMMIT).exists():
            (self.dir / f"{COMMIT}.tmp").unlink(missing_ok=True)
        _tidy(self.dir)


def restore(f: Path, to: Path) -> bool:
    """Back where it was, never over a file that was made meanwhile (then it stays in the trash)."""
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        os.link(to, f, follow_symlinks=False)
        to.unlink()
        return True
    except OSError:
        return False


def _tidy(d: Path) -> None:
    (d / COMMIT).unlink(missing_ok=True) if _only_commit(d) else None
    for t, _, _ in os.walk(d, topdown=False):
        with contextlib.suppress(OSError):
            os.rmdir(t)  # (the trash's own folders, and only empty ones)


def _only_commit(d: Path) -> bool:
    return not any(fs and set(fs) != {COMMIT} for _, _, fs in os.walk(d))


def recover(home) -> list:
    """Under the sweep lock: what a killed sweep left. Committed: its named files go, as it had decided. Not: all of
    it goes back. Returns what it did, as text."""
    home, out = Path(os.path.realpath(home)), []
    for d in sorted((home / "_disk").glob("trash-*")):
        if d.is_symlink() or not d.is_dir():
            continue
        files = [Path(t) / f for t, _, fs in os.walk(d) for f in fs if not f.startswith(COMMIT)]
        ends = (d / COMMIT).read_text().split("\n") if (d / COMMIT).exists() else None
        if ends is not None:
            names = {x for x in ends if x}
            for f in files:
                if str(f) in names:
                    f.unlink()
        else:
            (d / f"{COMMIT}.tmp").unlink(missing_ok=True)
            files.sort(key=lambda f: f.name in FIRST)  # (the marks last)
            kept = [f for f in files if not restore(home / f.relative_to(d), f)]
            out.append(f"disk: an interrupted sweep undone: {len(files) - len(kept)} files back in their places"
                       + (f", {len(kept)} left in {d} (made again meanwhile)" if kept else ""))
        _tidy(d)
    return out


def evict(home, sweeps: list, guard, why, log=None) -> int:
    """Delete what `sweeps` chose, as the module says. why(guard, kind name, entry): why it stays, or None."""
    trash = Trash(home)
    taken = []
    try:
        for sw in sweeps:
            taken += [(sw, e) for e in sw.go if e.files and why(guard, sw.kind, e) is None and trash.take(e)]
        if taken:
            guard.look()
        for sw, e in taken:
            files = next(fs for x, fs in trash.moved if x is e)
            used = any(o == str(to) or o.startswith(str(trash.at(e.path)) + "/") for _, to in files for o in guard.open)
            stays = "open in a live process" if used else "written meanwhile" if trash.changed(e, files) else \
                why(guard, sw.kind, e) or ("named meanwhile" if e.without(guard.refs) is not e else None)
            if stays:
                trash.put_back(e)
                if log:
                    log(f"disk: {e.path} stays: {stays}")
        freed = trash.commit() if taken else {}
    finally:
        trash.close()
    for sw, e in taken:
        sw.freed += freed.get(e.path, 0)
    return sum(s.freed for s in sweeps)


def refuse_links(home) -> None:
    """The trash and the lists lie in the home itself."""
    d = Path(home) / "_disk"
    if d.is_symlink() or (d.exists() and os.stat(d).st_dev != os.stat(home).st_dev):
        raise disk_protect.Refused(f"{d} is not a folder of the home itself")
