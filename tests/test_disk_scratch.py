"""A scratch mark is its own folder's: what was copied, moved or swapped in is never removed (disk_scratch)."""
import os
import subprocess
import sys

import pytest

from hifipushie import disk_scratch

PREFIXES = ["suite_home_", "hp_test_", "hp_proc_"]


@pytest.fixture(autouse=True)
def alone(monkeypatch):
    """(Who uses a folder is test_disk_runs' business: the machine's other processes have no say here.)"""
    monkeypatch.setattr(disk_scratch, "pids", lambda: [])


def killed(root, prefix):
    """A folder marked by disk_scratch.scratch, its owner killed outright."""
    code = ("import os, signal, sys; sys.path.insert(0, sys.argv[3]); import disk_scratch as s\n"
            "d = s.scratch(sys.argv[1], sys.argv[2]); open(d + '/work', 'w').write('x'); print(d, flush=True)\n"
            "os.kill(os.getpid(), signal.SIGKILL)")
    out = subprocess.run([sys.executable, "-c", code, prefix, str(root), os.path.dirname(disk_scratch.__file__)], capture_output=True, text=True)
    return type(root)(out.stdout.strip())


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize("how", ["cp -a", "mv"])
def test_a_copied_or_moved_scratch_folder_is_somebodys(tmp_path, prefix, how):
    d = killed(tmp_path, prefix)
    other = tmp_path / f"{prefix}saved"
    subprocess.run([*how.split(), str(d), str(other)], check=True)
    gone = disk_scratch.sweep_stale(tmp_path, prefix)
    assert (other / "work").exists()
    assert gone == ([str(d)] if how == "cp -a" else []) and not d.exists()


def test_a_copy_put_at_the_originals_path_stays(tmp_path):
    d = killed(tmp_path, "suite_home_")
    subprocess.run(["cp", "-a", d, tmp_path / "x"], check=True)
    d.rename(tmp_path / "y")
    (tmp_path / "x").rename(d)
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and (d / "work").exists()


@pytest.mark.parametrize("gone", [False, True])
def test_what_is_swapped_in_after_the_check_stays(tmp_path, monkeypatch, gone):
    d = killed(tmp_path, "suite_home_")
    real, n = disk_scratch.users, []

    def users(p):
        n.append(1)
        if len(n) == 1:  # (the last thing the check asks)
            d.rename(tmp_path / "elsewhere")
            if not gone:
                d.mkdir()
                (d / "mine").write_text("x")
        return real(p)
    monkeypatch.setattr(disk_scratch, "users", users)
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == []
    assert (tmp_path / "elsewhere" / "work").exists() and (gone or (d / "mine").exists())


def test_a_process_that_enters_it_after_the_check_keeps_it(tmp_path, monkeypatch):
    d = killed(tmp_path, "suite_home_")
    asked = []
    with monkeypatch.context() as m:  # (undo() would take the fixture's patch off too)
        m.setattr(disk_scratch, "users", lambda p: (asked.append(str(p)), [1] if len(asked) > 1 else [])[1])
        assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and (d / "work").exists()
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [str(d)]  # (still known)


def test_a_mark_without_its_folder_stays(tmp_path):
    import json
    d = killed(tmp_path, "suite_home_")
    m = json.loads((d / disk_scratch.MARK).read_text())
    (d / disk_scratch.MARK).write_text(json.dumps({k: m[k] for k in ("pid", "started", "boot", "ns", "made")}))
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and d.exists()


def test_the_owner_removes_only_the_folder_it_made(tmp_path):
    d = tmp_path / disk_scratch.scratch("hp_proc_", tmp_path)
    d.rename(tmp_path / "moved")
    subprocess.run(["cp", "-a", tmp_path / "moved", d], check=True)
    (d / "mine").write_text("x")
    disk_scratch.remove(str(d))
    assert (d / "mine").exists()


def test_one_killed_while_it_was_removed_goes_at_the_next_sweep(tmp_path, monkeypatch):
    d = killed(tmp_path, "suite_home_")
    with monkeypatch.context() as m:
        m.setattr(disk_scratch.shutil, "rmtree", lambda *a, **kw: None)
        disk_scratch.sweep_stale(tmp_path, "suite_home_")
    disk_scratch.sweep_stale(tmp_path, "suite_home_")
    assert not d.exists() and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("times, told", [(1, True), (disk_scratch.LOOKS - 1, True), (10**6, False)])
def test_a_process_unreadable_for_a_moment_is_looked_at_again(monkeypatch, times, told):
    n = []

    def look(pid):
        n.append(pid)
        if len(n) <= times:
            raise disk_scratch.CannotTell("x")
        return [], b"", ""
    monkeypatch.setattr(disk_scratch, "APART_S", 0)
    monkeypatch.setattr(disk_scratch, "_proc_names", look)
    monkeypatch.setattr(disk_scratch, "pids", lambda: [1])
    if told:
        assert disk_scratch.users("/nowhere") == []
    else:
        with pytest.raises(disk_scratch.CannotTell):
            disk_scratch.users("/nowhere")
        assert len(n) == disk_scratch.LOOKS
