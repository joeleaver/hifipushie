"""What the smoke run (bin/suite) needs around it: the machine's shared limit, the third-party packs, one scratch folder that
goes with the run, and the environment and cwd put back after every test."""
import importlib.util
import os
import subprocess
import tempfile
from pathlib import Path

import pytest
import run_slice

run_slice.join()  # (first: a plain pytest obeys bin/capped's shared CPU and memory limit too)

REPO = Path(__file__).parent.parent


def _main_checkout() -> Path:
    git = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, cwd=REPO)
    return Path(git.stdout.strip()).parent if git.returncode == 0 else REPO


# A worktree has no workspace/_templates: the main checkout's, unless the run names its own.
ASSETS = _main_checkout() / "workspace" / "_templates"
if not os.environ.get("HIFIPUSHIE_ASSETS") and ASSETS.is_dir():
    os.environ["HIFIPUSHIE_ASSETS"] = str(ASSETS)

# Every tempfile of the run, and of the processes it starts, in one marked folder that goes when the run ends (a killed
# run's goes at the next start).
if not os.environ.get("HIFIPUSHIE_TEST_SCRATCH"):  # (a process a test started: its scratch is inside ours)
    _spec = importlib.util.spec_from_file_location("hp_disk_scratch", REPO / "src" / "hifipushie" / "disk_scratch.py")
    _scratch = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_scratch)
    _made = _scratch.scratch("hp_test_", signals="die")
    os.environ.update(HIFIPUSHIE_TEST_SCRATCH=_made, TMPDIR=_made)
    tempfile.tempdir = None
# The run ledger stays off the real data disk, and no test's write measures or sweeps the checkout's own workspace
os.environ["HIFIPUSHIE_DATA"] = os.path.join(os.environ["HIFIPUSHIE_TEST_SCRATCH"], "data")
os.environ["HIFIPUSHIE_DISK"] = "0"
# (the smoke export's memory peaks: in the real record they would push out the real jobs' and lower their estimates)
os.environ["HIFIPUSHIE_HEAVY_PEAKS"] = os.path.join(os.environ["HIFIPUSHIE_TEST_SCRATCH"], "heavy_peaks.json")


@pytest.fixture(autouse=True)
def _test_restores_state():
    env, cwd = dict(os.environ), os.getcwd()
    yield
    os.environ.clear()
    os.environ.update(env)
    os.chdir(cwd)
