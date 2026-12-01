"""bin/disk: what is on the disk, what may go, and deleting it on purpose.
  bin/disk report [--home H]             by kind (budget, total, what would go, why the rest stays) and the biggest
                                         models; deletes nothing
  bin/disk plan [--home H] [--kind K].. [--budget K=GB]..
                                         writes the list of what would go to <home>/_disk/ and prints it; deletes nothing
  bin/disk sweep [--home H] [--kind K]..  what the writers of an armed home run (refused in any other)
  bin/disk apply <list> --delete         deletes what that list names, if still unprotected and unused since
  bin/disk arm --by joe|coordinator [--home H] [--budget K=GB].. | disarm [--home H]
                                         writers then keep the home under budget themselves
  bin/disk runs [--all]                  run folders on the data disk: owner, size, lease
  bin/disk runs keep <run> --by <who> [--days N]     longer (an agent: 30 days at most)
  bin/disk runs close <run> [--delete] [--by joe|coordinator]   list it; with --delete, delete it
  bin/disk runs enforce --by joe|coordinator [--budget GB] [--off]   jobs are refused while the folders are over
The policy: hifipushie/disk.py, disk_protect.py, disk_runs.py (their docstrings are the spec)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import disk, disk_protect, disk_runs, disk_scratch
from .disk import GB


def _home(a) -> Path:
    h = Path(a.home) if a.home else disk.home_dir()
    if not h.is_dir():
        raise disk_protect.Refused(f"no home {h}; pass --home")
    return Path(os.path.realpath(h))


def _budgets(pairs) -> dict:
    out = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        if k not in disk.KINDS:
            raise disk_protect.Refused(f"no kind {k!r}: {', '.join(disk.KINDS)}")
        out[k] = float(v)
    return out


def _table(sweeps: list) -> list:
    out = [f"{'kind':15s} {'GB':>7s} {'budget':>7s} {'would go':>9s}  stays although over budget"]
    for s in sweeps:
        why: dict = {}
        for k, v in s.kept.items():
            k = "shared by links" if k.startswith("linked from") else k
            why[k] = why.get(k, 0) + v
        out.append(f"{s.kind:15s} {s.total / GB:7.2f} {s.budget / GB:7.2f} {sum(e.bytes for e in s.go) / GB:9.2f}  " +
                   "; ".join(f"{v / GB:.2f} GB {k}" for k, v in sorted(why.items(), key=lambda x: -x[1])))
    out.append(f"{'total':15s} {sum(s.total for s in sweeps) / GB:7.2f} {'':7s} "
               f"{sum(e.bytes for s in sweeps for e in s.go) / GB:9.2f}")
    held = sorted(((v, k[12:]) for s in sweeps for k, v in s.kept.items() if k.startswith("linked from")), reverse=True)
    return out + [f"  {v / GB:.2f} GB held by the link {k}" for v, k in held[:8]]


def _folders(home: Path, n: int = 12) -> list:
    sizes = {m.name: sum(e.stat(follow_symlinks=False).st_blocks * 512 for e, ln in disk_protect.walk(m) if not ln)
             for m in disk._dirs(home)}
    top = sorted(sizes.items(), key=lambda x: -x[1])
    return [f"  {v / GB:7.2f} GB {k}" for k, v in top[:n]] + \
        [f"  {sum(v for _, v in top[n:]) / GB:7.2f} GB in {max(0, len(top) - n)} others"]


def report(a) -> int:
    home = _home(a)
    print(f"{home}: {'ARMED: writers evict past a budget' if disk.armed(home) else 'not armed: nothing is deleted'}; "
          f"{shutil.disk_usage(home).free / GB:.0f} GB free")
    print("\n".join(_table(disk.plan(home, list(disk.KINDS)))))
    print("retired_stages go only by name (bin/disk plan --kind retired_stages): their caches, never a scene.blend.\n"
          "by folder:\n" + "\n".join(_folders(home)))
    return 0


def plan(a) -> int:
    home = _home(a)
    sweeps = disk.plan(home, a.kind, budgets=_budgets(a.budget))
    f = disk.write_list(home, sweeps)
    print("\n".join(_table(sweeps)))
    print(f"list: {f}\nnothing deleted. next: read it, then bin/disk apply {f} --delete")
    return 0


def apply(a) -> int:
    d = json.loads(Path(a.list).read_text())
    n = sum(len(k["entries"]) for k in d["kinds"])
    b = sum(e["bytes"] for k in d["kinds"] for e in k["entries"])
    if not a.delete:
        print(f"{n} entries, {b / GB:.2f} GB in {d['home']}; nothing deleted (pass --delete)")
        return 0
    print(f"freed {disk.apply_list(a.list) / GB:.2f} of the list's {b / GB:.2f} GB")
    return 0


def sweep(a) -> int:
    disk.sweep(_home(a), a.kind, log=print)
    return 0


def arm(a) -> int:
    home, on = _home(a), a.cmd == "arm"
    if on and a.by not in disk_runs.APPROVERS:
        raise disk_protect.Refused("arming a home is Joe's or the coordinator's, after reading a plan's list: --by joe|coordinator")
    disk.set_policy(home, on, a.by if on else None, _budgets(a.budget) if on else {})
    print(f"{home}: {'armed' if on else 'disarmed'}")
    return 0


# ---------------------------------------------------------------- run folders
def _run_line(n: str, r: dict) -> str:
    who = r.get("owner") or {}
    state = "before leases" if r.get("before_leases") else "EXPIRED" if disk_runs.expired(r) else "leased"
    last = time.strftime("%Y-%m-%d", time.localtime(r["written"])) if r.get("written") else "?"
    return (f"{r.get('bytes', 0) / GB:8.2f} GB  {n:28s} {state:13s} last write {last}  {who.get('branch', '')} "
            f"{who.get('session', '')} {'kept by ' + r['kept_by'] if r.get('kept_by') else ''}").rstrip()


def runs(a) -> int:
    if a.what in ("keep", "close") and not a.run:
        raise disk_runs.DiskRefused(f"name the run folder to {a.what}")
    if a.what == "close":
        return close(a)
    if a.what == "keep":
        disk_runs.keep(a.run, a.by or "agent", a.days)
        print(f"{a.run}: kept {a.days:g} days")
        return 0
    if a.what == "enforce":
        disk_runs.settle(a.by or "", a.budget, not a.off)
        print("not enforced" if a.off else "enforced: jobs are refused while the run folders are over budget")
        return 0
    disk_runs.measure()
    with disk_runs.ledger() as d:
        rows = sorted(d["runs"].items(), key=lambda x: -x[1].get("bytes", 0))
        print(f"{disk_runs.total(d) / GB:.1f} GB in {len(rows)} run folders, budget "
              f"{float(d.get('budget_gb') or disk_runs.BUDGET_GB):g} GB "
              f"({'enforced' if d.get('enforce') else 'said, not enforced'}); {len(disk_runs.due(d))} leases over")
    print("\n".join(_run_line(n, r) for n, r in (rows if a.all else rows[:25])))
    return 0


def close(a) -> int:
    """Delete one run folder: never a permanent one; one from before leases, or kept by Joe or the coordinator, only
    by them; never one that is linked into, named in approved.json, holds a git checkout, or is in use."""
    name = a.run
    if name not in disk_runs.folders():
        raise disk_runs.DiskRefused(f"{name!r} is no run folder of {disk_runs.root()} (permanent ones are never closed)")
    with disk_runs.ledger() as d:
        disk_runs.register(d)
        r = dict(d["runs"][name])
    if (r.get("before_leases") or r.get("kept_by") in disk_runs.APPROVERS) and a.by not in disk_runs.APPROVERS:
        raise disk_runs.DiskRefused(f"{name} is {'kept by ' + r['kept_by'] if r.get('kept_by') else 'from before leases'}: "
                                    "its deletion is Joe's or the coordinator's (--by)")
    top = disk_runs.root() / name
    why = _run_stays(top)
    if why:
        raise disk_runs.DiskRefused(f"{name} stays: {why}")
    files = [(p, p.lstat().st_size) for t, _, fs in os.walk(top) for p in (Path(t) / f for f in fs)]
    lst = disk_runs.root() / ".disk" / f"close-{name}-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    lst.write_text("".join(f"{s}\t{p}\n" for p, s in files))
    size = sum(s for _, s in files) / GB
    if not a.delete:
        print(f"{name}: {len(files)} files, {size:.2f} GB, listed in {lst}; nothing deleted (pass --delete)")
        return 0
    shutil.rmtree(top)
    with disk_runs.ledger() as d:
        disk_runs.register(d)
        d.setdefault("closed", []).append({"run": name, "gb": round(size, 2), "by": a.by or "agent",
                                           "when": time.strftime("%Y-%m-%d %H:%M"), "list": str(lst)})
    print(f"{name}: deleted, {size:.2f} GB; the list: {lst}")
    return 0


def _run_stays(top: Path) -> str | None:
    real = os.path.realpath(top)
    for t, ds, fs in os.walk(top):
        if ".git" in ds or ".git" in fs:
            return f"a git checkout is in it ({t})"
    homes = {os.path.realpath(h) for h in [disk.home_dir(), *(c / "workspace" for c in disk_protect.checkouts())]
             if h.is_dir()}
    for h in homes:
        for s in disk_protect.approved(Path(h)):
            p = os.path.realpath(s if os.path.isabs(s) else os.path.join(h, s))
            if p == real or p.startswith(real + "/"):
                return f"approved.json names {s}"
    for r in {*homes, *map(str, disk_protect.roots(top))}:
        for e, is_link in disk_protect.walk(r, files=False):
            if is_link and not e.path.startswith(real + "/") and (os.path.realpath(e.path) + "/").startswith(real + "/"):
                return f"{e.path} links into it"
    pids = disk_scratch.users(top)
    return f"in use by process {pids[0]}" if pids else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bin/disk", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("report", "plan", "sweep", "arm", "disarm"):
        p = sub.add_parser(n)
        p.add_argument("--home")
        if n in ("plan", "arm"):
            p.add_argument("--budget", action="append")
        if n in ("plan", "sweep"):
            p.add_argument("--kind", action="append", choices=list(disk.KINDS))
        if n == "arm":
            p.add_argument("--by")
    p = sub.add_parser("apply")
    p.add_argument("list")
    p.add_argument("--delete", action="store_true")
    p = sub.add_parser("runs")
    p.add_argument("what", nargs="?", choices=["keep", "close", "enforce", "list"], default="list")
    p.add_argument("run", nargs="?")
    p.add_argument("--by")
    p.add_argument("--days", type=float, default=disk_runs.LEASE_DAYS)
    p.add_argument("--budget", type=float)
    for f in ("delete", "all", "off"):
        p.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args(argv)
    try:
        return {"report": report, "plan": plan, "sweep": sweep, "apply": apply, "runs": runs, "arm": arm, "disarm": arm}[a.cmd](a)
    except (disk_protect.Refused, disk_runs.DiskRefused) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
