"""Google's photo fit as the START of a head from pictures (Joe, 2026-12-28: "Google as a starting point is a huge
improvement"; docs/notes/google_fit.md). GNM v4's Head Prediction finds 729 points of GNM's own surface on each picture
and fits one identity to all of them: it keeps small features of a face our class-mean start never recovered, and gets
some masses wrong (a pinched chin). So it is the start and the centre of the prior, never the result: block_in_solve
corrects it from the outlines, irises, lids and lips, with Google's points in its dense slot (dense="google").

  start_identity(views, mean)   -> the fitted identity, its overall SIZE put back at the class mean's
  landmarks(images)             -> Google's points per picture, as face_ruler_camera._dense_obs takes them

GNM v4's head has the arrays of the v3 head hifipushie carries, so its first 170 identity components are ours. The code,
weights and Python environment are an optional install outside the repo ($HIFIPUSHIE_GOOGLE_GNM; Apache 2.0):
docs/notes/google_fit.md "## Install". Results are cached by the pictures' content under <workspace>/_cache/googlefit."""
from __future__ import annotations

import functools
import hashlib
import json
import os
from pathlib import Path

import numpy as np

VERSION = 2                     # of the worker's method: part of every cache key
ENV = "HIFIPUSHIE_GOOGLE_GNM"
ROOT = "/mnt/data/hifipushie/gnm4"      # holds env/ (its Python) and hf/ (gnm_head.npz, glr_large/)
WORKER_GB = 4.0                 # a stage's declared peak
TIMEOUT = 1800                  # seconds a stage may run
UNSURE = 0.03                   # a picture is read when the network's median sigma is under this share of its points' span:
#                                 faces 0.002-0.004 (a quarter of the picture wide, a true profile), no face or one missed > 0.3
PRIOR = 0.01                    # Google's identity prior weight in its fit (its preset's own suits its GMR start)
LENS_SD = 0.003                 # a KNOWN lens in a Google start's camera fit: held (block_in_start's own 5 % let two phone
#                                 pictures drift to 0.67 x and 3.5 x their true focal length over a block-in)
# mm: what a point is trusted to, by region: least where Google was seen to go wrong or hair hides the skin
SIG_MM = {"chin": 2.0, "cheeks": 1.8, "forehead": 2.0, "ears": 2.5, "face_other": 2.0}
SIG_OTHER = 1.0
REGIONS = ("lids", "eyes", "lips", "brows", "mouth", "nose", "chin", "cheeks", "forehead")   # the regions the solve reads
SOLVE = {"dense_region_sig": False, "dense_floor": 1.0, "dense_neff": 200, "dense_regions": REGIONS}


def _root() -> Path:
    return Path(os.environ.get(ENV) or ROOT)


def missing() -> list:
    """What the install lacks ([] = ready)."""
    r = _root()
    return [str(p) for p in (r / "env/bin/python", r / "hf/gnm_head.npz", r / "hf/glr_large/model.tflite", r / "hf/glr_large/metadata.json")
            if not p.exists()]


def available() -> bool:
    return not missing()


class NoFace(ValueError):
    """Google's network finds no face in any of the pictures."""


def why_not(views: list, attach: str = "native") -> str:
    """Why a block-in of these views cannot start from the fit ("" = it can)."""
    if attach != "native":
        return "Google's fit is an identity of GNM's own head, and attach is not \"native\""
    if not views or not all(v.get("image") for v in views):
        return "not every view has its picture"
    return "" if available() else "Google's photo fit is not installed (docs/notes/google_fit.md \"## Install\")"


def _need():
    m = missing()
    if m:
        raise RuntimeError(f"Google's photo fit is not installed (missing {', '.join(m)}): docs/notes/google_fit.md "
                           f"\"## Install\", or set {ENV} to its folder. block_in_start(start=\"mean\") needs none of it")


def _cache() -> Path:
    from . import store
    d = store.HOME / "_cache" / "googlefit"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _key(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p).encode())
        h.update(b"|")
    return h.hexdigest()[:20]


def _upright(images: list) -> None:
    """A picture whose EXIF says it is stored turned is read turned by every reader here: refused by name."""
    from PIL import Image
    for f in images:
        with Image.open(f) as im:
            if im.getexif().get(274, 1) not in (0, 1):
                raise ValueError(f"{f}: stored turned (its EXIF orientation says how to show it); save it upright first "
                                 "(PIL.ImageOps.exif_transpose), then start again")


def _worker(stage: str, job: dict, outs: tuple) -> None:
    """Run one stage in Google's Python; `outs` = the job's output keys, written beside their final names and moved
    there once the stage is done (a killed stage leaves no half-written cache)."""
    import tempfile
    from . import resources
    final = {k: Path(job[k]) for k in outs}
    with resources.heavy(f"google fit: {stage}", gb=WORKER_GB), tempfile.TemporaryDirectory(dir=_cache()) as td:
        j = {**job, **{k: f"{td}/{p.name}" for k, p in final.items()}}
        Path(f"{td}/job.json").write_text(json.dumps(j))
        env = {**os.environ, "JAX_PLATFORMS": "cpu"}
        for k in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(k, None)
        # -P: not this package's folder on its path (our modules' names would hide its own)
        r = resources.run([str(_root() / "env/bin/python"), "-P", str(Path(__file__).with_name("googlefit_worker.py")), stage, f"{td}/job.json"],
                          env=env, capture_output=True, timeout=TIMEOUT)
        if r.returncode or not all(Path(j[k]).exists() for k in outs):
            tail = (r.stderr or b"").decode(errors="replace").strip().splitlines()[-6:]
            raise RuntimeError(f"Google's photo fit failed in its {stage!r} stage (exit {r.returncode}"
                               + (": killed, most often for memory" if r.returncode in (-9, 137) else "") + "): " + " / ".join(tail)[-900:])
        for k, p in final.items():
            os.replace(j[k], p)


def _landmark_files(images: list) -> tuple:
    """(points .npz, the fitter's inputs .pkl) for this set of pictures, made when not in the cache."""
    images = [str(Path(f).resolve()) for f in images]
    k = _key(VERSION, "lm", *[Path(f).read_bytes() for f in images])
    lm, pkl = _cache() / f"{k}_lm.npz", _cache() / f"{k}_in.pkl"
    if not (lm.exists() and pkl.exists()):
        _need()
        _upright(images)
        _worker("lm", {"models": str(_root() / "hf"), "images": images, "lm": str(lm), "pkl": str(pkl)}, ("lm", "pkl"))
    return k, lm, pkl


def fit(images: list, focals: list) -> dict:
    """Google's fit of ONE person's pictures, each through its given focal length (px). -> {"identity": (253,),
    "expression": (n, 383), "miss_px": (n,) the median landmark miss, "focal": (n,)}."""
    if not images or len(images) != len(focals):
        raise ValueError("google fit: one focal length per picture, one picture at least")
    lk, _, pkl = _landmark_files(images)
    focals = [round(float(f), 2) for f in focals]
    out = _cache() / f"{_key(VERSION, 'fit', lk, focals, PRIOR)}_fit.npz"
    if not out.exists():
        _need()
        _worker("fit", {"models": str(_root() / "hf"), "pkl": str(pkl), "focals": focals, "prior": PRIOR, "fit": str(out)}, ("fit",))
    with np.load(out) as z:
        return {k: np.asarray(z[k], float) for k in z.files}


def _size_dir() -> np.ndarray:
    """The face's similarity scale per unit of each identity component (solve_report.size_row's own row)."""
    from . import solve_report
    return np.asarray(solve_report.size_row()["J"], float)


def at_size(c, mean) -> np.ndarray:
    """c with the least change that gives it `mean`'s overall size. No picture reads a head's size (a bigger head further
    away is the same image) and the joint solve HOLDS the start's, so a size Google's fit drifted to would stay."""
    g = _size_dir()
    c, mean = np.asarray(c, float), np.asarray(mean, float)
    return c - g * float(g @ (c - mean)) / float(g @ g)


def start_identity(views: list, mean) -> dict:
    """{"c": the (170,) identity to start from, "size": what Google's fit made of the head's size against the class
    mean's (taken out), "miss_px" (None = a picture its network found no face in: left out of the fit), "unread": those pictures, "focals"}.
    views as block_in_start's, with "size"."""
    from . import humanfit_map
    pics = [v.get("image") for v in views]
    if not pics or not all(pics):
        raise ValueError('block_in_start(start="google"): every view needs its picture ("image")')
    foc = [humanfit_map.lens_prior(v)[0] for v in views]
    read = [x is not None for x in landmarks(pics)]
    if not any(read):
        raise NoFace('block_in_start(start="google"): Google\'s network finds no face in any of these pictures; start="mean" needs no fit')
    r = fit([p for p, ok in zip(pics, read) if ok], [f for f, ok in zip(foc, read) if ok])
    miss = iter(r["miss_px"])
    c0 = r["identity"][:170]
    c = at_size(c0, mean)
    return {"c": c, "size": float(_size_dir() @ (c0 - np.asarray(mean, float))), "focals": foc,
            "miss_px": [round(float(next(miss)), 2) if ok else None for ok in read],
            "unread": [Path(p).name for p, ok in zip(pics, read) if not ok]}


# ---- its points as the joint solve's dense reads ----------------------------------------------------------------------

@functools.lru_cache(maxsize=2)
def _set(idx: tuple) -> dict:
    """Google's points as a landmark set in denselm's terms: "gnm" ids (-1 = a point the one mesh has no skin vertex
    for: the eyeballs' and the inner mouth's), "region", "names"."""
    from . import denselm
    _, gr, present, _ = denselm._groups()
    ids, reg = [], []
    for v in idx:
        ok = bool(gr["skin_exterior"][v] and present[v])
        ids.append(v if ok else -1)
        reg.append(next((n for n, gs in denselm.REGIONS if any(gr[k][v] for k in gs)), "scalp_neck") if ok else "eyeball")
    return {"gnm": np.array(ids), "region": np.array(reg), "names": [f"glr_{v}" for v in idx], "n": len(ids), "key": f"google{len(ids)}"}


def landmarks(images: list) -> list:
    """Per picture {"xy": (L, 2) px, "sigma_mm": (L,), "set"}: what a point is trusted to at the head, SIG_MM by region
    over the root of the network's own weight (its least sure points go past face_ruler.DENSE_MAX_MM and are left out).
    None for a picture in which the network finds no face (UNSURE)."""
    _, lm, _ = _landmark_files(images)
    with np.load(lm) as z:
        idx, P, W = z["idx"].astype(int), np.asarray(z["points"], float), np.asarray(z["weights"], float)
        unsure = np.asarray(z["unsure"], float)
    S = _set(tuple(int(i) for i in idx))
    base = np.array([SIG_MM.get(r, SIG_OTHER) for r in S["region"]])
    out = []
    for xy, w, doubt in zip(P, W, unsure):
        top = float(np.nan_to_num(w).max())
        out.append({"xy": xy, "sigma_mm": base / np.sqrt(np.maximum(np.nan_to_num(w) / top, 1e-6)), "set": S}
                   if top > 0 and doubt < UNSURE else None)
    return out
