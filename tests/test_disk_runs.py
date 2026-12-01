"""Scratch folders that cannot outlive their run (disk_scratch) and the run folders' leases (disk_runs, bin/capped)."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hifipushie import disk_cli, disk_protect, disk_runs, disk_scratch, store

REPO = Path(__file__).resolve().parent.parent
SCRATCH = REPO / "src" / "hifipushie" / "disk_scratch.py"
MAIN = """
import importlib.util, sys, time
s = importlib.util.spec_from_file_location("ds", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
print(m.scratch("suite_home_", sys.argv[2], signals=sys.argv[4]), flush=True)
time.sleep(float(sys.argv[3]))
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
    import tempfile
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
        return json.loads(json.dumps(led["runs"]))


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


def test_close_lists_first_and_deletes_only_when_told(data):
    f = put(data / "new" / "a" / "f")
    disk_runs.gate(lambda s: None)
    assert disk_cli.main(["runs", "close", "new"]) == 0 and f.exists()
    assert str(f) in next((data / ".disk").glob("close-new-*.txt")).read_text()
    assert disk_cli.main(["runs", "close", "new", "--delete"]) == 0 and not (data / "new").exists()


@pytest.mark.parametrize("why", ["old", "permanent", "git", "linked", "approved", "used", "kept"])
def test_close_refuses(data, tmp_path, why):
    name = {"old": "october", "permanent": "assets"}.get(why, "new")
    f = put(data / name / "f")
    disk_runs.gate(lambda s: None)
    p = None
    if why == "git":
        put(data / name / "wt" / ".git")
    elif why == "linked":
        (data / "other").mkdir()
        (data / "other" / "ln").symlink_to(f)
    elif why == "approved":
        (tmp_path / "ws" / "approved.json").write_text(json.dumps({"approved": {"a/b": {"model": str(f)}}}))
    elif why == "used":
        p = subprocess.Popen(["sleep", "60"], cwd=data / name)
    elif why == "kept":
        disk_runs.keep(name, "joe", 5)
    try:
        assert disk_cli.main(["runs", "close", name, "--delete"]) == 2 and f.exists()
    finally:
        if p:
            p.kill()
            p.wait()
