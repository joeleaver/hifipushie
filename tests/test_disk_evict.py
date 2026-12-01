"""Deleting (disk_evict), the lists and approvals (disk_lists), arming and the writers' call (disk.wrote)."""
import json
import os
from pathlib import Path

import pytest
from disk_helpers import AA, age, approved, arm, home, mk, model, put, stage, swept  # noqa: F401

from hifipushie import disk, disk_cli, disk_evict, disk_kinds, disk_lists, disk_protect, disk_refs


# ---- arming and the writers' call
def test_an_unarmed_home_reports_and_deletes_nothing(home):
    m, said = model(home, "a"), []
    disk.wrote("scene_cache", log=said.append)
    assert (m / "scene_cache" / AA).exists() and "not swept" not in said[0] and "armed" in said[0]
    with pytest.raises(disk_protect.Refused):
        disk.sweep(home)


def test_an_armed_home_is_swept_by_its_own_process(home, monkeypatch):
    a, b = model(home, "a"), model(home, "b", days=0)
    calls = []
    monkeypatch.setattr(disk.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    disk.wrote("scene_cache", log=lambda s: None)
    assert not calls
    arm(home)
    disk._CHECKED.clear()
    (home / "_disk" / "scene_cache.checked").unlink()
    disk.wrote("scene_cache", log=lambda s: None)
    assert (a / "scene_cache" / AA).exists() and disk_cli.main(calls[0][3:]) == 0
    assert not (a / "scene_cache" / AA).exists() and (b / "scene_cache" / AA).exists()
    assert list((home / "_disk").glob("2*.json"))  # (the list was written)


def test_a_background_sweep_that_failed_is_said_at_the_next_write(home):
    model(home, "a")
    said = []
    for text, n in (("Traceback\nOSError: no room\n", 1), (f"x\n{disk.DONE}\n", 0), ("", 1)):
        put(home / "_disk" / "sweep-scene_cache.log", 0, text)
        put(home / "_disk" / "scene_cache.checked", 0)
        disk._CHECKED.clear()
        said.clear()
        disk.wrote("scene_cache", log=said.append)
        assert len(said) == n and (not n or "last sweep" in said[0])


@pytest.mark.parametrize("text", ["[]", "{", '{"budgets": null}', '{"armed": true, "budgets": {"scene_cache": null}}', '"x"'])
def test_a_broken_policy_never_fails_the_write_and_never_sweeps(home, text):
    m, said = model(home, "a"), []
    put(home / "_disk" / "policy.json", 0, text)
    disk.wrote("scene_cache", log=said.append)
    assert "not swept" in said[0]
    with pytest.raises(disk_protect.Refused):
        disk.sweep(home)
    assert (m / "scene_cache" / AA).exists()


def test_the_sweep_command_refuses_an_unarmed_home(home):
    m = model(home, "a")
    assert disk_cli.main(["sweep", "--home", str(home)]) == 2 and (m / "scene_cache" / AA).exists()


def test_a_failing_sweep_never_fails_the_write(home):
    model(home, "a")
    arm(home)
    said = []

    def broken(h):
        raise RuntimeError("x")
    mp = pytest.MonkeyPatch()
    mp.setattr(disk.KINDS["scene_cache"], "entries", broken)
    try:
        disk.wrote("scene_cache", log=said.append)
    finally:
        mp.undo()
    assert "not swept" in said[0]


def test_arming_takes_an_approved_and_applied_list(home, capsys):
    model(home, "a")
    lst = str(disk_lists.write(home, disk.plan(home, ["scene_cache"])))
    go = ["arm", lst, "--by", "joe", "--budget", "stages=3"]
    assert disk_cli.main(go) == 2 and "not approved" in capsys.readouterr().err
    approved(lst)
    assert disk_cli.main(go) == 2 and "not been applied" in capsys.readouterr().err
    assert disk_cli.main(["apply", lst, "--delete"]) == 0
    assert disk_cli.main(["arm", lst, "--by", "agent-7"]) == 2 and not disk.armed(home)
    assert disk_cli.main(go) == 0
    assert disk.armed(home) and disk.budget(home, "stages") == 3e9
    assert disk_cli.main(["disarm", "--home", str(home)]) == 0 and not disk.armed(home)


def test_apply_takes_the_approval_of_exactly_that_list(home, capsys):
    m = model(home, "a")
    lst = disk_lists.write(home, disk.plan(home, ["scene_cache"]))
    arm(home)  # (arming is no approval of a list)
    for n, by in ((2, None), (2, "agent")):
        assert disk_cli.main(["approve", str(lst), *(["--by", by] if by else [])]) == n
        assert "an agent must not" in capsys.readouterr().err
    assert disk_cli.main(["apply", str(lst), "--delete"]) == 2 and "not approved" in capsys.readouterr().err
    approved(lst)
    text = lst.read_text()
    lst.write_text(text + " ")
    assert disk_cli.main(["apply", str(lst), "--delete"]) == 2 and (m / "scene_cache" / AA).exists()
    lst.write_text(text)
    assert disk_cli.main(["apply", str(lst), "--delete"]) == 0 and not (m / "scene_cache" / AA).exists()


def test_plan_lists_and_apply_needs_delete_and_spares_what_became_protected(home):
    a, b = model(home, "a"), model(home, "b")
    assert disk_cli.main(["plan", "--home", str(home), "--kind", "scene_cache"]) == 0
    lst = approved(next((home / "_disk").glob("2*.json")))
    assert disk_cli.main(["apply", str(lst)]) == 0 and (a / "scene_cache" / AA).exists()
    put(home / "approved.json", text=json.dumps({"approved": {"head/b": {"model": "b"}}}))
    assert disk_cli.main(["apply", str(lst), "--delete"]) == 0
    assert not (a / "scene_cache" / AA).exists() and (b / "scene_cache" / AA).exists()


def test_a_copy_of_an_armed_home_is_not_armed_and_its_approvals_are_void(home):
    import shutil
    m = model(home, "a")
    lst = approved(disk_lists.write(home, disk.plan(home, ["scene_cache"])))
    arm(home)
    shutil.copytree(home, home.parent / "ws2", symlinks=True)
    copy = home.parent / "ws2"
    assert disk.armed(home) and not disk.armed(copy)
    shutil.rmtree(home)
    copy.rename(home)  # (the same path, another folder)
    assert not disk.armed(home) and disk_cli.main(["apply", str(lst), "--delete"]) == 2
    assert (m / "scene_cache" / AA).exists()


def test_the_list_itself_protects_nothing(home):
    f = mk(home, 7)
    disk_lists.write(home, disk.plan(home, ["image_maps"]))
    swept(home, "image_maps")
    assert not f.exists()


# ---- between the look and the deletion
def during(monkeypatch, act):
    """act() once, when the entries are moved aside and the second survey is about to run."""
    real, n = disk_refs.survey, []

    def survey(h, *a, **kw):
        n.append(1)
        if len(n) == 2:
            act()
        return real(h, *a, **kw)
    monkeypatch.setattr(disk_refs, "survey", survey)


@pytest.mark.parametrize("how", ["spec", "approved", "link", "unreadable"])
def test_what_becomes_protected_while_it_sweeps_is_put_back(home, tmp_path, monkeypatch, how):
    f = mk(home, 7) if how != "approved" else model(home, "a") / "scene_cache" / AA

    def act():
        assert not f.exists()
        if how == "spec":
            put(home / "m" / "spec.json", text=f.stem)
        elif how == "approved":
            put(home / "approved.json", text=json.dumps({"approved": {"x": {"model": "a"}}}))
        elif how == "link":
            (tmp_path / "repo" / "ln").symlink_to(f)
        else:
            put(home / "approved.json", text="{")
    during(monkeypatch, act)
    if how == "unreadable":
        with pytest.raises(disk_protect.Refused):
            swept(home)
    else:
        swept(home)
    assert f.exists() and not list((home / "_disk").glob("trash-*"))


def test_what_was_made_again_meanwhile_is_never_replaced(home, tmp_path, monkeypatch):
    f = mk(home, 7)

    def act():
        put(f, 0, "new")
        put(home / "m" / "spec.json", text=f.stem)
    during(monkeypatch, act)
    swept(home, "image_maps")
    assert f.read_text() == "new" and [x.read_text() for x in (home / "_disk").glob(f"trash-*/_images/{f.name}")] == ["x" * 100]


@pytest.mark.parametrize("what", ["folder", "file", "locked"])
def test_one_in_use_since_it_was_listed_is_not_taken(home, what):
    m = model(home, "a")
    e = disk_kinds.scene_caches(home)[0]
    if what == "folder":
        disk.touch(m / "scene_cache")
    elif what == "file":
        put(m / "scene_cache" / AA, 1)
        age(m / "scene_cache", 60)
        os.utime(m / "scene_cache", ns=(0, e.stamp[e.path][1]))
    t = disk_evict.Trash(home)
    if what == "locked":
        with disk.using("a"):
            assert not t.take(e)
    else:
        assert not t.take(e)
    t.close()
    assert (m / "scene_cache" / AA).exists() and (m / "scene_cache" / "used.json").exists()


def test_the_scene_writers_hold_the_lock():
    from hifipushie import scene_objects, scene_sync
    assert scene_objects.objects.__wrapped__ and scene_sync.sync.__wrapped__


@pytest.mark.parametrize("commit", [False, True])
def test_a_sweep_killed_midway_is_undone_or_finished_by_the_next(home, commit):
    d = stage(home, "_sr_x")
    t = disk_evict.Trash(home)
    e = disk_kinds.stages(home)[0]
    assert t.take(e) and not (d / "scene.blend").exists() and (d / "spec.json").exists()
    if commit:
        (t.dir / disk_evict.COMMIT).write_text("\n".join(str(to) for _, fs in t.moved for _, to in fs))
    else:
        (t.dir / f"{disk_evict.COMMIT}.tmp").write_text("half")
    disk_evict.recover(home)
    back = [(d / n).exists() for n in ("scene.blend", "sr_stage.key", f"scene_cache/{AA}")]
    assert back == [not commit] * 3 and not list((home / "_disk").glob("trash-*"))


def test_the_mark_goes_first_and_comes_back_last(home, monkeypatch):
    stage(home, "_sr_x")
    order, real = [], os.rename
    monkeypatch.setattr(disk_evict.os, "rename", lambda a, b: (order.append(Path(a).name), real(a, b)))
    t = disk_evict.Trash(home)
    t.take(disk_kinds.stages(home)[0])
    assert order[0] == "sr_stage.key"
    back, put_ = [], disk_evict.restore
    monkeypatch.setattr(disk_evict, "restore", lambda f, to: (back.append(f.name), put_(f, to))[1])
    t.close()
    assert back[-1] == "sr_stage.key" and (home / "_sr_x" / "sr_stage.key").exists()


def test_no_room_for_the_commit_puts_everything_back(home, monkeypatch):
    m = model(home, "a")

    def full(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(disk_evict.os, "fsync", full)
    with pytest.raises(OSError):
        swept(home, "scene_cache")
    assert (m / "scene_cache" / AA).exists() and not list((home / "_disk").glob("trash-*"))
