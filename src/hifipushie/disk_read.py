"""Reading any file whole for the names in it (disk_names): streamed, unpacked where it is packed, within its Budget.

A format is told by enough of its header that a text file can't pass for it. Packed files are read as bytes too (stored
members, member names, what follows the end). What can't be read to its end raises: a name may be in the rest."""

from __future__ import annotations

import bz2
import io
import lzma
import os
import re
import struct
import subprocess
import tempfile
import threading
import zipfile
import zlib

from .disk_names import CHUNK, Names, Plain
from .disk_protect import Refused

DEPTH = 6
PIECE = 1 << 20
LONG = 1 << 20  # bytes of a tar's long name or pax header
INDEX = 1 << 27  # bytes of a zip's central directory
LZ_MEMORY = 1 << 28
TMP = "/var/tmp"  # (on the disk: /tmp may be memory)


def read(f, n: int) -> bytes:
    out = []
    while n > 0 and (b := f.read(min(n, PIECE))):
        out.append(b)
        n -= len(b)
    return b"".join(out)


class _Stream(io.RawIOBase):
    """read(n) over another's, with what was read already before it; `take` sees every byte that passes."""

    def __init__(self, f, head: bytes = b"", take=None):
        self.f, self.head, self.take = f, head, take

    def readable(self):
        return True

    def read(self, n=-1):
        n = PIECE if n is None or n < 0 else n
        if self.head:
            b, self.head = self.head[:n], self.head[n:]
        else:
            b = self.f.read(n)
        if self.take and b:
            self.take(b)
        return b


class _Chunks:
    """read(n) over a generator of bytes."""

    def __init__(self, gen):
        self.gen, self.buf = gen, b""

    def read(self, n):
        while not self.buf:
            self.buf = next(self.gen, None)
            if self.buf is None:
                self.buf = b""
                return b""
        b, self.buf = self.buf[:n], self.buf[n:]
        return b


def _drain(f) -> None:
    while f.read(PIECE):
        pass


def payload(head: bytes) -> bool:
    """Pictures, sound and video that can be told for sure (a magic in letters could be a text's first word: read)."""
    return head[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" or head[:3] == b"\xff\xd8\xff" and 0xC0 <= head[3] < 0xFF or \
        head[:6] in (b"\x76\x2f\x31\x01\2\0", b"\x76\x2f\x31\x01\2\2", b"\x76\x2f\x31\x01\2\4") or \
        head[:3] == b"\0\0\0" and head[4:8] == b"ftyp"


def _packed(head: bytes):
    if head[:3] == b"\x1f\x8b\x08" and len(head) > 3 and head[3] < 0x20:
        return _gzip
    if head[:3] == b"BZh" and head[3:4] in b"123456789" and head[4:10] in (b"1AY&SY", b"\x17rE8P\x90"):
        return _bzip2
    if head[:6] == b"\xfd7zXZ\0":
        return _xz
    if head[:4] == b"\x28\xb5\x2f\xfd":
        return _zstd
    if head[:4] in (b"PK\3\4", b"PK\5\6"):
        return _zip
    if _header(head):
        return _tar
    return None


def scan(f, out: Names, depth: int = 0) -> None:
    """The names in a byte stream (seekable at depth 0)."""
    head = read(f, 512)
    if len(head) > 16 and payload(head):
        return
    if head.startswith((b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07")):
        raise Refused("a 7z or rar archive")
    body = _Stream(f, head)
    if head[:8] == b"glTF\2\0\0\0" and head[16:20] == b"JSON":
        return _plain(_Part(body, 20 + int.from_bytes(head[12:16], "little")), out)
    if head[:6] == b"\x93NUMPY":
        return _array(f, head, out)
    how = _packed(head)
    if how is None:
        return _plain(body, out)
    if depth >= DEPTH:
        raise Refused(f"packed over {DEPTH} deep")
    if how is _tar:
        return _tar(body, out, depth)
    raw = Plain(out)
    if how is _zip:
        _zip(f if depth == 0 else None, body, raw, out, depth)
    else:
        src = _Stream(body, take=raw.feed)
        how(src, out, depth)
        _drain(src)
    raw.end()


def _plain(f, out: Names) -> None:
    p = Plain(out)
    while b := f.read(PIECE):
        p.feed(b)
    p.end()


def _array(f, head: bytes, out: Names) -> None:
    """Numbers name nothing (but bytes may be text). An array of text: item by item, for nothing stands between them."""
    at = 12 if head[6:7] > b"\1" else 10
    end = at + int.from_bytes(head[8:at], "little")
    head += read(f, min(end, 1 << 16) - len(head))
    m = re.search(rb"'descr': '[<>|=]([a-zA-Z])(\d*)'", head[:end])
    if m and (m[1] in b"fcb" or m[1] in b"iuMm" and m[2] != b"1"):
        return
    raw, items = Plain(out), Plain(out)
    src = _Stream(f, head, raw.feed)
    if m and m[1] in b"SU" and len(head) >= end:
        w = int(m[2]) * (4 if m[1] == b"U" else 1)
        read(src, end)
        while w >= 5 and (b := read(src, max(1, PIECE // w) * w)):
            items.feed(b"\n".join(b[i:i + w].replace(b"\0", b"") for i in range(0, len(b), w)) + b"\n")
            out.budget.check()
        items.end()
    _drain(src)
    raw.end()


# ---- one stream, packed
def _unpacked(f, new, out: Names):
    """The bytes of a gzip, bzip2 or xz file: its streams one after another, to the last byte of the last."""
    data, first = b"", True
    while True:
        data = data.lstrip(b"\0") if not first else data  # (padding)
        if not data:
            data = f.read(1 << 18)
            if not data:
                return
            continue
        d, first = new(), False
        while not d.eof:
            starved = False
            if not data and getattr(d, "needs_input", True):
                data = f.read(1 << 18)
                starved = not data
            b = d.decompress(data, PIECE)
            data = getattr(d, "unconsumed_tail", b"")
            if b:
                out.budget.spend(len(b))
                yield b
            elif starved and not d.eof:
                raise Refused("cut short")
            else:
                out.budget.check()
        data = d.unused_data


def _with(new):
    def how(f, out, depth):
        s = _Chunks(_unpacked(f, new, out))
        scan(s, out, depth + 1)
        _drain(s)  # (a picture inside is not read; that it is whole is)
    return how


_gzip = _with(lambda: zlib.decompressobj(31))
_bzip2 = _with(bz2.BZ2Decompressor)
_xz = _with(lambda: lzma.LZMADecompressor(memlimit=LZ_MEMORY))


def _zstd(f, out: Names, depth: int) -> None:
    try:
        p = subprocess.Popen(["zstd", "-dcq", "--memory=512MB"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL)
    except OSError as e:
        raise Refused(f"zstd is not installed ({e})") from e
    bad: list = []

    def feed():
        try:
            while b := f.read(PIECE):
                p.stdin.write(b)
        except BrokenPipeError:
            pass
        except BaseException as e:  # noqa: BLE001 (raised again below)
            bad.append(e)
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass

    def chunks():
        while b := p.stdout.read(PIECE):
            out.budget.spend(len(b))
            yield b
    t = threading.Thread(target=feed, daemon=True)
    t.start()
    try:
        s = _Chunks(chunks())
        scan(s, out, depth + 1)
        _drain(s)
        code = p.wait()
    finally:
        p.kill()
        t.join()
        p.stdout.close()
        p.wait()
    if bad:
        raise bad[0]
    if code:
        raise Refused("a zstd file that does not unpack to its end")


# ---- many files, packed
def _zip(f, body, raw: Plain, out: Names, depth: int) -> None:
    tmp = None
    try:
        if f is None:  # (a member's stream: it cannot seek)
            tmp = f = tempfile.SpooledTemporaryFile(1 << 24, dir=TMP)
            while b := body.read(PIECE):
                out.budget.spooled(len(b))
                tmp.write(b)
        f.seek(0)
        while b := f.read(PIECE):
            raw.feed(b)
            out.budget.check()
        _members(f, out, depth)
    finally:
        if tmp:
            tmp.close()


def _members(f, out: Names, depth: int) -> None:
    f.seek(0)
    end = zipfile._EndRecData(f)
    if not end:
        raise Refused("a zip without its end")
    if end[5] > INDEX or end[4] > out.budget.members:
        raise Refused("a zip with too large an index")
    size = f.seek(0, os.SEEK_END)
    _gap(f, _zip_end(f, end), size, out, b"")
    with zipfile.ZipFile(f) as z:
        at = 0
        for i in sorted(z.infolist(), key=lambda i: i.header_offset):
            out.budget.member()
            if i.header_offset < at:
                raise Refused("a zip whose members overlap")
            _gap(f, at, i.header_offset, out, b"PK\3\4")
            f.seek(i.header_offset)
            h = read(f, 30)
            if len(h) < 30 or h[:4] != b"PK\3\4":
                raise Refused("a damaged zip")
            at = i.header_offset + 30 + sum(struct.unpack("<HH", h[26:30])) + i.compress_size
            if i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2):
                raise Refused(f"a zip packed by method {i.compress_type}")
            p = Plain(out)
            p.feed(i.filename.encode("utf-8", "replace"))
            p.end()
            with z.open(i) as m:
                scan(_Stream(m, take=lambda b: out.budget.spend(len(b))), out, depth + 1)
        _gap(f, at, z.start_dir, out, b"PK\3\4")


def _zip_end(f, end) -> int:
    """Where the end record ends. A zip64 (every torch.save) has its own before it, and a pointer to it between the two."""
    at = end[9]
    if end[0] == b"PK\6\6":
        f.seek(at)
        h = read(f, 12)
        at += 12 + int.from_bytes(h[4:12], "little")
        f.seek(at)
        where = read(f, 20)
        if at > end[9] + 12 + 4096 or where[:4] != b"PK\6\7" or int.from_bytes(where[8:16], "little") != end[9]:
            raise Refused("a damaged zip64")
        at += 20
    f.seek(at)
    h = read(f, 22)
    if len(h) < 22 or h[:4] != b"PK\5\6":
        raise Refused("a damaged zip")
    return at + 22 + int.from_bytes(h[20:22], "little")


def _gap(f, at: int, to: int, out: Names, holds: bytes) -> None:
    """Between what the zip's index lists: nothing that unpacks (its other bytes are read as they are)."""
    f.seek(at)
    tail = b""
    while at < to and (b := f.read(min(PIECE, to - at))):
        if holds in tail + b if holds else b.strip(b"\0"):
            raise Refused("a zip that holds more than its index lists")
        tail, at = b[-3:], at + len(b)
        out.budget.check()


class _Part:
    """The next n bytes of a stream."""

    def __init__(self, f, n: int):
        self.f, self.n = f, n

    def read(self, n):
        b = self.f.read(min(n, self.n)) if self.n > 0 else b""
        self.n -= len(b)
        return b


def _number(b: bytes) -> int:
    if b[0] & 0x80:
        if b[0] != 0x80:
            raise ValueError("a negative or huge number")
        return int.from_bytes(b[1:], "big")
    return int(b.strip(b" \0") or b"0", 8)


def _header(b: bytes) -> bool:
    """A tar member's header, by its checksum."""
    try:
        return len(b) == 512 and any(b) and _number(b[148:156]) == sum(b[:148]) + 256 + sum(b[156:])
    except ValueError:
        return False


def _tar(f, out: Names, depth: int) -> None:
    """Every member, of every archive in the file (one after another), and what follows them."""
    raw = Plain(out)
    names, out.headers = out.headers, True  # (a record's own member names don't count; those of a tar in it do)
    ended, size = False, None
    while b := read(f, 512):
        if not any(b):
            ended = True
            continue
        if not _header(b):
            if not ended:
                raise Refused("a tar with a bad header")
            src = _Stream(f, b, raw.feed)
            scan(src, out, depth + 1)
            _drain(src)
            break
        ended = False
        out.budget.member()
        kind, n = b[156:157], _number(b[124:136])
        if names:
            raw.feed(b"\n" + b[345:500].rstrip(b"\0") + b"/" + b[:100].rstrip(b"\0") + b"\n" + b)
        if kind in b"LKxXg":
            if n > LONG:
                raise Refused(f"a tar with a {n} byte name")
            t = read(f, n)
            if len(t) < n:
                raise Refused("a tar cut short")
            if names:
                raw.feed(t + b"\n")
            s = re.search(rb"(?:^|\n)\d+ size=(\d+)\n", t) if kind in b"xXg" else None
            if kind in b"xXg" and b"GNU.sparse" in t or s and kind == b"g":
                raise Refused("a sparse tar")
            size = int(s[1]) if s else size
        else:
            if kind == b"S":
                raise Refused("a sparse tar")
            n = 0 if kind in b"123456" else n if size is None else size
            size = None
            part = _Part(f, n)
            src = _Stream(part, take=raw.feed)
            scan(src, out, depth + 1)
            _drain(src)
            if part.n:
                raise Refused("a tar cut short")
        if len(read(f, -n % 512)) < -n % 512:
            raise Refused("a tar cut short")
    raw.end()
