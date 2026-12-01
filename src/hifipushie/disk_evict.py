"""Deleting what a sweep chose, in an order that loses nothing when it is wrong or killed:
1. each entry's files are renamed into <home>/_disk/trash-<time>-<pid>/, under its model's lock and only if nothing about it
   changed since it was listed (size, mtime, inode of every file and the folder's own mtime, which a hit touches);
2. the whole survey again (disk_protect.Guard.look): links, names, approvals, open files, as they are now;
3. what turned out protected goes back, never over a file made meanwhile; COMMIT is written; the rest is unlinked.
A sweep killed before COMMIT is undone by the next one, or by the next write (disk.recover: needs no arming, for it puts
back); one killed after it is finished: in an armed home, or by `apply` of the very list whose hash the COMMIT carries
(disk.apply_list; a COMMIT without one, a sweep's own, waits for arming). What can't go back yet (its model in use, made
again) stays in the trash, is named, and is tried again. Folders are never removed.

A mark (disk_kinds.FIRST) says that the rest of its entry is right. It goes back last, and only when every other file of
the entry, as ENTRIES in the trash lists them, was put back just before it or lies where it was exactly as it was: with
one missing, made again or written since, the mark stays in the trash. So it does when nothing lists its entry.

A model's lock (<home>/_disk/locks/<model>, flock): `using(name)` is held shared by what writes or reads a scene's
cache (scene_sync.sync, scene_objects.objects, the stage writers) and taken exclusively, without waiting, to rename."""

from __future__ import annotations

import contextlib
import fcntl
import functools
import json
import os
import time
from pathlib import Path

from . import disk_protect
from .disk_kinds import FIRST, Entry, look

COMMIT = "COMMIT"
ENTRIES = "ENTRIES.jsonl"  # (no model's name: it has a dot)
OWN = {COMMIT, f"{COMMIT}.tmp", ENTRIES}  # a trash folder's own files, at its top
LIST = "list "  # a COMMIT's first line, when an approved list is what decided it: its hash
RECHECK_S = 300.0  # looking again with files in the trash takes no longer, or all of them go back
RELOOK_S = 60.0  # a first survey that took longer is brought up to date before anything is moved


def home_dir() -> Path:
    from . import store
    return Path(store.HOME)


def _lock_file(home: Path, name: str):
    """(In a home that is there; a missing one is not made.)"""
    if name in ("", ".", "..") or "/" in name or "\0" in name:
        raise ValueError(f"no name of a folder in a home: {name!r}")
    d = Path(home) / "_disk"
    for x in (d, d / "locks"):
        x.mkdir(exist_ok=True)
    return open(d / "locks" / name, "a")


@contextlib.contextmanager
def using(name: str):
    """Held while a model's scene_cache or stage is written or read: no sweep takes anything of it. Where no lock can
    be made (read-only, no room) the work goes on: what it touches or writes changes the stamps a sweep compares.
    A name that is no model's is the store's ValueError, before anything is made."""
    from . import store
    store._dir(name)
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
        self.left: list = []  # what could not be put back, in the trash

    def at(self, f: Path) -> Path:
        return self.dir / os.path.relpath(f, self.home)

    def take(self, e: Entry) -> bool:
        """Move an entry aside; all of it, or (changed, in use) nothing."""
        rel = os.path.relpath(e.path, self.home)
        with _sole(self.home, rel.split("/")[0]) as mine:
            if not mine or not all(_same(p, st) for p, st in e.stamp.items()):
                return False
            if not self._list(e):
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
            self._back(e)
            return False

    def _list(self, e: Entry) -> bool:
        """Every file of the entry (one that is named somewhere stays in its place, and is of it all the same), written
        down before the first is moved. No fsync: a list lost with the power only keeps a mark in the trash."""
        if not any(f.name in FIRST for f in e.files):
            return True
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / ENTRIES, "a") as fh:  # (the line before may have been cut short)
                fh.write("\n" + json.dumps({os.path.relpath(f, self.home): e.stamp[f] for f in e.sizes}) + "\n")
            return True
        except OSError:
            return False

    def _back(self, e: Entry) -> list:
        i = next(i for i, (x, _) in enumerate(self.moved) if x is e)
        left = _return([*reversed(self.moved[i][1])], {f: e.stamp[f] for f in e.sizes})
        self.left += left
        del self.moved[i]
        return left

    def put_back(self, e: Entry) -> list:
        """Under its model's lock. What could not go back, and stays in the trash (recover tries again)."""
        with _sole(self.home, os.path.relpath(e.path, self.home).split("/")[0]) as mine:
            if mine:
                return self._back(e)
        i = next(i for i, (x, _) in enumerate(self.moved) if x is e)
        left = [to for _, to in self.moved.pop(i)[1]]
        self.left += left
        return left

    def changed(self, e: Entry, files: list) -> bool:
        return not all(_same(to, e.stamp[f]) for f, to in files)

    def commit(self, sha: str | None = None) -> dict:
        """Delete what is still here. {entry path: bytes}. sha: the approved list's."""
        out: dict = {}
        if not self.moved:
            return out
        tmp = self.dir / f"{COMMIT}.tmp"
        with open(tmp, "w") as fh:
            fh.write("\n".join([*([LIST + sha] if sha else []), *(str(to) for _, fs in self.moved for _, to in fs)]))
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
    """Back where it was, never over a file that was made meanwhile, nor through a folder that became a link (then it
    stays in the trash). Where it is already (killed between the link and the unlink): out of the trash."""
    try:
        if os.path.realpath(f.parent) != str(f.parent):
            return False
        f.parent.mkdir(parents=True, exist_ok=True)
        if not _linked(f, to):
            os.link(to, f, follow_symlinks=False)
        to.unlink()
        return True
    except OSError:
        return False


def _linked(f: Path, to: Path) -> bool:
    """One file by two names."""
    try:
        return os.path.samestat(os.lstat(f), os.lstat(to))
    except OSError:
        return False


def _return(files: list, was: dict | None) -> list:
    """[(file, where it is now)] of one entry, back in their places, the marks last and as the module says. was: {file:
    look} of every file of the entry; None: not known. Those (where they are) that could not go."""
    left, fresh = [], set()
    for f, to in files:
        if f.name in FIRST:
            continue
        there = _linked(f, to)  # (since an earlier run: it may have been written in the meantime)
        if not restore(f, to):
            left.append(to)
        elif not there:
            fresh.add(f)
    whole = was is not None and all(f.name in FIRST or f in fresh or _same(f, tuple(st)) for f, st in was.items())
    for f, to in files:
        if f.name in FIRST and not ((whole or _linked(f, to)) and restore(f, to)):
            left.append(to)
    return left


def _tidy(d: Path) -> None:
    if _only_own(d):  # (the list of the entries last: a COMMIT names nothing that is still here)
        for n in (COMMIT, ENTRIES):
            (d / n).unlink(missing_ok=True)
    for t, _, _ in os.walk(d, topdown=False):
        with contextlib.suppress(OSError):
            os.rmdir(t)  # (the trash's own folders, and only empty ones)


def _only_own(d: Path) -> bool:
    return not any(set(fs) - ({COMMIT, ENTRIES} if t == str(d) else set()) for t, _, fs in os.walk(d))


def has_trash(home) -> bool:
    try:
        return any(n.startswith("trash-") for n in os.listdir(Path(home) / "_disk"))
    except OSError:
        return False


def _listed(home: Path, d: Path) -> list:
    """Each listed entry's {file: look}. (A line cut short was written by a sweep killed before it moved that entry.)"""
    out = []
    try:
        lines = (d / ENTRIES).read_text(errors="replace").split("\n")
    except OSError:
        return out
    for ln in lines:
        with contextlib.suppress(ValueError):
            out.append({home / k: tuple(v) for k, v in json.loads(ln).items()})
    return out


def _put_all_back(home: Path, d: Path, files: list) -> list:
    """Each entry's (and each file that is in none listed) under its model's lock. Those that could not."""
    left, entries, of = [], _listed(home, d), {}
    for i, was in enumerate(entries):
        of.update(dict.fromkeys(was, i))
    groups: dict = {}
    for to in files:
        f = home / to.relative_to(d)
        groups.setdefault((to.relative_to(d).parts[0], of.get(f)), []).append((f, to))
    for (m, i), fs in groups.items():
        with _sole(home, m) as mine:
            left += _return(fs, None if i is None else entries[i]) if mine else [to for _, to in fs]
    return left


def recover(home, finish: bool = True, sha: str | None = None) -> list:
    """Under the sweep lock: what a killed sweep left. All that its COMMIT doesn't name goes back, armed or not. What it
    names was decided: it goes (finish: the home is armed still; or sha: the approved list being applied is the one that
    decided it) or waits. Returns what it did and could not, as text."""
    home, out = Path(os.path.realpath(home)), []
    for d in sorted((home / "_disk").glob("trash-*")):
        if d.is_symlink() or not d.is_dir():
            continue
        done = d / COMMIT
        files = [Path(t) / f for t, _, fs in os.walk(d) for f in fs]
        files = [f for f in files if f not in [d / n for n in OWN]]
        lines = done.read_text().split("\n") if done.exists() else []
        by = lines[0][len(LIST):] if lines and lines[0].startswith(LIST) else None
        names = {x for x in lines if x}
        if not done.exists():
            (d / f"{COMMIT}.tmp").unlink(missing_ok=True)
        back = [f for f in files if str(f) not in names]
        left = _put_all_back(home, d, back)
        wait = [f for f in files if str(f) in names]
        go = finish or (by is not None and by == sha)
        for f in wait if go else ():
            f.unlink()
        if len(back) > len(left):
            out.append(f"disk: an interrupted sweep undone: {len(back) - len(left)} files back in their places")
        out += stranded(left)
        if wait and go and not finish:
            out.append(f"disk: {len(wait)} files that this list's interrupted apply had decided to delete are deleted")
        elif wait and not go:
            out.append(f"disk: {len(wait)} files an interrupted sweep had decided to delete wait in {d} (not armed"
                       + (f"; applying the approved list {by[:12]} again finishes it)" if by else ")"))
        _tidy(d)
    return out


def stranded(left: list) -> list:
    if not left:
        return []
    return ["disk: could not be put back (in use, made again meanwhile, or the mark of what could not or was written "
            "since), still in the trash, tried again at the next write or sweep: " + ", ".join(map(str, left[:20]))
            + (f" and {len(left) - 20} more" if len(left) > 20 else "")]


def evict(home, sweeps: list, guard, why, log=None, sha: str | None = None) -> int:
    """Delete what `sweeps` chose, as the module says. why(guard, kind name, entry): why it stays, or None. sha: the
    approved list's that chose it."""
    if guard.took > RELOOK_S and any(sw.go for sw in sweeps):
        guard.look()
    trash = Trash(home)
    say = log or (lambda s: None)
    taken = []
    try:
        for sw in sweeps:
            taken += [(sw, e) for e in sw.go if e.files and why(guard, sw.kind, e) is None and trash.take(e)]
        if taken:
            guard.look(within=RECHECK_S)
        for sw, e in taken:
            files = next(fs for x, fs in trash.moved if x is e)
            used = any(o == str(to) or o.startswith(str(trash.at(e.path)) + "/") for _, to in files for o in guard.open)
            stays = "open in a live process" if used else "written meanwhile" if trash.changed(e, files) else \
                why(guard, sw.kind, e) or ("named meanwhile" if e.without(guard.refs) is not e else None)
            if stays:
                say(f"disk: {e.path} " + ("is not deleted, but not all of it could be put back: " if trash.put_back(e) else
                                          "stays: ") + stays)
        freed = trash.commit(sha) if taken else {}
    finally:
        trash.close()
        for ln in stranded(trash.left):
            say(ln)
    for sw, e in taken:
        sw.freed += freed.get(e.path, 0)
    return sum(s.freed for s in sweeps)


def refuse_links(home) -> None:
    """The trash and the lists lie in the home itself."""
    d = Path(home) / "_disk"
    if d.is_symlink() or (d.exists() and os.stat(d).st_dev != os.stat(home).st_dev):
        raise disk_protect.Refused(f"{d} is not a folder of the home itself")
