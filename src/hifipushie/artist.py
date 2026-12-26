"""hifipushie as an oxidegen artist: the `sculpt` artist of the Art Department, run as a LOCAL RUNNER.

    uv run hifipushie-artist                 (token in $OXIDEGEN_RUNNER_TOKEN or ~/.config/hifipushie/runner-token)

The runner dials out to the department (oxidegen's artist/1 contract, docs/artist-contract.md §10) and pulls work:
register -> heartbeat (a thread) -> long-poll `next` -> run the task -> post its result. Nothing listens.

- Capabilities are derived from the live tool registry (`mcp.list_tools()`), so new tools show up by themselves,
  through a small policy table (`POLICY`): `name` is the session's subject, host paths are dropped (inputs arrive as
  library versions, outputs leave as task files), tools that make no sense for a department are left out.
- A session (`_open` ... `_close`) gets its own workspace (work_root/<session id>, HIFIPUSHIE_HOME for the tools)
  and its own worker subprocess (artist_worker.py) in its own process group: a cancel kills the whole group,
  Blender included, and the next task starts a fresh worker. The live-Blender socket is off (HIFIPUSHIE_NO_LIVE).
- Standalone hifipushie (the MCP server) is untouched: this is only an extra entry point.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
from dataclasses import dataclass, field
from pathlib import Path

from .artist_caps import (EXCLUDE, FILLS, POLICY, SAFE_FOLDER, SUBJECTLESS_OK, PAINTED, Policy, _host_path_param, capabilities,  # noqa: F401
                          capability, instructions)
from .artist_dept import (PROGRESS_SECS, Canceled, Department, HTTPError, Unauthorized, Worker, WorkerDied, packs_state,  # noqa: F401
                          refetch_packs)
from .artist_files import Files, _questions, _role, _safe, _stamps  # noqa: F401
from .artist_machine import artist_version, equipment, gpu_info, gpu_note, gpu_probe  # noqa: F401

log = logging.getLogger("hifipushie.artist")

CONTRACT = "artist/1"
ARTIST = "sculpt"
DEFAULT_URL = "https://oxidegen.jkbase.app"
SAFE_NAME = re.compile(r"[A-Za-z0-9_\-]+")
EXIT_UNAUTHORIZED = 77  # the department refused the token: don't retry (systemd: RestartPreventExitStatus)
DISCONNECTED = "This computer was disconnected; run hifipushie-artist setup to connect again."

# ---------------------------------------------------------------------------------------------- config

@dataclass
class Config:
    url: str = DEFAULT_URL
    token: str = ""
    name: str = ""
    work_root: Path = Path("~/.cache/hifipushie-artist").expanduser()
    assets: str | None = None
    mode: str = "local"
    preload: list = field(default_factory=list)
    probe: bool = False  # run the GPU/EEVEE readiness probe before registering (hosted boxes)
    updater: object = None  # artist_update.Updater (a local install that follows the department's pinned sha)
    update_failed: str | None = None  # a sha that couldn't be switched to (hosted start), reported in heartbeats


def hosted_config(env=None) -> Config:
    """A hosted box's config: env only (no token file, no flags needed). Raises ValueError naming what's missing."""
    env = os.environ if env is None else env
    missing = [k for k in ("OXIDEGEN_URL", "OXIDEGEN_RUNNER_TOKEN") if not env.get(k, "").strip()]
    if missing:
        raise ValueError(f"hosted mode needs {' and '.join(missing)} in the environment")
    return Config(url=env["OXIDEGEN_URL"].strip(), token=env["OXIDEGEN_RUNNER_TOKEN"].strip(),
                  name=env.get("OXIDEGEN_RUNNER_NAME", "").strip() or f"hosted-{socket.gethostname()}",
                  work_root=Path(env.get("HIFIPUSHIE_ARTIST_WORK") or "/work").expanduser(),
                  assets=env.get("HIFIPUSHIE_ASSETS") or None, mode="hosted", probe=True)


def _token(arg: str | None, token_file: str | None) -> str:
    if arg:
        return arg.strip()
    if os.environ.get("OXIDEGEN_RUNNER_TOKEN"):
        return os.environ["OXIDEGEN_RUNNER_TOKEN"].strip()
    p = Path(token_file).expanduser() if token_file else token_path()
    if p.exists():
        return p.read_text().strip()
    return ""


def _assets_default() -> str | None:
    """Where the third-party packs (GNM, MakeHuman) are: the runner's HIFIPUSHIE_ASSETS, else the person's usual
    HIFIPUSHIE_HOME/_templates (a session's HIFIPUSHIE_HOME is its own workspace, so it can't be found from there)."""
    if os.environ.get("HIFIPUSHIE_ASSETS"):
        return os.environ["HIFIPUSHIE_ASSETS"]
    for home in (os.environ.get("HIFIPUSHIE_HOME"), str(Path.cwd() / "workspace")):
        if home and (Path(home) / "_templates").is_dir():
            return str(Path(home) / "_templates")
    return None


# ---------------------------------------------------------------------------------------------- the runner

@dataclass
class Session:
    id: str
    kind: str
    name: str
    ws: Path
    worker: Worker | None = None


class Runner(Files):
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.dept = Department(cfg.url, cfg.token)
        self.caps, self.left_out = capabilities(cfg.preload)
        self.gpu = gpu_probe() if cfg.probe else None
        if self.gpu is not None:
            log.info("GPU probe: eevee %s, workbench %s (%s)", self.gpu["eevee"], self.gpu["workbench"],
                     self.gpu.get("renderer") or "no renderer")
            if self.gpu["eevee"] != "ok":
                for c in self.caps:
                    if c["tool"] in PAINTED:
                        c["needs"]["gpu"] = True
        self.cap_of = {c["tool"]: c for c in self.caps}
        self.exit_code = 0
        self.updater = cfg.updater
        self.wanted = None  # (sha, repo) the department wants this runner to run
        self.runner_id: str | None = None
        self.heartbeat_secs = 15.0
        self.poll_secs = 25.0
        self.progress_secs = PROGRESS_SECS
        self.session: Session | None = None
        self.task_id: str | None = None
        self.task_msg: str | None = None
        self.cancels: set[str] = set()
        self.lock = threading.Lock()
        self.need_register = threading.Event()
        self.uploaded: set[str] = set()
        self.stop = threading.Event()
        # Asset packs: checked now (quick: checksums); a damaged or outdated pack is refetched in the background and
        # the runner registers NOT READY meanwhile (equipment.packs.ok false: the department offers it no sessions).
        self.packs = packs_state(cfg.assets)
        if not self.packs["ok"]:
            log.warning("asset packs not usable: %s", self.packs["problems"])
            if cfg.assets:
                threading.Thread(target=self._refetch_packs, daemon=True, name="packs").start()

    def _refetch_packs(self):
        err = refetch_packs(self.cfg.assets, list(self.packs["problems"]))
        state = packs_state(self.cfg.assets)
        if err:
            state.setdefault("problems", {}).setdefault("fetch", []).append(err)
            log.error("asset packs: could not refetch (%s); this runner stays NOT READY. Fix: "
                      "HIFIPUSHIE_ASSETS=%s hifipushie-assets fetch, then restart the runner", err, self.cfg.assets)
        else:
            log.info("asset packs: %s", "refetched, ready" if state["ok"] else f"still not usable: {state['problems']}")
        self.packs = state
        self.need_register.set()  # tell the department (re-registering is how equipment changes)

    # -- registration and heartbeat

    def register(self):
        eq = equipment(self.cfg.work_root)
        if self.gpu is not None:
            eq.update(eevee=self.gpu["eevee"], workbench=self.gpu["workbench"], gpu_renderer=self.gpu.get("renderer"),
                      gpu_backend=self.gpu.get("backend"))
        eq["packs"] = {"ok": self.packs["ok"], "problems": self.packs["problems"]}
        body = {"name": self.cfg.name, "artist": ARTIST, "artist_version": artist_version(), "contract": CONTRACT,
                "mode": self.cfg.mode, "equipment": eq, "capabilities": self.caps,
                "instructions": instructions() + gpu_note(self.gpu)}
        if self._update_failed():
            body["update_failed"] = self._update_failed()
        try:
            r = self.dept.request("POST", "/v1/runners/register", body)
        except HTTPError as e:
            if e.status in (401, 403):
                raise Unauthorized(f"the department refused this runner's token (HTTP {e.status}: {e.body[:200]})")
            raise
        self.runner_id = r["runner_id"]
        self._wanted(r)
        if self.updater:
            self.updater.confirm()
        self.heartbeat_secs = float(r.get("heartbeat_secs") or 15)
        self.poll_secs = float(r.get("poll_secs") or 25)
        self.need_register.clear()
        self.uploaded.clear()
        if self.session:  # re-registering ends the department's side of it ("runner_restarted")
            log.info("re-registered: dropping session %s", self.session.id)
            self._drop_session()
        write_status({"state": "registered", "runner_id": self.runner_id, "name": self.cfg.name,
                      "url": self.cfg.url, "at": time.time(), "version": artist_version(), "pid": os.getpid()})
        log.info("registered %s as runner %s (%d capabilities; left out: %s)", self.cfg.name, self.runner_id,
                 len(self.caps), ", ".join(f"{k} ({v})" for k, v in self.left_out.items()) or "none")

    def _heartbeat_loop(self):
        last = 0.0
        while not self.stop.wait(0.2):  # (heartbeat_secs is only known after registering)
            rid = self.runner_id
            if not rid or self.need_register.is_set() or time.monotonic() - last < self.heartbeat_secs:
                continue
            last = time.monotonic()
            with self.lock:
                body = {"task": self.task_id, "message": self.task_msg}
            if self._update_failed():
                body["update_failed"] = self._update_failed()
            try:
                r = self.dept.request("POST", f"/v1/runners/{rid}/heartbeat", body) or {}
            except HTTPError as e:
                if e.status in (401, 403, 404):  # (re-registering tells a revoked token from a forgotten runner)
                    self.need_register.set()
                log.warning("heartbeat: %s", e)
                continue
            except OSError as e:
                log.warning("heartbeat: %s", e)
                continue
            with self.lock:
                self.cancels |= set(r.get("cancel") or [])
            self._wanted(r)

    def _wanted(self, reply):
        from .artist_update import wanted
        w = wanted(reply)
        if w:
            self.wanted = w

    def _update_failed(self) -> str | None:
        return (self.updater.last_failed() if self.updater else None) or self.cfg.update_failed

    def _maybe_update(self):
        """Idle (no session, no task): follow the department's pinned sha, or roll back a switch that never
        registered. On a switch this process becomes the new version (exec)."""
        u = self.updater
        if u is None or self.session is not None or self.task_id is not None:
            return
        if u.overdue(self.runner_id is not None):
            log.error("this version (%s) didn't register within a minute of the update: rolling back", u.current[:12])
            u.rollback("didn't register after the switch")
            self.shutdown()
            u.reexec()
        if u.due(self.wanted) and u.update(self.wanted) is None:
            self.shutdown()
            u.reexec()

    # -- main loop

    def run(self):
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        backoff = 1.0
        while not self.stop.is_set():
            try:
                if self.runner_id is None or self.need_register.is_set():
                    self.register()
                task = self.dept.request("POST", f"/v1/runners/{self.runner_id}/next", {},
                                         timeout=self.poll_secs + 15)
                backoff = 1.0
            except Unauthorized as e:
                log.error("%s: stopping", e)
                write_status({"state": "unauthorized", "name": self.cfg.name, "url": self.cfg.url,
                              "at": time.time(), "error": str(e)})
                self.exit_code = EXIT_UNAUTHORIZED
                break
            except HTTPError as e:
                if e.status in (401, 403, 404):
                    log.warning("department forgot this runner (%s): registering again", e.status)
                    self.need_register.set()
                else:
                    log.warning("next: %s", e)
                self.stop.wait(backoff)
                backoff = min(backoff * 2, 60)
                continue
            except OSError as e:
                log.warning("department unreachable: %s", e)
                self._maybe_update()
                self.stop.wait(backoff)
                backoff = min(backoff * 2, 60)
                continue
            if task:
                self.handle(task)
            else:
                self._maybe_update()
        self.shutdown()

    def shutdown(self):
        self.stop.set()
        if self.session:
            self._drop_session()

    # -- tasks

    def handle(self, task: dict):
        tid = task["task_id"]
        with self.lock:
            self.task_id, self.task_msg = tid, f"{task.get('tool')} for session {task.get('session_id')}"
        t0 = time.monotonic()
        try:
            res = self._dispatch(task)
        except Canceled:
            res = {"status": "canceled", "content": [], "error": None}
        except WorkerDied as e:
            res = _error(str(e), retryable=True)
        except HTTPError as e:
            res = _error(f"department: {e}", retryable=True)
        except Exception as e:  # (the runner reports, it doesn't fall over)
            log.exception("task %s", tid)
            res = _error(f"{type(e).__name__}: {e}")
        if res.get("status") == "error":  # in runner.log too: the department's copy is one task among many
            log.warning("task %s (%s) failed: %s", tid, task.get("tool"), (res.get("error") or {}).get("message"))
        if task.get("tool") == "_open" and res.get("status") != "ok" and self.session \
                and self.session.id == task.get("session_id"):
            self._drop_session()  # an open that failed (e.g. hydrating) leaves nothing behind
        res.setdefault("content", [])
        res.setdefault("files", [])
        res.setdefault("error", None)
        res.setdefault("questions", None)
        res["metering"] = {"wall_secs": round(time.monotonic() - t0, 3)}
        try:
            self.dept.request("POST", f"/v1/tasks/{tid}/result", res)
        except HTTPError as e:
            log.warning("result of %s: %s", tid, e)
        except OSError as e:
            log.warning("result of %s: %s", tid, e)
        with self.lock:
            self.task_id = self.task_msg = None
            self.cancels.discard(tid)

    def _dispatch(self, task: dict) -> dict:
        tool = task["tool"]
        if tool == "_open":
            return self._open(task)
        s = self.session
        if s is None or s.id != task["session_id"]:
            return _error(f"session {task['session_id']} isn't open on this runner")
        if tool == "_close":  # the workspace goes before the result says so
            self._drop_session()
            return {"status": "ok", "content": [{"type": "text", "text": "closed"}]}
        cap = self.cap_of.get(tool)
        if cap is None:
            return _error(f"no tool {tool!r} on this artist")
        if s.kind not in cap["subject_kinds"]:
            return _error(f"{tool} works on a {' or '.join(cap['subject_kinds'])}; this session's subject "
                          f"{s.name!r} is a {s.kind}")
        args = dict(task.get("args") or {})
        bad = sorted(set(args) - set(cap["input_schema"].get("properties", {})))
        if bad:
            return _error(f"{tool}: unknown argument(s) {bad}")
        if tool == "snapshot":
            return self._snapshot(task, bool(args.get("look", True)))
        pol = POLICY.get(tool, Policy())
        for p, rx in pol.restrict.items():
            if args.get(p) is not None and not (isinstance(args[p], str) and re.fullmatch(rx, args[p])):
                return _error(f"{tool}: {p} {args[p]!r} isn't allowed here (a name, not a path)")
        for p, sub in pol.under.items():  # names of the session's own folders -> their paths
            if p not in args:
                continue
            names = args[p] if isinstance(args[p], list) else [args[p]]
            paths = []
            for n in names:
                if not (isinstance(n, str) and re.fullmatch(SAFE_FOLDER, n)):
                    return _error(f"{tool}: {p} {n!r} isn't allowed here (a folder name, not a path)")
                d = s.ws / sub / n
                if not d.is_dir():
                    have = sorted(q.name for q in (s.ws / sub).glob("*") if q.is_dir()) if (s.ws / sub).is_dir() else []
                    return _error(f"{tool}: no folder {n!r} in this session (it has: {', '.join(have) or 'none'})")
                paths.append(str(d))
            args[p] = paths if isinstance(args[p], list) else paths[0]
        out = s.ws / "_artist" / "out" / _safe(task["task_id"])
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        args = self._refs(task, args)  # library versions anywhere in the arguments, then those in a parameter of their own
        for new, (param, _) in pol.inputs.items():
            given = args.pop(new, None)
            if new in (task.get("inputs") or {}):
                args[param] = str(self._fetch_input(task, new))
            elif given is not None or new in cap["input_schema"].get("required", []):
                return _error(f"{tool}: {new} takes a library version id, \"<id>\" or \"<id>/<role>\" (a file of that version)")
        files_dir = out / "files"
        fill = FILLS.get(tool, pol.fill)
        for param, how in fill.items():
            if how == "obj":
                files_dir.mkdir(exist_ok=True)
                args[param] = str(files_dir / f"{s.name}.obj")
            elif how == "png":  # a picture the tool also returns inline: scratch, not a task file
                args[param] = str(out / f"{_safe(param)}.png")
            elif how.startswith("ws:"):
                (s.ws / how[3:]).mkdir(parents=True, exist_ok=True)
                args[param] = str(s.ws / how[3:])
            else:
                files_dir.mkdir(exist_ok=True)
                args[param] = str(files_dir)
        if tool not in SUBJECTLESS_OK:  # every other offered tool takes the subject's name (capability())
            args["name"] = s.name
        before = _stamps(s.ws / pol.collect) if pol.collect else {}
        rep = self._call(task, {"op": "call", "tool": tool, "args": args, "out": str(out / "content")})
        if not rep.get("ok"):
            return _error(rep.get("error") or "the tool failed")
        content, questions = self._content(rep["content"])
        files = []
        if files_dir.is_dir():
            files = self._files(files_dir)
        if pol.collect:
            files += self._files(s.ws / pol.collect, unchanged=before, keep=pol.keep)
        if files_dir.is_dir() or (pol.collect and files):
            files += self._spec_files()
        res = {"status": "ok", "content": content, "files": files}
        if questions is not None:
            res.update(status="needs_input", questions=questions)
        return res

    def _call(self, task: dict, req: dict) -> dict:
        s = self.session
        if s.worker is None or not s.worker.alive():
            s.worker = Worker(s.ws, self.cfg.assets, self.cfg.preload)
        tid = task["task_id"]

        def tick(due: bool) -> bool:
            with self.lock:
                if tid in self.cancels:
                    return True
            if not due:
                return False
            msg = self._progress_line()
            with self.lock:
                self.task_msg = msg or self.task_msg
            try:
                r = self.dept.request("POST", f"/v1/tasks/{tid}/progress",
                                      {"fraction": None, "message": msg or f"{req.get('tool', req['op'])} running"})
                return bool((r or {}).get("cancel"))
            except (HTTPError, OSError) as e:
                log.warning("progress: %s", e)
                return False

        try:
            return s.worker.ask(req, tick, self.progress_secs)
        except (Canceled, WorkerDied):
            s.worker = None  # restarted lazily for the next task
            raise

    def _progress_line(self) -> str | None:
        s = self.session
        base = s.ws / "terrain" / s.name if s.kind == "terrain" else s.ws / s.name
        p = base / "progress.log"
        try:
            lines = p.read_text(errors="replace").strip().splitlines()
        except OSError:
            return None
        return lines[-1][:500] if lines else None

    # -- session framing

    def _open(self, task: dict) -> dict:
        args = task.get("args") or {}
        subj = args.get("subject") or {}
        kind, name = subj.get("kind"), subj.get("name")
        if kind not in ("model", "terrain"):
            return _error(f"subject kind {kind!r}: this artist works on a model or a terrain")
        if not isinstance(name, str) or not SAFE_NAME.fullmatch(name) or name.startswith("_"):
            return _error(f"subject name {name!r}: letters, digits, _ and - only")
        wsname = str(args.get("workspace") or task["session_id"])
        if not SAFE_NAME.fullmatch(wsname):
            return _error(f"workspace {wsname!r} isn't a safe directory name")
        if self.session:
            log.warning("_open while session %s is open: dropping it", self.session.id)
            self._drop_session()
        ws = self.cfg.work_root / wsname
        shutil.rmtree(ws, ignore_errors=True)
        ws.mkdir(parents=True)
        self.session = Session(task["session_id"], kind, name, ws)
        text = f"ready: {kind} {name} (new)"
        if subj.get("version"):
            if "spec" not in (task.get("inputs") or {}):
                self._drop_session()
                return _error("the subject has a version but no spec input to hydrate from")
            raw = self._fetch_input(task, "spec").read_bytes()
            try:
                spec = json.loads(raw)
            except ValueError as e:
                self._drop_session()
                return _error(f"the subject's spec isn't JSON: {e}")
            # the department says which library version this is (asset, number, uuid, whether it's the approved one:
            # subject.from); a bare id read like an unrelated asset in sculpt_history
            src = (subj.get("from") or {}).get("summary") or f"library version {subj['version']}"
            rep = self._call(task, {"op": "hydrate", "kind": kind, "name": name, "spec": spec,
                                    "note": f"hydrated from {src}"})
            if not rep.get("ok"):
                self._drop_session()
                return _error(f"hydrating {name}: {rep.get('error')}")
            text = f"ready: {rep['text']} (from {src})"
        return {"status": "ok", "content": [{"type": "text", "text": text}]}

    def _drop_session(self):
        s, self.session = self.session, None
        if s is None:
            return
        if s.worker is not None:
            s.worker.kill()
        shutil.rmtree(s.ws, ignore_errors=True)

    def _snapshot(self, task: dict, look: bool) -> dict:
        s = self.session
        if not self._spec_path().exists():
            return _error(f"nothing to snapshot: {s.kind} {s.name} has no spec yet")
        spec_file = self._spec_file()
        content = [{"type": "text", "text": f"snapshot of {s.kind} {s.name}"}]
        if look:
            out = s.ws / "_artist" / "out" / _safe(task["task_id"])
            shutil.rmtree(out, ignore_errors=True)
            if s.kind == "terrain":
                req = {"op": "call", "tool": "look_terrain", "args": {"name": s.name, "map": True, "size": 800}}
            else:
                req = {"op": "call", "tool": "look",
                       "args": {"name": s.name, "paint": False, "size": 384, "resolution": 128}}
            rep = self._call(task, {**req, "out": str(out / "content")})
            if rep.get("ok"):
                imgs, _ = self._content([c for c in rep["content"] if c["type"] == "image"])
                content += imgs
                # the look also as a file (role "preview"): a snapshot published to the library then carries its
                # image, so a sculpt WIP shows in dailies and gets reviewed on it (it reached dailies spec-only)
                files = [{"role": "preview", "filename": f"preview{i or ''}.{'png' if im['mime'] == 'image/png' else 'jpg'}",
                          "blob": im["blob"], "mime": im["mime"]} for i, im in enumerate(imgs)]
                return {"status": "ok", "content": content, "files": [spec_file] + files}
            content.append({"type": "text", "text": f"(no look: {rep.get('error')})"})
        return {"status": "ok", "content": content, "files": [spec_file]}


def _error(message: str, retryable: bool = False) -> dict:
    return {"status": "error", "content": [], "error": {"message": message, "retryable": retryable}}


COMMANDS = ("run", "setup", "login", "logout", "install", "uninstall", "status", "probe")


def run_parser(prog: str = "hifipushie-artist") -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0],
                                 epilog="other commands: " + ", ".join(COMMANDS[1:]) + " (hifipushie-artist <command> -h)")
    ap.add_argument("--mode", choices=("local", "hosted"), default=os.environ.get("OXIDEGEN_RUNNER_MODE") or "local",
                    help="local (default; your machine) or hosted (a department-rented box: config from env only, "
                         "OXIDEGEN_RUNNER_MODE)")
    ap.add_argument("--url", default=None, help="the department (OXIDEGEN_URL, else the saved one, else "
                                                f"{DEFAULT_URL})")
    ap.add_argument("--token", default=None, help="runner token (default $OXIDEGEN_RUNNER_TOKEN, else --token-file)")
    ap.add_argument("--token-file", default=None, help="default ~/.config/hifipushie/runner-token")
    ap.add_argument("--name", default=None, help="runner name, stable per machine (default: the saved one, else the "
                                                 "hostname)")
    ap.add_argument("--work-root", default=None, help="session workspaces live under here (HIFIPUSHIE_ARTIST_WORK, "
                                                      "default ~/.cache/hifipushie-artist)")
    ap.add_argument("--assets", default=None, help="third-party asset packs (default $HIFIPUSHIE_ASSETS, else "
                                                   "./workspace/_templates or $HIFIPUSHIE_HOME/_templates)")
    ap.add_argument("--dir", default=None, help="the runner's directory from `setup` (<project>/.oxidegen/runner: "
                                                "config, token, logs, workspaces; OXIDEGEN_RUNNER_DIR)")
    ap.add_argument("--capabilities", action="store_true", help="print the capabilities and exit")
    ap.add_argument("-v", "--verbose", action="store_true")
    return ap


def _logging(verbose: bool = False):
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(message)s")


def local_config(a) -> Config:
    """A local runner's config: flags, then env, then what `setup` saved (runner.json), then defaults."""
    saved = saved_settings()
    url = a.url or os.environ.get("OXIDEGEN_URL") or saved.get("url") or DEFAULT_URL
    name = a.name or os.environ.get("HIFIPUSHIE_ARTIST_NAME") or saved.get("name") or socket.gethostname()
    d = runner_dir()
    work = a.work_root or os.environ.get("HIFIPUSHIE_ARTIST_WORK") or (d / "work" if d else
                                                                      "~/.cache/hifipushie-artist")
    from .artist_update import Updater
    return Config(url=url, token=_token(a.token, a.token_file), name=name, work_root=Path(work).expanduser(),
                  assets=a.assets or saved.get("assets") or _assets_default(),
                  updater=Updater.for_this_install(d, saved.get("git_repo") or ""))


RUNNER_DIR: Path | None = None  # a runner set up by `setup` (<project>/.oxidegen/runner): its config, token, state


def runner_dir() -> Path | None:
    if RUNNER_DIR is not None:
        return RUNNER_DIR
    d = os.environ.get("OXIDEGEN_RUNNER_DIR")
    return Path(d).expanduser().resolve() if d else None


def config_dir() -> Path:
    return runner_dir() or Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser() / "hifipushie"


def token_path() -> Path:
    d = runner_dir()
    return d / "token" if d else config_dir() / "runner-token"


def status_path() -> Path:
    """The runner's own last state (`setup` waits on it): <runner dir>/status.json, else
    $XDG_STATE_HOME/hifipushie/runner-status.json."""
    if runner_dir():
        return runner_dir() / "status.json"
    return Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state").expanduser() / "hifipushie" / "runner-status.json"


def write_status(d: dict) -> None:
    try:
        p = status_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(p)
    except OSError as e:
        log.debug("status file: %s", e)


def saved_settings() -> dict:
    try:
        return json.loads((config_dir() / "runner.json").read_text())
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None):
    global RUNNER_DIR
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "probe":  # (the update check runs it: Blender renders with this version)
        print(json.dumps(gpu_probe()))
        return
    if argv and argv[0] in COMMANDS[1:]:
        from . import artist_setup
        sys.exit(artist_setup.main(argv))
    if argv and argv[0] == "run":
        argv = argv[1:]
    a = run_parser().parse_args(argv)
    if a.dir:
        RUNNER_DIR = Path(a.dir).expanduser().resolve()
    _logging(a.verbose)
    if a.capabilities:
        caps, left = capabilities()
        print(json.dumps({"capabilities": caps, "left_out": left}, indent=1))
        return
    if a.mode == "hosted":
        try:
            cfg = hosted_config()
        except ValueError as e:
            log.error("%s", e)
            sys.exit(2)
        for flag in ("url", "token", "token_file", "name", "work_root"):
            if getattr(a, flag):
                log.warning("hosted mode takes its config from the environment: --%s ignored", flag.replace("_", "-"))
        cfg.update_failed = hosted_start_update(cfg)
    else:
        cfg = local_config(a)
        if not cfg.token:
            log.error("no runner token (none in OXIDEGEN_RUNNER_TOKEN or %s). %s", token_path(), DISCONNECTED)
            sys.exit(EXIT_UNAUTHORIZED)
    if not cfg.assets:
        log.warning("no asset packs found (GNM, MakeHuman): bases with heads/bodies from them will fail; "
                    "pass --assets or set HIFIPUSHIE_ASSETS")
    log.info("hifipushie-artist (%s, %s mode) -> %s as %s", artist_version(), cfg.mode, cfg.url, cfg.name)
    runner = Runner(cfg)
    signal.signal(signal.SIGTERM, lambda *_: runner.stop.set())
    try:
        runner.run()
    except KeyboardInterrupt:
        runner.shutdown()
    if runner.exit_code == EXIT_UNAUTHORIZED:
        if cfg.mode == "local":
            log.error(DISCONNECTED)
            print(DISCONNECTED, file=sys.stderr)
        sys.exit(EXIT_UNAUTHORIZED)


def hosted_start_update(cfg: Config) -> str | None:
    """A hosted box runs the department's pinned sha (OXIDEGEN_WANTED_VERSION) if it differs from the baked one:
    installed over a copy of the image's venv and run as a child. Returns None when there's nothing to do; when
    the child ran, exits with its code; when the update failed (install, check, or no registration within 60 s),
    returns the failed sha so the baked version runs and reports it."""
    from . import artist_update as U
    want = os.environ.get("OXIDEGEN_WANTED_VERSION", "").strip()
    if not want or os.environ.get("OXIDEGEN_UPDATE_CHILD") or U.same(want, U.running_sha()):
        return None
    repo = os.environ.get("OXIDEGEN_WANTED_REPO") or U.DEFAULT_REPO
    log.info("the department wants %s (baked %s): installing it", want[:12], U.running_sha()[:12])
    py, why = U.hosted_update(want, repo, cfg.work_root)
    if py is None:
        log.error("update to %s failed: %s; running the baked version", want[:12], why)
        return want
    started = time.time()
    env = {k: v for k, v in os.environ.items() if k != "HIFIPUSHIE_GIT_SHA"}  # (the child's sha is its own)
    child = subprocess.Popen([str(py), "-m", "hifipushie.artist"], env={**env, "OXIDEGEN_UPDATE_CHILD": "1"})
    signal.signal(signal.SIGTERM, lambda *_: child.terminate())
    registered = False
    while child.poll() is None:
        if not registered:
            try:
                st = json.loads(status_path().read_text())
                registered = st.get("state") == "registered" and st.get("at", 0) >= started
            except (OSError, ValueError):
                pass
            if not registered and time.time() - started > U.CONFIRM_SECS + 30:  # (+ its own GPU probe)
                log.error("%s didn't register in time: stopping it, running the baked version", want[:12])
                child.terminate()
                try:
                    child.wait(30)
                except subprocess.TimeoutExpired:
                    child.kill()
                return want
        time.sleep(0.5)
    if child.returncode == EXIT_UNAUTHORIZED or registered:
        sys.exit(child.returncode)
    log.error("%s exited %s before registering; running the baked version", want[:12], child.returncode)
    return want


if __name__ == "__main__":
    main()
