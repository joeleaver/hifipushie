"""What names a cache: every regular file in the roots (disk_protect.roots) is read as bytes for names of our stores,
whatever its type, because a name that was missed is a file that is lost. One walk also finds the links.

Read: everything, streamed with an overlap. Decompressed first: gzip, bzip2, xz, zstd, zip and tar, nested ones too.
Wide text (UTF-16 / 32, numpy strings) counts. Not read, by the file's first bytes and never by its extension:
pictures, sound, video and fonts; a .glb beyond its JSON chunk; numpy arrays of floats, bools and integers over one
byte. Not entered: .git, node_modules, Python venvs. What cannot be read refuses the sweep.

A file's names are kept by size, mtime, ctime and inode (<home>/_cache/disk_names.json): a later survey reads only
what changed."""

from __future__ import annotations

import bz2
import concurrent.futures as cf
import gzip
import io
import json
import lzma
import multiprocessing
import os
import re
import stat as stat_
import subprocess
import tarfile
import tempfile
import zipfile
import zlib
from pathlib import Path

from . import disk_protect
from .disk_protect import Refused

VERSION = 1
CHUNK = 1 << 24
SMALL = 1 << 28  # bytes: no more than this are read in this process
OVERLAP = 2048  # longer than any name in UTF-32
STAGE = rb"_(?:skin|sr|g3|meb|lb)_"
STAGE_AT = re.compile(rb"(?=(" + STAGE + rb"[\w\-]{1,120}))")
KEYED = rb"(?:groom|tiles|mp2|mediapipe|bisenet|sapiens03|moge2|lashes|pre|job)_[0-9a-f]{8,}"
PATTERNS = [  # (what must be in the bytes at all, the name)
    ((b"_cache", b"_images"), re.compile(rb"(?:_cache|_images)[/\\]+([\w.:\-/\\]{1,240})")),
    ((b"mk_",), re.compile(rb"mk_[\w\-]{8,100}")),
    ((b"_skin_", b"_sr_", b"_g3_", b"_meb_", b"_lb_"), re.compile(STAGE + rb"[\w\-]{1,120}")),
    ((b"groom_", b"tiles_", b"mp2_", b"mediapipe_", b"bisenet_", b"sapiens03_", b"moge2_", b"lashes_", b"pre_", b"job_"),
     re.compile(KEYED)),
]
LITERALS = [x for lits, _ in PATTERNS for x in lits]
WIDE = [x.decode().encode(e) for x in LITERALS for e in ("utf-16-le", "utf-32-le", "utf-16-be", "utf-32-be")]
PAYLOAD = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF8", b"RIFF", b"\x76\x2f\x31\x01", b"#?RADIANCE", b"OTTO", b"wOFF",
           b"wOF2", b"ID3", b"OggS", b"fLaC")
INDEXES = ("/_cache/disk_names.json", "/_cache/disk_blends.json")  # (any home's: all the names there are)
STATES = ("inputs_state.json", "used.json", "rt_state.json")  # (a scene_cache's own list of itself)


class Names(set):
    cut = False  # something compressed in it ended early or was none: its raw bytes are read too


def _add(out: set, buf: bytes) -> None:
    for lits, rx in PATTERNS:
        if any(x in buf for x in lits):
            for m in rx.finditer(buf):
                t = (m[1] if rx.groups else m[0]).decode("latin1").replace("\\", "/")
                out.update(p for p in t.split("/") if p)
    for m in STAGE_AT.finditer(buf) if any(x in buf for x in PATTERNS[2][0]) else ():
        out.add(m[1].decode("latin1"))  # (one stage name inside another's: "_g3_a_sr_b" counts as _sr_b too)


def scan(f, out: set, depth: int = 0) -> None:
    """The names in a byte stream (seekable or not)."""
    head = _read(f, 512)
    if head.startswith(PAYLOAD) or head[4:8] == b"ftyp":
        return
    if head.startswith((b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07")):
        raise Refused("a 7z or rar archive")
    if head[:4] == b"glTF" and len(head) >= 20:
        n = int.from_bytes(head[12:16], "little")
        return _plain(io.BytesIO(head[20:] + _read(f, max(0, min(n, 1 << 28) - len(head) + 20))), out)
    if head[:6] == b"\x93NUMPY":
        m = re.search(rb"'descr': '[<>|=]([a-zA-Z])(\d*)'", head)
        if m and (m[1] in b"fcb" or m[1] in b"iuMm" and m[2] != b"1"):
            return
    body = _Joined(head, f)
    if depth < 6:
        if head[:2] == b"\x1f\x8b":
            return _unpacked(gzip.GzipFile(fileobj=body), out, depth)
        if head[:3] == b"BZh":
            return _unpacked(bz2.BZ2File(body), out, depth)
        if head[:6] == b"\xfd7zXZ\0":
            return _unpacked(lzma.LZMAFile(body), out, depth)
        if head[:4] == b"\x28\xb5\x2f\xfd":
            return _zstd(body, out, depth)
        if head[:4] in (b"PK\3\4", b"PK\5\6"):
            return _zip(f, body, out, depth)
        if head[257:262] == b"ustar":
            return _tar(body, out, depth)
    _plain(body, out)


class _Joined(io.RawIOBase):
    """What was read already, then the rest."""

    def __init__(self, head: bytes, f):
        self.head, self.f = head, f

    def readable(self):
        return True

    def read(self, n=-1):
        if self.head:
            n = len(self.head) if n is None or n < 0 else n
            b, self.head = self.head[:n], self.head[n:]
            return b
        return self.f.read(CHUNK if n is None or n < 0 else n)

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


def _read(f, n: int) -> bytes:
    out = b""
    while len(out) < n:
        b = f.read(n - len(out))
        if not b:
            break
        out += b
    return out


def _plain(f, out: set) -> None:
    tail = b""
    while True:
        b = f.read(CHUNK)
        if not b:
            return
        buf = tail + b
        _add(out, buf)
        if b"\0" in buf and any(w in buf for w in WIDE):
            _add(out, buf.replace(b"\0", b""))
        tail = buf[-OVERLAP:]


def _unpacked(f, out: set, depth: int) -> None:
    try:
        scan(f, out, depth + 1)
    except (EOFError, OSError, zlib.error, lzma.LZMAError) as e:
        if getattr(e, "errno", None):
            raise  # (the disk's error, not the file's)
        out.cut = True  # (cut short, or not compressed after all)


def _zstd(f, out: set, depth: int) -> None:
    with tempfile.TemporaryFile() as src:
        while b := f.read(CHUNK):
            src.write(b)
        src.seek(0)
        try:
            p = subprocess.Popen(["zstd", "-dcq"], stdin=src, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise Refused(f"zstd is not installed ({e})") from e
        with p:
            scan(p.stdout, out, depth + 1)
            while p.stdout.read(CHUNK):
                pass
        out.cut = out.cut or p.returncode != 0


def _zip(f, body, out: set, depth: int) -> None:
    tmp = None
    try:
        if depth:  # (a member's stream: some cannot seek, and a streamed tar's cannot even say so)
            tmp = tempfile.TemporaryFile()
            while b := body.read(CHUNK):
                tmp.write(b)
        with zipfile.ZipFile(tmp or f) as z:
            for i in z.infolist():
                _add(out, i.filename.encode("utf-8", "replace"))
                with z.open(i) as m:
                    scan(m, out, depth + 1)
    except (zipfile.BadZipFile, EOFError, zlib.error):  # (cut short, or no zip after all: its bytes as they are)
        src = tmp or f
        src.seek(0)
        _plain(src, out)
    except (RuntimeError, NotImplementedError) as e:
        raise Refused(f"a zip that cannot be read ({e})") from e
    finally:
        if tmp:
            tmp.close()


def _tar(body, out: set, depth: int) -> None:
    try:
        with tarfile.open(fileobj=io.BufferedReader(body, CHUNK), mode="r|") as t:
            for m in t:
                _add(out, f"{m.name} {m.linkname}".encode("utf-8", "replace"))
                if m.isreg() and (g := t.extractfile(m)):
                    scan(g, out, depth + 1)
    except tarfile.TarError:
        out.cut = True


def file_names(path: str) -> list:
    """The names one file holds (gone meanwhile: none)."""
    out = Names()
    try:
        with open(path, "rb") as f:
            scan(f, out)
            if out.cut:
                f.seek(0)
                _plain(f, out)
    except FileNotFoundError:
        return []
    except Exception as e:  # (whatever a damaged file makes a reader raise: not knowing is a refusal)
        raise Refused(f"{path}: cannot tell what it names ({type(e).__name__}: {e})") from None
    return sorted(out)


def _names_or_fault(path: str) -> list | str:
    try:
        return file_names(path)
    except Refused as e:
        return str(e)


def _batch(paths: list) -> list:
    return [_names_or_fault(p) for p in paths]


def _scan_all(todo: list) -> dict:
    """{path: its names, or (text) why they cannot be told} of (path, size): here when little, else by a few processes."""
    if sum(s for _, s in todo) < SMALL and len(todo) < 4000:
        return {p: _names_or_fault(p) for p, _ in todo}
    batches, now, size = [], [], 0
    for p, s in sorted(todo, key=lambda x: -x[1]):
        now.append(p)
        size += s
        if size > 1 << 26 or len(now) >= 500:
            batches.append(now)
            now, size = [], 0
    batches.append(now)
    out = {}
    with cf.ProcessPoolExecutor(min(8, os.cpu_count() or 1), mp_context=multiprocessing.get_context("spawn")) as ex:
        for ps, ns in zip(batches, ex.map(_batch, batches)):
            out.update(zip(ps, ns))
    return out


def survey(home: Path) -> tuple:
    """({link's real target in the home: the link}, the names anything in the roots mentions). Minutes the first time."""
    home = Path(os.path.realpath(home))
    index = home / "_cache" / "disk_names.json"
    try:
        d = json.loads(index.read_text())
        known = d["files"] if d["version"] == VERSION else {}
    except (OSError, ValueError, KeyError, TypeError):
        known = {}
    links, seen, todo = {}, {}, []
    pre = str(home) + "/"
    for r in disk_protect.roots(home):
        for e, is_link in disk_protect.walk(r):
            if is_link:
                t = os.path.realpath(e.path)
                if t.startswith(pre):  # (a link to the whole home is the same home under another name)
                    links.setdefault(t, e.path)
                continue
            if e.path.startswith(pre + "_disk/") or e.path.endswith(INDEXES):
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
    for p, names in _scan_all(todo).items():
        if isinstance(names, str):
            faults.append(names)
            del seen[p]
        else:
            seen[p] = [*seen[p][:4], *names]
    if todo and index.parent.is_dir():
        tmp = index.with_name(f"{index.name}.{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps({"version": VERSION, "files": seen}, separators=(",", ":")))
            os.replace(tmp, index)
        except OSError:  # (no room: the next survey reads everything again)
            tmp.unlink(missing_ok=True)
    if faults:  # (after the index is kept: the next survey reads only these again)
        raise Refused("; ".join(faults[:20]) + (f"; and {len(faults) - 20} more" if len(faults) > 20 else ""))
    out: set = set()
    for p, v in seen.items():
        if len(v) > 4:
            out |= _counted(p, v[4:], pre)
    return links, out


def _counted(path: str, names: list, pre: str) -> set:
    """A file's names, less those by which a cache names itself: a stage's own name in its folder, a scene_cache's
    state files, the job folders' and the map sidecars' own names."""
    if not path.startswith(pre):
        return _ends(names)
    rel = path[len(pre):].split("/")
    if rel[-1] in STATES and "scene_cache" in rel:
        return {n for n in _ends(names) if re.match(STAGE.decode(), n) and n != rel[0]}
    got = {n for n in _ends(names) if n != rel[0]}
    if rel[:2] == ["_cache", "cloth"]:
        got = {n for n in got if not re.match(r"(job|pre)_", n)}
    elif rel[0] == "_images":
        got = {n for n in got if not n.startswith("mk_")}
    return got


def _ends(names) -> set:
    """A name, without its extension, and without what punctuation the text put after it."""
    out = set(names)
    out |= {n.rstrip("-_.:") for n in names}
    return out | {os.path.splitext(n)[0] for n in out}
