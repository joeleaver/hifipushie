"""What names a cache (disk_refs): any file, whatever its type, read as bytes."""
import os
import subprocess

import pytest
from disk_helpers import home, mk, put, swept  # noqa: F401

from hifipushie import disk_protect, disk_refs


def npz(f, **a):
    import numpy as np
    f.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(f, **a)


@pytest.mark.parametrize("where", ["npz_text", "npz_bytes", "pkl", "ipynb", "blend1", "none", "target", "pyc", "gz", "zst", "bz2", "xz",
                                   "zip", "tgz", "zip_npz", "glb", "utf16", "cut_gz", "edge", "npy_int"])
def test_a_name_in_any_file_counts(home, tmp_path, where):
    import gzip
    import io
    import tarfile
    import zipfile
    import numpy as np
    f = mk(home, 0xABC)
    name, d = f"see {f.name} ", tmp_path / "data" / "run"
    raw = name.encode()
    d.mkdir()
    buf = io.BytesIO()
    if where == "npz_text":
        npz(d / "a.npz", big=np.zeros(50), t=np.array([name]))
    elif where == "npz_bytes":
        npz(d / "a.npz", t=np.frombuffer(raw, np.uint8))
    elif where == "npy_int":  # (the stated rule: an array of wide integers names nothing; the text beside it does)
        npz(d / "a.npz", t=np.arange(9), o=np.array([{"a": name}], dtype=object))
    elif where == "zip_npz":
        np.savez_compressed(buf, t=np.array(name))
        with zipfile.ZipFile(d / "a.bin", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("x/a.npz", buf.getvalue())
    elif where == "tgz":
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            i = tarfile.TarInfo("n/spec")
            i.size = len(raw)
            t.addfile(i, io.BytesIO(raw))
        (d / "a").write_bytes(buf.getvalue())
    elif where == "zip":
        with zipfile.ZipFile(d / "a.docx", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("t", raw)
    elif where in ("gz", "bz2", "xz", "zst", "cut_gz"):
        import bz2
        import lzma
        if where == "zst":
            (d / "t").write_bytes(raw * 50)
            if subprocess.run(["zstd", "-q", "--rm", str(d / "t"), "-o", str(d / "a")]).returncode:
                pytest.skip("no zstd")
        else:
            pack = {"gz": gzip.compress, "bz2": bz2.compress, "xz": lzma.compress, "cut_gz": lambda b: b"\x1f\x8b" + b}[where]
            (d / "a").write_bytes(pack(raw))
    elif where == "glb":
        (d / "a.glb").write_bytes(b"glTF" + b"\2\0\0\0" + (99).to_bytes(4, "little") + len(raw).to_bytes(4, "little") + b"JSON" + raw)
    elif where == "utf16":
        (d / "a.txt").write_bytes(name.encode("utf-16"))
    elif where == "edge":
        (d / "a").write_bytes(b"\0" * (disk_refs.CHUNK + 512 - 12) + raw)
    else:
        ext = {"none": "a", "target": "target/x/a.json", "pyc": "__pycache__/a.pyc"}.get(where, f"a.{where}")
        (d / ext).parent.mkdir(parents=True, exist_ok=True)
        (d / ext).write_bytes(b"\x80\x04" + raw)
    swept(home, "image_maps")
    assert f.exists()


def test_what_cannot_be_read_refuses(home, tmp_path):
    f = mk(home, 1)
    put(tmp_path / "data" / "x.7z").write_bytes(b"7z\xbc\xaf\x27\x1c" + b"0" * 60)
    with pytest.raises(disk_protect.Refused, match="x.7z"):
        swept(home, "image_maps")
    assert f.exists()


def test_the_index_is_by_content_not_by_path(home, tmp_path):
    f, n = mk(home, 1), put(tmp_path / "data" / "n.md", text="a" * len("mk_base_0000000000000001"))
    st = n.stat()
    disk_refs.survey(home)
    n.write_text(f.stem)  # (the same size, and its old mtime put back)
    os.utime(n, ns=(st.st_atime_ns, st.st_mtime_ns))
    swept(home, "image_maps")
    assert f.exists()


def test_many_files_are_read_by_several_processes_to_the_same_answer(home, tmp_path, monkeypatch):
    for i in range(40):
        put(tmp_path / "data" / f"{i}.md", text=f"mk_base_{i:016x}")
    one = disk_refs.survey(home)
    (home / "_cache").mkdir()
    monkeypatch.setattr(disk_refs, "SMALL", 0)
    assert disk_refs.survey(home) == one and {f"mk_base_{i:016x}" for i in range(40)} <= one[1]
    assert (home / "_cache" / "disk_names.json").exists() and disk_refs.survey(home) == one


@pytest.mark.parametrize("kind", ["plain", "gzip"])
def test_a_map_a_saved_scene_loads_stays(home, kind):
    import gzip
    f = put(home / "_images" / "mk_base_0123456789abcdef.png")
    raw = b"BLENDER" + b"\0" * ((1 << 24) - 20) + b"//../_images/mk_base_0123456789abcdef.png\0"  # (over a read's edge)
    b = put(home / "m" / "scene.blend")
    b.write_bytes(gzip.compress(raw) if kind == "gzip" else raw)
    swept(home, "image_maps")
    assert f.exists()


def test_a_zip_inside_a_streamed_tar_is_read(tmp_path):
    import io
    import tarfile
    import zipfile
    z, buf = io.BytesIO(), io.BytesIO()
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("t", b"see mk_base_0123456789abcdef.png ")
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        i = tarfile.TarInfo("a.zip")
        i.size = len(z.getvalue())
        t.addfile(i, io.BytesIO(z.getvalue()))
    (tmp_path / "a").write_bytes(buf.getvalue())
    assert any("0123456789abcdef" in n for n in disk_refs.file_names(str(tmp_path / "a")))


def test_any_fault_in_a_file_refuses_by_its_name_and_keeps_the_index(home, tmp_path, monkeypatch):
    d = tmp_path / "data"
    (d / "good.txt").write_text("see mk_base_0123456789abcdef.png ")
    bad = d / "bad.bin"
    bad.write_bytes(b"x" * 10)
    real = disk_refs.scan

    def scan(f, out, depth=0):
        if getattr(f, "name", "") == str(bad):
            raise AttributeError("a reader's own bug")
        return real(f, out, depth)
    (home / "_cache").mkdir(exist_ok=True)
    monkeypatch.setattr(disk_refs, "scan", scan)
    with pytest.raises(disk_protect.Refused, match="bad.bin"):
        disk_refs.survey(home)
    index = (home / "_cache" / "disk_names.json").read_text()
    assert "good.txt" in index and "bad.bin" not in index
    monkeypatch.setattr(disk_refs, "scan", real)
    assert any("0123456789abcdef" in n for n in disk_refs.survey(home)[1])
