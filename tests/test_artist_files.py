"""Files through the oxidegen runner: a retopo started from library versions and its products sent back as task files, a version named
anywhere in the arguments, and mesh names that cannot be paths of this computer. (retopo_start refused a version id: it wanted a host path.)"""
import pytest

from hifipushie import artist
from test_artist import _artist_env, _assets_env_restored, _caps, dept_runner, text_of  # noqa: F401  (fixtures)
from test_artretopo_animal import _CAGE, _figure


def _open(dept, sid, name="beast"):
    assert dept.run(sid, "_open", {"subject": {"kind": "model", "name": name, "version": None}, "workspace": sid})["status"] == "ok"


def _version(dept, data, filename, role):
    sha = dept.put_blob(data)
    return {"version": "ver-1", "role": role, "filename": filename, "sha256": sha, "url": f"/v1/blobs/{sha}"}


def test_the_retopo_tools_are_offered_with_versions_in_and_files_out():
    caps, _ = _caps(); S = lambda t: caps[t]["input_schema"]
    assert S("retopo_start")["properties"]["mesh"]["x-oxidegen"] == S("retopo_start")["properties"]["concept"]["x-oxidegen"] == "version"
    assert S("retopo_start")["required"] == ["mesh"] and S("set_reference")["required"].count("image") == 1
    assert S("retopo_armature")["properties"]["mesh"]["x-oxidegen"] == "version" and "mesh" not in S("retopo_armature").get("required", [])
    for t in ("retopo_cage", "retopo_press", "retopo_assemble", "retopo_armature", "retopo_rom", "retopo_lod", "retopo_report"):
        assert "file" in caps[t]["returns"], t
    assert "image" in caps["retopo_look"]["returns"] and "file" not in caps["retopo_look"]["returns"]


@pytest.mark.slow
def test_a_retopo_from_a_library_version_sends_back_what_it_makes(dept_runner, tmp_path):  # noqa: F811
    dept, _, root = dept_runner; sid = "sess-retopo"; _open(dept, sid)
    mesh = {"mesh": _version(dept, _figure(tmp_path / "s.ply").read_bytes(), "fused.ply", "mesh_ply")}
    res = dept.run(sid, "retopo_start", {"mesh": "ver-1/mesh_ply", "align": False}, mesh)
    assert res["status"] == "ok" and any(c["type"] == "image" for c in res["content"]) and str(root) not in text_of(res), res
    res = dept.run(sid, "retopo_cage", {"code": _CAGE}); assert res["status"] == "ok", res
    assert [f["filename"] for f in res["files"]] == ["cage_v1.py"] and dept.blobs[res["files"][0]["blob"]].decode().strip() == _CAGE.strip()
    res = dept.run(sid, "retopo_press", {"levels": 1, "after": 0}); assert [f["filename"] for f in res["files"]] == ["low.ply"], res
    assert dept.run(sid, "_close")["status"] == "ok"


def test_a_parts_own_files_come_back_too():
    """part_<name>_cage_v1.py and part_<name>_low.ply, as artretopo_run and _steps call them"""
    from fnmatch import fnmatch
    kept = lambda tool, f: any(fnmatch(f, k) for k in artist.POLICY[tool].keep); c, p = "retopo_cage", "retopo_press"
    assert kept(c, "cage_v2.py") and kept(c, "part_left ear_cage_v1.py") and kept(p, "low.ply") and kept(p, "part_comb_low.ply") and kept(p, "lod1.ply")
    assert not kept(c, "cage.py") and not kept(p, "part_comb.ply") and not kept(p, "high.ply")


def test_a_missing_version_and_a_host_path_are_refused(dept_runner, tmp_path):  # noqa: F811
    dept, _, _ = dept_runner; sid = "sess-refuse"; _open(dept, sid); said = lambda r: r["error"]["message"]
    r = dept.run(sid, "retopo_start", {"mesh": "/etc/hostname"}); assert r["status"] == "error" and "library version id" in said(r)
    r = dept.run(sid, "retopo_look", {"mesh": "part_left ear_low"}); assert "not a path" not in said(r)
    for bad in ("/etc/hostname", "../../x.ply", "..", "a\\\\b"):
        r = dept.run(sid, "retopo_look", {"mesh": bad}); assert r["status"] == "error" and "not a path" in said(r), bad
    assert dept.run(sid, "_close")["status"] == "ok"


def test_a_version_named_inside_an_argument_becomes_the_file(dept_runner):  # noqa: F811
    dept, _, _ = dept_runner; sid = "sess-refs"; _open(dept, sid); inp = {"ref_1": _version(dept, b"a decal", "decal.txt", "image")}
    r = dept.run(sid, "fake_reads", {"paint": {"layers": [{"file": {"$input": "ref_1"}}]}}, inp); assert "read: a decal" in text_of(r), r
    r = dept.run(sid, "fake_reads", {"paint": {"layers": [{"file": {"$input": "ref_1", "as": "json"}}]}}, inp); assert r["status"] == "error" and "JSON" in r["error"]["message"]
    r = dept.run(sid, "fake_reads", {"paint": {"layers": [{"file": {"$input": "ref_9"}}]}}, inp); assert r["status"] == "error" and "ref_9" in r["error"]["message"]
    assert dept.run(sid, "_close")["status"] == "ok"
