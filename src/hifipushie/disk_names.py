"""The names of our stores in a stretch of bytes, what reading one file may cost, and the question "is it named?".

Every name is looked for from every place it could start (an anchor, its fixed text), so one inside or straight after
another is found too. Where a key ends can't always be told (arrays of text have nothing between their items): what
follows it is kept, and `mentions` takes any name that begins with a file's own."""

from __future__ import annotations

import bisect
import re
import time

from .disk_protect import Refused

CHUNK = 1 << 22
OVERLAP = 2048  # longer than any name in UTF-32
STAGE = rb"_(?:skin|sr|g3|meb|lb)_"
STATES = ("inputs_state.json", "used.json", "rt_state.json")  # (a scene_cache's own list of itself, the same in each)
HASHED = re.compile(r"[0-9a-f]{8}")
_PATH = re.compile(rb"(?:_cache|_images)[/\\]+([\w.:\-/\\]{1,240})")
_MODEL = re.compile(rb"([\w\-]{1,120})[/\\]+scene\Z")
_MK = re.compile(rb"mk_[\w\-]{8,100}")
_STAGE = re.compile(STAGE + rb"[\w\-]{1,120}")
_NEXT = re.compile(STAGE + rb"|mk_|_cache|_images")
_KEYED = re.compile(rb"[a-z0-9]+_[0-9a-f]{8,40}(?:_[0-9a-f]{8,64})?")
_SCENE = re.compile(rb"[0-9a-f]{8,40}(?:_hide_[0-9a-f]{8,40}|(?::[0-9a-f]{8,40})?_(?:in|field|masks)_[0-9a-f]{8,40})?\Z")
_EXT = re.compile(r"\.(?:npz|png|json|npy|pkl|miss)")


def _path(buf, i, out):
    m = _PATH.match(buf, i)
    if not m:
        return
    parts = [p for p in m[1].decode("latin1").replace("\\", "/").split("/") if p]
    out.update(parts)
    for p in parts:
        out.update(p[:x.end()] for x in _EXT.finditer(p) if x.end() < len(p))
    if parts and parts[0].startswith(STATES) and (o := _MODEL.search(buf[max(0, i - 130):i])):
        out.update(f"{o[1].decode()}/scene_cache/{s}" for s in STATES if parts[0].startswith(s))


def _stage(buf, i, out):
    m = _STAGE.match(buf, i)
    if m:
        t = m[0]
        out.add(t.decode("latin1"))
        out.update(t[:x.start()].decode("latin1") for x in _NEXT.finditer(t, 1))  # (another name straight after it)


def _whole(rx):
    def at(buf, i, out):
        if m := rx.match(buf, i):
            out.add(m[0].decode("latin1"))
    return at


def _npz(buf, i, out):  # (a scene_cache's own file by its bare name)
    if m := _SCENE.search(buf[max(0, i - 130):i]):
        out.add(m[0].decode("latin1") + ".npz")


ANCHORS = [(b"_cache", _path), (b"_images", _path), (b"mk_", _whole(_MK)), (b".npz", _npz)] + \
    [(b"_%s_" % s, _stage) for s in (b"skin", b"sr", b"g3", b"meb", b"lb")] + \
    [(b"%s_" % s, _whole(_KEYED)) for s in (b"groom", b"tiles", b"mp2", b"mediapipe", b"bisenet", b"sapiens03", b"moge2",
                                            b"lashes", b"pre", b"job")]
_AT = dict(ANCHORS)
_ANY = re.compile(b"|".join(re.escape(a) for a in _AT))
WIDE = re.compile(b"|".join(rb"\0{1,3}".join(re.escape(bytes([c])) for c in a) for a, _ in ANCHORS))


class Budget:
    """What reading one file may cost: bytes unpacked (and against its size: a bomb), members, names, time, and what is
    spooled to disk. Past any of them the file refuses. Its time is this process' CPU (how busy the machine is says
    nothing of the file), an hour of the clock at most."""
    MEMBERS, NAMES, SPOOL = 1_000_000, 1_000_000, 1 << 31

    def __init__(self, size: int = 0, until: float | None = None):
        self.bytes = min(10**9 + 100 * size, 1 << 38)
        self.cpu = time.process_time() + min(120 + size / 1e6, 3600)
        self.until = time.monotonic() + 3600
        if until is not None:
            self.until = min(self.until, until)
        self.members, self.spool = self.MEMBERS, self.SPOOL

    def check(self) -> None:
        if time.process_time() > self.cpu or time.monotonic() > self.until:
            raise Refused("reading it takes too long")

    def spend(self, n: int) -> None:
        self.bytes -= n
        if self.bytes < 0:
            raise Refused("it unpacks to more than its bound (a bomb?)")
        self.check()

    def member(self) -> None:
        self.members -= 1
        if self.members < 0:
            raise Refused(f"over {self.MEMBERS} members")
        if not self.members % 256:
            self.check()

    def spooled(self, n: int) -> None:
        self.spool -= n
        if self.spool < 0:
            raise Refused(f"the archives in it take over {self.SPOOL >> 30} GB of temp room")
        self.spend(n)


class Names(set):
    """One file's names, with what reading it may still cost. headers: a tar's member names count (disk_refs.RECORDS)."""

    def __init__(self, budget: Budget | None = None, headers: bool = True):
        super().__init__()
        self.budget, self.headers = budget or Budget(), headers


def find(buf: bytes, out: Names) -> None:
    m, n = _ANY.search(buf), 0
    while m:
        n += 1
        if not n % 4096:
            out.budget.check()
        _AT[m[0]](buf, m.start(), out)
        m = _ANY.search(buf, m.start() + 1)


class Plain:
    """Bytes as they are, pushed in any pieces."""

    def __init__(self, out: Names):
        self.out, self.buf, self.tail = out, bytearray(), b""

    def feed(self, b: bytes) -> None:
        self.buf += b
        if len(self.buf) >= CHUNK:
            self.end()

    def end(self) -> None:
        buf, self.buf = self.tail + bytes(self.buf), bytearray()
        for i in range(0, len(buf), CHUNK):  # (pieces that share OVERLAP)
            b = buf[max(0, i - OVERLAP):i + CHUNK]
            find(b, self.out)
            if WIDE.search(b):
                find(b.replace(b"\0", b""), self.out)
            self.out.budget.check()
            if len(self.out) > Budget.NAMES:
                raise Refused(f"over {Budget.NAMES} names")
        self.tail = buf[-OVERLAP:]


class Refs(set):
    """All the names there are."""
    _sorted = None

    def begins(self, name: str) -> bool:
        if self._sorted is None:
            self._sorted = sorted(n for n in self if HASHED.search(n))
        i = bisect.bisect_left(self._sorted, name)
        return i < len(self._sorted) and self._sorted[i].startswith(name)


def mentions(refs: set, name: str) -> bool:
    """`name` is in refs, or (it holds a key) something in refs begins with it."""
    return name in refs or bool(HASHED.search(name)) and (
        refs.begins(name) if isinstance(refs, Refs) else any(r.startswith(name) for r in refs))
