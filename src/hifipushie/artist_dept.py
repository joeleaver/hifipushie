"""The runner's two ends: the department's HTTP API (Department), and a session's own tool process (Worker). Also the asset packs' state."""
from __future__ import annotations

import json
import logging
import os
import queue
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("hifipushie.artist")
PROGRESS_SECS = 10.0


def packs_state(assets: str | None) -> dict:
    """The REQUIRED asset packs (assets.json, not the optional ones) checked against THIS version's manifest:
    {"ok", "problems": {pack: [first few]}, "dir"}. A version update can change a pack's files (MakeHuman's
    hand-made weights, 2026-10-05) while the directory the runner was set up with stays as it was."""
    if not assets:
        return {"ok": False, "problems": {"assets": ["no asset packs directory (HIFIPUSHIE_ASSETS)"]}, "dir": None}
    os.environ["HIFIPUSHIE_ASSETS"] = assets
    from . import assets as packs
    try:
        required = [n for n, p in packs.manifest().items() if not p.get("optional")]
        probs = {n: v[:5] for n, v in packs.verify(required).items() if v}
    except (OSError, ValueError) as e:
        probs = {"assets": [f"{type(e).__name__}: {e}"]}
    return {"ok": not probs, "problems": probs, "dir": assets}


def refetch_packs(assets: str, names: list[str]) -> str | None:
    """Download what is missing or damaged in these packs (by checksum, into the runner's packs directory); the
    error text when it couldn't."""
    os.environ["HIFIPUSHIE_ASSETS"] = assets
    from . import assets as packs
    try:
        packs.fetch([n for n in names if n in packs.manifest()], log=lambda m: log.info("packs: %s", m))
    except Exception as e:  # (network, a changed source: the runner stays not ready and says so)
        return f"{type(e).__name__}: {e}"
    return None


class HTTPError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


class Unauthorized(Exception):
    """The department refused the runner's token (401/403): retrying won't help."""


class Department:
    def __init__(self, url: str, token: str):
        self.base = url.rstrip("/")
        self.token = token

    def request(self, method: str, path: str, body=None, raw: bytes | None = None, ctype: str | None = None,
                timeout: float = 30.0):
        url = path if path.startswith(("http://", "https://")) else self.base + path
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(url, data=data, method=method)
        if self.token:  # (pairing and the install manifest are public)
            req.add_header("Authorization", f"Bearer {self.token}")
        if data is not None:
            req.add_header("Content-Type", ctype or "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                payload = r.read()
                status = r.status
        except urllib.error.HTTPError as e:
            raise HTTPError(e.code, e.read().decode(errors="replace")) from None
        if status == 204 or not payload:
            return None
        return json.loads(payload)

    def get_bytes(self, path: str, timeout: float = 300.0) -> bytes:
        url = path if path.startswith(("http://", "https://")) else self.base + path
        req = urllib.request.Request(url)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise HTTPError(e.code, e.read().decode(errors="replace")) from None


# ---------------------------------------------------------------------------------------------- worker

class Canceled(Exception):
    pass


class WorkerDied(Exception):
    pass


class Worker:
    """A session's tool process, in its own process group (cancel = kill the group, Blender children included)."""

    def __init__(self, workspace: Path, assets: str | None, preload: list[str]):
        self.ws = workspace
        logf = workspace / "_artist" / "worker.log"
        logf.parent.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("OXIDEGEN_")}  # the token stays here
        env.update(HIFIPUSHIE_HOME=str(workspace), HIFIPUSHIE_NO_LIVE="1")
        env.pop("BLENDER_MCP_PORT", None)
        if assets:
            env["HIFIPUSHIE_ASSETS"] = assets
        if preload:
            env["HIFIPUSHIE_ARTIST_PRELOAD"] = ",".join(preload)
        rfd, wfd = os.pipe()
        self._log = open(logf, "ab")
        self.proc = subprocess.Popen([sys.executable, "-m", "hifipushie.artist_worker", str(wfd)], cwd=workspace,
                                     env=env, stdin=subprocess.PIPE, stdout=self._log, stderr=self._log,
                                     pass_fds=(wfd,), start_new_session=True)
        os.close(wfd)
        self.pgid = self.proc.pid  # start_new_session: the worker leads its own group
        self.replies: queue.Queue = queue.Queue()
        self._rf = os.fdopen(rfd, "r")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self._rf:
            try:
                self.replies.put(json.loads(line))
            except ValueError:
                continue
        self.replies.put(None)  # the worker is gone

    def alive(self) -> bool:
        return self.proc.poll() is None

    def ask(self, req: dict, tick=None, tick_secs: float = PROGRESS_SECS) -> dict:
        """Send a request and wait for its reply. tick() runs every tick_secs while waiting and every 0.25 s checks
        for a cancel: it returns True to cancel (then the group is killed and Canceled raised)."""
        self.proc.stdin.write((json.dumps(req) + "\n").encode())
        self.proc.stdin.flush()
        last = time.monotonic()
        while True:
            try:
                rep = self.replies.get(timeout=0.25)
            except queue.Empty:
                rep = ...
            if rep is None:
                self.kill()
                raise WorkerDied(f"the worker exited ({self.proc.returncode}); log: {self._tail()}")
            if rep is not ...:
                return rep
            due = time.monotonic() - last >= tick_secs
            if tick and tick(due):
                self.kill()
                raise Canceled()
            if due:
                last = time.monotonic()

    def _tail(self) -> str:
        try:
            return (self.ws / "_artist" / "worker.log").read_text(errors="replace")[-600:]
        except OSError:
            return ""

    def kill(self):
        try:
            os.killpg(self.pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        try:
            self._log.close()
        except OSError:
            pass
