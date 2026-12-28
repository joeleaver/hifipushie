"""DRESS SETTLE: one fitted garment settled under gravity by ZOZO (dress_build's last stage; clothing unjam M0 / M1).

    write_job(folder, res, g, label) -> arrays    settle(folder, res, g, label, progress) -> {"V", "Vprev", "seconds"}

res is pattern_form.on_form's result, already through the pattern gate with lifts=True. The job is one stage: FRAMES
of gravity on the posed body, seams sewn, the cloth colliding with itself. No pins, holds or carried pieces: the body's
contact is the only support. The start is the fit moved off the body with its laps kept in order (settle_start.clear);
the rest is the flat pattern, made pieces (interfaced ones) resting as they start. ZOZO cannot start a face past its
strain limit, and a fit starts some there: those vertices get a local limit (in.npz releaseIdx) from which they contract
to the flat rest. cloth_job.require_pattern_gate opens the solver only on the gate's own record.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

FRAMES = 144     # ZOZO frames (M0, M1: what is left to move by then is under a millimetre a frame)
SNAP = 24        # a snapshot every so many frames


def flat_rest(res: dict, X: np.ndarray, g: dict) -> tuple[np.ndarray, np.ndarray]:
    """(the shape each vertex rests in: the flat pattern, made pieces as they start in X; the mask of made vertices)."""
    from . import cloth
    M = res["mesh"]
    made = cloth.made_pieces(M, cloth.interfacing(res["pieces"], M))
    is_made = np.isin(np.asarray(M["piece"]), [list(M["names"]).index(n) for n in made])
    rest = np.c_[np.asarray(M["uv"], float), np.zeros(len(X))]
    rest[is_made] = X[is_made]
    return rest, is_made


def write_job(folder: Path, res: dict, g: dict, label: str) -> dict:
    """The job folder ZOZO reads (in.npz, job.json, the gate's keys). Returns the arrays; "rest" is flat_rest's, for
    the stretch reading, and is not written: the solver makes the same one from uv and the start."""
    from . import cloth, cloth_job as cj, cloth_zozo, folds, settle_start
    M, Bp, body = res["mesh"], res["pieces"], res["body"]
    F, names = np.asarray(M["F"], np.int64), list(M["names"])
    stiff = cloth.interfacing(Bp, M)
    made = cloth.made_pieces(M, stiff)
    X, _ = settle_start.clear(M, np.asarray(res["A"], float), body, g, made)
    rest, is_made = flat_rest(res, X, g)
    lim = cloth.strain_limit_of(g)
    over = (cloth_zozo._start_stretch(rest, X, F) > 1.0 + lim) & ~is_made[F].all(1)
    arrays = dict(X=X, uv=np.asarray(M["uv"], float), F=F, sew=np.asarray(M["sew"], np.int64).reshape(-1, 2),
                  stitch=np.asarray(M["stitch"], np.int64).reshape(-1, 2), stiff=np.asarray(stiff, float),
                  piece=np.asarray(M["piece"], np.int64), pins=np.zeros(0, np.int64), bodyV=np.asarray(body.V, float),
                  bodyT=np.asarray(body.T, np.int64), releaseIdx=np.unique(F[over]).astype(np.int64))
    if M.get("folds"):
        arrays["fold"] = folds.weights(M)
        arrays["bend_rest"] = folds.bend_reference(M, np.c_[arrays["uv"], np.zeros(len(X))], Bp.get("faces"))
    cfg = {"fabric": res["fabric"], "name": label, "placement": "smooth", "made": made,
           "wraps": {n: Bp["pieces"][n]["wrap"].get("to", "torso") for n in names}}
    if declared := cloth.declared_pieces(Bp, names):
        cfg["declared"] = declared
    if lim > 0.05:  # (the solver's own default)
        cfg["strain_limit"] = lim
    if g.get("zozo"):
        cfg["zozo"] = dict(g["zozo"])
    jc = cj.job_config(cfg, names)
    jc["stages"] = [{"name": "settle", "frames": FRAMES, "gravity": 1, "sew": True, "self_collision": True, "fixed": [],
                     "body": True}]
    jc["snap"] = SNAP
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    np.savez(folder / "in.npz", **arrays)
    (folder / "job.json").write_text(json.dumps(jc, indent=1, default=cj._jsonable))
    cj.write_gate_keys(folder, res["gate_keys"])
    return dict(arrays, rest=rest)


def settle(folder: Path, res: dict, g: dict, label: str, progress) -> dict:
    """write_job, then ZOZO (it waits for the machine's heavy slot itself). Raises when the gate's record does not open
    the solver, or the solver fails."""
    from . import cloth_job as cj
    arrays = write_job(folder, res, g, label)
    cj.require_pattern_gate(Path(folder))
    t = time.time()
    out, _ = cj.run_zozo(Path(folder), progress)
    V = np.asarray(out["V"], float)
    if V.shape != arrays["X"].shape or not np.isfinite(V).all():
        raise RuntimeError("the solver returned cloth that is not a shape (missing or infinite vertices)")
    return {"V": V, "Vprev": None if out.get("Vprev") is None else np.asarray(out["Vprev"], float), "rest": arrays["rest"],
            "seconds": round(time.time() - t)}
