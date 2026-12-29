"""tests/run_slice.py: a process started outside the shared slice ends up in it, and so does what it starts."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import run_slice


def test_a_process_outside_joins_and_its_children_follow():
    if not (shutil.which("systemd-run") and run_slice.inside()):
        pytest.skip("no systemd user slice here")
    code = ("import subprocess, run_slice; print(run_slice.inside(), run_slice.join()); "
            "print(subprocess.run(['cat', '/proc/self/cgroup'], capture_output=True, text=True).stdout)")
    # (app.slice: outside ours, as a shell's plain pytest is)
    p = subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--slice=app.slice", sys.executable,
                        "-c", code], cwd=Path(__file__).parent, capture_output=True, text=True, timeout=30)
    first, child = p.stdout.split("\n", 1)
    assert first == "False True", p.stderr
    assert f"/{run_slice.SLICE}/" in child
