"""Reading any file whole for the names in it (disk_names): streamed, unpacked where it is packed, within its Budget.

A format is told by enough of its header that a text file can't pass for it. Packed files are read as bytes too (stored
members, member names, what follows the end). Its parts: disk_stream, disk_zip, disk_npy, disk_guess. What can't be read to its end raises: a name may be in the rest."""

from __future__ import annotations

import bz2
import lzma
import re
import subprocess
import threading
import zlib

from . import disk_guess, disk_npy
from .disk_names import Names, Plain
from .disk_protect import Refused
from .disk_stream import PIECE, Chunks, Part, Stream, drain, read
from .disk_zip import Ends, embedded, unzip

DEPTH = 6
LONG = 1 << 20  # bytes of a tar's long name or pax header
LZ_MEMORY = 1 << 28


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
        return unzip
    if _header(head):
        return _tar
    return None


def scan(f, out: Names, depth: int = 0, size: int | None = None) -> None:
    """The names in a byte stream (seekable at depth 0, and at its beginning). size: all its bytes, where that is known."""
    seek = f if depth == 0 else None
    if seek:
        size = f.seek(0, 2)
        f.seek(0)
    name = getattr(f, "name", "")
    body, raw, n = Stream(f, name=name if isinstance(name, str) else ""), None, 0
    while head := body.peek(512):  # (one thing after another: arrays, streams that are packed without a real header)
        out.budget.check()
        n += 1
        if n > 1:
            out.budget.member()
        if head[:6] == disk_npy.MAGIC and disk_npy.array(body, out, size, seek):
            continue
        new = disk_guess.how(body) if _packed(head) is None and not payload(head) else None
        if new is None:
            return _one(body, head, out, depth, seek)
        if depth >= DEPTH:
            raise Refused(f"packed over {DEPTH} deep")
        raw = Plain(out)
        body.take = raw.feed
        disk_guess.unpack(body, new, out, depth, scan)
        body.take = None
        raw.end()


def _one(body: Stream, head: bytes, out: Names, depth: int, seek) -> None:
    """A stream that is one thing to its end."""
    if len(head) > 16 and payload(head):
        return
    if head.startswith((b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07")):
        raise Refused("a 7z or rar archive")
    if head[:8] == b"glTF\2\0\0\0" and head[16:20] == b"JSON":
        return _plain(Part(body, 20 + int.from_bytes(head[12:16], "little")), out)
    how = _packed(head) or (_brotli if disk_guess.brotli(body.name, head) else None)
    if how is None:
        ends = Ends(body.pos)
        _plain(body, out, ends)
        return embedded(seek, ends.at, out, depth, scan)
    if depth >= DEPTH:
        raise Refused(f"packed over {DEPTH} deep")
    if how is _tar:
        return _tar(body, out, depth)
    raw = Plain(out)
    if how is unzip:
        unzip(seek if body.pos == 0 else None, body, raw, out, depth, scan)
    else:
        src = Stream(body, take=raw.feed)
        how(src, out, depth)
        drain(src)
    raw.end()


def _plain(f, out: Names, *also) -> None:
    p = Plain(out)
    while b := f.read(PIECE):
        p.feed(b)
        for a in also:
            a.feed(b)
    p.end()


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
        s = Chunks(_unpacked(f, new, out))
        scan(s, out, depth + 1)
        drain(s)  # (a picture inside is not read; that it is whole is)
    return how


_gzip = _with(lambda: zlib.decompressobj(31))
_bzip2 = _with(bz2.BZ2Decompressor)
_xz = _with(lambda: lzma.LZMADecompressor(memlimit=LZ_MEMORY))


def _tool(*argv: str):
    """Unpacked by a program: there is no reader for these in the standard library."""
    def how(f, out, depth):
        _by(argv, f, out, depth)
    return how


_zstd = _tool("zstd", "-dcq", "--memory=512MB")
_brotli = _tool("brotli", "-dc")


def _by(argv: tuple, f, out: Names, depth: int) -> None:
    try:
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as e:
        raise Refused(f"{argv[0]} is not installed ({e})") from e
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
        s = Chunks(chunks())
        scan(s, out, depth + 1)
        drain(s)
        code = p.wait()
    finally:
        p.kill()
        t.join()
        p.stdout.close()
        p.wait()
    if bad:
        raise bad[0]
    if code:
        raise Refused(f"a {argv[0]} file that does not unpack to its end")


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
            src = Stream(f, b, raw.feed)
            scan(src, out, depth + 1)
            drain(src)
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
            part = Part(f, n)
            src = Stream(part, take=raw.feed, name=b[:100].rstrip(b"\0").decode("latin1"))
            scan(src, out, depth + 1)
            drain(src)
            if part.n:
                raise Refused("a tar cut short")
        if len(read(f, -n % 512)) < -n % 512:
            raise Refused("a tar cut short")
    raw.end()
