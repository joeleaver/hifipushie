"""numpy arrays, for disk_read: numbers name nothing and are passed over, exactly as many bytes as the header says."""

from __future__ import annotations

import ast
import math
import re

from .disk_names import Names, Plain
from .disk_stream import PIECE, Stream, ahead

MAGIC = b"\x93NUMPY"
HEADER = 1 << 16  # bytes: a longer one is no plain array's


def _header(body: Stream):
    """(where the data begins, its kind, the bytes of an item, how many) or None: no array of plain items."""
    h = body.peek(12)
    at = 12 if h[6:7] > b"\1" else 10
    end = at + int.from_bytes(h[8:at], "little")
    if len(h) < 12 or end > HEADER:
        return None
    try:
        d = ast.literal_eval(body.peek(end)[at:].decode("latin1").strip())
        m = re.fullmatch(r"[<>|=]?([a-zA-Z])(\d+)(?:\[\w+\])?", d["descr"])
        shape = d["shape"]
        if not m or not isinstance(shape, tuple) or not all(type(n) is int and n >= 0 for n in shape):
            return None
    except Exception:  # noqa: BLE001 (whatever a text that is no such header raises: it is read as bytes)
        return None
    return end, m[1], int(m[2]) * (4 if m[1] == "U" else 1), math.prod(shape)


def array(body: Stream, out: Names, size: int | None, seek) -> bool:
    """Reads the array a stream is at, up to its end (False: it can't be told where that is; nothing was read). An array
    of text: item by item, for nothing stands between them. size: of the whole stream, where it is known."""
    h = _header(body)
    if h is None or h[1] == "O":
        return False
    end, kind, w, n = h
    if size is not None and body.pos + end + n * w > size:
        return False  # (more numbers than there are bytes: what they are can't be told)
    if kind in "fcb" or kind in "iuMm" and w != 1:
        if size is not None and body.pos + end + n * w == size:
            body.head, body.pos = b"", size  # (and nothing else: not even unpacked)
            body.f = _Empty()
        elif seek and (over := end + n * w - len(body.head)) > 0:
            seek.seek(over, 1)
            body.head, body.pos = b"", body.pos + end + n * w
        else:
            ahead(out, end + n * w, body)
        return True
    raw, items = Plain(out), Plain(out)
    ahead(out, end, body)
    left, step = n * w, max(1, PIECE // max(w, 1)) * w
    while left and (b := body.read(min(left, step))):
        while len(b) % w and (more := body.read(w - len(b) % w)):
            b += more
        left -= len(b)
        raw.feed(b)
        if kind in "SU" and w >= 5:
            items.feed(b"\n".join(b[i:i + w].replace(b"\0", b"") for i in range(0, len(b), w)) + b"\n")
        out.budget.check()
    items.end()
    raw.end()
    return True


class _Empty:
    def read(self, n=-1):
        return b""
