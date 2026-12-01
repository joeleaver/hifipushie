"""bin/disk: what is on the disk, what may go, and deleting it on purpose.
  bin/disk report [--home H]             by kind (budget, total, what would go, why the rest stays) and the biggest
                                         models; deletes nothing
  bin/disk plan [--home H] [--kind K].. [--budget K=GB]..
                                         writes the list of what would go to <home>/_disk/ and prints it; deletes nothing
  bin/disk approve <list> --by joe|coordinator
                                         records that Joe or the coordinator read that list (its bytes, by hash).
                                         NOT FOR AGENTS: --by proves nobody, and an agent's own record is void
  bin/disk apply <list> --delete         deletes what an approved list names, if still unprotected and unused since
  bin/disk arm <list> --by joe|coordinator [--budget K=GB].. | disarm [--home H]
                                         writers then keep the list's home under budget themselves; the list must have
                                         been approved and applied. NOT FOR AGENTS
  bin/disk sweep [--home H] [--kind K]..  what the writers of an armed home run (refused in any other)
  bin/disk runs [--all]                  run folders on the data disk: owner, size, lease
  bin/disk runs keep <run> --by <who> [--days N]     longer (an agent: 30 days at most)
  bin/disk runs close <run> [--by joe|coordinator]   records "finished, may be deleted" (the owner's session); deletes
                                         nothing: Joe or the coordinator does, by hand
  bin/disk runs enforce --by joe|coordinator [--budget GB] [--off]   jobs are refused while the folders are over
The policy: hifipushie/disk.py and the disk_* modules (their docstrings are the spec)."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

from . import disk, disk_kinds, disk_lists, disk_protect, disk_runs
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
             for m in disk_kinds._dirs(home)}
    top = sorted(sizes.items(), key=lambda x: -x[1])
    return [f"  {v / GB:7.2f} GB {k}" for k, v in top[:n]] + \
        [f"  {sum(v for _, v in top[n:]) / GB:7.2f} GB in {max(0, len(top) - n)} others"]


def report(a) -> int:
    home = _home(a)
    print(f"{home}: {'ARMED: writers evict past a budget' if disk.armed(home) else 'not armed: nothing is deleted'}; "
          f"{shutil.disk_usage(home).free / GB:.0f} GB free")
    print("\n".join(_table(disk.plan(home, list(disk.KINDS)))))
    for d in (home / "_disk").glob("trash-*"):
        print(f"{d}: an interrupted sweep's; the next write, sweep or bin/disk recover puts it back")
    print("retired_stages go only by name (bin/disk plan --kind retired_stages): their caches, never a scene.blend; image_ids never.\n"
          "by folder:\n" + "\n".join(_folders(home)))
    return 0


def plan(a) -> int:
    home = _home(a)
    sweeps = disk.plan(home, a.kind, budgets=_budgets(a.budget))
    print("\n".join(_table(sweeps)))
    f = disk_lists.write(home, sweeps)
    print(f"list: {f}\nnothing deleted. next: Joe or the coordinator reads it and records it (bin/disk approve {f}); an agent "
          f"must not. Then bin/disk apply {f} --delete")
    return 0


def approve(a) -> int:
    print(f"{a.list}: recorded as approved by {a.by} (sha256 {disk_lists.approve(a.list, a.by)[:12]})")
    return 0


def apply(a) -> int:
    d, _ = disk_lists.read(a.list)
    n = sum(len(k["entries"]) for k in d["kinds"])
    b = sum(e["bytes"] for k in d["kinds"] for e in k["entries"])
    if not a.delete:
        print(f"{n} entries, {b / GB:.2f} GB in {d['home']['path']}; nothing deleted (pass --delete)")
        return 0
    print(f"freed {disk.apply_list(a.list) / GB:.2f} of the list's {b / GB:.2f} GB")
    return 0


def sweep(a) -> int:
    """(Its output is what `wrote` reports when the last line isn't DONE.)"""
    if os.environ.get(disk.BOUNDED):
        disk.bound_process()
    disk.sweep(_home(a), a.kind, log=print)
    print(disk.DONE, flush=True)
    return 0


def recover(a) -> int:
    """What an interrupted sweep left goes back (armed or not; only what it had decided goes, and only if armed)."""
    out = disk.recover(_home(a))
    print("another sweep of this home is running" if out is None else "\n".join(out) or "nothing to recover")
    return 0


def arm(a) -> int:
    if a.by not in disk_runs.APPROVERS:
        raise disk_protect.Refused(f"arming a home takes --by joe|coordinator: {disk_lists.WHOSE}")
    home = Path(disk_lists.needs_applied(a.list)["home"]["path"])
    disk.set_policy(home, True, a.by, _budgets(a.budget))
    for f in (home / "_disk").glob("*.checked"):
        f.unlink()
    print(f"{home}: armed")
    return 0


def disarm(a) -> int:
    home = _home(a)
    disk.set_policy(home, False, None, {})
    print(f"{home}: disarmed")
    return 0


# ---------------------------------------------------------------- run folders
def _run_line(n: str, r: dict) -> str:
    who = r.get("owner") or {}
    state = "CLOSED" if r.get("closed") else "before leases" if r.get("before_leases") else "EXPIRED" if disk_runs.expired(r) else "leased"
    last = time.strftime("%Y-%m-%d", time.localtime(r["written"])) if r.get("written") else "?"
    return (f"{r.get('bytes', 0) / GB:8.2f} GB  {n:28s} {state:13s} last write {last}  {who.get('branch', '')} "
            f"{who.get('session', '')} {'kept by ' + r['kept_by'] if r.get('kept_by') else ''}").rstrip()


def runs(a) -> int:
    if a.what in ("keep", "close") and not a.run:
        raise disk_runs.DiskRefused(f"name the run folder to {a.what}")
    if a.what == "close":
        disk_runs.close(a.run, a.by or "agent")
        print(f"{a.run}: finished, may be deleted (recorded; nothing deleted: that is Joe's or the coordinator's)")
        return 0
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
        rows = sorted(disk_runs.here(d).items(), key=lambda x: -x[1].get("bytes", 0))
        print(f"{disk_runs.total(d) / GB:.1f} GB in {len(rows)} run folders, budget "
              f"{float(d.get('budget_gb') or disk_runs.BUDGET_GB):g} GB "
              f"({'enforced' if d.get('enforce') else 'said, not enforced'}); {len(disk_runs.due(d))} leases over or closed")
    print("\n".join(_run_line(n, r) for n, r in (rows if a.all else rows[:25])))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bin/disk", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("report", "plan", "sweep", "recover", "disarm"):
        p = sub.add_parser(n)
        p.add_argument("--home")
        if n == "plan":
            p.add_argument("--budget", action="append")
        if n in ("plan", "sweep"):
            p.add_argument("--kind", action="append", choices=list(disk.KINDS))
    for n in ("approve", "apply", "arm"):
        p = sub.add_parser(n)
        p.add_argument("list")
        if n == "apply":
            p.add_argument("--delete", action="store_true")
        else:
            p.add_argument("--by")
        if n == "arm":
            p.add_argument("--budget", action="append")
    p = sub.add_parser("runs")
    p.add_argument("what", nargs="?", choices=["keep", "close", "enforce", "list"], default="list")
    p.add_argument("run", nargs="?")
    p.add_argument("--by")
    p.add_argument("--days", type=float, default=disk_runs.LEASE_DAYS)
    p.add_argument("--budget", type=float)
    for f in ("all", "off"):
        p.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args(argv)
    try:
        return {"report": report, "plan": plan, "sweep": sweep,
                "approve": approve, "apply": apply, "runs": runs, "recover": recover, "arm": arm, "disarm": disarm}[a.cmd](a)
    except (disk_protect.Refused, disk_runs.DiskRefused) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
