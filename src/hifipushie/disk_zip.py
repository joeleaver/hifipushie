"""Zips, for disk_read: every member, and nothing in between that the index doesn't list. Also those that don't start
their file (a program that unpacks itself): found by their end record, wherever it is."""

from __future__ import annotations

import io
import os
import struct
import tempfile
import zipfile

from .disk_names import Names, Plain
from .disk_protect import Refused
from .disk_stream import PIECE, TMP, Stream, read

INDEX = 1 << 27  # bytes of a zip's central directory
END = b"PK\5\6"


def unzip(f, body, raw: Plain, out: Names, depth: int, scan) -> None:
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
        _members(f, out, depth, scan)
    finally:
        if tmp:
            tmp.close()


def _members(f, out: Names, depth: int, scan) -> None:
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
                scan(Stream(m, take=lambda b: out.budget.spend(len(b)), name=i.filename), out, depth + 1, i.file_size)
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


# ---- zips that don't start their file
class Ends:
    """Pushed the bytes of a file that is no zip: where a zip's end record is in it (`at`), by enough of its fields that
    the four letters in a program's code or in noise don't pass for one."""

    def __init__(self, base: int = 0):
        self.at, self.buf, self.base = [], b"", base

    def feed(self, b: bytes) -> None:
        buf = self.buf + b
        i = buf.find(END)
        while i >= 0:
            if i + 22 <= len(buf) and self.base + i not in self.at[-1:] and \
                    _is_end(buf[i:i + 22], buf[max(0, i - 20):i], self.base + i):
                self.at.append(self.base + i)
            i = buf.find(END, i + 1)
        keep = min(len(buf), 48)  # (the record, and the zip64 pointer before it)
        self.buf, self.base = buf[len(buf) - keep:], self.base + len(buf) - keep


def _is_end(b: bytes, before: bytes, at: int) -> bool:
    disk, first, here, n, size, _, _ = struct.unpack("<4HLLH", b[4:])
    if before[:4] == b"PK\6\7" and len(before) == 20:  # (zip64: the fields say nothing)
        return True
    return disk == first == 0 and here == n > 0 and 46 * n <= size <= at


class _Window(io.RawIOBase):
    """Part of a file, as a file."""

    def __init__(self, f, start: int, end: int):
        self.f, self.start, self.end, self.pos = f, start, end, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, n, whence=0):
        self.pos = max(0, n + (0, self.pos, self.end - self.start)[whence])
        return self.pos

    def tell(self):
        return self.pos

    def readinto(self, b):
        self.f.seek(self.start + self.pos)
        got = self.f.read(max(0, min(len(b), self.end - self.start - self.pos)))
        b[:len(got)] = got
        self.pos += len(got)
        return len(got)


def embedded(f, ends: list, out: Names, depth: int, scan) -> None:
    """The zips whose end records are there, in a file that can seek (None: it can't, so they can't be read)."""
    if ends and f is None:
        raise Refused("a zip after something else, in an archive: it can't be unpacked there")
    for at in ends:
        f.seek(at + 20)
        to = at + 22 + int.from_bytes(read(f, 2), "little")
        end = zipfile._EndRecData(io.BufferedReader(_Window(f, 0, min(to, f.seek(0, os.SEEK_END)))))
        if not end:
            raise Refused("a damaged zip after something else")
        cut = end[9] - end[5] - end[6]
        f.seek(max(0, end[9] - end[5]))
        if read(f, 4) != b"PK\1\2":  # (no index where the record says)
            if end[0] == END:
                continue
            raise Refused("a damaged zip64 after something else")
        if cut < 0:
            raise Refused("a zip whose beginning is missing")
        _members(io.BufferedReader(_Window(f, cut, to)), out, depth, scan)
