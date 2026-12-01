"""Streams for the readers (disk_read and its parts), and what they share."""

from __future__ import annotations

from .disk_names import Names
from .disk_protect import Refused

PIECE = 1 << 20
TMP = "/var/tmp"  # (on the disk: /tmp may be memory)


def read(f, n: int) -> bytes:
    out = []
    while n > 0 and (b := f.read(min(n, PIECE))):
        out.append(b)
        n -= len(b)
    return b"".join(out)


class Stream:
    """read(n) over another's, which can be looked ahead in (peek); pos: how far it is. `take` sees every byte that is
    read. name: what the stream's file is called."""

    def __init__(self, f, head: bytes = b"", take=None, name: str = ""):
        self.f, self.head, self.take, self.name, self.pos = f, head, take, name, 0

    def read(self, n=-1):
        n = PIECE if n is None or n < 0 else n
        if self.head:
            b, self.head = self.head[:n], self.head[n:]
        else:
            b = self.f.read(n)
        self.pos += len(b)
        if self.take and b:
            self.take(b)
        return b

    def peek(self, n: int) -> bytes:
        if len(self.head) < n:
            self.head += read(self.f, n - len(self.head))
        return self.head[:n]

    def back(self, b: bytes) -> None:
        """Read too far: what comes next."""
        self.head, self.pos = b + self.head, self.pos - len(b)


class Chunks:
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


def drain(f) -> None:
    while f.read(PIECE):
        pass


class Part:
    """The next n bytes of a stream."""

    def __init__(self, f, n: int):
        self.f, self.n = f, n

    def read(self, n):
        b = self.f.read(min(n, self.n)) if self.n > 0 else b""
        self.n -= len(b)
        return b


def ahead(out: Names, n: int, f) -> None:
    """Passes over n bytes of a stream."""
    while n > 0:
        b = f.read(min(PIECE, n))
        if not b:
            raise Refused("an array cut short")
        n -= len(b)
        out.budget.check()
