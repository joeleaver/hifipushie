"""The forms a raised arm shows, laid on the filled skin of its corrective: the trapezius bunched between neck and
shoulder tip, the deltoid's cap and the groove round it, the chest's cord and the back's fold running up into the arm
with the armpit's hollow between them, the shoulder blade's lower corner swung out. A skinned shoulder has none of them.

Made as a sculptor would: strokes (a ridge or a groove along a line) between landmarks. A landmark is a point of the
body AT REST, named in the body's own measures, so it falls on the same anatomy on every build; the stroke runs
between where those points of the skin have gone in the pose. FORMS' numbers are for the arm straight up; a lower
arm takes `grow` of them. References: scans of people with raised arms (docs/notes/codified.md)."""
from __future__ import annotations

import numpy as np

from . import rig
from .skin_fill import _cot_laplacian, _sstep

# A landmark: ("f" | "b", x, z) on the trunk's front or back: x in shoulder half widths out from the middle, z in upper-arm
# lengths up from the shoulder joint; ("a", t, deg) on the upper arm: t along it from the shoulder joint, deg round it from
# its outer side towards the front (180: the side that lies on the ribs).
# {form: (landmarks, height, half width (both in upper-arm lengths), (elevation it starts at, elevation it is whole at, its share
# with the arm straight up))}
FORMS = {
    "deltoid": ([("b", 0.92, 0.20), ("a", 0.12, 0), ("a", 0.38, 0)], 0.060, 0.24, (30, 85, 0.2)),
    "deltoid_back": ([("a", 0.14, -75), ("a", 0.42, -45)], 0.075, 0.13, (30, 85, 0.4)),
    "deltoid_front": ([("a", 0.14, 70), ("a", 0.42, 40)], 0.055, 0.12, (30, 85, 0.5)),
    "deltoid_groove": ([("b", 0.76, 0.16), ("b", 0.84, 0.0), ("b", 0.88, -0.18)], -0.020, 0.12, (40, 90, 0.5)),
    "notch": ([("f", 0.66, 0.12), ("b", 0.66, 0.22)], -0.085, 0.14, (40, 85, 0.0)),
    "triceps": ([("a", 0.35, 200), ("a", 0.70, 200)], 0.040, 0.15, (30, 85, 0.6)),
    "chest_cord": ([("f", 0.50, -0.26), ("f", 0.82, -0.18), ("a", 0.30, 110)], 0.040, 0.09, (50, 120, 1.0)),
    "chest_groove": ([("f", 0.72, 0.02), ("f", 0.90, -0.02), ("a", 0.30, 70)], -0.025, 0.055, (40, 90, 0.6)),
    "hollow": ([("a", 0.10, 170), ("a", 0.34, 160)], -0.060, 0.09, (60, 140, 1.0)),
    "blade": ([("b", 0.62, -0.36), ("b", 0.80, -0.52)], 0.022, 0.13, (50, 150, 1.0)),
    "blade_edge": ([("b", 0.34, -0.10), ("b", 0.42, -0.50)], -0.015, 0.08, (50, 130, 1.0)),
}
FAIR = (0.40, 0.16)  # the armpit's skin evened out: over how far round it, and how smooth (upper-arm lengths)
STILL_FAIR = (0.75, 0.24)  # and with the arm overhead, the collar bone still: the corner between the shoulder's top and the arm
# Webs: skin that spans between two places in a straight line in the pose, where a skinned one is pinched in: a round
# bar just under both landmarks and the skin pushed out onto it. {name: (two landmarks, bar radius, bulge, grow)}
WEBS = {
    "back": (("b", 0.92, -0.62), ("a", 0.50, 205), 0.15, 0.05, (60, 140)),
    "chest": (("f", 0.80, -0.42), ("a", 0.42, 120), 0.11, 0.02, (60, 140)),
}
# the trapezius: a round bar under the skin from the neck's side to the shoulder tip, the skin pushed out onto it
TRAP = {"neck": (0.26, 0.10, 0.30), "tip": (0.92, 0.06, 0.10), "r": 0.17, "lift": 0.05, "grow": (80, 150)}

SPREAD = 0.10   # upper-arm lengths over which the bar's push is evened out along the skin (a stroke's: a quarter of it)


def grow(e: float, span: tuple) -> float:
    late = 1.0 if len(span) < 3 else 1 + (span[2] - 1) * _sstep((e - span[1]) / (170.0 - span[1]))
    return float(_sstep((e - span[0]) / (span[1] - span[0])) * late)


def _frame(bones: list[dict], side: str) -> dict:
    at = {b["name"]: np.asarray(b["head"], float) for b in bones}
    P = rig.PREFIX
    s, f = at[P + side + "Arm"], at[P + side + "ForeArm"]
    ln = float(np.linalg.norm(f - s))
    sg = 1.0 if s[0] > 0 else -1.0
    d = (f - s) / ln
    out = np.array([sg, 0.0, 0.0]) - d * (sg * d[0])
    out /= np.linalg.norm(out)
    front = np.array([0.0, -1.0, 0.0])
    front = front - (front @ d) * d - (front @ out) * out
    return {"s": s, "d": d, "len": ln, "sg": sg, "out": out, "front": front / np.linalg.norm(front),
            "half": abs(s[0]), "names": [b["name"] for b in bones]}


def landmark(fr: dict, V: np.ndarray, N: np.ndarray, lm: tuple) -> int:
    """The skin vertex (at rest) a landmark names."""
    if lm[0] == "a":
        c = fr["s"] + lm[1] * fr["len"] * fr["d"]
        t = np.radians(lm[2])
        ray = np.cos(t) * fr["out"] + np.sin(t) * fr["front"]
        far = 0.5 * fr["len"]
    else:
        c = np.array([fr["sg"] * lm[1] * fr["half"], fr["s"][1], fr["s"][2] + lm[2] * fr["len"]])
        ray = np.array([0.0, -1.0 if lm[0] == "f" else 1.0, 0.0])
        far = 1.0 * fr["len"]
    X = V - c
    along = X @ ray
    off = np.linalg.norm(X - along[:, None] * ray, axis=1)
    cost = off + np.where((along > 0) & (along < far) & (N @ ray > 0.1), 0.0, 1.0)
    near = np.flatnonzero(cost < cost.min() + 0.004)
    return int(near[np.argmin(along[near])])  # the first skin the ray meets


def _to_line(P: np.ndarray, line: np.ndarray) -> tuple:
    """(distance, nearest point) of each P on a line of points."""
    best, at = np.full(len(P), np.inf), np.zeros_like(P)
    for a, b in zip(line[:-1], line[1:]):
        ab = b - a
        q = a + np.clip((P - a) @ ab / max(ab @ ab, 1e-12), 0, 1)[:, None] * ab
        d = np.linalg.norm(P - q, axis=1)
        at, best = np.where((d < best)[:, None], q, at), np.minimum(d, best)
    return best, at


def _spread(V: np.ndarray, F: np.ndarray, X: np.ndarray, length: float) -> np.ndarray:
    """A field on the skin smoothed over `length` (m): an even lump, whatever the mesh."""
    from scipy import sparse
    from scipy.sparse.linalg import splu
    A = _cot_laplacian(V, F)
    fa = 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
    area = np.maximum(np.bincount(F.ravel(), np.repeat(fa / 3, 3), len(V)), 1e-12)
    L = sparse.diags(np.asarray(A.sum(1)).ravel()) - A
    lu = splu((sparse.diags(area) + 0.5 * length ** 2 * L).tocsc())
    return lu.solve(area[:, None] * lu.solve(area[:, None] * X))


def _bar(V, F, P, line, r, ln, share, up):
    """The move that brings the skin inside a round bar (radius r along `line`) out onto it, evened along the skin.
    up: how much of the push goes straight up besides out of the bar (a slot closes from below)."""
    d, q = _to_line(P, line)
    k = 0.04 * ln
    push = (k * np.logaddexp(0.0, (r - d) / k)) * (d < 2 * r) * share
    way = (P - q) / (d[:, None] + 1e-9) + [0, 0, up]
    return _spread(V, F, push[:, None] * way / (np.linalg.norm(way, axis=1)[:, None] + 1e-6), SPREAD * ln)


def shape(bones: list[dict], side: str, V: np.ndarray, F: np.ndarray, T: np.ndarray, M: np.ndarray, elev: float,
          collar: np.ndarray, only: set | None = None, still: bool = False) -> np.ndarray:
    """The posed skin T (its rest V, F) with the forms laid on it. elev: the arm's elevation from hanging (deg);
    collar: the 4x4 the shoulder tip rides; still: the collar bone has not risen with the arm."""
    from .correctives import vertex_normals
    fr = _frame(bones, side)
    ln, Nr, P = fr["len"], vertex_normals(V, F), T.copy()
    own = V[:, 0] * fr["sg"] > -0.02
    for lm, (reach, smooth) in [(("a", 0.20, 180), FAIR)] + [(("a", 0.02, 0), STILL_FAIR)] * still:
        far = np.linalg.norm(V - V[landmark(fr, V, Nr, lm)], axis=1) / (reach * ln)
        P += (1 - _sstep(far))[:, None] * grow(elev, (40, 90)) * (_spread(V, F, P, smooth * ln) - P)
    if only is None or "trap" in only:
        g = grow(elev, TRAP["grow"])
        rest = lambda c: fr["s"] * [0, 1, 1] + [fr["sg"] * c[0] * fr["half"], c[1] * ln, c[2] * ln]
        a, b = rest(TRAP["neck"]), collar[:3, :3] @ rest(TRAP["tip"]) + collar[:3, 3]
        mid = 0.5 * (a + b) + [0, 0, TRAP["lift"] * ln]
        t = np.linspace(0, 1, 13)[:, None]
        line = (1 - t) ** 2 * a + 2 * t * (1 - t) * (2 * mid - 0.5 * (a + b)) + t ** 2 * b
        P += _bar(V, F, P, line, TRAP["r"] * ln, ln, g * own, 1.0)
    N = vertex_normals(P, F)
    for name, (a, b, r, bulge, span) in WEBS.items():
        if only is not None and name not in only:
            continue
        ia, ib = landmark(fr, V, Nr, a), landmark(fr, V, Nr, b)
        a, b = P[ia] - r * ln * N[ia], P[ib] - r * ln * N[ib]
        n = N[ia] + N[ib]
        t = np.linspace(0, 1, 13)[:, None]
        line = (1 - t) * a + t * b + 4 * t * (1 - t) * bulge * ln * n / np.linalg.norm(n)
        P += _bar(V, F, P, line, r * ln, ln, grow(elev, span) * own, 0.0)
    N = vertex_normals(P, F)
    mv = np.zeros(len(P))
    for name, (lms, h, w, span) in FORMS.items():
        if only is not None and name not in only:
            continue
        idx = [landmark(fr, V, Nr, x) for x in lms]
        dist = _to_line(P, P[idx])[0] / (w * ln)
        face = np.clip(N @ (N[idx].mean(0) / np.linalg.norm(N[idx].mean(0))) * 2 + 0.6, 0, 1)  # not the far side
        mv += h * ln * grow(elev, span) * np.exp(-dist ** 2) * face * own
    return P + _spread(V, F, mv[:, None] * N, 0.25 * SPREAD * ln)
