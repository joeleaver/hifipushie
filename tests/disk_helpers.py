"""A temp home with its own roots, for the tests of the disk policy (the `home` fixture and what fills it)."""
import os
import time
from pathlib import Path

import pytest

from hifipushie import disk, disk_cli, disk_kinds, disk_protect, disk_scratch, store

DAY = 86400.0


@pytest.fixture
def home(tmp_path, monkeypatch):
    h, data, repo = tmp_path / "ws", tmp_path / "data", tmp_path / "repo"
    for d in (h, data / "refs", repo / "workspace"):
        d.mkdir(parents=True)
    (repo / "workspace" / "approved.json").write_text('{"approved": {}}')
    (h / "keep").mkdir()
    real = disk_scratch.proc_names

    def proc_names(pid):  # (the machine's own unreadable processes are test_disk_runs' business)
        try:
            return real(pid)
        except disk_scratch.CannotTell as e:
            raise OSError(str(e)) from e
    monkeypatch.setattr(disk_scratch, "proc_names", proc_names)
    pids, t0 = disk_scratch.pids, int(disk_scratch.started("self"))
    monkeypatch.setattr(disk_scratch, "pids", lambda: [p for p in pids() if int(disk_scratch.started(p) or 0) >= t0])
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


AA = "00aa00aa00aa00aa.npz"


def model(home, name, days=60.0):
    put(home / name / "spec.json", days, "{}")
    put(home / name / "history" / "0001.json", days, "{}")
    put(home / name / "scene.blend", days)
    put(home / name / "scene_cache" / AA, days)
    put(home / name / "scene_cache" / "used.json", days, f'["{home}/{name}/scene_cache/{AA}"]')
    age(home / name / "scene_cache", days)
    return home / name


def stage(home, name, days=60.0):
    d = model(home, name, days)
    put(d / disk.STAGES["_sr_" if name.startswith("_sr_") else "_skin_"], days)
    disk.stage_synced(d, True)
    age(d / disk_kinds.SYNCED, days)
    age(d, days)
    return d


def arm(home):
    disk.set_policy(home, True, "joe", {})


def swept(home, *kinds):
    arm(home)
    return disk.sweep(home, list(kinds) or None)


def mk(home, i, days=60.0):
    return put(home / "_images" / f"mk_base_{i:016x}.png", days)


def approved(lst, by="joe"):
    assert disk_cli.main(["approve", str(lst), "--by", by]) == 0
    return lst
