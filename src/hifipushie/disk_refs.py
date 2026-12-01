"""What names a cache: every regular file in the roots (disk_protect.roots) is read as bytes for names of our stores,
whatever its type, because a name that was missed is a file that is lost. One walk also finds the links. disk_names:
what could be one; disk_match: which names it holds; disk_read: how a file is read.

Read: everything, streamed with an overlap. Decompressed first: gzip, bzip2, xz, zstd, zip (also one after something
else), tar, zlib and lzma-alone (by whether they unpack), brotli (by .br), nested ones too. Can't be told and are read
as they are: deflate without a header, zlib with a preset dictionary. Wide text (UTF-16 / 32, numpy strings) counts.
Not read, by the file's first bytes and never by its extension: PNG, JPEG, EXR and MP4; a .glb beyond its JSON chunk;
numpy arrays of floats, bools and integers over one byte (what follows one is read). Not entered: .git, node_modules,
Python venvs. RECORDS: lists of what was deleted. What cannot be read whole within its bounds (disk_names.Budget)
refuses the sweep, by its name.

The pieces of a file that could hold a name are kept, whatever names there are then, by size, mtime, ctime and inode
(<home>/_cache/disk_names.json): a later survey reads only what changed."""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import multiprocessing
import os
import re
import resource
import stat as stat_
import time
from pathlib import Path

from . import disk_protect, disk_scratch
from .disk_match import Refs
from .disk_names import CHUNK, STAGE, STATES, Budget, Names  # noqa: F401 (CHUNK: the tests' edge)
from .disk_protect import Refused
from .disk_read import scan

VERSION = 3
SMALL = 1 << 28  # bytes: no more than this are read in this process
WORKERS = 8
WORKER_GB = 3  # of address space: a file that takes more fails there, by its name
INDEXES = re.compile(r".*/_cache/(disk_names\.json(\.\d+\.tmp)?|disk_blends\.json)")  # (any home's: all the names there are)
# The records of the deletion of 2026-12-01, by exact place and content (nothing else, and nothing in another place or
# with another byte, is spared): the lists name what was deleted and refer to nothing. The archive holds the deleted
# folders' scripts and notes, whose text still counts; only the paths its members had do not (as no file's own path does).
RECORDS_DIR = "_diskclean_20261201"
RECORDS = {
    "archive_files.txt": "37777a5bcb546c30f97583c8f5a199f20a9143a9146bd7df43485004ae56dd80",
    "delete.txt": "4795ec88e0c6644e51636190edfb2789b4e1be80731140a54e0f99500336ec36",
    "deleted.log": "5f08bd2d99713bf466292d8e9838b0195eaa035f4da930071fac2d4ad90f4913",
    "keep.txt": "32029c99a1c0c03a188c44ae088cf84874eed33f867c3fd7e488272cb029d371",
    "scripts_and_notes.tar.zst": "1e8ce36348251fc339b1b4262c830325188ad6a5421a04310a074d86c9c5216c",
}


def _record(f, path: str, home) -> bool:
    if home is None or os.path.dirname(path) != os.path.join(home, RECORDS_DIR) or os.path.basename(path) not in RECORDS:
        return False
    sha = hashlib.file_digest(f, "sha256").hexdigest()
    f.seek(0)
    return sha == RECORDS[os.path.basename(path)]


def file_names(path: str, home: str | None = None, until: float | None = None) -> list:
    """The names one file holds (gone meanwhile: none). until: when at the latest (time.monotonic)."""
    try:
        f = open(path, "rb")
    except FileNotFoundError:
        return []
    except OSError as e:
        raise Refused(f"{path}: cannot tell what it names ({e})") from None
    with f:
        try:
            st = os.fstat(f.fileno())
            out = Names(Budget(min(st.st_size, st.st_blocks * 512), until))
            if _record(f, path, home):
                if not path.endswith(".tar.zst"):
                    return []
                out.headers = False
            scan(f, out)
        except Exception as e:  # (whatever a damaged file makes a reader raise: not knowing is a refusal)
            raise Refused(f"{path}: cannot tell what it names ({type(e).__name__}: {e})") from None
    return sorted(out)


def _names_or_fault(path: str, home, until) -> list | str:
    try:
        return file_names(path, home, until)
    except Refused as e:
        return str(e)


def _batch(paths: list, home, until) -> list:
    return [_names_or_fault(p, home, until) for p in paths]


def _bounded() -> None:
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    n = WORKER_GB << 30
    resource.setrlimit(resource.RLIMIT_AS, (n if soft == resource.RLIM_INFINITY else min(n, soft), hard))


def _scan_all(todo: list, home=None, until=None) -> dict:
    """{path: its names, or (text) why they cannot be told} of (path, size): here when little, else by a few processes."""
    if sum(s for _, s in todo) < SMALL and len(todo) < 4000:
        return {p: _names_or_fault(p, home, until) for p, _ in todo}
    batches, now, size = [], [], 0
    for p, s in sorted(todo, key=lambda x: -x[1]):
        now.append(p)
        size += s
        if size > 1 << 26 or len(now) >= 500:
            batches.append(now)
            now, size = [], 0
    batches.append(now)
    out = {}
    with cf.ProcessPoolExecutor(min(WORKERS, os.cpu_count() or 1), initializer=_bounded,
                                mp_context=multiprocessing.get_context("spawn")) as ex:
        for ps, ns in zip(batches, ex.map(_batch, batches, [home] * len(batches), [until] * len(batches))):
            out.update(zip(ps, ns))
    return out


def _known(index: Path) -> dict:
    try:
        d = json.loads(index.read_text())
        return d["files"] if d["version"] == VERSION else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _tidy(index: Path) -> None:
    """The half-written indexes of writers that are gone, in this home's _cache."""
    for f in index.parent.glob(f"{index.name}.*.tmp"):
        pid = f.name.split(".")[-2]
        if pid.isdigit() and disk_scratch.started(pid) is None and not f.is_symlink() and disk_scratch.namespace():
            f.unlink(missing_ok=True)


def survey(home: Path, seen: dict | None = None, until: float | None = None) -> tuple:
    """({link's real target in the home: the link}, the names anything in the roots mentions). Minutes the first time.
    seen: the index of an earlier survey, brought up to date in place. until: refuses past it (time.monotonic)."""
    home = Path(os.path.realpath(home))
    index = home / "_cache" / "disk_names.json"
    known = dict(seen) if seen else _known(index)
    kept, seen = seen, {}
    links, todo = {}, []
    pre = str(home) + "/"
    for r in disk_protect.roots(home):
        for e, is_link in disk_protect.walk(r):
            if until is not None and time.monotonic() > until:
                raise Refused("looking again took too long")
            if is_link:
                t = os.path.realpath(e.path)
                if t.startswith(pre):  # (a link to the whole home is the same home under another name)
                    links.setdefault(t, e.path)
                continue
            if e.path.startswith(pre + "_disk/") or INDEXES.fullmatch(e.path):
                continue
            try:
                st = e.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if not stat_.S_ISREG(st.st_mode):
                continue
            k = [st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino]
            old = known.get(e.path)
            if old and old[:4] == k:
                seen[e.path] = old
            elif st.st_size:
                seen[e.path] = k
                todo.append((e.path, st.st_size))
    faults = []
    for p, names in _scan_all(todo, str(home), until).items():
        if isinstance(names, str):
            faults.append(names)
            del seen[p]
        else:
            seen[p] = [*seen[p][:4], *names]
    if kept is not None:
        kept.clear()
        kept.update(seen)
    if todo and index.parent.is_dir():
        _tidy(index)
        tmp = index.with_name(f"{index.name}.{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps({"version": VERSION, "files": seen}, separators=(",", ":")))
            os.replace(tmp, index)
        except OSError:  # (no room: the next survey reads everything again)
            tmp.unlink(missing_ok=True)
    if faults:  # (after the index is kept: the next survey reads only these again)
        raise Refused("; ".join(faults[:20]) + (f"; and {len(faults) - 20} more" if len(faults) > 20 else ""))
    out = Refs()
    for p, v in seen.items():
        if len(v) > 4:
            _count(out, p, v[4:], pre)
    return links, out


def _count(out: Refs, path: str, names: list, pre: str) -> None:
    """Adds a file's pieces, less those by which a cache names itself: a stage's own name in its folder, a scene_cache's
    state files, the job folders' and the map sidecars' own names. A longer piece that holds the stage's own name counts
    for every other name; the own name by itself counts for none, also not for a stage whose name its own begins with
    (every one of its files holds it)."""
    if not path.startswith(pre):
        out |= _ends(names)
        return
    rel = path[len(pre):].split("/")
    own = rel[0]
    got = {n for n in _ends(names) if n != own}
    if rel[-1] in STATES and "scene_cache" in rel:
        got = {n for n in got if re.match(STAGE.decode(), n)}
    elif rel[:2] == ["_cache", "cloth"]:
        got = {n for n in got if not re.match(r"(job|pre)_", n)}
    elif own == "_images":
        got = {n for n in got if not n.startswith("mk_")}
    if re.match(STAGE.decode(), own):
        mine = {n for n in got if own in n}
        out.mine(own, mine)
        got -= mine
    out |= got


def _ends(names) -> set:
    """A piece as it is, and without its extension or the punctuation the text put after it (a mesh in rt/ is named by
    a whole piece: disk_kinds.named)."""
    out = set(names)
    out |= {n.rstrip("-_.:") for n in names}
    return out | {os.path.splitext(n)[0] for n in out}
