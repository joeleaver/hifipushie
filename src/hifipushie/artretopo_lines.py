"""Artist retopo: how far a loop of the cage strays from the line it was drawn to follow (`Cage.follow`).

A cage is a control net: subdividing draws every rim inside the points it was drawn with, and nothing presses a pinned
rim back. Points drawn exactly on a brow's edge or a lip's line therefore give a rim that lies somewhere else, and with
few points a straight edge comes out as an arch. The report compares the rim as it comes OUT with the line it was meant
to be: after `retopo_cage` on the cage subdivided as the press will (an estimate: nothing is pressed yet), after
`retopo_press` on the pressed mesh itself.

`report(V, F, lines)`: V, F is any mesh subdivided from the cage whose first vertices are the cage's own, in order (the
press keeps them so). lines: {name: {loop, line, closed, within}} (cage_lines.json)."""
from __future__ import annotations

import json
from collections import deque
from pathlib import Path

import numpy as np


def smoothed(V, F, levels: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """a closed quad mesh subdivided as Blender's modifier does it: Catmull-Clark, each level's points on the limit surface"""
    V, F = np.asarray(V, float), np.asarray(F, int)
    for _ in range(levels):
        n, m = len(V), len(F)
        half = np.stack([F, np.roll(F, -1, 1)], 2).reshape(-1, 2)
        E, k = np.unique(np.sort(half, axis=1), axis=0, return_inverse=True); k = k.reshape(m, 4)
        centre = V[F].mean(1); mid = V[E].mean(1); beside = np.zeros_like(mid); np.add.at(beside, k.ravel(), np.repeat(centre, 4, 0))
        val = np.bincount(E.ravel(), minlength=n)[:, None]
        faces, mids = np.zeros_like(V), np.zeros_like(V)
        np.add.at(faces, F.ravel(), np.repeat(centre, 4, 0)); np.add.at(mids, E.ravel(), np.repeat(mid, 2, 0))
        P = np.vstack([(faces / val + 2 * mids / val + (val - 3) * V) / val, mid / 2 + beside / 4, centre])
        e = n + k; c = n + len(E) + np.arange(m)
        G = np.stack([np.stack([F[:, j], e[:, j], c, e[:, j - 1]], 1) for j in range(4)], 1).reshape(-1, 4)
        # onto the limit surface: its neighbours along edges, and across each face
        near, far, val = np.zeros_like(P), np.zeros_like(P), np.bincount(G.ravel(), minlength=len(P))[:, None]
        for j in range(4):
            np.add.at(near, G[:, j], (P[G[:, j - 1]] + P[G[:, (j + 1) % 4]]) / 2); np.add.at(far, G[:, j], P[G[:, (j + 2) % 4]])
        V, F = (val ** 2 * P + 4 * near + far) / (val * (val + 5)), G
    return V, F


def steps(loop, closed: bool) -> list:
    return list(zip(loop, loop[1:] + loop[:1] if closed else loop[1:]))


def _beside(F) -> dict:
    nb: dict = {}
    for q in np.asarray(F).tolist():
        for a, b in zip(q, q[1:] + q[:1]):
            nb.setdefault(a, set()).add(b); nb.setdefault(b, set()).add(a)
    return nb


def _path(nb: dict, a: int, b: int) -> list:
    """the subdivided edge a-b: the one shortest way along the mesh's edges"""
    came = {a: a}; todo = deque([a])
    while todo:
        i = todo.popleft()
        if i == b:
            break
        for j in nb[i]:
            if j not in came:
                came[j] = i; todo.append(j)
    out = [b]
    while out[-1] != a:
        out.append(came[out[-1]])
    return out[::-1]


def _to_line(P, L) -> np.ndarray:
    """each point's distance to the polyline L"""
    a, d = L[:-1], np.diff(L, axis=0); w = P[:, None] - a
    t = np.clip((w * d).sum(2) / np.maximum((d * d).sum(1), 1e-18), 0, 1)
    return np.linalg.norm(w - t[..., None] * d, axis=2).min(1)


def _fine(L, step: float) -> np.ndarray:
    return np.vstack([np.linspace(p, q, max(int(np.linalg.norm(q - p) / step), 1), endpoint=False) for p, q in zip(L[:-1], L[1:])] + [L[-1:]])


def report(V, F, lines: dict) -> dict:
    """{name: how far the rim strays from its line and where, and how far the line runs without the rim} in mm"""
    V = np.asarray(V, float); nb = _beside(F); out = {}
    for name, it in lines.items():
        loop, L = it["loop"], np.asarray(it["line"], float)
        rim = V[[loop[0]] + [i for a, b in steps(loop, it["closed"]) for i in _path(nb, a, b)[1:]]]
        if it["closed"]:
            L = np.vstack([L, L[:1]])
        fine = it["within"] / 2; R = _fine(rim, fine); d = _to_line(R, L); Lf = _fine(L, fine); left = _to_line(Lf, rim)
        k, j = int(d.argmax()), int(left.argmax()); worst = max(d[k], left[j])
        out[name] = {"strays_mm": round(1e3 * d[k], 1), "at": R[k].round(3).tolist(), "mean_mm": round(1e3 * d.mean(), 1),
                     "line_without_rim_mm": round(1e3 * left[j], 1), "line_at": Lf[j].round(3).tolist(),
                     "each_point_mm": (1e3 * _to_line(V[loop], L)).round(1).tolist(), "within_mm": round(1e3 * it["within"], 1),
                     "ok": bool(worst <= it["within"])}
    return out


def notes(rep: dict) -> list:
    """what to tell the artist: the loops further from their line than they may be"""
    out = []
    for name, r in rep.items():
        if r["ok"]:
            continue
        way = (f"{r['strays_mm']} mm off its line at {r['at']}" if r["strays_mm"] >= r["line_without_rim_mm"] else
               f"{r['line_without_rim_mm']} mm away where its line passes {r['line_at']}")
        out.append(f"loop {name!r} comes out {way} (allowed {r['within_mm']}): subdividing draws a rim inside its points. More points along it "
                   "and a supporting loop close by on each side hold it; then move the points out by what is left")
    return out


def of_press(d: Path, cage: str, low: str) -> dict | None:
    """the same on the pressed mesh in folder d, or None when the cage's artist gave no line"""
    from .artretopo_mesh import read_ply
    f = d / f"{cage}_lines.json"
    if not f.exists():
        return None
    V, F, _ = read_ply(d / f"{low}.ply")
    return report(V, F, json.loads(f.read_text()))
