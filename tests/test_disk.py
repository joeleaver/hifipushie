"""The disk policy (disk.py, disk_protect.py): budgets over the whole home, least recently used first, and above all
that what is protected survives. Every test works in its own temp home and its own roots."""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from hifipushie import disk, disk_cli, disk_protect, images, store, terrain_cache

DAY = 86400.0


@pytest.fixture
def home(tmp_path, monkeypatch):
    h, data, repo = tmp_path / "ws", tmp_path / "data", tmp_path / "repo"
    for d in (h, data, repo):
        d.mkdir()
    monkeypatch.setattr(store, "HOME", h)
    monkeypatch.setattr(disk_protect, "DATA", data)
    monkeypatch.setattr(disk_protect, "checkouts", lambda: [repo])
    monkeypatch.setenv("HIFIPUSHIE_DATA", str(data))
    monkeypatch.delenv("HIFIPUSHIE_DISK", raising=False)
    monkeypatch.delenv("HIFIPUSHIE_APPROVED", raising=False)
    monkeypatch.setattr(disk, "_CHECKED", {})
    for k in disk.KINDS.values():
        monkeypatch.setattr(k, "budget_gb", 1e-9)  # (one byte: everything evictable is asked for)
    return h


def put(f: Path, days: float = 60, text="x" * 100):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    age(f, days)
    return f


def age(f: Path, days: float):
    t = time.time() - days * DAY
    os.utime(f, (t, t))


def model(home, name, days=60.0):
    put(home / name / "spec.json", days, "{}")
    put(home / name / "history" / "0001.json", days, "{}")
    put(home / name / "scene.blend", days)
    put(home / name / "scene_cache" / "aa.npz", days)
    put(home / name / "scene_cache" / "used.json", days, "[]")
    age(home / name / "scene_cache", days)
    return home / name


def stage(home, name, days=60.0):
    d = model(home, name, days)
    put(d / disk.STAGES["_sr_" if name.startswith("_sr_") else "_skin_"], days)
    age(d, days)
    return d


def arm(home):
    disk.set_policy(home, True, "joe", {})


def swept(home, *kinds):
    arm(home)
    return disk.sweep(home, list(kinds) or None)


def img(home, i, days=60.0):
    return put(home / "_images" / f"{i:016x}.png", days)


# ---- budgets
def test_a_scratch_model_never_opened_again_is_evicted_whole_home_oldest_first(home, monkeypatch):
    old, mid, new = model(home, "a", 60), model(home, "b", 50), model(home, "c", 40)
    monkeypatch.setattr(disk.KINDS["scene_cache"], "budget_gb", 250 / 1e9)
    swept(home, "scene_cache")
    assert not (old / "scene_cache" / "aa.npz").exists()
    assert (mid / "scene_cache" / "aa.npz").exists() and (new / "scene_cache" / "aa.npz").exists()
    for f in ("spec.json", "history/0001.json", "scene.blend"):
        assert (old / f).exists()


def test_both_live_stage_writers_share_one_budget_and_spec_survives(home):
    a, b = stage(home, "_skin_x_head"), stage(home, "_sr_x")
    swept(home, "stages")
    for d in (a, b):
        assert not (d / "scene.blend").exists() and (d / "spec.json").exists() and (d / "history" / "0001.json").exists()
        assert not any((d / m).exists() for m in disk.STAGES.values())


def test_a_stage_someone_saved_by_hand_stays(home):
    d = stage(home, "_skin_x_head")
    age(d / "scene.blend", 50)  # saved ten days after the mark's last touch
    swept(home, "stages")
    assert (d / "scene.blend").exists()


def test_a_stage_without_its_mark_stays(home):
    d = stage(home, "_sr_x")
    (d / "sr_stage.key").unlink()
    age(d, 60)
    swept(home, "stages")
    assert (d / "scene.blend").exists()


def test_retired_stages_go_only_by_name_and_keep_their_scene(home):
    d = model(home, "_g3_old")
    age(d, 60)
    swept(home)
    assert (d / "scene_cache" / "aa.npz").exists()
    sweeps = disk.plan(home, ["retired_stages"])
    disk.apply_list(disk.write_list(home, sweeps))
    assert not (d / "scene_cache" / "aa.npz").exists() and (d / "scene.blend").exists()


def test_maps_go_with_their_sidecar(home):
    p = put(home / "_images" / "mk_base_0123456789abcdef.png")
    j = put(home / "_images" / "mk_base_0123456789abcdef.json", text="{}")
    other = put(home / "_images" / "skin_pores_16.png")
    swept(home, "image_maps")
    assert not p.exists() and not j.exists() and other.exists()


def test_cloth_results_dead_by_code_go_sims_never(home):
    c = home / "_cache" / "cloth"
    pre, sim, fine = put(c / "pre_00ff.pkl"), put(c / "0123456789abcdef.npz"), put(c / "0123456789abcdef_fine.npz")
    job = put(c / "job_0123456789abcdef" / "sim" / "in.npz").parent
    put(job / "job.json", text="{}")
    for d in (job, job.parent):
        age(d, 60)
    swept(home)
    assert not pre.exists() and (job / "in.npz").exists()  # (the job's inputs aren't indexed yet)
    put(job / "inputs_hash")
    for d in (job, job.parent):
        age(d, 60)
    swept(home)
    assert not job.exists() and sim.exists() and fine.exists()


@pytest.mark.parametrize("days, stays", [(20, True), (40, False)])
def test_a_job_without_a_sim_is_kept_a_month(home, days, stays):
    f = put(home / "_cache" / "cloth" / "job_0123456789abcdef" / "in.npz", days)
    age(f.parent, days)
    swept(home, "cloth_jobs")
    assert f.exists() is stays


def test_a_job_a_note_names_stays(home, tmp_path):
    f = put(home / "_cache" / "cloth" / "job_0123456789abcdef" / "in.npz")
    age(f.parent, 60)
    put(tmp_path / "repo" / "docs" / "n.md", text="applied _cache/cloth/job_0123456789abcdef/out.npz")
    swept(home, "cloth_jobs")
    assert f.exists()


def test_terrain_cache_uses_the_same_rule(tmp_path, monkeypatch):
    monkeypatch.setenv("HIFIPUSHIE_TERRAIN_CACHE", str(tmp_path))
    fs = [put(tmp_path / f"{n}{terrain_cache.SUFFIX}", d) for n, d in (("a", 3), ("b", 2), ("c", 1))]
    assert terrain_cache.prune(cap=0) == 2
    assert [f.exists() for f in fs] == [False, False, True]


# ---- what is protected
@pytest.mark.parametrize("where", ["spec", "history", "data", "docs"])
def test_an_image_anything_names_stays(home, tmp_path, where):
    f, loose = img(home, 0x1234), img(home, 0x5678)
    at = {"spec": home / "m" / "spec.json", "history": home / "m" / "history" / "0003.json",
          "data": tmp_path / "data" / "run" / "ws" / "m" / "spec.json", "docs": tmp_path / "repo" / "docs" / "x.md"}[where]
    put(at, text=json.dumps({"image": {"id": f.stem}, "t": "a\nb"}))
    swept(home, "image_orphans")
    assert f.exists() and not loose.exists()


@pytest.mark.parametrize("text", ['"images_%s"', r'"\n%s"', "ws/_images/%s.png", "t_%s"])
def test_a_name_inside_other_text_still_counts(home, text):
    f = img(home, 0xABC)
    put(home / "m" / "spec.json", text=text % f.stem)
    swept(home, "image_orphans")
    assert f.exists()


def test_a_new_image_no_spec_names_yet_stays(home):
    f = img(home, 1, days=10)
    swept(home, "image_orphans")
    assert f.exists()


def test_reusing_an_image_makes_it_new(home):
    from PIL import Image
    src = home / "s.png"
    Image.new("RGB", (4, 4)).save(src)
    f = images.id_path(images.ingest(src))
    age(f, 60)
    images.ingest(src)
    assert time.time() - f.stat().st_mtime < 60


@pytest.mark.parametrize("kind", ["plain", "gzip"])
def test_a_map_a_saved_scene_loads_stays(home, kind):
    import gzip
    f = put(home / "_images" / "mk_base_0123456789abcdef.png")
    raw = b"BLENDER" + b"\0" * ((1 << 24) - 20) + b"//../_images/mk_base_0123456789abcdef.png\0"  # (over a read's edge)
    b = put(home / "m" / "scene.blend")
    b.write_bytes(gzip.compress(raw) if kind == "gzip" else raw)
    swept(home, "image_maps")
    assert f.exists()


def test_a_linked_file_and_everything_under_a_linked_folder_stay(home, tmp_path):
    a, b, c = (put(home / "_images" / f"mk_base_{i}123456789abcdef.png") for i in "012")
    ln = tmp_path / "data" / "run"
    ln.mkdir()
    (ln / "a.png").symlink_to(a)
    swept(home, "image_maps")
    assert a.exists() and not b.exists() and not c.exists()
    (ln / "images").symlink_to(home / "_images")
    d = put(home / "_images" / "mk_base_4123456789abcdef.png")
    swept(home, "image_maps")
    assert d.exists()


def test_a_folder_holding_a_linked_file_stays(home, tmp_path):
    m = model(home, "a")
    (tmp_path / "repo" / "ln").symlink_to(m / "scene_cache" / "aa.npz")
    swept(home, "scene_cache")
    assert (m / "scene_cache" / "used.json").exists()


def test_a_home_whose_cache_is_a_link_never_deletes_through_it(home, tmp_path):
    real = put(tmp_path / "other" / "_images" / "mk_base_0123456789abcdef.png")
    (home / "_images").symlink_to(real.parent)
    real2 = put(tmp_path / "other" / "m" / "scene_cache" / "aa.npz")
    (home / "m").mkdir()
    (home / "m" / "scene_cache").symlink_to(real2.parent)
    swept(home)
    assert real.exists() and real2.exists()


def test_approved_models_their_stages_and_paths_stay(home):
    keep = [model(home, "ok"), stage(home, "_skin_ok_head"), stage(home, "_sr_ok"), model(home, "bypath")]
    go = model(home, "okay")
    put(home / "approved.json", text=json.dumps({"approved": {
        "head/x": {"model": "ok", "by": "joe"}, "skin/x": {"model": "f", "sheet": "workspace/bypath/scene_cache/aa.npz"}}}))
    swept(home)
    assert all((d / "scene_cache" / "aa.npz").exists() for d in keep)
    assert not (go / "scene_cache" / "aa.npz").exists()


def test_an_unreadable_approved_json_deletes_nothing(home):
    m = model(home, "a")
    put(home / "approved.json", text="{")
    with pytest.raises(disk_protect.Refused):
        swept(home)
    assert (m / "scene_cache" / "aa.npz").exists()


def test_open_and_recently_used_stay(home):
    a, b, c = model(home, "a"), model(home, "b", days=0.5), model(home, "c")
    with open(a / "scene_cache" / "aa.npz"):
        p = subprocess.Popen(["sleep", "30"], cwd=c / "scene_cache")
        try:
            swept(home, "scene_cache")
        finally:
            p.kill()
            p.wait()
    assert all((d / "scene_cache" / "aa.npz").exists() for d in (a, b, c))


def test_one_used_after_it_was_listed_stays(home):
    m = model(home, "a")
    f = disk.write_list(home, disk.plan(home, ["scene_cache"]))
    disk.touch(m / "scene_cache")
    assert disk.apply_list(f) == 0 and (m / "scene_cache" / "aa.npz").exists()


def test_templates_assets_refs_and_weights_stay(home):
    keep = [put(home / "_templates" / "p" / "a.npz"), put(home / "a" / "scene_cache" / "refs" / "r.png"),
            put(home / "a" / "scene_cache" / "net.onnx")]
    age(home / "a" / "scene_cache", 60)
    swept(home)
    assert all(f.exists() for f in keep)


def test_a_home_lying_under_a_folder_called_refs_still_has_a_budget(home, monkeypatch):
    h = home / "refs" / "ws"
    m = model(h, "a")
    swept(h, "scene_cache")
    assert not (m / "scene_cache" / "aa.npz").exists()


# ---- arming and the writers' call
def test_an_unarmed_home_reports_and_deletes_nothing(home):
    m, said = model(home, "a"), []
    disk.wrote("scene_cache", log=said.append)
    assert (m / "scene_cache" / "aa.npz").exists() and "not swept" not in said[0] and "armed" in said[0]
    with pytest.raises(disk_protect.Refused):
        disk.sweep(home)


def test_an_armed_home_sweeps_on_a_write_keeping_what_was_written(home):
    a, b = model(home, "a"), model(home, "b")
    arm(home)
    disk.wrote("scene_cache", keep=[b / "scene_cache"], log=lambda s: None)
    assert not (a / "scene_cache" / "aa.npz").exists() and (b / "scene_cache" / "aa.npz").exists()
    assert list((home / "_disk").glob("2*.json"))  # (the list was written)


def test_a_kind_that_needs_the_scan_is_swept_by_its_own_process(home, monkeypatch):
    f = img(home, 1)
    calls = []
    monkeypatch.setattr(disk.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    disk.wrote("image_orphans", log=lambda s: None)
    assert not calls
    arm(home)
    disk._CHECKED.clear()
    (home / "_disk" / "image_orphans.checked").unlink()
    disk.wrote("image_orphans", log=lambda s: None)
    assert f.exists() and disk_cli.main(calls[0][3:]) == 0 and not f.exists()


def test_the_sweep_command_refuses_an_unarmed_home(home):
    m = model(home, "a")
    assert disk_cli.main(["sweep", "--home", str(home)]) == 2 and (m / "scene_cache" / "aa.npz").exists()


def test_a_failing_sweep_never_fails_the_write(home):
    model(home, "a")
    put(home / "approved.json", text="{")
    arm(home)
    said = []
    disk.wrote("scene_cache", log=said.append)
    assert "not swept" in said[0]


def test_arming_is_joes_or_the_coordinators(home, capsys):
    assert disk_cli.main(["arm", "--home", str(home), "--by", "agent-7"]) == 2 and not disk.armed(home)
    assert disk_cli.main(["arm", "--home", str(home), "--by", "joe", "--budget", "stages=3"]) == 0
    assert disk.armed(home) and disk.budget(home, "stages") == 3e9
    assert disk_cli.main(["disarm", "--home", str(home)]) == 0 and not disk.armed(home)


def test_plan_lists_apply_needs_delete_and_spares_what_became_protected(home, capsys):
    a, b = model(home, "a"), model(home, "b")
    assert disk_cli.main(["plan", "--home", str(home), "--kind", "scene_cache"]) == 0
    lst = next((home / "_disk").glob("2*.json"))
    assert disk_cli.main(["apply", str(lst)]) == 0 and (a / "scene_cache" / "aa.npz").exists()
    put(home / "approved.json", text=json.dumps({"approved": {"head/b": {"model": "b"}}}))
    assert disk_cli.main(["apply", str(lst), "--delete"]) == 0
    assert not (a / "scene_cache" / "aa.npz").exists() and (b / "scene_cache" / "aa.npz").exists()


def test_the_list_itself_protects_nothing(home):
    f = img(home, 7)
    disk.write_list(home, disk.plan(home, ["image_orphans"]))
    swept(home, "image_orphans")
    assert not f.exists()


def test_every_stage_writer_uses_the_policy():
    """A stage prefix in src that the policy doesn't know would grow for ever (_sr_ did)."""
    src = Path(disk.__file__).parent
    text = "".join(f.read_text() for f in src.glob("*.py"))
    for mark in disk.STAGES.values():
        assert f'd / "{mark}"' in text
    assert (src / "skin_read_frames.py").read_text().count('disk.wrote("stages"') == 1
    assert (src / "skin_look.py").read_text().count('disk.wrote("stages"') == 1


def test_no_library_code_makes_a_temp_folder_it_never_removes():
    """tempfile.mkdtemp has no owner: TemporaryDirectory, or disk_scratch.mkdtemp (goes with the process)."""
    src = Path(disk.__file__).parent
    bad = [f.name for f in src.glob("*.py") if "tempfile.mkdtemp(" in f.read_text().replace('tempfile.mkdtemp(prefix="review_", dir=', "")
           and f.name != "disk_scratch.py"]
    assert not bad, bad
