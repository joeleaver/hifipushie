"""Killed at any line, a sweep (disk_evict) and a sweep of scratch folders (disk_scratch) leave what the next one finishes
or puts back; a mark never comes back beside what it doesn't vouch for; an apply is finished by its own list only."""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from disk_helpers import AA, approved, arm, home, mk, model, stage  # noqa: F401
from test_disk_recover import write

from hifipushie import disk, disk_cli, disk_evict, disk_kinds, disk_lists, disk_scratch

SRC = Path(disk_scratch.__file__).parent
TESTS = Path(__file__).parent


def program(*args):
    """tests/disk_kill.py, with the package that is being tested."""
    return subprocess.run([sys.executable, str(TESTS / "disk_kill.py"), *map(str, args)], text=True, capture_output=True,
                          env={**os.environ, "PYTHONPATH": f"{SRC.parent}:{SRC}", "PYTHONDONTWRITEBYTECODE": "1"})


def fine(*args):
    p = program(*args)
    assert p.returncode == 0, p.stderr[-1500:]


@pytest.mark.parametrize("then", ["unused", "used", "new"])
def test_a_scratch_sweep_killed_at_any_line(tmp_path, then):
    fine("scratch", tmp_path, then)


@pytest.mark.parametrize("kind, at, then", [
    *(("_skin_x", at, then) for at in ("take", "back", "recover") for then in ("again", "replaced", "in place")),
    *(("job", at, then) for at in ("take", "recover") for then in ("again", "replaced")), ("_sr_x", "recover", "replaced")])
def test_an_entry_with_a_mark_killed_at_any_line(tmp_path, kind, at, then):
    fine("marks", tmp_path, kind, at, then)


# ---- partial restores, without a kill
def in_trash(home, name="_skin_x"):
    d = stage(home, name)
    e = disk_kinds.stages(home)[0]
    t = disk_evict.Trash(home)
    assert t.take(e)
    return d, d / disk_kinds.STAGES[name[:-1]], t


def test_the_mark_waits_and_is_reported_while_its_scene_cannot_come_back(home):
    d, mark, t = in_trash(home)
    (d / "scene.blend").write_text("new")
    said = write(home)
    assert not mark.exists() and any(str(t.at(mark)) in s and "could not be put back" in s for s in said)
    assert (d / "scene_cache" / AA).exists()
    (d / "scene.blend").unlink()
    write(home)
    assert mark.exists() and (d / "scene.blend").read_text() == "x" * 100 and not t.dir.exists()


def test_what_came_back_in_an_earlier_run_must_be_as_it_was(home):
    d, mark, t = in_trash(home)
    (d / "scene.blend").write_text("new")
    write(home)  # (all but the scene is back)
    used = d / "scene_cache" / "used.json"
    used.write_text("[]")
    (d / "scene.blend").unlink()
    write(home)
    assert (d / "scene.blend").exists() and not mark.exists() and t.at(mark).exists()


def test_a_named_file_that_stayed_is_vouched_for_too(home):
    d = stage(home, "_skin_x")
    e = disk_kinds.stages(home)[0].without({"scene.blend"})
    t = disk_evict.Trash(home)
    assert d / "scene.blend" not in e.files and t.take(e) and (d / "scene.blend").exists()
    (d / "scene.blend").write_text("new")
    write(home)
    assert not (d / "skin_look.key").exists() and (d / "scene_cache" / AA).exists()


def test_put_back_in_the_sweep_itself_keeps_the_mark_too(home):
    d, mark, t = in_trash(home)
    (d / "scene.blend").write_text("new")
    t.close()
    assert not mark.exists() and {t.at(mark), t.at(d / "scene.blend")} == set(t.left)


def test_a_mark_whose_entry_nothing_lists_stays_in_the_trash(home):
    d, mark, t = in_trash(home)
    for f in t.dir.iterdir():
        if f.is_file():
            f.unlink()
    said = write(home)
    assert (d / "scene.blend").exists() and not mark.exists() and t.at(mark).exists() and any(mark.name in s for s in said)


def test_one_entrys_stranded_file_keeps_no_other_entrys_mark(home):
    d, mark, t = in_trash(home)
    o = stage(home, "_sr_x")
    assert t.take(next(e for e in disk_kinds.stages(home) if e.path == o))
    (d / "scene.blend").write_text("new")
    write(home)
    assert not mark.exists() and (o / "sr_stage.key").exists() and (o / "scene.blend").exists()


def test_a_list_cut_short_is_of_an_entry_that_was_not_moved(home):
    d, mark, t = in_trash(home)
    o = stage(home, "_sr_x")
    with open(t.dir / "ENTRIES.jsonl", "a") as f:
        f.write('\n{"half')
    assert t.take(next(e for e in disk_kinds.stages(home) if e.path == o))
    write(home)
    assert mark.exists() and (o / "sr_stage.key").exists() and not t.dir.exists()


# ---- between the link and the unlink
def test_one_that_is_back_already_leaves_the_trash(home, monkeypatch):
    f = mk(home, 1)
    t = disk_evict.Trash(home)
    assert t.take(disk_kinds.image_maps(home)[0])
    real = Path.unlink
    with monkeypatch.context() as m:
        def unlink(self, *a, **kw):
            if self == t.at(f):
                raise OSError(5, "Input/output error")
            return real(self, *a, **kw)
        m.setattr(Path, "unlink", unlink)
        disk_evict.recover(home, finish=False)
    assert f.exists() and t.at(f).exists() and os.path.samefile(f, t.at(f))
    write(home)
    assert f.read_text() == "x" * 100 and not t.dir.exists()


# ---- an apply killed after its COMMIT
def killed_apply(home, lst, nth):
    p = program("apply", home, lst, nth)
    assert p.returncode == -signal.SIGKILL, p.stderr[-1500:]


def waiting(home):
    return [f for f in (home / "_disk").glob("trash-*/**/*") if f.is_file() and f.parent.name == "scene_cache"]


@pytest.mark.parametrize("nth", [0, 1])
def test_an_unarmed_homes_killed_apply_is_finished_by_its_own_list_only(home, nth):
    a = model(home, "a")
    lst = approved(disk_lists.write(home, disk.plan(home, ["scene_cache"])))
    b = model(home, "b")
    other = approved(disk_lists.write(home, disk.plan(home, ["scene_cache"])))
    killed_apply(home, lst, nth)
    n = 2 - nth
    assert len(waiting(home)) == n and not any(disk_cli.main(["recover", "--home", str(home)]) for _ in range(2))
    said = write(home)
    assert any("not armed" in s for s in said) and len(waiting(home)) == n
    assert disk_cli.main(["apply", str(other), "--delete"]) == 0  # (another approved list, though it names them too)
    assert not (b / "scene_cache" / AA).exists() and len(waiting(home)) == n
    text = lst.read_text()
    lst.write_text(text + " ")
    assert disk_cli.main(["apply", str(lst), "--delete"]) == 2 and len(waiting(home)) == n
    lst.write_text(text)
    assert disk_cli.main(["apply", str(lst)]) == 0 and len(waiting(home)) == n
    assert disk_cli.main(["apply", str(lst), "--delete"]) == 0
    assert not list((home / "_disk").glob("trash-*")) and not (a / "scene_cache" / AA).exists()
    assert disk_lists.needs_applied(lst) and not disk.armed(home)


@pytest.mark.parametrize("revoked", [False, True])
def test_a_commit_without_its_lists_hash_or_approval_keeps(home, revoked):
    model(home, "a")
    lst = approved(disk_lists.write(home, disk.plan(home, ["scene_cache"])))
    killed_apply(home, lst, 0)
    commit = next((home / "_disk").glob("trash-*/COMMIT"))
    if revoked:
        (home / "_disk" / "approvals.json").unlink()
    else:
        commit.write_text("\n".join(ln for ln in commit.read_text().split("\n") if ln.startswith("/")))
    assert disk_cli.main(["apply", str(lst), "--delete"]) == (2 if revoked else 0)
    assert len(waiting(home)) == 2
    arm(home)
    write(home)
    assert not list((home / "_disk").glob("trash-*"))


def test_an_armed_sweeps_commit_is_nobodys_list(home):
    model(home, "a")
    t = disk_evict.Trash(home)
    assert t.take(disk_kinds.scene_caches(home)[0])
    real = os.rename
    os_rename = []
    disk_evict.os.rename = lambda x, y: (real(x, y), os_rename.append(y), (_ for _ in ()).throw(KeyboardInterrupt))
    try:
        with pytest.raises(KeyboardInterrupt):
            t.commit()
    finally:
        disk_evict.os.rename = real
    assert os_rename == [t.dir / "COMMIT"] and all(ln.startswith("/") for ln in os_rename[0].read_text().split("\n"))
    disk_evict.recover(home, finish=False, sha=json.dumps(None))
    assert len(waiting(home)) == 2
