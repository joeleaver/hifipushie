"""The written lists of what would go, and who approved them: <home>/_disk/<time>.json, and approvals.json beside them
({sha256 of the list's bytes: {by, date, applied}}), so that a list edited after its approval, or written since, has none.

On one machine nothing can prove who typed --by. An approval is what Joe or the coordinator recorded after reading the
list (as with bin/approve); an agent must not run `approve` or `arm`, and one it recorded itself is void."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .disk_protect import Refused

APPROVERS = ("joe", "coordinator")
WHOSE = ("only Joe's or the coordinator's own record counts, made after reading the list; an agent must not run it, "
         "whatever it passes as --by")


def identity(home) -> dict:
    """A home is this folder, not a copy of it (its _disk folder travels with cp -a)."""
    real = os.path.realpath(home)
    st = os.stat(real)
    return {"path": real, "dev": st.st_dev, "ino": st.st_ino}


def read_json(f, what: str) -> dict:
    """{} when there is none; anything but an object refuses."""
    try:
        d = json.loads(Path(f).read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Refused(f"{what} {f} is unreadable ({e})") from e
    if not isinstance(d, dict):
        raise Refused(f"{what} {f} is not an object")
    return d


def write_json(f, d: dict) -> None:
    f = Path(f)
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, indent=1))
    os.replace(tmp, f)


def write(home, sweeps: list) -> Path:
    """The list of what is to go, written before anything does. An empty one is none: approving it would say nothing."""
    if not any(s.go for s in sweeps):
        raise Refused("nothing is to go: an empty list is not written, and none can be approved, applied or armed on")
    d = Path(home) / "_disk"
    d.mkdir(exist_ok=True)
    f = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.json"
    n = 0
    while f.exists():
        n += 1
        f = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{n}.json"
    write_json(f, {"home": identity(home), "made": time.time(), "kinds": [
        {"kind": s.kind, "total": s.total, "budget": s.budget, "kept": s.kept,
         "entries": [{"path": os.path.relpath(e.path, home), "bytes": e.bytes, "used": e.used} for e in s.go]}
        for s in sweeps]})
    return f


def read(f) -> tuple:
    """(the list, its sha256): one read, so that what was approved is what is acted on."""
    try:
        raw = Path(f).read_bytes()
        d = json.loads(raw)
        [(k["kind"], k["total"], k["budget"], x["path"], x["bytes"], x["used"]) for k in d["kinds"] for x in k["entries"]]
        home = d["home"]
        if identity(home["path"]) != home:
            raise Refused(f"{f} was written for another folder than what is now {home['path']}")
    except (OSError, ValueError, KeyError, TypeError) as e:  # (a missing field: not one of ours)
        raise Refused(f"{f} is no list of bin/disk plan ({e!r})") from e
    if not any(k["entries"] for k in d["kinds"]):
        raise Refused(f"{f} lists nothing: it cannot be approved, applied or armed on")
    return d, hashlib.sha256(raw).hexdigest()


def _ledger(home) -> Path:
    return Path(home) / "_disk" / "approvals.json"


def approval(d: dict, sha: str) -> dict | None:
    home = d["home"]["path"]
    led = read_json(_ledger(home), "the approvals")
    got = (led.get("lists") or {}).get(sha) if led.get("home") == d["home"] else None
    return got if isinstance(got, dict) and got.get("by") in APPROVERS else None


def approve(f, by: str | None) -> str:
    d, sha = read(f)
    if by not in APPROVERS:
        raise Refused(f"approving a list takes --by joe|coordinator: {WHOSE}")
    home = d["home"]["path"]
    led = read_json(_ledger(home), "the approvals")
    if led.get("home") != d["home"]:
        led = {"home": d["home"], "lists": {}}
    led["lists"][sha] = {"by": by, "date": time.strftime("%Y-%m-%d %H:%M"), "list": str(f)}
    write_json(_ledger(home), led)
    return sha


def needs_approval(f) -> tuple:
    d, sha = read(f)
    if approval(d, sha) is None:
        raise Refused(f"{f} as it is now (sha256 {sha[:12]}) is not approved: bin/disk approve {f} --by joe|coordinator; {WHOSE}")
    return d, sha


def applied(d: dict, sha: str) -> None:
    home = d["home"]["path"]
    led = read_json(_ledger(home), "the approvals")
    led["lists"][sha]["applied"] = time.strftime("%Y-%m-%d %H:%M")
    write_json(_ledger(home), led)


def needs_applied(f) -> dict:
    """The list arming rests on: approved, and applied with --delete."""
    d, sha = needs_approval(f)
    if not approval(d, sha).get("applied"):
        raise Refused(f"{f} has not been applied: bin/disk apply {f} --delete, look at the home, then arm")
    return d
