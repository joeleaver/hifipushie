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


@pytest.mark.parametrize("prefix, how", [*((p, "cp -a") for p in PREFIXES), (PREFIXES[0], "mv")])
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

    def users(*p):
        n.append(1)
        if len(n) == 1:  # (the last thing the check asks)
            d.rename(tmp_path / "elsewhere")
            if not gone:
                d.mkdir()
                (d / "mine").write_text("x")
        return real(*p)
    monkeypatch.setattr(disk_scratch, "users", users)
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == []
    assert (tmp_path / "elsewhere" / "work").exists() and (gone or (d / "mine").exists())


SLEEP = "import time\nprint(1, flush=True)\nwhile True: time.sleep(600)"
UNREADABLE = "import ctypes; ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)\n" + SLEEP  # (not dumpable)


class Between:
    """A real process, started between _drop's two looks, and also() once it is moved aside. (Only it is looked at: the machine's others have no say.)"""

    def __init__(self, monkeypatch, start, also=lambda: None):
        self.p, self.looks = None, 0
        real = disk_scratch.users

        def users(*paths):
            if self.looks:
                also()
                return self.look(real, paths)
            got = self.look(real, paths)
            assert got == []
            self.p = subprocess.Popen(**start, stdout=subprocess.PIPE)
            assert self.p.stdout.readline()
            return got
        monkeypatch.setattr(disk_scratch, "pids", lambda: [self.p.pid] if self.p else [])
        monkeypatch.setattr(disk_scratch, "users", users)

    def look(self, real, paths):
        self.looks += 1
        return real(*paths)

    def end(self):
        if self.p:
            self.p.kill()
            self.p.wait()
            self.p.stdout.close()
            self.p = None


def started_with(d, how):
    run = [sys.executable, "-c", SLEEP]
    return {"env": {"args": run, "env": {**os.environ, "HIFIPUSHIE_HOME": str(d)}, "cwd": "/"},
            "argument": {"args": [*run, f"--home={d}"], "cwd": "/"},
            "relative": {"args": [*run, d.name], "cwd": d.parent},
            "through a link": {"args": [*run, str(d.parent.parent / "link" / d.name / "work")], "cwd": "/"},
            "cwd": {"args": run, "cwd": d},
            "unreadable": {"args": [sys.executable, "-c", UNREADABLE], "cwd": "/"}}[how]


@pytest.mark.parametrize("how", ["env", "argument", "relative", "through a link", "cwd", "unreadable"])
def test_a_process_that_starts_between_the_looks_keeps_it(tmp_path, monkeypatch, how):
    root = tmp_path / "r"
    root.mkdir()
    (tmp_path / "link").symlink_to(root)
    d = killed(root, "suite_home_")
    before = (d / disk_scratch.MARK).read_bytes()
    with monkeypatch.context() as m:  # (undo() would take the fixture's patch off too)
        p = Between(m, started_with(d, how))
        try:
            assert disk_scratch.sweep_stale(root, "suite_home_") == []
            assert p.looks == 2
        finally:
            p.end()
    assert list(root.iterdir()) == [d] and (d / "work").exists() and (d / disk_scratch.MARK).read_bytes() == before
    assert disk_scratch.sweep_stale(root, "suite_home_") == [str(d)]  # (still known)


@pytest.mark.parametrize("new", ["empty", "full"])
def test_what_is_new_at_its_path_is_not_replaced(tmp_path, monkeypatch, new):
    d = killed(tmp_path, "suite_home_")

    def made():
        d.mkdir()
        if new == "full":
            (d / "mine").write_text("x")
    with monkeypatch.context() as m:
        p = Between(m, started_with(d, "env"), made)
        try:
            assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == []
        finally:
            p.end()
    aside = [x for x in tmp_path.iterdir() if x != d]
    assert len(aside) == 1 and (aside[0] / "work").exists() and [x.name for x in d.iterdir()] == ["mine"] * (new == "full")
    d.rename(tmp_path / "away")
    with monkeypatch.context() as m:  # (its path is free again, and its user still there: back)
        q = Between(m, started_with(d, "env"))
        try:
            q.p = subprocess.Popen(**started_with(d, "env"), stdout=subprocess.PIPE)
            assert q.p.stdout.readline()
            q.looks = 1
            assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == []
        finally:
            q.end()
    assert (d / "work").exists()
    (tmp_path / "away").rename(tmp_path / "suite_home_new")
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [str(d)] and (tmp_path / "suite_home_new").exists()


def test_a_swap_in_the_moment_of_putting_back_replaces_nothing(tmp_path, monkeypatch):
    """Not even the empty folder that rename(2) would replace: whatever the code asked just before."""
    d = killed(tmp_path, "suite_home_")
    seen, real = [], os.path.lexists
    with monkeypatch.context() as m:
        m.setattr(disk_scratch.os.path, "lexists", lambda p: False if str(p) == str(d) else real(p))

        def made():
            d.mkdir()
            seen.append(d.stat().st_ino)
        p = Between(m, started_with(d, "cwd"), made)
        try:
            assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == []
        finally:
            p.end()
    assert d.stat().st_ino == seen[0] and list(d.iterdir()) == []


def test_a_second_sweeper_leaves_one_that_is_being_swept(tmp_path, monkeypatch):
    """Two at once: what one puts back, the other must not be in the middle of deleting."""
    d = killed(tmp_path, "suite_home_")
    code = "import sys; sys.path.insert(0, sys.argv[1]); import disk_scratch as s; s.pids = lambda: []; print(s.sweep_stale(sys.argv[2]))"
    other = []

    def sweeps():
        other.append(subprocess.run([sys.executable, "-c", code, os.path.dirname(disk_scratch.__file__), str(tmp_path)],
                                    capture_output=True, text=True, check=True).stdout.strip())
    with monkeypatch.context() as m:
        real, n = disk_scratch.users, []

        def users(*paths):
            n.append(1)
            sweeps()
            return real(*paths)
        m.setattr(disk_scratch, "users", users)
        assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [str(d)]
    assert other == ["[]"] * 2 and len(n) == 2 and list(tmp_path.iterdir()) == []


def test_a_copy_that_got_its_path_and_inode_stays(tmp_path):
    """The inode is given to it here (a filesystem reuses it when it likes): the copy says of itself what the folder
    that had it would have said."""
    import json
    d = killed(tmp_path, "suite_home_")
    subprocess.run(["cp", "-a", d, tmp_path / "kept"], check=True)
    subprocess.run(["rm", "-rf", d], check=True)
    subprocess.run(["cp", "-a", tmp_path / "kept", d], check=True)
    f = d / disk_scratch.MARK
    m = json.loads(f.read_text())
    f.write_text(json.dumps({**m, "dev": d.stat().st_dev, "ino": d.stat().st_ino}))
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and (d / "work").exists()


def test_where_no_birth_time_is_told_nothing_is_swept(tmp_path, monkeypatch):
    import json
    d = killed(tmp_path, "suite_home_")
    f = d / disk_scratch.MARK
    f.write_text(json.dumps({**json.loads(f.read_text()), "born": None}))
    monkeypatch.setattr(disk_scratch, "_born", lambda fd: None)
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and d.exists()
    own = disk_scratch.scratch("hp_proc_", tmp_path)  # (its owner knows it all the same)
    disk_scratch.remove(own)
    assert not os.path.exists(own)


@pytest.mark.parametrize("root", [None, "/dev/shm"])
def test_the_birth_time_is_the_folders_own(tmp_path, root):
    import tempfile
    if root and not os.access(root, os.W_OK):
        pytest.skip("no such filesystem here")
    with tempfile.TemporaryDirectory(dir=root or tmp_path) as t:
        d = os.path.join(t, "d")
        os.mkdir(d)
        os.utime(d, (1, 1))
        fd = os.open(d, os.O_RDONLY)
        try:
            born = disk_scratch._born(fd)
            os.rename(d, d + "2")
            os.chmod(d + "2", 0o700)
            stat = subprocess.run(["stat", "-c", "%W", d + "2"], capture_output=True, text=True, check=True)
            assert born == disk_scratch._born(fd) and born // 10**9 == int(stat.stdout)
        finally:
            os.close(fd)


@pytest.mark.parametrize("change", [{"token": "../../x"}, {"token": ""}, {"token": 7}, {"path": 7}, {"born": 1}])
def test_a_mark_that_is_not_as_written_stays(tmp_path, change):
    import json
    d = killed(tmp_path, "suite_home_")
    f = d / disk_scratch.MARK
    f.write_text(json.dumps({**json.loads(f.read_text()), **change}))
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and d.exists()


def test_one_that_cannot_be_emptied_goes_once_it_can(tmp_path):
    d = killed(tmp_path, "suite_home_")
    (d / "sub").mkdir()
    (d / "sub" / "f").write_text("x")
    (d / "sub").chmod(0o500)
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == []
    left = next(tmp_path.iterdir())
    assert (left / "sub" / "f").exists() and (left / disk_scratch.MARK).exists()
    (left / "sub").chmod(0o700)
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [str(left)] and list(tmp_path.iterdir()) == []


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


@pytest.mark.parametrize("image", [[], ["1", "2", "3", "0"], "changes"])
def test_a_process_in_the_middle_of_an_exec_cannot_be_told(monkeypatch, image):
    """Its arguments and environment read as empty, which is no sign that it uses nothing."""
    n = iter(range(10**6))
    monkeypatch.setattr(disk_scratch, "_image", lambda pid: [next(n)] if image == "changes" else image)
    with pytest.raises(disk_scratch.CannotTell):
        disk_scratch._proc_names(os.getpid())
