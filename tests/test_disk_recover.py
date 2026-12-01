"""What a sweep moved aside always comes back unless it was decided (disk_evict.recover, disk.recover), nothing is put
back under a writer, and nothing is done on an empty list or an unchecked name."""
import json
import os
import time

import pytest
from disk_helpers import AA, arm, home, mk, model, put, stage, swept  # noqa: F401

from hifipushie import disk, disk_cli, disk_evict, disk_kinds, disk_lists, disk_protect, disk_refs
from test_disk_evict import during


def killed(home, name="a", commit=()):
    """A sweep killed with the model's scene_cache in the trash (and those files named in COMMIT)."""
    m = model(home, name)
    t = disk_evict.Trash(home)
    assert t.take(next(e for e in disk_kinds.scene_caches(home) if e.path.parent == m))
    if commit:
        (t.dir / disk_evict.COMMIT).write_text("\n".join(str(to) for _, fs in t.moved for f, to in fs if f.name in commit))
    return m, t.dir


def write(home):
    said = []
    disk._CHECKED.clear()
    disk.wrote("hair_strands", log=said.append)
    return said


def test_the_next_write_puts_it_back_unarmed(home):
    m, trash = killed(home)
    said = write(home)
    assert (m / "scene_cache" / AA).exists() and not trash.exists() and "undone" in said[0]


def test_bin_disk_recover_needs_no_arming(home):
    m, trash = killed(home)
    assert disk_cli.main(["recover", "--home", str(home)]) == 0
    assert (m / "scene_cache" / AA).exists() and not trash.exists()


@pytest.mark.parametrize("how", ["unarmed", "armed", "disarmed", "copy", "broken policy"])
def test_what_was_decided_goes_only_in_a_home_still_armed(home, how):
    m, trash = killed(home, commit=[AA])
    if how in ("armed", "disarmed"):
        arm(home)
    if how == "disarmed":
        disk.set_policy(home, False, None, {})
    if how == "broken policy":
        put(home / "_disk" / "policy.json", text="{")
    if how == "copy":
        arm(home)
        p = json.loads((home / "_disk" / "policy.json").read_text())
        p["home"]["ino"] += 1
        (home / "_disk" / "policy.json").write_text(json.dumps(p))
    said = write(home)
    assert (m / "scene_cache" / "used.json").exists()  # (not named in COMMIT: back, whatever else)
    assert not (m / "scene_cache" / AA).exists()
    waits = trash / "a" / "scene_cache" / AA
    assert waits.exists() is (how != "armed")
    assert how == "armed" or any("not armed" in s for s in said)


def test_a_live_sweep_is_left_alone(home):
    m, trash = killed(home)
    with disk._lock(home):
        said = write(home)
        assert disk.recover(home) is None
    assert (trash / "a" / "scene_cache" / AA).exists() and not said


def test_recover_waits_for_the_models_writer(home):
    m, trash = killed(home)
    with disk.using("a"):
        said = write(home)
        assert not (m / "scene_cache" / AA).exists() and any(AA in s and "could not be put back" in s for s in said)
    write(home)
    assert (m / "scene_cache" / AA).exists() and not trash.exists()


def test_one_models_writer_does_not_keep_anothers_away(home):
    a, trash = killed(home)
    b, _ = killed(home, "b")
    with disk.using("a"):
        write(home)
    assert (b / "scene_cache" / AA).exists() and not (a / "scene_cache" / AA).exists() and trash.exists()


@pytest.mark.parametrize("error", [OSError, RuntimeError, disk_protect.Refused])
def test_a_failing_recover_never_fails_the_write(home, monkeypatch, error):
    killed(home)

    def broken(*a, **kw):
        raise error("x")
    monkeypatch.setattr(disk_evict, "recover", broken)
    assert "x" in write(home)[0]


def test_put_back_waits_for_the_models_writer_and_says_so(home, tmp_path, monkeypatch):
    f = model(home, "a") / "scene_cache" / AA
    said, held = [], []

    def act():
        put(home / "approved.json", text=json.dumps({"approved": {"x": {"model": "a"}}}))
        held.append(disk.using("a"))
        held[0].__enter__()
    during(monkeypatch, act)
    arm(home)
    disk.sweep(home, ["scene_cache"], log=said.append)
    assert not f.exists() and list((home / "_disk").glob(f"trash-*/a/scene_cache/{AA}"))
    assert any(AA in s and "could not be put back" in s for s in said) and not any(" stays: " in s for s in said)
    held[0].__exit__(None, None, None)
    write(home)
    assert f.exists() and not list((home / "_disk").glob("trash-*"))


def test_a_stranded_file_outlives_the_commit_of_the_others(home, monkeypatch):
    f, g = mk(home, 1), mk(home, 2)
    real = disk_evict.restore
    during(monkeypatch, lambda: put(home / "m" / "spec.json", text=f.stem))
    monkeypatch.setattr(disk_evict, "restore", lambda a, b: False)
    said = []
    arm(home)
    disk.sweep(home, ["image_maps"], log=said.append)
    assert any(f.name in s and "could not be put back" in s for s in said) and not any(" stays: " in s for s in said)
    assert not g.exists()
    monkeypatch.setattr(disk_evict, "restore", real)
    write(home)
    assert f.exists() and not g.exists() and not list((home / "_disk").glob("trash-*"))


def test_nothing_goes_back_through_a_folder_that_became_a_link(home, tmp_path):
    m, trash = killed(home)
    other = tmp_path / "data" / "other"
    other.mkdir()
    os.rename(m / "scene_cache", m / "was")
    (m / "scene_cache").symlink_to(other)
    write(home)
    assert not list(other.iterdir()) and (trash / "a" / "scene_cache" / AA).exists()


# ---- how long files lie in the trash
def test_looking_again_past_its_time_puts_everything_back(home, monkeypatch):
    f = mk(home, 1)
    monkeypatch.setattr(disk_evict, "RECHECK_S", -1.0, raising=False)
    with pytest.raises(disk_protect.Refused, match="too long"):
        swept(home, "image_maps")
    assert f.exists() and not list((home / "_disk").glob("trash-*"))


def test_a_big_file_new_at_the_second_look_cannot_hold_it(home, tmp_path, monkeypatch):
    f = mk(home, 1)
    monkeypatch.setattr(disk_evict, "RECHECK_S", 1.5, raising=False)
    during(monkeypatch, lambda: put(tmp_path / "data" / "big").write_bytes(b"mk_" * (1 << 22)))
    t = time.monotonic()
    with pytest.raises(disk_protect.Refused, match="big"):
        swept(home, "image_maps")
    assert f.exists() and time.monotonic() - t < 12 and not list((home / "_disk").glob("trash-*"))


def test_the_second_look_reads_only_what_changed(home, tmp_path, monkeypatch):  # (there is no _cache to keep an index in)
    f = mk(home, 1)
    put(tmp_path / "data" / "big.md", text="x")
    real, n = disk_refs.scan, []
    monkeypatch.setattr(disk_refs, "scan", lambda fh, *a: (n.append(fh.name), real(fh, *a))[1])
    swept(home, "image_maps")
    assert not f.exists() and n.count(str(tmp_path / "data" / "big.md")) == 1


def test_a_slow_first_look_is_brought_up_to_date_before_anything_is_moved(home, monkeypatch):
    f = mk(home, 1)
    monkeypatch.setattr(disk_evict, "RELOOK_S", -1.0, raising=False)
    there, real = [], disk_refs.survey
    monkeypatch.setattr(disk_refs, "survey", lambda *a, **kw: (there.append(f.exists()), real(*a, **kw))[1])
    swept(home, "image_maps")
    assert there == [True, True, False] and not f.exists()


def test_a_background_sweep_is_bounded_and_this_process_is_not(home, monkeypatch):
    import resource
    model(home, "a")
    arm(home)
    ran = []
    monkeypatch.setattr(disk.subprocess, "Popen", lambda cmd, **kw: ran.append((cmd, kw)))
    disk.wrote("scene_cache", log=lambda s: None)
    (cmd, kw), was = ran[0], resource.getrlimit(resource.RLIMIT_AS)
    assert kw["env"][disk.BOUNDED] and disk.BOUNDED not in os.environ
    code = ("import os, resource\nfrom hifipushie import disk, disk_cli\n"
            "disk.sweep = lambda *a, **kw: print(os.nice(0), resource.getrlimit(resource.RLIMIT_AS)[0])\n"
            f"disk_cli.main({cmd[3:]!r})")
    import subprocess
    import sys
    monkeypatch.undo()
    out = subprocess.run([sys.executable, "-c", code], env=kw["env"], capture_output=True, text=True).stdout.split()
    assert out[0] == "19" and 0 < int(out[1]) <= 8 << 30 and resource.getrlimit(resource.RLIMIT_AS) == was


# ---- empty lists, unchecked names
def test_an_empty_list_is_not_written(home):
    assert disk_cli.main(["plan", "--home", str(home), "--kind", "scene_cache"]) == 2
    with pytest.raises(disk_protect.Refused):
        disk_lists.write(home, disk.plan(home, ["scene_cache"]))
    assert not list((home / "_disk").glob("2*.json"))


@pytest.mark.parametrize("what", ["approve", "apply", "arm"])
@pytest.mark.parametrize("kinds", [[], [{"kind": "scene_cache", "total": 0, "budget": 1, "kept": {}, "entries": []}]])
def test_an_empty_list_is_good_for_nothing(home, what, kinds):
    f = home / "_disk" / "20260101-000000-1.json"
    put(f, text=json.dumps({"home": disk_lists.identity(home), "made": 0, "kinds": kinds}))
    if what != "approve":  # (one approved and applied before this was refused)
        import hashlib
        put(home / "_disk" / "approvals.json", text=json.dumps({"home": disk_lists.identity(home), "lists": {
            hashlib.sha256(f.read_bytes()).hexdigest(): {"by": "joe", "applied": "then"}}}))
    args = {"approve": ["--by", "joe"], "apply": ["--delete"], "arm": ["--by", "joe"]}[what]
    assert disk_cli.main([what, str(f), *args]) == 2 and not disk.armed(home)


@pytest.mark.parametrize("name", ["../../keep/evil", "..", ".", "", "a/b", "/tmp/x", "a b"])
def test_a_name_that_is_no_models_makes_nothing(home, name):
    before = sorted(home.parent.rglob("*"))
    with pytest.raises(ValueError):
        with disk.using(name):
            pass
    assert sorted(home.parent.rglob("*")) == before


def test_a_missing_home_is_not_made(home, monkeypatch):
    from hifipushie import store
    monkeypatch.setattr(store, "HOME", home.parent / "no")
    with disk.using("a"):
        pass
    assert not (home.parent / "no").exists()


def test_a_model_is_locked_as_before(home):
    d = stage(home, "_sr_x")
    with disk.using("_sr_x"):
        assert not disk_evict.Trash(home).take(disk_kinds.stages(home)[0])
    assert (d / "scene.blend").exists() and (home / "_disk" / "locks" / "_sr_x").exists()
