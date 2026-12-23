"""Scratch folders that cannot outlive their run (disk_scratch) and the run folders' leases (disk_runs, bin/capped)."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from hifipushie import disk_cli, disk_protect, disk_runs, disk_scratch, store


@pytest.fixture(autouse=True)
def since_the_test_began(monkeypatch):
    """Real processes, but only those started since this test began: one of the desktop's that cannot be read (a
    Flatpak app, in a sandbox of its own) rightly keeps every folder, and would decide these tests instead of their own
    processes. Unreadable processes the tests start themselves are still seen."""
    now = float(Path("/proc/uptime").read_text().split()[0]) * os.sysconf("SC_CLK_TCK")  # (start times count in ticks)
    pids, t0 = disk_scratch.pids, int(now) - 1
    monkeypatch.setattr(disk_scratch, "pids", lambda: [p for p in pids() if int(disk_scratch.started(p) or 0) >= t0])

REPO = Path(__file__).resolve().parent.parent
SCRATCH = REPO / "src" / "hifipushie" / "disk_scratch.py"
MAIN = """
import importlib.util, sys, time
s = importlib.util.spec_from_file_location("ds", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
print(m.scratch("suite_home_", sys.argv[2], signals=sys.argv[4]), flush=True)
end = time.time() + float(sys.argv[3])
while time.time() < end:  # (in one long sleep, a signal from just before it is handled only after it)
    time.sleep(0.05)
"""


def start(tmp_path, secs, how="raise"):
    p = subprocess.Popen([sys.executable, "-c", MAIN, str(SCRATCH), str(tmp_path), str(secs), how], stdout=subprocess.PIPE, text=True)
    return p, Path(p.stdout.readline().strip())


# ---- scratch
def test_scratch_goes_when_its_process_ends(tmp_path):
    p, d = start(tmp_path, 0)
    p.wait(30)
    assert d.parent == tmp_path and not d.exists()


@pytest.mark.parametrize("how", ["raise", "die"])
@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
def test_scratch_goes_on_a_signal(tmp_path, sig, how):
    p, d = start(tmp_path, 60, how)
    assert d.is_dir()
    p.send_signal(sig)
    p.wait(30)
    assert not d.exists()


def test_a_killed_ones_leftover_goes_at_the_next_start_a_live_ones_stays(tmp_path):
    p, dead = start(tmp_path, 60)
    q, live = start(tmp_path, 60)
    p.kill()
    p.wait(30)
    assert dead.is_dir()
    disk_scratch.sweep_stale(tmp_path, "suite_home_")
    q_alive = live.is_dir()
    q.kill()
    q.wait(30)
    assert not dead.exists() and q_alive


def test_a_dead_owners_folder_still_in_use_stays(tmp_path):
    p, d = start(tmp_path, 60)
    child = subprocess.Popen(["sleep", "60"], env={**os.environ, "HIFIPUSHIE_HOME": str(d)})  # (pytest outliving its suite)
    try:
        p.kill()
        p.wait(30)
        time.sleep(0.2)
        assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and d.is_dir()
    finally:
        child.kill()
        child.wait()
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [str(d)]


MARKED = {"pid": 4194304, "started": "1", "made": 0}  # (above pid_max: no such process)


def bound(d, **kw):
    """The mark of a gone owner, of this very folder."""
    fd = os.open(d, os.O_RDONLY)
    who = disk_scratch.whose(fd)
    os.close(fd)
    (d / disk_scratch.MARK).write_text(json.dumps({**MARKED, "boot": disk_scratch._boot(), "ns": disk_scratch.namespace(),
                                                   "path": os.path.realpath(d), "token": "0" * 16, **who, **kw}))


@pytest.mark.parametrize("change, stays", [({}, False), ({"ns": "pid:[1]"}, True), ({"ns": ""}, True), ({"ns": None}, True),
                                           ({"boot": "another"}, False), ({"boot": ""}, True),
                                           ({"boot": "another", "ns": "pid:[1]"}, False)])
def test_only_an_owner_that_can_be_seen_can_be_gone(tmp_path, change, stays):
    d = Path(tempfile.mkdtemp(prefix="suite_home_", dir=tmp_path))  # (its name is in no other process' words)
    bound(d, **change)
    disk_scratch.sweep_stale(tmp_path, "suite_home_")
    assert d.exists() is stays


@pytest.mark.parametrize("how", [["--mount-proc"], []])
def test_another_namespaces_sweep_leaves_a_live_owners_folder(tmp_path, how):
    un = ["unshare", "--user", "--map-root-user", "--pid", "--fork", *how]
    if subprocess.run([*un, "true"], capture_output=True).returncode:
        pytest.skip("no user namespaces here")
    p, d = start(tmp_path, 60)
    try:
        subprocess.run([*un, sys.executable, "-c", MAIN, str(SCRATCH), str(tmp_path), "0", "raise"], check=True, capture_output=True)
        assert d.is_dir()
        q = subprocess.Popen([*un, sys.executable, "-c", MAIN, str(SCRATCH), str(tmp_path), "60", "raise"], stdout=subprocess.PIPE, text=True)
        inner = Path(q.stdout.readline().strip())
        disk_scratch.sweep_stale(tmp_path, "suite_home_")
        assert inner.is_dir()
    finally:
        p.kill()
        p.wait()
        subprocess.run(["pkill", "-KILL", "-P", str(q.pid)]) if "q" in locals() else None
        q.wait(30) if "q" in locals() else None


def test_a_process_of_ours_that_cannot_be_read_may_be_using_it(tmp_path, monkeypatch):
    d = Path(tempfile.mkdtemp(prefix="suite_home_", dir=tmp_path))  # (its name is in no other process' words)
    bound(d)
    code = "import ctypes, time; ctypes.CDLL(None).prctl(4, 0, 0, 0, 0); print(1, flush=True); time.sleep(60)"  # (not dumpable)
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    try:
        p.stdout.readline()
        with pytest.raises(disk_scratch.CannotTell):
            disk_scratch.users(d)
        with pytest.raises(disk_protect.Refused):
            disk_protect.open_paths()
        assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and d.is_dir()
    finally:
        p.kill()
        p.wait()


def test_a_link_that_cannot_be_followed_on_a_command_line_stops_nothing(tmp_path):
    """`stat /proc/1/exe` running anywhere refused every sweep: another user's process, whose links only its owner reads.
    What the same command line names after it is still protected, through links too."""
    try:
        os.readlink("/proc/1/exe")
        pytest.skip("this user may read process 1")
    except PermissionError:
        pass
    f = tmp_path / "model.glb"
    f.write_text("x")
    (tmp_path / "way").symlink_to(f)
    code = "import time; print(1, flush=True); time.sleep(60)"
    p = subprocess.Popen([sys.executable, "-c", code, "/proc/1/exe", str(tmp_path / "way")], stdout=subprocess.PIPE)
    try:
        p.stdout.readline()
        assert {"/proc/1/exe", os.path.realpath(f)} <= disk_protect.open_paths()
    finally:
        p.kill()
        p.wait()


def test_unmarked_folders_are_never_swept(tmp_path):
    d = tmp_path / "suite_home_old"
    d.mkdir()
    (tmp_path / "suite_home_bad").mkdir()
    (tmp_path / "suite_home_bad" / disk_scratch.MARK).write_text("{}")
    assert disk_scratch.sweep_stale(tmp_path, "suite_home_") == [] and d.is_dir()


@pytest.mark.filterwarnings("ignore:This process")
def test_a_forked_child_leaves_its_parents_scratch(tmp_path):
    d = Path(disk_scratch.scratch("x_", tmp_path))
    pid = os.fork()
    if pid == 0:
        disk_scratch._remove_all()
        os._exit(0)
    os.waitpid(pid, 0)
    assert d.is_dir()
    disk_scratch.remove(d)
    assert not d.exists()


def test_the_suites_tempfiles_are_in_its_scratch():
    assert tempfile.gettempdir().startswith(os.environ["HIFIPUSHIE_TEST_SCRATCH"])
    assert (Path(os.environ["HIFIPUSHIE_TEST_SCRATCH"]) / disk_scratch.MARK).exists()


# ---- leases
@pytest.fixture
def data(tmp_path, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    (d / "october").mkdir()
    monkeypatch.setenv("HIFIPUSHIE_DATA", str(d))
    monkeypatch.setenv("HIFIPUSHIE_DISK_FLOOR_GB", "0")
    monkeypatch.setattr(disk_protect, "DATA", d)
    monkeypatch.setattr(disk_protect, "checkouts", lambda: [])
    (tmp_path / "ws").mkdir()
    monkeypatch.setattr(store, "HOME", tmp_path / "ws")
    with disk_runs.ledger() as led:
        disk_runs.register(led)
        led["measured"] = time.time()
    return d


def runs():
    with disk_runs.ledger() as led:
        return json.loads(json.dumps(disk_runs.here(led)))


def put(f: Path, n=10):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x" * n)
    return f


def test_a_new_run_folder_is_leased_by_the_gate_an_old_one_is_not(data):
    (data / "new").mkdir()
    (data / "assets").mkdir()
    said = []
    disk_runs.gate(said.append)
    r = runs()
    assert r["october"].get("before_leases") and "assets" not in r
    assert r["new"]["owner"]["cwd"] == os.getcwd() and "new is leased" in said[0]


def test_a_lease_ends_two_weeks_past_the_last_write(data):
    (data / "new").mkdir()
    disk_runs.gate(lambda s: None)
    r = runs()["new"]
    assert not disk_runs.expired(r) and disk_runs.expired(r, time.time() + 15 * 86400)
    assert not disk_runs.expired({**r, "written": time.time() + 10 * 86400}, time.time() + 15 * 86400)
    assert not disk_runs.expired(runs()["october"], time.time() + 999 * 86400)


def test_over_budget_is_said_then_refused_once_enforced(data):
    put(data / "new" / "f", 100_000)
    disk_runs.measure()
    with disk_runs.ledger() as led:
        led["budget_gb"] = 1e-6
    said = []
    disk_runs.gate(said.append)
    assert "over their" in said[-1]
    with pytest.raises(disk_runs.DiskRefused):
        disk_runs.settle("agent", None, True)
    disk_runs.settle("coordinator", None, True)
    with pytest.raises(disk_runs.DiskRefused):
        disk_runs.gate(said.append)
    disk_runs.settle("joe", 1.0, True)
    disk_runs.gate(said.append)


def test_the_floor_refuses(data, monkeypatch):
    monkeypatch.setenv("HIFIPUSHIE_DISK_FLOOR_GB", "1e9")
    with pytest.raises(disk_runs.DiskRefused):
        disk_runs.gate(lambda s: None)
    from hifipushie import resources
    with pytest.raises(disk_runs.DiskRefused):
        with resources.heavy("t", gb=0.1):
            pass


@pytest.mark.parametrize("floor, code", [("1e9", 3), ("0", 0)])
def test_the_shell_gate_bin_capped_runs(data, floor, code):
    p = subprocess.run(["python3", "-I", str(REPO / "src/hifipushie/disk_runs.py"), "gate"],
                       env={**os.environ, "HIFIPUSHIE_DISK_FLOOR_GB": floor}, capture_output=True, text=True)
    assert p.returncode == code, p.stderr


def test_bin_capped_stops_on_a_refusal(data):
    p = subprocess.run([str(REPO / "bin/capped"), "echo", "ran"], capture_output=True, text=True,
                       env={**{k: v for k, v in os.environ.items() if k != "HIFIPUSHIE_CAPPED"}, "HIFIPUSHIE_DISK_FLOOR_GB": "1e9"})
    assert p.returncode == 3 and "ran" not in p.stdout


def test_a_broken_ledger_does_not_stop_jobs(data):
    (data / ".disk" / "runs.json").write_text("{")
    assert disk_runs.main(["gate"]) == 0


def test_keep_is_bounded_for_agents(data):
    (data / "new").mkdir()
    disk_runs.keep("new", "garments", 30)
    for name, by, days in (("new", "garments", 90), ("october", "garments", 5), ("nope", "joe", 5)):
        with pytest.raises(disk_runs.DiskRefused):
            disk_runs.keep(name, by, days)
    disk_runs.keep("new", "joe", 300)
    with pytest.raises(disk_runs.DiskRefused):
        disk_runs.keep("new", "garments", 1)


def test_close_only_records_and_only_for_the_owner(data, monkeypatch):
    f = put(data / "new" / "a" / "f")
    monkeypatch.setenv("CLAUDE_CODE_HOST_SESSION_ID", "session-a")
    disk_runs.gate(lambda s: None)
    monkeypatch.setenv("CLAUDE_CODE_HOST_SESSION_ID", "session-b")
    assert disk_cli.main(["runs", "close", "new"]) == 2 and "closed" not in runs()["new"]
    with pytest.raises(SystemExit):
        disk_cli.main(["runs", "close", "new", "--delete"])  # (there is no such thing)
    monkeypatch.setenv("CLAUDE_CODE_HOST_SESSION_ID", "session-a")
    assert disk_cli.main(["runs", "close", "new"]) == 0
    assert runs()["new"]["closed"]["session"] == "session-a" and f.exists()


@pytest.mark.parametrize("name, kept", [("october", False), ("new", True), ("assets", False)])
def test_close_refuses(data, name, kept):
    put(data / name / "f")
    disk_runs.gate(lambda s: None)
    if kept:
        disk_runs.keep(name, "joe", 5)
    assert disk_cli.main(["runs", "close", name]) == 2
    assert disk_cli.main(["runs", "close", name, "--by", "joe"]) == (2 if name == "assets" else 0)


def test_a_renamed_folder_keeps_its_entry(data):
    (data / "october").rename(data / "november")
    disk_runs.gate(lambda s: None)
    assert runs()["november"]["before_leases"] and "october" not in runs()


def test_a_folder_that_goes_and_comes_back_is_as_protected_as_before(data, tmp_path):
    put(data / "new" / "f")
    disk_runs.keep("new", "joe", 5)
    (data / "new").rename(tmp_path / "away")
    (data / "october").rename(tmp_path / "away2")
    disk_runs.gate(lambda s: None)
    assert not runs()
    (tmp_path / "away").rename(data / "new")
    (data / "october").mkdir()  # (a copy: another inode)
    disk_runs.gate(lambda s: None)
    assert runs()["new"]["kept_by"] == "joe" and runs()["october"]["before_leases"]


def test_a_closed_folders_tombstone_never_closes_another(data):
    put(data / "new" / "f")
    disk_runs.gate(lambda s: None)
    disk_runs.close("new", "joe")
    with disk_runs.ledger() as led:
        for r in led["runs"].values():
            if r["name"] == "new":
                r["gone"] = 1.0
    disk_runs.gate(lambda s: None)
    assert "closed" not in runs()["new"]


def test_a_ledger_keyed_by_name_is_read(data):
    (data / ".disk" / "runs.json").write_text(json.dumps({"begun": 1, "measured": time.time(), "runs": {
        "october": {"created": 1, "before_leases": True}, "lost": {"created": 1, "before_leases": True}}}))
    disk_runs.gate(lambda s: None)
    (data / "lost").mkdir()
    disk_runs.gate(lambda s: None)
    assert runs()["october"]["before_leases"] and runs()["lost"]["before_leases"]


def test_a_stuck_ledger_lock_does_not_stop_jobs(data, monkeypatch, capsys):
    import fcntl
    monkeypatch.setattr(disk_runs, "LOCK_S", 0.2)
    with open(data / ".disk" / "lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        assert disk_runs.main(["gate"]) == 0
    assert "not checked" in capsys.readouterr().err
