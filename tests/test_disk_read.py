"""Reading a file to its end or not at all, and within bounds (disk_read)."""
import bz2
import gzip
import io
import lzma
import os
import subprocess
import sys
import tarfile
import time
import zipfile
import zlib

import pytest
from disk_helpers import home, mk, put, swept  # noqa: F401

from hifipushie import disk_protect, disk_refs

NAME = "mk_base_0123456789abcdef"
RAW = f"see {NAME} ".encode()


def names(tmp_path, raw: bytes):
    (tmp_path / "a").write_bytes(raw)
    return disk_refs.file_names(str(tmp_path / "a"))


def tar(*members, fmt=tarfile.GNU_FORMAT):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w", format=fmt) as t:
        for n, raw in members:
            i = tarfile.TarInfo(n)
            i.size = len(raw)
            t.addfile(i, io.BytesIO(raw))
    return b.getvalue()


def zipped(raw=RAW, how=zipfile.ZIP_DEFLATED):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", how) as z:
        z.writestr("t", raw)
    return b.getvalue()


OTHER = tar(("x", b"nothing"))
FOUND = {
    "a second archive": OTHER + tar(("t", RAW)),
    "a second archive packed": OTHER + tar(("t.gz", gzip.compress(RAW))),
    "bytes after": OTHER + RAW,
    "packed after": OTHER + gzip.compress(RAW),
    "long name": tar(("d/" * 80 + NAME, b"")),
    "pax name": tar(("d/" * 80 + NAME, b""), fmt=tarfile.PAX_FORMAT),
    "ustar name": tar(("d/" * 45 + "_images/" + NAME, b""), fmt=tarfile.USTAR_FORMAT),
    "picture in a tar": tar(("p.png", b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + RAW)),
    "gz after gz": gzip.compress(b"x") + gzip.compress(RAW),
    "xz after xz": lzma.compress(b"x") + lzma.compress(RAW),
    "bz2 after bz2": bz2.compress(b"x") + bz2.compress(RAW),
    "zip comment": zipped(b"x")[:-2] + len(RAW).to_bytes(2, "little") + RAW,
    "tar in zip in gz": gzip.compress(zipped(tar(("t", RAW)))),
    "text like gzip": b"\x1f\x8b" + RAW, "text like bzip2": b"BZh9 " + RAW, "text like glb": b"glTF " + RAW + b" " * 30,
    **{f"text starting {m!r}": m + b" " * 20 + RAW for m in (
        b"RIFF", b"OTTO", b"ID3", b"GIF8", b"GIF89a", b"#?RADIANCE", b"wOFF", b"wOF2", b"OggS", b"fLaC", b"abcdftyp", b"\xff\xd8\xff",
        b"\x76\x2f\x31\x01")},
}


@pytest.mark.parametrize("what", FOUND)
def test_a_name_anywhere_in_it_is_found(tmp_path, what):
    assert any(NAME in n for n in names(tmp_path, FOUND[what]))


def damaged():
    t = bytearray(OTHER[:1024] + tar(("t.gz", gzip.compress(RAW))))
    t[512 * 2 + 5] ^= 1  # (the second member's header)
    noise = os.urandom(3000)
    return {"a bad header": bytes(t), "a cut member": tar(("t", b"x" * 5000))[:3000], "a cut gzip": gzip.compress(noise)[:-900],
            "a cut xz": lzma.compress(noise)[:-900], "a cut bz2": bz2.compress(noise)[:-900], "a cut zip": zipped(noise)[:-40],
            "zips one after another": zipped() + zipped(b"x"), "bytes after a gzip": gzip.compress(b"x") + gzip.compress(RAW)[1:],
            "bytes after a bz2": bz2.compress(b"x") + zlib.compress(RAW), "nested": tar(("a.gz", gzip.compress(noise)[:-900]))}


@pytest.mark.parametrize("what", damaged())
def test_what_cannot_be_read_to_its_end_refuses_by_name(tmp_path, what):
    with pytest.raises(disk_protect.Refused, match=str(tmp_path / "a")):
        names(tmp_path, damaged()[what])


# ---- bounds
def run(tmp_path, raw: bytes, gb: float = 1.0):
    """(seconds, MB of memory, what it said) of reading the file in a process of its own."""
    (tmp_path / "a").write_bytes(raw)
    code = ("import sys, time\nfrom hifipushie import disk_refs, disk_protect\nt = time.time()\n"
            "try:\n    print(len(disk_refs.file_names(sys.argv[1])))\nexcept disk_protect.Refused as e:\n    print(str(e)[-90:])\n"
            "kb = next(x for x in open('/proc/self/status') if x.startswith('VmHWM')).split()[1]\n"  # (ru_maxrss starts at the parent's)
            "print(time.time() - t, int(kb) / 1024)")
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path / "a")], capture_output=True, text=True, timeout=110).stdout.splitlines()
    return *map(float, r[1].split()), r[0]


@pytest.mark.parametrize("what", ["zeros", "zeros in gz", "spaces"])
def test_a_big_dull_file_is_read_in_a_moment(tmp_path, what):
    n = 32 << 20
    t, mb, said = run(tmp_path, {"zeros": bytes(n), "zeros in gz": gzip.compress(bytes(n), 1), "spaces": b" " * n}[what])
    assert said == "0" and t < 6 and mb < 250  # (0.6 s here, alone)


def packed_zeros(head: bytes, n: int) -> bytes:
    c = zlib.compressobj(1, wbits=31)
    return c.compress(head) + b"".join(c.compress(bytes(1 << 20)) for _ in range(n >> 20)) + c.flush()


@pytest.mark.parametrize("kind", ["L", "x", "g"])
def test_a_tars_huge_name_is_refused_unread(tmp_path, kind):
    i = tarfile.TarInfo("././@LongLink")
    i.type, i.size = kind.encode(), 256 << 20
    t, mb, said = run(tmp_path, packed_zeros(i.tobuf(tarfile.GNU_FORMAT), 256 << 20))
    assert "byte name" in said and mb < 250


def test_a_bomb_is_refused(tmp_path):
    t, mb, said = run(tmp_path, packed_zeros(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", 2 << 30))
    assert "unpacks to more" in said and mb < 250


def test_nesting_is_bounded(tmp_path):
    raw = RAW
    for _ in range(9):
        raw = gzip.compress(raw)
    with pytest.raises(disk_protect.Refused, match="deep"):
        names(tmp_path, raw)


@pytest.mark.parametrize("bound, raw", [("MEMBERS", tar(*[(f"{i}", b"") for i in range(9)])), ("SPOOL", gzip.compress(zipped())),
                                        ("NAMES", b" ".join(b"mk_base_%016x" % i for i in range(9))),
                                        ("MEMBERS", zipped())])
def test_members_spool_and_names_are_bounded(tmp_path, monkeypatch, bound, raw):
    from hifipushie import disk_names
    monkeypatch.setattr(disk_names.Budget, bound, 0)
    with pytest.raises(disk_protect.Refused, match="/a: "):
        names(tmp_path, raw)


def test_time_is_bounded(tmp_path):
    (tmp_path / "a").write_bytes(b"mk_" * (4 << 20))
    t = time.monotonic()
    with pytest.raises(disk_protect.Refused, match="too long"):
        disk_refs.file_names(str(tmp_path / "a"), until=t + 0.5)
    assert time.monotonic() - t < 10


def test_the_bounds_let_the_real_big_files_be_read():
    from hifipushie import disk_names
    for size, unpacked in ((634 << 20, 634 << 20), (135 << 20, 700 << 20), (3 << 20, 900 << 20), (1400 << 20, 8 << 30)):
        b = disk_names.Budget(size)
        assert b.bytes > unpacked and b.cpu - time.process_time() > unpacked / 20e6


def test_a_file_over_a_bound_is_named_and_the_index_is_kept(home, tmp_path):
    f = mk(home, 1)
    (home / "_cache").mkdir()
    put(tmp_path / "data" / "good.md", text="x")
    put(tmp_path / "data" / "bad.gz").write_bytes(gzip.compress(os.urandom(99))[:-9])
    with pytest.raises(disk_protect.Refused, match="bad.gz"):
        swept(home, "image_maps")
    assert f.exists() and "good.md" in (home / "_cache" / "disk_names.json").read_text()


def zip64(name=b"see mk_base_0123456789abcdef.png "):
    """As torch.save ends its files: a zip64 end record, the pointer to it, then the plain end record."""
    import io
    import struct
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("data.pkl", name)
    raw, (n, size, at) = b.getvalue(), (1, 0, 0)
    size, at = struct.unpack("<LL", raw[-10:-2])
    rec = struct.pack("<4sQ2H2L4Q", b"PK\6\6", 44, 45, 45, 0, 0, n, n, size, at)
    loc = struct.pack("<4sLQL", b"PK\6\7", 0, at + size, 1)
    end = struct.pack("<4s4H2LH", b"PK\5\6", 0, 0, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0)
    return raw[:-22], rec, loc, end


def test_a_zip64_reads_and_what_follows_it_still_refuses(tmp_path):
    f = tmp_path / "model.pt"
    f.write_bytes(b"".join(zip64()))
    assert any("mk_base_0123456789abcdef" in n for n in disk_refs.file_names(str(f)))
    body, rec, loc, end = zip64()
    for bad in (body + rec + loc + end + b"PK\3\4more", body + rec + b"x" * 20 + end, body + rec + loc + b"hidden" + end):
        f.write_bytes(bad)
        with pytest.raises(disk_protect.Refused):
            disk_refs.file_names(str(f))


def test_a_busy_machine_is_no_reason_to_refuse_a_file(tmp_path, monkeypatch):
    import time
    from hifipushie import disk_names
    now, real = [0.0], time.monotonic
    monkeypatch.setattr(disk_names.time, "monotonic", lambda: real() + now[0])
    b = disk_names.Budget(1000)
    now[0] = 600.0  # (ten minutes of waiting, no work)
    b.check()
    b.cpu = time.process_time() - 1
    with pytest.raises(disk_protect.Refused):
        b.check()
    late = disk_names.Budget(1000, until=real() + 1)
    now[0] = 700.0
    with pytest.raises(disk_protect.Refused):
        late.check()
