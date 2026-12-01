"""Packed streams that begin with no real magic (zlib, lzma-alone, brotli), for disk_read.

Two bytes of zlib's header are in one of some thousand other files, and "x^2" begins with them: so the beginning is
unpacked, and it is taken for one only if that works (over the wrong bytes it fails within a few dozen). Text is none.
brotli has no header at all: a file called .br is one unless it is text, and refuses if it does not unpack."""

from __future__ import annotations

import lzma
import zlib

from .disk_names import Names
from .disk_protect import Refused
from .disk_stream import Chunks, Stream, drain

TRIAL = 4096  # bytes looked at
SURE = 512  # so many unpacked and then a fault: a damaged one, not another file
LZ_MEMORY = 1 << 28


def text(b: bytes) -> bool:
    return not any(c < 9 or 13 < c < 32 and c != 27 or c == 127 for c in b) and _utf8(b)


def _utf8(b: bytes) -> bool:
    try:
        b.decode()
    except UnicodeDecodeError as e:
        return e.start >= len(b) - 3 and e.reason == "unexpected end of data"
    return True


def brotli(name: str, head: bytes) -> bool:
    return name.endswith(".br") and not text(head)


def _zlib_like(h: bytes) -> bool:
    return len(h) > 6 and h[0] & 15 == 8 and h[0] < 0x80 and (h[0] << 8 | h[1]) % 31 == 0 and not h[1] & 0x20


def _lzma_like(h: bytes) -> bool:
    """As xz tells them: the coder's settings, a dictionary's usual size, a size that can be, and the coder's first 0."""
    d, n = int.from_bytes(h[1:5], "little"), int.from_bytes(h[5:13], "little")
    return len(h) > 17 and h[0] < 225 and h[0] % 9 + h[0] // 9 % 5 <= 4 and h[13] == 0 and \
        d >= 4096 and (d == 0xFFFFFFFF or d & d - 1 == 0 or d % 3 == 0 and (d // 3) & (d // 3 - 1) == 0) and \
        (n == (1 << 64) - 1 or 0 < n < 1 << 38) and (h[14:18] != b"\0\0\0\0" or h[0] == 0x5D)


def _zlib():
    return zlib.decompressobj(15)


def _lzma():
    return lzma.LZMADecompressor(lzma.FORMAT_ALONE, memlimit=LZ_MEMORY)


def _unpacks(new, b: bytes) -> bool:
    d = new()
    for i in range(0, len(b), 32):
        try:
            d.decompress(b[i:i + 32], 1 << 20)
        except (zlib.error, lzma.LZMAError) as e:
            if new is _lzma and "emory" in str(e):
                raise Refused("a lzma file that takes too much memory") from e
            return i >= SURE
        if d.eof or getattr(d, "unconsumed_tail", b"") or not getattr(d, "needs_input", True):
            return True
    return True


def how(body: Stream):
    """What to unpack the stream with, or None."""
    h = body.peek(18)
    new = _zlib if _zlib_like(h) else _lzma if _lzma_like(h) else None
    if new is None:
        return None
    b = body.peek(TRIAL)
    return new if not text(b) and _unpacks(new, b) else None


def unpack(body: Stream, new, out: Names, depth: int, scan) -> None:
    """One stream; what follows it is the body's next."""
    s = Chunks(_bytes(body, new, out))
    scan(s, out, depth + 1)
    drain(s)


def _bytes(body: Stream, new, out: Names):
    d, data = new(), b""
    while not d.eof:
        starved = False
        if not data and getattr(d, "needs_input", True):
            data = body.read(1 << 18)
            starved = not data
        b = d.decompress(data, 1 << 20)
        data = getattr(d, "unconsumed_tail", b"")
        if b:
            out.budget.spend(len(b))
            yield b
        elif starved and not d.eof:
            raise Refused("cut short")
        else:
            out.budget.check()
    body.back(d.unused_data)
