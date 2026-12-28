"""DRESS LOOK: a dress_build drape on its body as raw clay, one row a build, one column a view.

    look(folder, key, before, views, focus, references, size) -> (image, [what each row shows])

The camera is framed from the body's own landmarks, so a child and a giant fill the picture alike: the whole garment = from
over the chin to under the hem, the arms in; a focus = a close box round a landmark, rendered again at full size, not a
crop. Every row of one picture has the same frame (the box is the union of what the builds need), so two builds can be
compared by eye. Seams are drawn closed: the solver keeps sewn edges a contact gap apart (1-5 mm), which would show as skin
between two pieces that are joined; a seam open wider than SEAM_MM is a fault and is drawn as it is (the build's answer gives
every gap as numbers). Rendered pictures are kept in the job's folder by cloth, frame and size."""
from __future__ import annotations

import hashlib
import json
import pickle
from pathlib import Path

import numpy as np
from PIL import Image as PILImage, ImageDraw

VIEWS = ("front", "side", "back", "side_r")
FOCUS = ("neck", "shoulder", "sleeve", "cuff", "hem")
BODY, CLOTH = "#c9b8a6", "#5b7fa6"
PAD = 6
RENDER_GB = 2.0
SEAM_MM = 8.0  # (the solver's own sewn gap: 1-1.5 typical, 6.8 the widest on the shirts and tees settled so far)


def load(d: Path) -> tuple[dict, str] | None:
    """(the drape, "settled" | "start") a job has to show; None: nothing yet."""
    for f, what in (("drape.pkl", "settled"), ("start.pkl", "start")):
        if (d / f).exists():
            with open(d / f, "rb") as fh:
                return pickle.load(fh), what
    return None


def frame(d: dict, focus: str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The box (lo, hi) the camera must hold, from the body's landmarks (its left side for a focus on an arm)."""
    at, X = d["at"], d["X"]
    neck, sh, h = at["hps.L"], at["shoulder.L"], float(np.ptp(d["bodyV"][:, 2]))
    span = float(neck[2] - at["waist_z"])  # (neck point to waist: the garment's own yardstick)
    if focus is None:
        lo, hi = X.min(0), X.max(0)
        hi = np.array([hi[0], hi[1], max(hi[2], neck[2] + 0.35 * span)])
        lo = np.array([lo[0], lo[1], min(lo[2], at["waist_z"])])
        c = 0.0  # (centred on the body, not on a drape that swung a little to one side)
        half = max(hi[0] - c, c - lo[0])
        return np.array([c - half, lo[1], lo[2] - 0.03 * h]), np.array([c + half, hi[1], hi[2]])
    at_ = lambda p, r: (np.asarray(p, float) - r, np.asarray(p, float) + r)
    if focus == "neck":
        return at_([0.0, (at["cf_neck"][1] + at["cb_neck"][1]) / 2, (at["cf_neck"][2] + at["cb_neck"][2]) / 2 - 0.05 * span], 0.36 * span)
    if focus == "shoulder":
        return at_(sh - [0, 0, 0.12 * span], 0.36 * span)
    arm = X[np.isin(d["piece"], [i for i, n in enumerate(d["names"]) if d["wraps"][n] == "arm.L"])]
    if focus in ("sleeve", "cuff"):
        if not len(arm):
            raise ValueError(f"focus {focus!r}: this garment has no sleeve")
        lo, hi = arm.min(0), arm.max(0)
        if focus == "sleeve":
            return lo - 0.05 * span, hi + 0.05 * span
        end = arm[arm[:, 2] < lo[2] + 0.12 * span]
        return at_((end.min(0) + end.max(0)) / 2, 0.24 * span)
    t = X[np.isin(d["piece"], [i for i, n in enumerate(d["names"]) if d["wraps"][n] == "torso"])]
    r = 1.08 * max(np.abs(t[:, 0]).max(), 0.3 * span)
    c = np.array([0.0, (t[:, 1].min() + t[:, 1].max()) / 2, t[:, 2].min() + 0.6 * r])
    return c - r, c + r


def closed(d: dict) -> np.ndarray:
    """The cloth's vertices with each sewn group brought to its middle, for drawing only. A group with any stitch wider
    than SEAM_MM stays as it is: where several seams meet, a burst one must not be closed through its neighbours."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    X = np.asarray(d["X"], float)
    S = np.asarray(d.get("sew", ()), np.int64).reshape(-1, 2)
    if not len(S):
        return X
    n, g = connected_components(coo_matrix((np.ones(len(S)), (S[:, 0], S[:, 1])), shape=(len(X), len(X))), directed=False)
    count = np.bincount(g, minlength=n)
    burst = np.zeros(n, bool)
    burst[g[S[np.linalg.norm(X[S[:, 0]] - X[S[:, 1]], axis=1) > SEAM_MM / 1000, 0]]] = True
    mid = np.stack([np.bincount(g, X[:, k], n) / count for k in range(3)], 1)
    return np.where(((count > 1) & ~burst)[g][:, None], mid[g], X)


def _shots(d: Path, drape: dict, what: str, views: tuple, box, size: int, tag: str) -> list:
    """One picture a view, from the job's folder when the same frame was rendered before."""
    from . import cloth, resources
    X = closed(drape)
    cut = hashlib.sha1(np.asarray(X, np.float32).tobytes()).hexdigest()  # (a job run again draws again)
    key = hashlib.sha1(json.dumps([what, cut, np.round(np.asarray(box), 4).tolist(), size, BODY, CLOTH]).encode()).hexdigest()[:10]
    prefix = d / "look" / f"{what}_{tag}_{key}"
    paths = {v: Path(f"{prefix}_{v}.png") for v in views}
    need = [v for v in views if not paths[v].exists()]
    if need:
        prefix.parent.mkdir(parents=True, exist_ok=True)
        lo, hi = box
        aspect = float(np.clip(max(hi[0] - lo[0], hi[1] - lo[1]) / (hi[2] - lo[2]), 0.5, 1.3))
        objs = [{"name": "body", "V": drape["bodyV"], "F": drape["bodyT"], "color": BODY},
                {"name": "garment", "V": X, "F": drape["F"], "layer": 0, "color": CLOTH}]
        with resources.heavy("dress look", log=lambda *_: None, gb=RENDER_GB, gpu=True):
            for v, p in zip(need, cloth.render(objs, str(prefix), views=need, resolution=size, box=box, aspect=aspect)):
                if Path(p) != paths[v]:
                    Path(p).replace(paths[v])
    return [PILImage.open(paths[v]).convert("RGB") for v in views]


def _row(ims: list, label: str) -> PILImage.Image:
    h = max(i.height for i in ims)
    out = PILImage.new("RGB", (sum(i.width for i in ims) + PAD * (len(ims) - 1), h + 22), "white")
    x = 0
    for i in ims:
        out.paste(i, (x, 22))
        x += i.width + PAD
    ImageDraw.Draw(out).text((4, 5), label, fill="black")
    return out


def sheet(rows: list) -> PILImage.Image:
    out = PILImage.new("RGB", (max(r.width for r in rows), sum(r.height for r in rows) + PAD * (len(rows) - 1)), "white")
    y = 0
    for r in rows:
        out.paste(r, (0, y))
        y += r.height + PAD
    return out


def look(d: Path, before: tuple | None = None, views=("front", "side", "back"), focus: str | None = None, references=(),
         size: int = 760) -> tuple[PILImage.Image, list]:
    """The sheet (this build, then the reference pictures, then the build before: `before` = (its folder, its words))
    and what each row shows."""
    now, what = load(d)
    builds = [(d, now, what, "this build: " + ("settled" if what == "settled" else "THE FITTED START, before any sim"))]
    if before and (was := load(before[0])):
        builds.append((before[0], was[0], was[1], f"previous build ({before[1]}): " + ("settled" if was[1] == "settled" else "the fitted start")))
    boxes = [frame(b[1], focus) for b in builds]
    box = (np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0))
    rows = [_row(_shots(f, dr, w, tuple(views), box, size, focus or "whole"), label) for f, dr, w, label in builds]
    said = [b[3] for b in builds]
    if references:
        ims = [PILImage.open(p).convert("RGB") for p in references]
        ims = [i.resize((max(1, round(i.width * size / i.height)), size)) for i in ims]
        rows.insert(1, _row(ims, "your reference"))
        said.insert(1, "your reference: " + ", ".join(Path(p).name for p in references))
    return sheet(rows), said
