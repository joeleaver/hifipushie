"""Artist retopo: CLEAN the fused sculpt before anything is designed on it (retopo_clean).

Why: a fused concept sculpt carries the generator's faults into every later step. Its vertex colours are what the
bake turns into the colour map, its surface is what the bake turns into the normal map. Two faults are common:
  - one SIDE lit differently: the point cloud's views saw one flank in a grey band of shadow or a white highlight (an
    ear top), so the colour map would carry a lighting accident on one side only (Puddles, 2026-12-21: a grey band on
    the +x flank, arm and leg, a white +x ear top). A symmetric character takes its colour from the clean side,
    mirrored, blended across the middle so no seam shows;
  - PITTING: high-frequency dents over the whole clay (a fused field's noise, not sculpted detail) that bake into the
    normal map as pocked skin. Taubin smoothing (a shrink step, then an inflate step: no volume loss) removes them; 400
    rounds cleared Puddles' pits (1 cm wide, 0.5-1 mm deep, 3 mm mesh), snout, nostrils, ears and hooves kept. `keep` spheres (eyes, nostrils, a mouth's rim)
    are left exactly as they are, fading back in over `fade` metres.
Fur, drips and wool are not pitting: leave smooth=0 on those (Taubin flattened Scraps' fur clumps: a dead end).
Writes high.ply, keeps high_raw.ply (once: the sculpt as retopo_start left it; a rerun starts from it), clean.json."""
from __future__ import annotations

import json
import shutil

import numpy as np
from scipy import sparse
from scipy.spatial import cKDTree

from .artretopo_mesh import Mesh, write_ply

LAMBDA, MU = 0.5, -0.502       # the pass band ends near a 3-4 cm wavelength on a ~3 mm mesh: at the textbook -0.53 the
#                              pits (1 cm wide, 0.5-1 mm deep) sit INSIDE it and 80 rounds left them (Puddles)


def mirror_colour(V, C, source: str, band: float = 0.012) -> tuple[np.ndarray, int]:
    """C with the other side's colours replaced by the source side's ("left" = +x, "right" = -x), mirrored across
    x = 0 (nearest source vertex to each mirrored point), blended over |x| < band. Returns (colours, vertices changed)"""
    sd = 1.0 if source == "left" else -1.0
    src = V[:, 0] * sd >= 0
    if not src.any():
        raise ValueError(f"colour_from {source!r}: the sculpt has nothing on that side of x = 0")
    tree = cKDTree(V[src]); idx = np.flatnonzero(src)
    tgt = np.flatnonzero(V[:, 0] * sd < 0)
    _, j = tree.query(V[tgt] * [-1, 1, 1])
    w = np.clip(-V[tgt, 0] * sd / band, 0, 1)[:, None]          # 0 at the middle, 1 from `band` into the other side
    out = C.astype(float).copy()
    out[tgt] = (1 - w) * out[tgt] + w * C[idx[j]].astype(float)
    return np.clip(np.round(out), 0, 255).astype(np.uint8), len(tgt)


def taubin(V, F, rounds: int, keep=(), fade: float = 0.01) -> np.ndarray:
    """`rounds` Taubin passes (uniform Laplacian, lambda 0.5 / mu -0.53); vertices inside a keep sphere {c, R} don't
    move, fading in over `fade` past its edge"""
    n = len(V)
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]); E = np.concatenate([E, E[:, ::-1]])
    A = sparse.coo_matrix((np.ones(len(E)), (E[:, 0], E[:, 1])), shape=(n, n)).tocsr(); A.data[:] = 1.0
    deg = np.asarray(A.sum(axis=1)).ravel(); deg[deg == 0] = 1
    Lw = sparse.diags(1.0 / deg) @ A
    m = np.ones(n)
    for k in keep:
        dist = np.linalg.norm(V - np.asarray(k["c"], float), axis=1) - float(k["R"])
        m = np.minimum(m, np.clip(dist / max(fade, 1e-6), 0, 1))
    P = V.copy()
    for _ in range(rounds):
        for f in (LAMBDA, MU):
            P = P + (f * m)[:, None] * (Lw @ P - P)
    return P


def clean(name: str, colour_from: str | None = None, smooth: int = 0, keep=None, fade: float = 0.01,
          band: float = 0.012) -> dict:
    """colour_from "left" (+x) | "right" (-x) | None: the clean side whose colours both sides take; smooth: Taubin
    rounds against pitting (0 = none, 150 light, 400 clears it); keep: [{"c": [x, y, z], "R": r}] left untouched.
    Before retopo_repose (a repose is undone: call it again) and retopo_primitives (refused after)."""
    from .artretopo_repose import is_turned, place, sha, unturned
    from .artretopo_run import folder, need
    d = folder(name); need(d, "high.ply")
    if (d / "props.json").exists():
        raise ValueError("clean before retopo_primitives: the props are cut from the cleaned sculpt (delete props.json and "
                         "high_body.ply, clean, then cut them again)")
    if colour_from not in (None, "left", "right"):
        raise ValueError('colour_from: "left" (+x), "right" (-x) or None')
    if not 0 <= int(smooth) <= 1000:
        raise ValueError("smooth: Taubin rounds, 0-1000 (400 clears pitting on a 3 mm mesh)")
    keep = list(keep or [])
    for k in keep:
        if set(k) != {"c", "R"} or len(k["c"]) != 3 or not float(k["R"]) > 0:
            raise ValueError('keep: [{"c": [x, y, z], "R": radius > 0}, ...]')
    undone = is_turned(d)     # cleaning starts from the sculpt as it came, so it undoes a repose
    if not (d / "high_raw.ply").exists():
        place(unturned(d), d / "high_raw.ply")
    m = Mesh.load(d / "high_raw.ply"); V, C = m.V, m.C
    rep = {"colour_from": colour_from, "smooth": int(smooth), "keep": keep, "vertices": len(V)}
    if colour_from:
        if C is None:
            raise ValueError("colour_from: the sculpt has no vertex colours")
        before = _side_difference(V, C)
        C, rep["recoloured"] = mirror_colour(V, C, colour_from, band)
        rep["side_difference_rgb"] = [before, _side_difference(V, C)]
    if smooth:
        P = taubin(V, m.F, int(smooth), keep, fade); mv = np.linalg.norm(P - V, axis=1)
        rep["moved_mm"] = {"mean": round(float(mv.mean()) * 1000, 2), "p99": round(float(np.percentile(mv, 99)) * 1000, 2),
                           "max": round(float(mv.max()) * 1000, 2)}
        V = P
    # noted before it is swapped in, so retopo_start knows a cleaned high.ply from a new sculpt
    write_ply(d / "high_clean.ply", V, m.F, C); rep["cleaned"] = sha(d / "high_clean.ply")
    (d / "clean.json").write_text(json.dumps(rep, indent=1)); (d / "high_clean.ply").replace(d / "high.ply")
    for f in ("repose.json", "high_rest.ply", "cage_passed.json", "rom.json", "attach_tested.json"):
        (d / f).unlink(missing_ok=True)
    if undone:
        rep["repose_undone"] = "the arms are back as they came: call retopo_repose again with its numbers"
    for f in ("cage.ply", "low.ply"):
        if (d / f).exists():
            rep.setdefault("stale", []).append(f)
    (d / "clean.json").write_text(json.dumps(rep, indent=1))
    return rep


def _side_difference(V, C) -> float:
    """mean RGB distance between each +x vertex and the nearest -x vertex to its mirror point: 0 for a symmetric paint"""
    L = V[:, 0] > 0.01; Rr = V[:, 0] < -0.01
    if not L.any() or not Rr.any():
        return 0.0
    _, j = cKDTree(V[Rr]).query(V[L] * [-1, 1, 1])
    return round(float(np.linalg.norm(C[L, :3].astype(float) - C[Rr][j, :3].astype(float), axis=1).mean()), 2)
