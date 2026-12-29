"""DRESS JOB: dress_build's worker, its folder and the garment's record of sims.

    ask(model, garment, spec, waive) -> (folder, status)    the job for exactly these inputs, started once
    python -m hifipushie.dress_job <model> <garment> <key>  the worker (under bin/capped)

A job is keyed by content (`job_key`): the body, the garment's cloth entry without its colour, the waivers and
store.BUILD_VERSION, and the code and data the result comes from (FIT_CODE, BUILD_CODE, by content). The same inputs find
the same job, running or finished; changed inputs, or a changed tool, start a new one. A job runs on
the spec it was asked with (input.json), not on whatever the model holds later.

Stages: drafting (the flat rows, half a minute: a pattern that fails stops here, before the slow fit) -> fitting
(pattern_form.on_form) -> checking (pattern_gate.pattern_gate, which writes the record the solver asks for) -> settling
(dress_settle, one ZOZO sim) -> reading -> done. Ends: done, gate_failed (no sim ran), refused (nothing to build: said
why), superseded (a newer design was asked before this one's sim), failed (a fault of the tool or the machine: told once,
the next same call tries again).

Folders, under <workspace>/<model>/dress/<garment>/: record.json (the key asked last, every sim: finished or failed, its
facts), fits/<key>.pkl (the fit alone, without the waivers: a new waiver doesn't fit again; the last KEEP_FITS), and
jobs/<key>/ (input.json, status.json, worker.log, start.pkl, drape.pkl, zozo/ until the sim has finished)."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import pickle
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from . import chain_jobs as cj
from .dress_check import by_row

RUNNING = ("queued", "drafting", "fitting", "checking", "settling", "reading")
ENDS = ("done", "gate_failed", "refused", "superseded", "failed")
KEEP_FITS = 3
HERE = Path(__file__).parent
# What a fit, and what a build beyond its fit, comes from: a fix to any of these must not be answered with the old cloth
# (the start's repair changed what the solver got and BUILD_VERSION, which is the mesh's, stayed). test_dress_build walks
# the imports from here: a module the stages reach is listed, or named there with the reason it can't change a build.
FIT_CODE = (
    # the design and its draft
    "garment_design.py", "garment_reads.py", "garment_blocks.py", "garment_kb.json", "design_*.py", "cloth_designs.json",
    "cloth_checklist.json", "cloth_check.py", "pattern.py", "pattern_[!g]*.py", "freesewing*", "draft_*.py", "draft_own_run.mjs",
    "tailor.py", "measure_defs.py",
    # the fit
    "cloth.py", "cloth_detail.py", "cloth_job.py", "cloth_layers.py", "cloth_made.py", "cloth_reference.py", "cloth_release.py", "cloth_workflow.py",
    "garment_pull.py", "folds.py", "bending.py", "closures.py", "drape.py", "hanger.py", "structure_outline.py", "rig_template.py",
    # the body's surface (its own versions, base.VERSION and onemesh.VERSION, aren't BUILD_VERSION)
    "base*.py", "onemesh*.py", "makehuman.py", "headfit.py", "anthro.py", "gnmloops.py", "humanstyle.py", "shoulderdrop.py",
    "skin_fill.py", "retopo.py", "retopo_patches.py", "retopo_warp.py", "human_mesh.npz", "head_axes.npz", "head_fields.npz", "makehuman_lm68.json",
    "growth.json", "templates/*.npz", "templates/*.json")
BUILD_CODE = ("settle_*.py", "dress_job.py", "dress_check.py", "dress_settle.py", "dress_facts.py", "pattern_gate*.py",
              "cloth_zozo.py")
START_GRACE = 10.0  # s a job may be "queued" without a worker's number: ask() is just starting it
CAPPED = "/mnt/data/hifipushie/bin/capped"
SIM_CAP = "4G"   # ZOZO's own memory cap for one garment on one body (M0 / M1's settles ran in it)
JOB_CAP = "5G"   # the worker with the solver inside it


class Refused(ValueError):
    """This design can't be built by this route: the text says why and what to do."""


def folder(model: str, garment: str) -> Path:
    from . import store
    return store.HOME / model / "dress" / garment


def _sha(parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _code(names: tuple) -> str:
    """The files' content, read now: the worker starts from the disk, whatever this process loaded."""
    h = hashlib.sha1()
    for p in sorted({p for n in names for p in HERE.glob(n)}):
        h.update(p.name.encode() + b"\0" + p.read_bytes())
    return h.hexdigest()[:16]


def fit_key(spec: dict, garment: str) -> str:
    """What the fit depends on: the model without its clothes, this garment without its colour, the build's code."""
    from . import store
    return _sha([{k: v for k, v in spec.items() if k != "cloth"},
                 {k: v for k, v in spec["cloth"][garment].items() if k != "color"}, store.BUILD_VERSION, _code(FIT_CODE)])


def job_key(spec: dict, garment: str, waive: dict | None = None) -> str:
    return _sha([fit_key(spec, garment), waive or {}, _code(BUILD_CODE)])


# ------------------------------------------------------------------ the record


@contextlib.contextmanager
def _locked(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    with open(root / "lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def _write(p: Path, obj) -> None:
    t = p.with_suffix(f".{os.getpid()}.tmp")
    t.write_text(json.dumps(obj, indent=1, default=str))
    t.replace(p)


def _read_record(root: Path) -> dict:
    p = root / "record.json"
    return json.loads(p.read_text()) if p.exists() else {"current": None, "sims": []}


def record(root: Path) -> dict:
    """The garment's record, a sim whose worker is gone read as failed."""
    with _locked(root):
        rec = _read_record(root)
        for s in rec["sims"]:
            if s["result"] == "running" and live(root / "jobs" / s["key"]).get("stage") not in RUNNING:
                s.update(result="failed", error="the worker died during the sim")
        _write(root / "record.json", rec)
    return rec


def _log_sim(root: Path, key: str, **kw) -> None:
    """Start (result "running") or finish this job's sim in the record."""
    with _locked(root):
        rec = _read_record(root)
        mine = [s for s in rec["sims"] if s["key"] == key and s["result"] == "running"]
        if kw.get("result") == "running" or not mine:
            rec["sims"].append(dict(kw, key=key, time=time.strftime("%Y-%m-%d %H:%M:%S")))
        else:
            mine[-1].update(kw)
        _write(root / "record.json", rec)


def counts(rec: dict, key: str) -> dict:
    """{"n": this job's sim is the garment's n-th (None: it has none yet), "finished", "failed"}."""
    n = [i for i, s in enumerate(rec["sims"], 1) if s["key"] == key]
    return {"n": n[-1] if n else None, "finished": sum(s["result"] == "finished" for s in rec["sims"]),
            "failed": sum(s["result"] == "failed" for s in rec["sims"])}


def previous(rec: dict, key: str) -> dict | None:
    """The garment's most recent finished sim of another design."""
    return next((s for s in reversed(rec["sims"]) if s.get("facts") and s["key"] != key), None)


# ------------------------------------------------------------------ asking for a job


def born(pid) -> str | None:
    """When the process started, in the machine's ticks since boot: a number used again by another process isn't it."""
    try:
        return Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, TypeError, ValueError, IndexError):
        return None


def _working(st: dict, grace: float) -> bool:
    if st.get("pid") is None:
        return cj.elapsed(st) < grace if st.get("t0") else False
    return cj._alive(st["pid"]) and born(st["pid"]) == st.get("born")


def live(d: Path, grace: float = START_GRACE) -> dict:
    """The job's status; one whose worker died without a word, or never started, reads as failed."""
    st = cj.status(d)
    if st.get("stage") in RUNNING and not _working(st, grace) and (st := cj.status(d)).get("stage") in RUNNING:
        log = d / "worker.log"
        tail = log.read_text(errors="replace")[-300:].strip() if log.exists() else ""
        cj.write_status(d, stage="failed", error=f"the worker died while {st['stage']} ({tail or 'no output: killed, most likely for memory'})")
        st = cj.status(d)
    return st


def spawn(d: Path, model: str, garment: str, key: str) -> int:
    from . import store
    cmd = ([CAPPED] if os.path.exists(CAPPED) else []) + [sys.executable, "-m", "hifipushie.dress_job", model, garment, key]
    env = dict(os.environ, HIFIPUSHIE_HOME=str(store.HOME))
    env.setdefault("CAP", JOB_CAP)
    env.setdefault("HIFIPUSHIE_ZOZO_MEM", SIM_CAP)
    with open(d / "worker.log", "w") as log:
        return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=env).pid


def ask(model: str, garment: str, spec: dict, waive: dict | None = None) -> tuple[Path, dict]:
    """The job for these inputs: found, or started. A failed one that was told, or a superseded one, starts again."""
    root, key = folder(model, garment), job_key(spec, garment, waive)
    d = root / "jobs" / key
    with _locked(root):  # (two calls at once start one worker)
        rec = _read_record(root)
        rec["current"] = key
        _write(root / "record.json", rec)
        st = live(d, grace=0.0)  # (nobody else is starting it: the lock is ours)
        if not st or st["stage"] == "superseded" or (st["stage"] == "failed" and st.get("told")):
            d.mkdir(parents=True, exist_ok=True)
            for f in ("status.json", "start.pkl", "drape.pkl"):
                (d / f).unlink(missing_ok=True)
            shutil.rmtree(d / "look", ignore_errors=True)
            _write(d / "input.json", {"spec": dict(spec, cloth={garment: spec["cloth"][garment]}), "waive": waive or {}})
            cj.write_status(d, stage="queued", key=key, t0=time.time())
            try:
                pid = spawn(d, model, garment, key)
                cj.write_status(d, pid=pid, born=born(pid))
            except OSError as e:
                cj.write_status(d, stage="failed", at_stage="starting", error=f"no worker could be started: {type(e).__name__}: {e}")
            st = cj.status(d)
    return d, st


def asked(d: Path) -> dict:
    """What the job was asked with: {"spec", "waive"}."""
    p = d / "input.json"
    return json.loads(p.read_text()) if p.exists() else {"spec": {}, "waive": {}}


def design_of(d: Path, garment: str) -> dict:
    sheet = ((asked(d)["spec"].get("cloth") or {}).get(garment) or {}).get("design") or {}
    return {"kind": sheet.get("kind"), "from": sheet.get("from")}


def told(d: Path) -> None:
    """The caller has read this failure: the same call may try again."""
    cj.write_status(d, told=True)


# ------------------------------------------------------------------ the worker


def _dump(p: Path, obj) -> None:
    t = p.with_suffix(f".{os.getpid()}.tmp")
    with open(t, "wb") as fh:
        pickle.dump(obj, fh)
    t.replace(p)


def draft_rows(model: str, garment: str, spec: dict, waive: dict) -> tuple[list, dict]:
    """(the gate's rows that need no fit, the body's tape): the pattern drafted flat on this body."""
    from . import cloth, garment_design, pattern_form
    from .pattern_gate import reading_rows
    from .pattern_gate_flat import flat_rows
    raw = spec["cloth"][garment]
    g, design = cloth.expanded(raw), garment_design.resolve(raw["design"])
    body = cloth.Body(cloth.model_body(model, spec, raw, simulate=False))
    if not body.m["mm"]:
        raise Refused(f"{model}'s body can't be measured by a tailor's tape (no neck, limbs or pelvis found), so nothing "
                      "can be drafted for it")
    Bp = cloth.pieces(cloth._garment_for_sim(g), body.m["mm"])
    collar = [n for n, pc in Bp["pieces"].items() if garment_design.role_of(n, pc) in COLLAR_ROLES]
    if collar:
        raise Refused(f"the design drafts {', '.join(collar)}: dress_build makes the body without a collar only, so far. "
                      '"details": {"collar": "none"} on a shirt, a rib_neckband on a tee')
    knit = cloth.strain_limit_of({k: v for k, v in g.items() if k != "zozo"}) > pattern_form.KNIT_LIMIT
    rows = flat_rows(Bp, body, design["kind"], design, knit, dict(g, design=raw["design"]), None) + reading_rows(design["kind"], design, g, None)
    return rows, dict(body.m["mm"])


COLLAR_ROLES = ("collar_stand", "collar_fall", "hood")


def _check_waive(waive: dict, rows: list) -> None:
    unknown = sorted(k for k in waive if k not in {r["id"] for r in rows} and not k.startswith("start_"))
    if unknown:
        raise Refused(f"waive names no row of this garment's check: {', '.join(unknown)} (rows: {', '.join(r['id'] for r in rows)})")


def run(model: str, garment: str, key: str) -> dict:
    """The worker's stages on the job's own input; writes status.json as it goes and returns it."""
    root = folder(model, garment)
    d = root / "jobs" / key
    cj.write_status(d, pid=os.getpid(), born=born(os.getpid()))  # (its own word: the caller may have gone before writing it)
    try:
        _stages(model, garment, key, root, d)
    except Refused as e:
        cj.write_status(d, stage="refused", refused=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        cj.write_status(d, stage="failed", error=f"{type(e).__name__}: {str(e)[-900:]}", at_stage=cj.status(d).get("stage"))
    cj.write_status(d, seconds=cj.elapsed(cj.status(d)), peak_gb=round(cj._peak_gb(), 2))
    return cj.status(d)


def _stages(model, garment, key, root, d) -> None:
    from . import cloth, cloth_check, dress_facts, dress_settle, pattern_form, pattern_gate, resources, settle_start
    job = json.loads((d / "input.json").read_text())
    spec, waive = job["spec"], job["waive"]
    g = cloth.expanded(spec["cloth"][garment])
    say = lambda m: cj.write_status(d, note=str(m)[:200])

    def stage(nm: str) -> None:
        cj.write_status(d, stage=nm, note="")

    def stopped(rows: list, by: str) -> bool:
        cj.write_status(d, rows=rows)
        if cloth_check.verdict(rows, waive) != "FAIL":
            return False
        cj.write_status(d, stage="gate_failed", stopped_by=by)
        return True

    stage("drafting")
    with resources.heavy(f"dress {model}:{garment}: fit", log=say, kind="dress_fit", model=model):
        rows, tape = draft_rows(model, garment, spec, waive)
        waive = by_row(waive, rows)
        _check_waive(waive, rows)
        cj.write_status(d, tape=tape)
        if stopped(rows, "the flat pattern"):
            return
        stage("fitting")
        fit = root / "fits" / f"{fit_key(spec, garment)}.pkl"
        if fit.exists():
            res = pickle.loads(fit.read_bytes())
        else:
            res = pattern_form.on_form(model, garment, spec)
            fit.parent.mkdir(parents=True, exist_ok=True)
            _dump(fit, res)
            for old in sorted(fit.parent.glob("*.pkl"), key=lambda p: p.stat().st_mtime)[:-KEEP_FITS]:
                old.unlink(missing_ok=True)
        stage("checking")
        if np.isfinite(np.asarray(res["A"], float)).all():  # (the slow half of the check, kept for the gate, which reads the same start)
            say("clearing the fitted cloth off the body and pulling out what the fit left through other cloth (up to a few minutes)")
            settle_start.start(res, g)
            say("comparing the pattern and the start with the design")
        try:
            rec = pattern_gate.pattern_gate(model, garment, spec, waive=waive, res=res, lifts=True, log=print)
        except ValueError as e:  # (a waiver naming no row, a fit that isn't this garment's)
            raise Refused(str(e)) from e
        X, _, _ = settle_start.start(res, g)
        rest, _ = dress_settle.flat_rest(res, X, g)
        _dump(d / "start.pkl", dress_facts.pack(res, X, rest, rec["rows"]))
        if stopped(rec["rows"], "the fitted start"):
            return
    if _read_record(root)["current"] != key:
        cj.write_status(d, stage="superseded")
        return
    stage("settling")
    t = time.time()
    _log_sim(root, key, result="running")
    try:
        out = dress_settle.settle(d / "zozo", res, g, f"dress:{model}:{garment}:{key}", say)
    except BaseException as e:
        _log_sim(root, key, result="failed", error=f"{type(e).__name__}: {str(e)[-300:]}", seconds=round(time.time() - t))
        raise
    drape = dress_facts.pack(res, out["V"], out["rest"], rec["rows"], out["Vprev"])
    _dump(d / "drape.pkl", drape)
    _log_sim(root, key, result="finished", seconds=out["seconds"])
    stage("reading")
    facts = dress_facts.drape_facts(drape)
    _log_sim_facts(root, key, facts)
    shutil.rmtree(d / "zozo", ignore_errors=True)
    cj.write_status(d, stage="done", facts=facts, sim_seconds=out["seconds"], note="")


def _log_sim_facts(root: Path, key: str, facts: dict) -> None:
    with _locked(root):
        rec = _read_record(root)
        [s for s in rec["sims"] if s["key"] == key][-1]["facts"] = facts
        _write(root / "record.json", rec)


if __name__ == "__main__":
    st_ = run(*sys.argv[1:4])
    print(st_.get("stage"), st_.get("error") or "")
    sys.exit(1 if st_.get("stage") == "failed" else 0)
