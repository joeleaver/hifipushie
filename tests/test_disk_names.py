"""Every kind's real file names are found wherever they stand (disk_names), and a mention holds only what it names."""
import io
import os

import pytest
from disk_helpers import home, mk, model, put, stage, swept  # noqa: F401

from hifipushie import disk, disk_refs

K, K2 = "0123456789abcdef", "fedcba9876543210"
FILES = {  # kind -> the names of its files as its writer forms them, in the home
    "scene_cache": [f"m/scene_cache/{n}" for n in (f"{K}.npz", f"{K}_hide_{K2}.npz", f"{K}:{K2}_in_{K}.npz", f"{K}_field_{K2[:12]}.npz",
                                                   f"{K}_masks_{K2[:12]}.npz", f"lashes_{K}.npz")],
    "stages": [f"_sr_x/scene_cache/{K}.npz", f"_skin_x/scene_cache/{K}_hide_{K2}.npz"],
    "retired_stages": [f"_g3_x/scene_cache/{K}.npz", f"_meb_x/scene_cache/{K}.npz", f"_lb_x/scene_cache/{K}.npz"],
    "image_maps": [f"_images/mk_{n}_{K}.{x}" for n, x in (("base", "png"), ("base", "json"), ("shot", "png"), ("sheet", "png"),
                                                          ("mesh", "npz"), ("curv", "npy"))],
    "image_ids": [],  # (never deleted)
    "cloth_pre": [f"_cache/cloth/pre_{K}.pkl", f"_cache/cloth/pre_{K}.miss"],
    "cloth_jobs": [f"_cache/cloth/job_{K}/job.json"],
    "hair_strands": [f"_cache/hair_strands/groom_{K}_{K2[:10]}.npz", f"_cache/hair_strands/tiles_{K}_{K2[:10]}.npz"],
    "face_reads": [f"_cache/{d}/{n}" for d, n in (("likeness", f"mp2_{K}.json"), ("faceparse", f"mediapipe_{K}.npz"),
                                                  ("faceparse", f"bisenet_{K}.npz"), ("facenormals", f"sapiens03_{K}.npz"),
                                                  ("surfaceread", f"moge2_{K}.npy"))],
}


def short(kind, rel):
    """What a file of this kind is called without its folders (a job: its folder)."""
    return rel.split("/")[-2 if kind == "cloth_jobs" else -1]


def held(home, data, kind, rel, raw: bytes):
    f = put(home / rel, 90)
    if kind in ("stages", "retired_stages"):
        stage(home, rel.split("/")[0], 90)
        f = put(home / rel, 90)
    put(data / "run" / "a").write_bytes(raw)
    es = [e for e in disk.KINDS[kind].entries(home) if f in e.files]
    assert es, f"{rel} is in no entry"
    _, refs = disk_refs.survey(home)
    guard = type("G", (), {"refs": refs, "home": home, "approved": set(), "named": set(), "why": lambda s, p: None,
                           "stage_approved": lambda s, m: False})()
    return f not in es[0].without(refs).files if kind in disk.BY_FILE else disk._why(guard, kind, es[0]) is not None


def test_every_kind_is_here():
    assert set(FILES) == set(disk.KINDS)


def array(*items, dtype="U"):
    import numpy as np
    b = io.BytesIO()
    a = np.array(items, dtype=dtype)
    w = max(map(len, items))
    assert all(len(i) == w for i in items)  # (full width: nothing between the items)
    np.save(b, a)
    return b.getvalue()


WHERE = ["name", "path", "U", "S", "U paths", "raw U", "stem", "after", "start"]


@pytest.mark.parametrize("kind, rel, where", [(k, r, w) for k, rs in FILES.items() for i, r in enumerate(rs)
                                              for w in (WHERE if i == 0 else ("name", "S", "raw U"))])  # (each file; one of a kind, everywhere)
def test_every_kinds_file_is_found_by_its_name(home, tmp_path, kind, rel, where):
    n = short(kind, rel)
    stem = os.path.splitext(n)[0]
    if kind in disk.BY_FILE and not n.startswith("lashes_") and where in ("stem", "after"):
        pytest.skip("a bare key is no name of ours")
    other = n.replace(K, "a" * 16).replace(K2, "b" * 16)
    pad = "see " if kind not in disk.BY_FILE or n.startswith("lashes_") else "see /"
    raw = {"name": lambda: f"{pad}{n} ".encode(), "path": lambda: f'"{rel}"'.encode(), "U": lambda: array(n, other, n),
           "S": lambda: array(other, n, other, dtype="S"), "U paths": lambda: array(rel, rel.replace(K, "a" * 16)),
           "raw U": lambda: f"{rel}{rel}".encode("utf-32-le"),
           "stem": lambda: f"x={stem}".encode(), "after": lambda: f"mk_shot_{stem}{stem}cafe".encode(),
           "start": lambda: f"mk_sheet-{n}".encode() if kind == "image_maps" else n.encode()}[where]()
    assert held(home, tmp_path / "data", kind, rel, raw)


@pytest.mark.parametrize("off", range(-40, 2, 6))
def test_at_a_reads_edge_too(home, tmp_path, off):
    n = f"mk_base_{K}"
    assert held(home, tmp_path / "data", "image_maps", f"_images/{n}.png", b"\1" * (disk_refs.CHUNK + off) + n.encode())


@pytest.mark.parametrize("text", [f"mk_shot_mk_base_{K}", f"mk_sheet-mk_base_{K}", f"mk_base_{K2}mk_base_{K}", f"mk_mk_mk_base_{K}"])
def test_one_name_inside_another(home, tmp_path, text):
    assert held(home, tmp_path / "data", "image_maps", f"_images/mk_base_{K}.png", text.encode())


@pytest.mark.parametrize("raw", [b"_sr_a_sr_x", array("_sr_x", "ws_ab", dtype="S"), array("_sr_x", "ws_ab"), b"_sr_x_images/a.png"])
def test_a_stages_name_straight_before_another(home, tmp_path, raw):
    put(tmp_path / "data" / "a").write_bytes(raw)
    stage(home, "_sr_x")
    assert not going(home, "stages")


def going(home, kind):
    """The stages / models a sweep of the kind would take from."""
    d = disk.plan(home, [kind])[0]
    return {os.path.relpath(e.path, home).split("/")[0] for e in d.go}


def test_another_key_is_not_this_one(home, tmp_path):
    assert not held(home, tmp_path / "data", "hair_strands", FILES["hair_strands"][0], f"groom_{K}_{K}.npz".encode())


# ---- a mention holds what it names, no more
def job(home, k):
    d = home / "_cache" / "cloth" / f"job_{k}"
    put(d / "job.json"), put(d / "inputs_hash"), put(home / "_cache" / "cloth" / f"{k}.npz")
    os.utime(d, (0, 0))
    return d


def test_one_jobs_file_named_holds_that_job_only(home, tmp_path):
    a, b = job(home, K), job(home, K2)
    put(tmp_path / "data" / "n.md", text=f"see _cache/cloth/job_{K}/job.json")
    swept(home, "cloth_jobs")
    assert (a / "job.json").exists() and not (b / "job.json").exists()


@pytest.mark.parametrize("state", ["used.json", "rt_state.json", "inputs_state.json"])
def test_one_models_state_named_holds_that_models_only(home, tmp_path, state):
    a, b = model(home, "a"), model(home, "b")
    put(a / "scene_cache" / state, 60, "{}"), put(b / "scene_cache" / state, 60, "{}")
    for m in (a, b):
        os.utime(m / "scene_cache", (1, 1))
    put(tmp_path / "data" / "n.md", text=f"see workspace/a/scene_cache/{state}")
    swept(home, "scene_cache")
    assert (a / "scene_cache" / state).exists() and not (b / "scene_cache" / state).exists()


@pytest.mark.parametrize("pid, stays", [("4194304", False), ("live", True)])
def test_a_half_written_index_names_nothing_and_a_dead_writers_goes(home, pid, stays):
    f = mk(home, 1)
    t = put(home / "_cache" / f"disk_names.json.{os.getppid() if pid == 'live' else pid}.tmp", text=f'{{"files": {{"x": ["{f.stem}"')
    swept(home, "image_maps")
    assert not f.exists() and t.exists() is stays


@pytest.mark.parametrize("where", ["_cache/disk_names.json.x.tmp", "_cache/my_disk_names.json.1.tmp", "m/disk_names.json.1.tmp",
                                   "_cache/disk_names.json.1.tmp/a"])
def test_only_the_indexs_own_temp_names_are_passed_over(home, where):
    f = mk(home, 1)
    t = put(home / where, text=f.stem)
    swept(home, "image_maps")
    assert f.exists() and t.exists()


# ---- the records of a deletion
@pytest.fixture
def record(home, monkeypatch):
    import hashlib
    monkeypatch.setattr(disk_refs, "RECORDS_DIR", "_diskclean_20261201", raising=False)
    recs: dict = {}
    monkeypatch.setattr(disk_refs, "RECORDS", recs, raising=False)

    def add(name, raw: bytes, at="_diskclean_20261201"):
        recs.setdefault(name, hashlib.sha256(raw).hexdigest())
        return put(home / at / name, text="").write_bytes(raw)
    return add


def test_a_list_of_what_was_deleted_holds_nothing(home, record):
    f = mk(home, 1)
    record("delete.txt", f"/x/_images/{f.name}".encode())
    swept(home, "image_maps")
    assert not f.exists()


@pytest.mark.parametrize("how", ["edited", "elsewhere", "another file", "deeper", "spec"])
def test_nothing_but_that_very_record_is_passed_over(home, record, tmp_path, how):
    f = mk(home, 1)
    raw = f"/x/_images/{f.name}".encode()
    record("delete.txt", raw)
    if how == "edited":
        put(home / "_diskclean_20261201" / "delete.txt", text=raw.decode() + "\n")
    else:
        put({"elsewhere": home / "m" / "delete.txt", "another file": home / "_diskclean_20261201" / "more.txt",
             "deeper": home / "_diskclean_20261201" / "x" / "delete.txt", "spec": home / "m" / "spec.json"}[how], text=raw.decode())
    swept(home, "image_maps")
    assert f.exists()


@pytest.mark.parametrize("what", ["member", "text"])
def test_the_archives_paths_hold_nothing_its_text_does(home, record, tmp_path, what):
    import subprocess
    import tarfile
    f = mk(home, 1)
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t:
        i = tarfile.TarInfo(f"ws/_images/{f.name}" if what == "member" else "a.py")
        raw = b"" if what == "member" else f.stem.encode()
        i.size = len(raw)
        t.addfile(i, io.BytesIO(raw))
    p = subprocess.run(["zstd", "-qc"], input=b.getvalue(), capture_output=True)
    if p.returncode:
        pytest.skip("no zstd")
    record("scripts_and_notes.tar.zst", p.stdout)
    swept(home, "image_maps")
    assert f.exists() is (what == "text")
