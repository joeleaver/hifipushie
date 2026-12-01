"""Run folders on the data disk (/mnt/data/hifipushie/<run>): each gets an owner and a lifetime without anyone asking
for one, and the disk has a floor.

bin/capped (bin/slot goes through it; every job passes one of them) runs `gate`; resources.heavy checks the floor:
- A top-level folder not in the ledger (<data>/.disk/runs.json) gets a lease on the spot: the session, branch and
  working directory of the job that met it, kept LEASE_DAYS past its last write. The first gate enters what is
  already there as "before leases" (no owner, never expiring: the one-off cleanup's, not this module's).
- Less than FLOOR_GB free on the data disk or the working directory's: refused (exit 3). Under WARN_GB: said.
- Folders are measured at most once a day, by a detached process. Their total past the data budget is said with the
  expired leases, biggest first; once enforced (`bin/disk runs enforce`, Joe or the coordinator) it is refused.
- An entry is a folder (device and inode), its name only data: a renamed folder keeps its entry, one that goes leaves
  a tombstone and has its entry again when it, or a folder of its name, returns.
Nothing deletes a run folder: `bin/disk runs close` records that its owner is finished with it ("may be deleted");
Joe or the coordinator deletes by hand.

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
LOCK_S = 10.0
PERMANENT = {"assets", "bin", "refs", "gpulock", "offload", "facerefs_venv", "normals_venv", "audits", "handover",
             "standards", "deadcode", ".disk"}


class DiskRefused(RuntimeError):
    pass


def root() -> Path:
    return Path(os.environ.get("HIFIPUSHIE_DATA") or "/mnt/data/hifipushie")


def _lock(fh) -> None:
    """Waits LOCK_S at most: a stuck holder must not stop every job on the machine."""
    end = time.monotonic() + LOCK_S
    while True:
        try:
            return fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() > end:
                raise OSError(f"its lock has been held for {LOCK_S:g} s") from None
            time.sleep(0.05)


@contextlib.contextmanager
def ledger():
    """The ledger, locked; saved on leaving when it changed (not when the block raised)."""
    d = root() / ".disk"
    d.mkdir(exist_ok=True)
    with open(d / "lock", "w") as fh:
        _lock(fh)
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


def _key(name: str) -> str | None:
    try:
        st = os.stat(root() / name, follow_symlinks=False)
    except OSError:
        return None
    return f"{st.st_dev}:{st.st_ino}"


def here(data: dict) -> dict:
    """{name: entry} of the folders that are there now."""
    return {r["name"]: r for r in data["runs"].values() if not r.get("gone")}


def _by_name(data: dict) -> None:
    """A ledger from before entries were keyed by folder."""
    for n in [k for k, r in data["runs"].items() if "name" not in r]:
        r = data["runs"].pop(n)
        data["runs"][_key(n) or f"gone:{n}"] = {**r, "name": n}


def register(data: dict) -> list:
    """Lease the folders the ledger doesn't know (the first time: enter them as before leases). Returns the new names."""
    first = "begun" not in data
    if first:
        data["begun"] = time.time()
    _by_name(data)
    runs, now = data["runs"], {k: n for n in folders() if (k := _key(n))}
    for k, n in now.items():
        if k in runs:
            if runs[k].pop("gone", None):  # (back; or another folder with a reused inode, which nobody has closed)
                runs[k].pop("closed", None)
            runs[k]["name"] = n
    for k, r in runs.items():
        if k not in now:
            r.setdefault("gone", time.time())
    new = [k for k in now if k not in runs]
    who = owner() if new and not first else None
    for k in new:
        runs[k] = {"name": now[k], "created": time.time(), "before_leases": True} if first else \
            {"name": now[k], "created": time.time(), "owner": who, "until": time.time() + LEASE_DAYS * DAY}
        # a folder that went and came back as a copy: what protected its name still does
        was = max((r for r in runs.values() if r.get("gone") and r["name"] == now[k]), key=lambda r: r["gone"], default={})
        for f in ("before_leases", "kept_by", "owner", "until"):
            if f in was and (f != "until" or was["until"] > runs[k].get("until", 0)):
                runs[k][f] = was[f]
    return [] if first else [now[k] for k in new]


def expired(run: dict, now: float | None = None) -> bool:
    return not run.get("before_leases") and \
        (now or time.time()) > max(run.get("until", 0), run.get("written", 0) + LEASE_DAYS * DAY)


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
        for n, r in here(d).items():
            r.update(got.get(n, {}))
        d["measured"] = time.time()


def total(data: dict) -> int:
    return sum(r.get("bytes", 0) for r in here(data).values())


def due(data: dict) -> list:
    """(name, run) of the expired leases and the closed runs, biggest first."""
    return sorted(((n, r) for n, r in here(data).items() if expired(r) or r.get("closed")), key=lambda x: -x[1].get("bytes", 0))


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
            r = here(d)[n]
            if r.get("before_leases"):
                continue
            log(f"disk: {root() / n} is leased to this session ({(r.get('owner') or {}).get('branch') or 'no branch'}) until "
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


def _run(data: dict, name: str) -> dict:
    r = here(data).get(name)
    if r is None:
        raise DiskRefused(f"no run folder {name!r} in {root()} (permanent ones have no lease)")
    return r


def close(name: str, by: str) -> None:
    """Record that a run is finished and may be deleted: its owner's word (the session that leased it), or Joe's or the
    coordinator's. Nothing is deleted."""
    with ledger() as d:
        register(d)
        r = _run(d, name)
        if by not in APPROVERS:
            if r.get("before_leases") or r.get("kept_by") in APPROVERS:
                raise DiskRefused(f"{name} is " + ("from before leases" if r.get("before_leases") else f"kept by {r['kept_by']}")
                                  + ": Joe's or the coordinator's to close")
            mine, own = owner()["session"], (r.get("owner") or {}).get("session")
            if not mine or mine != own:
                raise DiskRefused(f"{name} is leased to session {own}, not to this one ({mine}): its own, Joe's or the "
                                  "coordinator's to close")
        r["closed"] = {"by": by, "session": owner()["session"], "when": time.strftime("%Y-%m-%d %H:%M")}


def keep(name: str, by: str, days: float) -> None:
    if by not in APPROVERS and days > KEEP_MAX_DAYS:
        raise DiskRefused(f"{by} may keep a run {KEEP_MAX_DAYS} days at most; longer is Joe's or the coordinator's")
    with ledger() as d:
        register(d)
        r = _run(d, name)
        if r.get("kept_by") in APPROVERS and by not in APPROVERS:
            raise DiskRefused(f"{name} is kept by {r['kept_by']}")
        if r.get("before_leases") and by not in APPROVERS:
            raise DiskRefused(f"{name} is from before leases: Joe's or the coordinator's to decide")
        r.pop("before_leases", None)
        r.pop("closed", None)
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
