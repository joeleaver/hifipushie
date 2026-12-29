"""A test run always counts against the machine's shared limit. bin/capped starts a command inside hifipushie.slice (10
cores and 34 GB for all agents' jobs together), but a plain `pytest` never went through it: one took 14 cores beside a
full suite (2026-12-28). conftest calls `join` first thing: the running process moves itself into the slice, as its own
scope with capped's memory cap, and everything it starts later is born there. Thread counts stay as they are, so no
result changes. Without systemd (another OS, a container) the run goes on unlimited."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SLICE = "hifipushie.slice"
# (the slice's own limits, as bin/capped sets them on every start: the first run after a boot may be this one)
LIMITS = ["MemoryMax=34G", "MemorySwapMax=0", "CPUWeight=20", "CPUQuota=1000%"]
UNITS = {"M": 2**20, "G": 2**30}


def inside() -> bool:
    try:
        return f"/{SLICE}/" in Path("/proc/self/cgroup").read_text()
    except OSError:
        return False


def cap_bytes(cap: str) -> int:
    m = re.fullmatch(r"(\d+)([MG])", cap)
    return int(m[1]) * UNITS[m[2]] if m else 12 * UNITS["G"]


def join() -> bool:
    """Move this process into the slice, unless bin/capped or an earlier call did. True: it is inside now."""
    if inside():
        return True
    pid = str(os.getpid())
    move = ["busctl", "--user", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
            "org.freedesktop.systemd1.Manager", "StartTransientUnit", "ssa(sv)a(sa(sv))", f"hifipushie-pytest-{pid}.scope",
            "fail", "5", "PIDs", "au", "1", pid, "Slice", "s", SLICE,
            "MemoryMax", "t", str(cap_bytes(os.environ.get("CAP", "12G"))), "MemorySwapMax", "t", "0",
            "OOMPolicy", "s", "continue", "0"]
    try:
        subprocess.run(["systemctl", "--user", "set-property", "--runtime", SLICE, *LIMITS], capture_output=True, timeout=10)
        said = subprocess.run(move, capture_output=True, text=True, timeout=10).stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        said = str(e)
    for _ in range(40):  # (the call answers when the job is queued, a moment before the process has moved)
        if inside():
            return True
        if said:
            break
        time.sleep(0.05)
    print(f"run_slice: NOT in {SLICE}, this run has no CPU or memory limit: {said or 'the move never happened'}", file=sys.stderr)
    return False
