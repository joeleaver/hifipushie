"""Run folders on the data disk (/mnt/data/hifipushie/<run>): each gets an owner and a lifetime without anyone asking
for one, and the disk has a floor.

bin/capped (bin/slot goes through it; every job passes one of them) runs `gate`; resources.heavy checks the floor:
- A top-level folder not in the ledger (<data>/.disk/runs.json) gets a lease on the spot: the session, branch and
  working directory of the job that met it, kept LEASE_DAYS past its last write. The first gate enters what is
  already there as "before leases" (no owner, never expiring: the one-off cleanup's, not this module's).
- Less than FLOOR_GB free on the data disk or the working directory's: refused (exit 3). Under WARN_GB: said.
- Folders are measured at most once a day, by a detached process. Their total past the data budget is said with the
  expired leases, biggest first; once enforced (`bin/disk runs enforce`, Joe or the coordinator) it is refused.
Nothing here deletes: `bin/disk runs close` does, one named folder, its list written first.

Stdlib only and no package imports: the shell gate runs it as a script."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

DAY = 86400.0
LEASE_DAYS = 14
KEEP_MAX_DAYS = 30  # an agent's own extension
APPROVERS = ("joe", "coordinator")
BUDGET_GB = 60.0
FLOOR_GB = 15.0
WARN_GB = 40.0
REFUSED = 3
PERMANENT = {"assets", "bin", "refs", "gpulock", "offload", "facerefs_venv", "normals_venv", "audits", "handover",
             "standards", "deadcode", ".disk"}


class DiskRefused(RuntimeError):
    pass


def root() -> Path:
    return Path(os.environ.get("HIFIPUSHIE_DATA") or "/mnt/data/hifipushie")


@contextlib.contextmanager
def ledger():
    """The ledger, locked; saved on leaving when it changed (not when the block raised)."""
    d = root() / ".disk"
    d.mkdir(exist_ok=True)
    with open(d / "lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        f = d / "runs.json"
        text = f.read_text() if f.exists() else "{}"
        data = json.loads(text)
        data.setdefault("runs", {})
        yield data
        new = json.dumps(data, indent=1, sort_keys=True)
        if new != text:
            tmp = f.with_name(f"runs.{os.getpid()}.tmp")
            tmp.write_text(new)
            os.replace(tmp, f)


def owner() -> dict:
    cwd = os.getcwd()
    try:
        branch = subprocess.run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True,
                                timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        branch = ""
    return {"session": os.environ.get("CLAUDE_CODE_HOST_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
            or os.environ.get("USER", ""), "branch": branch, "cwd": cwd}


def folders() -> list:
    try:
        return sorted(e.name for e in os.scandir(root()) if e.is_dir(follow_symlinks=False) and e.name not in PERMANENT
                      and not e.name.startswith("suite_home_"))  # (the suite's own: disk_scratch owns those)
    except FileNotFoundError:
        return []


def register(data: dict) -> list:
    """Lease the folders the ledger doesn't know (the first time: enter them as before leases). Returns the new."""
    first = "begun" not in data
    if first:
        data["begun"] = time.time()
    runs, here = data["runs"], folders()
    new = [n for n in here if n not in runs]
    who = owner() if new and not first else None
    for n in new:
        runs[n] = {"created": time.time(), "before_leases": True} if first else \
            {"created": time.time(), "owner": who, "until": time.time() + LEASE_DAYS * DAY}
    for n in set(runs) - set(here):  # (deleted or moved since)
        del runs[n]
    return [] if first else new


def expired(run: dict, now: float | None = None) -> bool:
    return not run.get("before_leases") and \
        (now or time.time()) > max(run["until"], run.get("written", 0) + LEASE_DAYS * DAY)


def measure() -> None:
    """Each run folder's bytes and last write, into the ledger."""
    got = {}
    for n in folders():
        size, last, stack = 0, 0.0, [root() / n]
        while stack:
            try:
                for e in os.scandir(stack.pop()):
                    st = e.stat(follow_symlinks=False)
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    else:
                        size += st.st_blocks * 512
                        last = max(last, st.st_mtime)
            except OSError:  # (a folder going while it is measured)
                continue
        got[n] = {"bytes": size, "written": last}
    with ledger() as d:
        register(d)
        for n, v in got.items():
            if n in d["runs"]:
                d["runs"][n].update(v)
        d["measured"] = time.time()


def total(data: dict) -> int:
    return sum(r.get("bytes", 0) for r in data["runs"].values())


def due(data: dict) -> list:
    """(name, run) of the expired leases, biggest first."""
    return sorted(((n, r) for n, r in data["runs"].items() if expired(r)), key=lambda x: -x[1].get("bytes", 0))


def floor(paths=None) -> list:
    """Warnings about free disk; raises DiskRefused under the floor ($HIFIPUSHIE_DISK_FLOOR_GB)."""
    low = float(os.environ.get("HIFIPUSHIE_DISK_FLOOR_GB") or FLOOR_GB)
    out, seen = [], set()
    for p in paths or [root(), Path(os.environ.get("HIFIPUSHIE_HOME") or Path.cwd())]:
        try:
            dev, free = os.stat(p).st_dev, shutil.disk_usage(p).free / 1e9
        except OSError:
            continue
        if dev in seen:
            continue
        seen.add(dev)
        if free < low:
            raise DiskRefused(f"disk: {free:.1f} GB free at {p}, the floor is {low:g} GB: no job starts. next: bin/disk "
                              "report (what is there, what may go)")
        if free < WARN_GB:
            out.append(f"disk: only {free:.0f} GB free at {p} (jobs are refused under {low:g} GB): bin/disk report")
    return out


def gate(log) -> None:
    """Before a job: the floor, the leases, the data budget. Raises DiskRefused."""
    for ln in floor():
        log(ln)
    if not root().is_dir():
        return
    with ledger() as d:
        for n in register(d):
            log(f"disk: {root() / n} is leased to this session ({d['runs'][n]['owner']['branch'] or 'no branch'}) until "
                f"{LEASE_DAYS} days after its last write; bin/disk runs keep | close {n}")
        stale = time.time() - d.get("measured", 0) > DAY and time.time() - d.get("measuring", 0) > 3600
        if stale:
            d["measuring"] = time.time()
        size, cap = total(d), float(d.get("budget_gb") or BUDGET_GB) * 1e9
        over, enforce, old = size > cap, d.get("enforce") is True, due(d)
        say = (over or old) and time.time() - d.get("said", 0) > 3600
        if say:
            d["said"] = time.time()
    if stale:
        subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "measure"], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    names = ", ".join(f"{n} ({r.get('bytes', 0) / 1e9:.1f} GB)" for n, r in old[:5])
    text = (f"disk: the run folders in {root()} are {size / 1e9:.0f} GB, over their {cap / 1e9:g} GB. " if over else
            "disk: ") + (f"{len(old)} run leases are over: {names}. " if old else "") + \
        "next: bin/disk runs; close what is finished"
    if over and enforce:
        raise DiskRefused(text)
    if say:
        log(text)


def keep(name: str, by: str, days: float) -> None:
    if by not in APPROVERS and days > KEEP_MAX_DAYS:
        raise DiskRefused(f"{by} may keep a run {KEEP_MAX_DAYS} days at most; longer is Joe's or the coordinator's")
    with ledger() as d:
        register(d)
        if name not in d["runs"]:
            raise DiskRefused(f"no run folder {name!r} in {root()}")
        r = d["runs"][name]
        if r.get("kept_by") in APPROVERS and by not in APPROVERS:
            raise DiskRefused(f"{name} is kept by {r['kept_by']}")
        if r.get("before_leases") and by not in APPROVERS:
            raise DiskRefused(f"{name} is from before leases: Joe's or the coordinator's to decide")
        r.pop("before_leases", None)
        r.setdefault("owner", owner())
        r.update(until=time.time() + days * DAY, kept_by=by)


def settle(by: str, budget_gb: float | None, enforce: bool) -> None:
    if by not in APPROVERS:
        raise DiskRefused("the data budget is Joe's or the coordinator's to set and enforce")
    with ledger() as d:
        register(d)
        d.update(enforce=enforce, enforced_by=by)
        if budget_gb:
            d["budget_gb"] = budget_gb


def main(argv: list) -> int:
    if argv == ["measure"]:
        measure()
        return 0
    try:
        gate(lambda s: print(s, file=sys.stderr, flush=True))
    except DiskRefused as e:
        print(e, file=sys.stderr, flush=True)
        return REFUSED
    except (OSError, ValueError, KeyError) as e:  # (a broken ledger must not stop every job on the machine)
        print(f"disk: the run ledger could not be read ({e}): not checked", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
