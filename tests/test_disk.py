"""The disk policy (disk.py, disk_kinds, disk_protect): budgets over the whole home, least recently used first, and above all
that what is protected survives. Every test works in its own temp home and its own roots (disk_helpers)."""
import json
import re
import subprocess
from pathlib import Path

import pytest
from disk_helpers import AA, age, approved, home, mk, model, put, stage, swept  # noqa: F401

from hifipushie import disk, disk_kinds, disk_lists, disk_protect, store, terrain_cache


# ---- budgets
def test_a_scratch_model_never_opened_again_is_evicted_whole_home_oldest_first(home, monkeypatch):
    old, mid, new = model(home, "a", 60), model(home, "b", 50), model(home, "c", 40)
    monkeypatch.setattr(disk.KINDS["scene_cache"], "budget_gb", sum(disk_kinds.scene_caches(home)[i].bytes for i in (1, 2)) / 1e9 + 2e-8)
    swept(home, "scene_cache")
    assert not (old / "scene_cache" / AA).exists()
    assert (mid / "scene_cache" / AA).exists() and (new / "scene_cache" / AA).exists()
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
    age(d / "scene.blend", 50)
    age(d / "skin_look.key", 45)  # (a cache hit after the save touches the mark)
    age(d, 45)
    swept(home, "stages")
    assert (d / "scene.blend").exists() and (d / "scene_cache" / AA).exists()


def test_a_stage_from_before_the_record_stays(home):
    d = stage(home, "_skin_x_head")
    (d / disk_kinds.SYNCED).unlink()
    age(d, 60)
    swept(home, "stages")
    assert (d / "scene.blend").exists()


def test_a_sync_into_a_hand_edited_scene_does_not_make_it_the_writers(home):
    d = home / "_sr_x"
    d.mkdir()
    assert disk.stage_clean(d) and not disk.stage_clean(d, live=True)
    put(d / "scene.blend", 60)
    assert not disk.stage_clean(d)
    disk.stage_synced(d, True)
    assert disk.stage_clean(d)
    put(d / "scene.blend", 50)  # (by hand)
    clean = disk.stage_clean(d)
    disk.stage_synced(d, clean)
    assert not clean and not (d / disk_kinds.SYNCED).exists()


def test_only_what_the_writers_make_goes_from_a_stage_or_a_scene_cache(home):
    d, m = stage(home, "_sr_x"), model(home, "a")
    keep = [put(d / "sr_exposure.json"), put(d / "look.png"), put(d / "scene.blend1"), put(d / "hair_body_0123456789abcdef.npz"),
            put(m / "scene_cache" / "lashes_0123456789abcdef_atlas.png"), put(m / "scene_cache" / "mine.npz")]
    go = [put(m / "scene_cache" / n) for n in ("0123456789abcdef_in_0123456789ab.npz", "lashes_0123456789.npz", "rt/body.npz",
                                               "0123456789abcdef:0123456789ab_masks_0123456789ab.npz")]
    for x in (d, m / "scene_cache", m / "scene_cache" / "rt"):
        age(x, 60)
    swept(home)
    assert all(f.exists() for f in keep) and not any(f.exists() for f in go) and not (d / "scene.blend").exists()


def test_every_file_the_scene_writers_name_is_known():
    """The whitelist follows the writers: each f-string they write in the cache matches a pattern here."""
    src = Path(disk.__file__).parent
    names = [n for f in ("scene_objects", "scene_inputs") for n in re.findall(r'cache / f?"([^"]+)"', (src / f"{f}.py").read_text())]
    names += re.findall(r'cache_dir / f"([^"]+)"', (src / "lashes.py").read_text())
    assert len(names) >= 8
    for n in set(names) - {"rt"}:
        eg = re.sub(r"\{[^{}]*\}", "0123456789ab", re.sub(r"\{key\(.*\)\}", "{}", n))
        assert disk_kinds.SCENE_FILE.fullmatch(eg), n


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
    assert (d / "scene_cache" / AA).exists()
    keep = put(d / "hair_scalp_0123456789abcdef.npz")
    disk.apply_list(approved(disk_lists.write(home, disk.plan(home, ["retired_stages"]))))
    assert keep.exists()
    assert not (d / "scene_cache" / AA).exists() and (d / "scene.blend").exists()


@pytest.mark.parametrize("how", ["approved", "note"])
def test_a_retired_stage_that_is_approved_or_named_stays(home, tmp_path, how):
    d, go = model(home, "_g3_tp_k19"), model(home, "_g3_other")
    if how == "approved":
        put(tmp_path / "repo" / "workspace" / "approved.json", text=json.dumps({"approved": {"x": {"model": "tp_k19"}}}))
    else:
        put(tmp_path / "repo" / "docs" / "n.md", text="see workspace/_g3_tp_k19.")
    disk.apply_list(approved(disk_lists.write(home, disk.plan(home, ["retired_stages"]))))
    assert (d / "scene_cache" / AA).exists() and not (go / "scene_cache" / AA).exists()


@pytest.mark.parametrize("where", ["log", "note", "key", "newline", "hyphen"])
def test_what_was_approved_before_or_is_only_spoken_of_stays(home, tmp_path, where):
    d, s, go = model(home, "_g3_tp_k19"), model(home, "tp_k19"), model(home, "_g3_other")
    now = {"model": "tp_k20", "note": {"note": "chin -2 mm; replaces tp_k19.", "newline": "replaces:\ntp_k19\t(old)",
                                       "hyphen": "a tp_k19-based head"}.get(where, "")}
    doc = {"approved": {"head/x": now}, "log": [{"op": "add", "model": "tp_k19"}] if where == "log" else []}
    if where == "key":
        doc["approved"]["tp_k19"] = {}
    put(tmp_path / "repo" / "workspace" / "approved.json", text=json.dumps(doc))
    disk.apply_list(approved(disk_lists.write(home, disk.plan(home, ["retired_stages"]))))
    assert (d / "scene_cache" / AA).exists() and not (go / "scene_cache" / AA).exists()
    swept(home)
    assert (s / "scene_cache" / AA).exists()


def test_a_word_of_an_approved_path_protects_no_folder_of_that_name(home):
    put(home / "approved.json", text=json.dumps({"approved": {"x": {"model": "ok", "sheet": "workspace/_images/a.png, scene_cache"}}}))
    go = model(home, "other")
    p = put(home / "_images" / "mk_base_0123456789abcdef.png")
    swept(home, "image_maps")
    swept(home)
    assert not p.exists() and not (go / "scene_cache" / AA).exists()


def test_maps_go_with_their_sidecar(home):
    p = put(home / "_images" / "mk_base_0123456789abcdef.png")
    j = put(home / "_images" / "mk_base_0123456789abcdef.json", text="{}")
    other = put(home / "_images" / "skin_pores_16.png")
    swept(home, "image_maps")
    assert not p.exists() and not j.exists() and other.exists()


def test_a_map_a_saved_scene_loads_stays_the_rest_is_freed(home):
    named, free, left = mk(home, 1), mk(home, 2), put(home / "_images" / "mk_base_0000000000000003.77.tmp.png")
    put(home / "keep" / "scene.blend", text="//../_images/mk_base_0000000000000001.png")
    swept(home, "image_maps")
    assert named.exists() and not free.exists() and not left.exists()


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
    assert not (job / "in.npz").exists() and sim.exists() and fine.exists()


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
def test_a_map_anything_names_stays(home, tmp_path, where):
    f, loose = mk(home, 0x1234), mk(home, 0x5678)
    at = {"spec": home / "m" / "spec.json", "history": home / "m" / "history" / "0003.json",
          "data": tmp_path / "data" / "run" / "ws" / "m" / "spec.json", "docs": tmp_path / "repo" / "docs" / "x.md"}[where]
    put(at, text=json.dumps({"image": {"id": f.stem}, "t": "a\nb"}))
    swept(home, "image_maps")
    assert f.exists() and not loose.exists()


@pytest.mark.parametrize("text", ['"images_%s"', r'"\n%s"', "ws/_images/%s.png", "t_%s"])
def test_a_name_inside_other_text_still_counts(home, text):
    f = mk(home, 0xABC)
    put(home / "m" / "spec.json", text=text % f.stem)
    swept(home, "image_maps")
    assert f.exists()


def test_content_id_images_are_never_deleted(home):
    f = put(home / "_images" / "0000000000001234.png")
    swept(home)
    sw = disk.plan(home, ["image_ids"])[0]
    assert sw.total and not sw.go and "report only" in str(sw.kept)
    with pytest.raises(disk_protect.Refused):
        disk.sweep(home, ["image_ids"])
    sw.go = disk_kinds.image_ids(home)
    lst = approved(disk_lists.write(home, [sw]))
    with pytest.raises(disk_protect.Refused):
        disk.apply_list(lst)
    assert f.exists()


def test_a_scene_cache_file_a_saved_scene_loads_stays(home):
    m, n = model(home, "a"), model(home, "b")
    put(n / "scene.blend").write_bytes(b"BLENDER" + b"\0" * 99 + f"//../a/scene_cache/{AA}".encode() + b"\0")
    swept(home, "scene_cache")
    assert (m / "scene_cache" / AA).exists() and not (m / "scene_cache" / "used.json").exists()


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
    (tmp_path / "repo" / "ln").symlink_to(m / "scene_cache" / AA)
    swept(home, "scene_cache")
    assert (m / "scene_cache" / "used.json").exists()


def test_a_home_whose_cache_is_a_link_never_deletes_through_it(home, tmp_path):
    real = put(tmp_path / "other" / "_images" / "mk_base_0123456789abcdef.png")
    (home / "_images").symlink_to(real.parent)
    real2 = put(tmp_path / "other" / "m" / "scene_cache" / AA)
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
    assert all((d / "scene_cache" / AA).exists() for d in keep)
    assert not (go / "scene_cache" / AA).exists()


def test_an_unreadable_approved_json_deletes_nothing(home):
    m = model(home, "a")
    put(home / "approved.json", text="{")
    with pytest.raises(disk_protect.Refused):
        swept(home)
    assert (m / "scene_cache" / AA).exists()


@pytest.mark.parametrize("what", ["data", "empty", "approved", "checkout", "main"])
def test_a_missing_root_or_approved_json_refuses(home, tmp_path, monkeypatch, what):
    import shutil
    m = model(home, "a")
    lst = approved(disk_lists.write(home, disk.plan(home)))
    if what == "data":
        shutil.rmtree(tmp_path / "data")
    elif what == "empty":
        (tmp_path / "data" / "refs").rmdir()
    elif what == "approved":
        (tmp_path / "repo" / "workspace" / "approved.json").unlink()
    elif what == "checkout":
        monkeypatch.setattr(disk_protect, "checkouts", lambda: [tmp_path / "repo", tmp_path / "gone"])
    else:
        (tmp_path / "repo" / "workspace" / "approved.json").write_text("{}")
    for go in (lambda: swept(home), lambda: disk.apply_list(lst)):
        with pytest.raises(disk_protect.Refused):
            go()
    assert (m / "scene_cache" / AA).exists()


def test_open_and_recently_used_stay(home):
    a, b, c = model(home, "a"), model(home, "b", days=0.5), model(home, "c")
    with open(a / "scene_cache" / AA):
        p = subprocess.Popen(["sleep", "30"], cwd=c / "scene_cache")
        try:
            swept(home, "scene_cache")
        finally:
            p.kill()
            p.wait()
    assert all((d / "scene_cache" / AA).exists() for d in (a, b, c))


def test_one_used_after_it_was_listed_stays(home):
    m = model(home, "a")
    f = approved(disk_lists.write(home, disk.plan(home, ["scene_cache"])))
    disk.touch(m / "scene_cache")
    assert disk.apply_list(f) == 0 and (m / "scene_cache" / AA).exists()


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
    assert not (m / "scene_cache" / AA).exists()


# ---- the writers
def test_the_skin_stages_keep_mains_bound_unarmed(home, monkeypatch):
    """Merging must not make it worse: store.prune_stages, called by look_skin whatever the policy is."""
    old, new = stage(home, "_skin_a_head", 5), stage(home, "_skin_b_head", 4)
    sr = stage(home, "_sr_c", 5)
    assert store.prune_stages("_skin_", "skin_look.key", keep="_skin_b_head", budget_gb=0) == ["_skin_a_head"]
    assert not old.exists() and new.exists() and sr.exists()
    assert (Path(disk.__file__).parent / "skin_look.py").read_text().count(
        '    store.prune_stages("_skin_", "skin_look.key", keep=sn)\n') == 1


def test_a_hit_on_what_just_went_is_a_miss(home):
    assert not disk.touch(home / "none") and disk.touch(put(home / "x"))


def test_every_image_map_writer_tells_the_policy():
    src = Path(disk.__file__).parent
    for f, n in (("skin_marks_map", 2), ("skin_marks_pores", 1), ("skin_marks_beard", 1), ("skin_marks_freckles", 1), ("skin_folds_map", 1)):
        assert (src / f"{f}.py").read_text().count('disk.wrote("image_maps")') == n, f
    for f, kind, n in (("hair_strands_eval", "hair_strands", 2), ("likeness_detect", "face_reads", 1), ("faceparse", "face_reads", 1),
                       ("facenormals", "face_reads", 1), ("surfaceread", "face_reads", 1)):
        t = (src / f"{f}.py").read_text()
        assert t.count(f'disk.wrote("{kind}")') == n and "disk.touch(" in t, f


def test_the_face_and_strand_caches_are_bounded_and_weights_are_not(home):
    c = home / "_cache"
    go = [put(c / "hair_strands" / "groom_0123456789_0123456789ab.npz"), put(c / "likeness" / "mp2_01234567890123456789.json"),
          put(c / "faceparse" / "bisenet_01234567890123456789.npz"), put(c / "facenormals" / "sapiens03_01234567890123456789.npz")]
    keep = [put(c / "facenormals" / "net.pt2"), put(c / "likeness" / "mine.json"), put(c / "denselm" / "0123456789_01234567.npy")]
    swept(home)
    assert not any(f.exists() for f in go) and all(f.exists() for f in keep)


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
