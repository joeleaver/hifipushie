"""Arrays one after another, and packed files without a real beginning (disk_npy, disk_zip, disk_guess)."""
import gzip
import io
import lzma
import os
import random
import shutil
import struct
import tarfile
import zipfile
import zlib

import numpy as np
import pytest
from disk_helpers import home, mk, put, swept  # noqa: F401

from hifipushie import disk_protect, disk_refs

NAME = "mk_base_0123456789abcdef"
RAW = f"see {NAME} ".encode()


def names(tmp_path, raw: bytes, name="a"):
    (tmp_path / name).write_bytes(raw)
    return disk_refs.file_names(str(tmp_path / name))


def found(tmp_path, raw: bytes, name="a"):
    return any(NAME in n for n in names(tmp_path, raw, name))


def npy(*arrays):
    b = io.BytesIO()
    for a in arrays:
        np.save(b, a)
    return b.getvalue()


def zipped(raw=RAW, how=zipfile.ZIP_DEFLATED, name="t"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", how) as z:
        z.writestr(name, raw)
    return b.getvalue()


def tarred(raw, name="t"):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t:
        i = tarfile.TarInfo(name)
        i.size = len(raw)
        t.addfile(i, io.BytesIO(raw))
    return b.getvalue()


# ---- 2: what follows an array of numbers
TEXT = np.array([NAME, "x"])
FIRST = {"zeros": np.zeros(50), "long": np.zeros(1 << 18), "empty": np.zeros((0, 3)), "scalar": np.float64(1), "ints": np.arange(9),
         "fortran": np.asfortranarray(np.ones((3, 5), "f4")), "bools": np.ones(7, bool), "complex": np.ones(3, "c16"),
         "dates": np.array(["2026-01-01"], "M8[D]"), "spans": np.array([1], "m8[ns]"), "big endian": np.ones(5, ">i4"), "half": np.ones(3, "f2")}
NEXT = {"text": npy(TEXT), "bytes": npy(TEXT.astype("S")), "object": npy(np.array([{"a": NAME}], dtype=object)), "plain": RAW,
        "gzip": gzip.compress(RAW), "two arrays": npy(np.zeros(3), np.zeros(0), TEXT), "u1": npy(np.frombuffer(RAW, "u1")), "zip": zipped(),
        "structured": npy(np.array([(1, NAME)], dtype=[("i", "i4"), ("n", "S30")]))}


@pytest.mark.parametrize("first", FIRST)
@pytest.mark.parametrize("then", ["text", "plain"])
def test_what_follows_numbers_is_read(tmp_path, first, then):
    assert found(tmp_path, npy(FIRST[first]) + NEXT[then])


@pytest.mark.parametrize("then", NEXT)
@pytest.mark.parametrize("in_", ["file", "gz", "zip", "tar"])
def test_whatever_follows_numbers_is_read(tmp_path, then, in_):
    raw = npy(np.zeros(50)) + NEXT[then]
    assert found(tmp_path, {"file": bytes, "gz": gzip.compress, "zip": zipped, "tar": tarred}[in_](raw))


@pytest.mark.parametrize("first", [TEXT[1:], TEXT[1:].astype("S"), np.zeros(9, "i1"), np.array([{}], dtype=object), np.zeros(2, "V8"),
                                   np.zeros(3, [("a", "f4")])], ids=lambda a: str(a.dtype))
def test_what_follows_other_arrays_is_read(tmp_path, first):
    assert found(tmp_path, npy(first, np.zeros(4), TEXT))


def header(shape, descr="<f8"):
    h = f"{{'descr': '{descr}', 'fortran_order': False, 'shape': {shape}, }}".encode().ljust(117) + b"\n"
    return b"\x93NUMPY\1\0" + struct.pack("<H", len(h)) + h


@pytest.mark.parametrize("head", [header("(1000000000000,)"), header("(-3,)"), header("(True,)"), header("3"), header("(2, 'x')"),
                                  header("(2,"), header("(" * 60), header("(9,)", "<f99999"), header("(10, 10000)")])
def test_numbers_that_cannot_be_there_hide_nothing(tmp_path, head):
    assert found(tmp_path, head + RAW)


def test_numbers_cut_short_in_an_archive_refuse(tmp_path):
    with pytest.raises(disk_protect.Refused, match="cut short"):
        names(tmp_path, gzip.compress(npy(np.zeros(5000))[:-900]))


def test_numbers_themselves_name_nothing(tmp_path):
    a = np.frombuffer(RAW.ljust(48), "<f8")
    assert not names(tmp_path, npy(a)) and not names(tmp_path, npy(a, a)) and not names(tmp_path, zipped(npy(a)))


def test_a_million_numbers_are_passed_over(tmp_path, monkeypatch):
    """Neither read nor unpacked: a cold survey of arrays stays as fast as it was."""
    from hifipushie import disk_names
    fed = []
    monkeypatch.setattr(disk_names, "find", lambda b, out: fed.append(len(b)))
    raw = npy(np.zeros(1 << 20))
    names(tmp_path, raw)
    assert sum(fed) == 0
    out = disk_names.Names()
    from hifipushie import disk_read
    with zipfile.ZipFile(io.BytesIO(zipped(raw))) as z, z.open("t") as m:
        disk_read.scan(m, out, 1, len(raw))
        assert m.tell() < 1 << 13


def test_the_second_arrays_name_holds_the_file(home, tmp_path):
    f = mk(home, 1)
    put(tmp_path / "data" / "a.npy").write_bytes(npy(np.zeros(9), np.array([f.stem])))
    swept(home, "image_maps")
    assert f.exists()


# ---- 9: packed, with no real beginning
def prefixed(pre=b"#!/usr/bin/env python3\n", raw=None):
    return pre + (zipped() if raw is None else raw)


def adjusted(pre=b"MZ" + b"\x90" * 500):  # (its offsets are the file's, as a self-extractor's)
    b = io.BytesIO(pre)
    b.seek(0, 2)
    with zipfile.ZipFile(b, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("t", RAW)
    return b.getvalue()


def zip64(pre):
    raw = zipped()
    (n, size, at) = (1, *struct.unpack("<LL", raw[-10:-2]))
    rec = struct.pack("<4sQ2H2L4Q", b"PK\6\6", 44, 45, 45, 0, 0, n, n, size, at)
    return pre + raw[:-22] + rec + struct.pack("<4sLQL", b"PK\6\7", 0, at + size, 1) + \
        struct.pack("<4s4H2LH", b"PK\5\6", 0, 0, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0)


LZ = [{"id": lzma.FILTER_LZMA1, "preset": p} for p in (0, 6)]
COMMENT = zipped()[:-2] + struct.pack("<H", 9) + b"a comment"
PACKED = {
    "zip after a line": prefixed(), "zip after a program": prefixed(os.urandom(5000)), "zip after a big one": prefixed(bytes(5 << 20)),
    "zip with the file's offsets": adjusted(), "zip and then more": prefixed() + b"x" * 100, "zip far from the end": prefixed() + bytes(1 << 20),
    "two zips": prefixed() + prefixed(b"and", zipped(b"x")), "two zips, the last": prefixed(raw=zipped(b"x")) + prefixed(b"and"),
    "zip with a comment": prefixed(raw=COMMENT), "zip64 after a line": zip64(b"#!/bin/sh\n"), "a zip in that zip": prefixed(raw=zipped(zipped())),
    "zip over a read's edge": prefixed(b"x" * ((1 << 20) - len(zipped()) + 10)), "zip after an array": npy(np.zeros(3)) + b"and" + zipped(),
    **{f"lzma {i}": lzma.compress(RAW, lzma.FORMAT_ALONE, filters=[f]) for i, f in enumerate(LZ)},
    "lzma long": lzma.compress(os.urandom(300_000) + RAW, lzma.FORMAT_ALONE),
    "lzma of zeros": lzma.compress(bytes(100_000) + RAW, lzma.FORMAT_ALONE),
    **{f"zlib {i}": zlib.compress(RAW, i) for i in range(10)},
    "zlib long": zlib.compress(os.urandom(300_000) + RAW), "zlib of zeros": zlib.compress(bytes(9_000_000) + RAW),
    "zlib small window": (lambda c: c.compress(RAW) + c.flush())(zlib.compressobj(9, wbits=10)),
    "zlib after zlib": zlib.compress(b"x" * 99) + zlib.compress(RAW), "text after zlib": zlib.compress(b"x" * 99) + RAW,
    "gzip after zlib": zlib.compress(b"x" * 99) + gzip.compress(RAW), "lzma after lzma": 2 * lzma.compress(RAW, lzma.FORMAT_ALONE),
    "zlib after numbers": npy(np.zeros(3)) + zlib.compress(RAW), "an array in zlib": zlib.compress(npy(np.zeros(3), TEXT)),
    "zlib in gzip": gzip.compress(zlib.compress(RAW)), "zlib in zip": zipped(zlib.compress(RAW)), "zlib in tar": tarred(zlib.compress(RAW)),
    "lzma in zip": zipped(lzma.compress(RAW, lzma.FORMAT_ALONE)), "zlib in zlib": zlib.compress(zlib.compress(RAW)),
}


@pytest.mark.parametrize("what", PACKED)
def test_a_packed_file_without_a_real_beginning_is_unpacked(tmp_path, what):
    assert found(tmp_path, PACKED[what])


NOISE = random.Random(1).randbytes(20_000)
REFUSED = {
    "a cut zlib": zlib.compress(NOISE)[:-900], "a small cut zlib": zlib.compress(NOISE[:300])[:-9], "a cut lzma": lzma.compress(NOISE, 2)[:-900],
    "a damaged zlib": (lambda b: b[:15000] + b"\xff" * 64 + b[15064:])(zlib.compress(RAW.join([b"%d" % i for i in range(9999)]) + NOISE)),
    "a prefixed zip in gzip": gzip.compress(prefixed()), "a prefixed zip in tar": tarred(prefixed()),
    "a prefixed zip with a damaged member": (lambda b: b[:60] + b"\xff" * 9 + b[69:])(prefixed(raw=zipped(RAW + NOISE))),
    "a prefixed zip whose beginning is missing": b"x" * 40 + (lambda z: z[len(z) // 2:])(zipped(NOISE)),
    "zlib 9 deep": (lambda f: f(f, 9))(lambda f, n: zlib.compress(f(f, n - 1)) if n else RAW),
}


@pytest.mark.parametrize("what", REFUSED)
def test_what_cannot_be_unpacked_refuses_by_name(tmp_path, what):
    with pytest.raises(disk_protect.Refused, match=str(tmp_path / "a")):
        names(tmp_path, REFUSED[what])


BR = bytes.fromhex("1f0401e8c5e646a912e2e3df12033d8b33111b06cb4409d07f169e30162db5f53197c73eb804")  # (RAW * 9)


@pytest.mark.parametrize("in_", ["file", "zip", "tar"])
@pytest.mark.parametrize("how", ["whole", "cut", "no brotli"])
def test_brotli_is_unpacked_or_refuses(tmp_path, monkeypatch, in_, how):
    raw = BR if how != "cut" else BR[:-4]
    raw = {"file": lambda: raw, "zip": lambda: zipped(raw, name="x/t.br"), "tar": lambda: tarred(raw, "x/t.br")}[in_]()
    name = "t.br" if in_ == "file" else "a"
    if how == "no brotli":
        monkeypatch.setenv("PATH", "/nowhere")
    if how == "whole" and shutil.which("brotli"):
        assert found(tmp_path, raw, name)
    else:
        with pytest.raises(disk_protect.Refused, match="brotli"):
            names(tmp_path, raw, name)


def test_a_zip_bomb_after_a_line_is_refused(tmp_path, monkeypatch):
    from hifipushie import disk_names
    monkeypatch.setattr(disk_names.Budget, "MEMBERS", 0)
    with pytest.raises(disk_protect.Refused):
        names(tmp_path, prefixed())


# ---- other files that begin like one
ALIKE = {
    "x^2 +": b"x^2 + y^2 = " + RAW, "x^ alone": b"x^", "x^2": b"x^2\n", "hC": b"hCard " + RAW, "x^ long": b"x^2 + 1\n" * 2000 + RAW,
    "utf-16 x^": "xŞ".encode("utf-16-le") + b" \0" * 99 + RAW, "zlib magic, noise": b"\x78\x9c" + NOISE + RAW,
    "zlib magic, zeros": b"\x78\x01" + bytes(600) + RAW, "zlib magic, small": b"\x78\x9c\xff\xff\xff\xff\xff\xff" + RAW,
    "ints": struct.pack("<9i", 93, 1, 0, 0, 5, 6, 7, 8, 9) + RAW, "lzma magic, noise": b"\x5d\0\0\x80\0" + b"\xff" * 8 + b"\0" + NOISE + RAW,
    "zip letters": b"code PK\5\6 and PK\3\4 " + RAW + bytes(50), "zip letters, noise": NOISE + b"PK\5\6" + NOISE + RAW,
    "an empty zip after text": RAW + zipped()[-22:][:8] + bytes(14), "zip letters, zeros": RAW + b"PK\5\6" + bytes(90),
    "zip letters in gzip": gzip.compress(NOISE + b"PK\5\6" + NOISE + RAW),
}


@pytest.mark.parametrize("what", ALIKE)
def test_another_file_that_begins_like_one_is_read_as_it_is(tmp_path, what):
    got = found(tmp_path, ALIKE[what])
    assert got or NAME.encode() not in ALIKE[what]


def test_a_text_called_br_is_read(tmp_path):
    assert found(tmp_path, RAW * 9, "pt.br")


@pytest.mark.parametrize("seed", range(4))
def test_noise_behind_zlibs_two_bytes_is_not_zlib(tmp_path, seed):
    r = random.Random(seed)
    heads = [bytes((a, b)) for a in range(8, 128, 16) for b in range(256) if (a << 8 | b) % 31 == 0 and not b & 32]
    for h in heads:
        assert found(tmp_path, h + r.randbytes(r.choice([600, 5000])) + b" " + RAW), h
