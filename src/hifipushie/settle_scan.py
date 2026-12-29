"""The solver's own reading of a start, before the solver gets it: which edges pass through which triangles.

    solver_scan(X, F) -> {"pairs": (k, 2) edge number and face, "edges", "unsure": the rows of pairs the two scans may read differently}

ZOZO looks at the start twice: its scene check in double precision, which exempts the pairs it finds
(allow-existing-intersection), and the solver's scan in single precision, which stops the run ("Intersection detected")
at any pair the first one did not exempt. So a start may hold crossings and run, and a start with ONE pair at the edge of
crossing fails at frame 0, every time (m2_review_shirt, cuffEase 0.3: face 22897 and edge 31729, 2026-12-28).

`crosses` is the solver's predicate (ppf-cts-solver intersect_core.hpp: edge ends strictly on either side of the
triangle's plane, the pierce point inside it by barycentrics). A pair is unsure when double precision sees no crossing but
the pierce is within UNSURE of one. Rounding the same formula to float32 here does not find it: the device's order of
operations is its own.
X is the start as the runner hands it over: cloth_zozo.part_stitches first."""
from __future__ import annotations

import numpy as np

UNSURE = 1e-7  # m: single precision places a pierce point on a 1 cm triangle no better than this (the pair that failed: 1e-9)


def edges(F: np.ndarray) -> np.ndarray:
    return np.unique(np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1), axis=0)


def crosses(e0, e1, v0, v1, v2) -> np.ndarray:
    """intersect_core.hpp's edge_triangle_intersect, row by row, in the precision of its inputs."""
    d1, d2, a0, a1 = v1 - v0, v2 - v0, e0 - v0, e1 - v0
    n = np.cross(d1, d2)
    s1, s2 = np.sum(a0 * n, 1), np.sum(a1 * n, 1)
    hit = ((s1 < 0) & (s2 > 0)) | ((s1 > 0) & (s2 < 0))
    one = n.dtype.type(1)
    t = (s1 / np.where(hit, s1 - s2, one))[:, None]
    r = (one - t) * a0 + t * a1
    a00, a01, a11 = np.sum(d1 * d1, 1), np.sum(d1 * d2, 1), np.sum(d2 * d2, 1)
    b0, b1 = np.sum(d1 * r, 1), np.sum(d2 * r, 1)
    det = a00 * a11 - a01 * a01
    hit &= det != 0
    det = np.where(det == 0, one, det)
    w0, w1 = (a11 * b0 - a01 * b1) / det, (a00 * b1 - a01 * b0) / det
    w = np.stack([w0, w1, one - w0 - w1], 1)
    return hit & (w.min(1) >= 0) & (w.max(1) <= 1)


def candidates(X: np.ndarray, F: np.ndarray, E: np.ndarray, reach: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """(edge number, face) of every pair whose balls meet (grown by `reach`), without those sharing a vertex."""
    from scipy.spatial import cKDTree
    if not len(E) or not len(F):
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    cen, mid = X[F].mean(1), X[E].mean(1)
    rad = np.linalg.norm(X[F] - cen[:, None], axis=2).max(1)
    half = 0.5 * np.linalg.norm(X[E[:, 0]] - X[E[:, 1]], axis=1)
    c = cKDTree(cen).query_ball_point(mid, r=half + rad.max() + reach, return_sorted=False)
    ei = np.repeat(np.arange(len(E)), [len(x) for x in c])
    ti = np.fromiter((t for x in c for t in x), dtype=np.int64, count=len(ei))
    k = np.linalg.norm(cen[ti] - mid[ei], axis=1) <= half[ei] + rad[ti] + reach
    ei, ti = ei[k], ti[k]
    k = ~((F[ti] == E[ei, 0][:, None]).any(1) | (F[ti] == E[ei, 1][:, None]).any(1))
    return ei[k], ti[k]


def margins(X: np.ndarray, P: np.ndarray, T: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(m the edges P reach through the planes of T, 0 or less = one side only; m their pierce points lie inside T)."""
    A, B, C = (X[T[:, k]] for k in range(3))
    n = np.cross(B - A, C - A)
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    a, b = (np.sum((X[P[:, k]] - A) * n, 1) for k in (0, 1))
    through = np.minimum(np.maximum(a, b), -np.minimum(a, b))
    t = np.clip(a / np.where(np.abs(a - b) < 1e-15, 1e-15, a - b), 0, 1)[:, None]
    H = X[P[:, 0]] + t * (X[P[:, 1]] - X[P[:, 0]])
    inside = np.full(len(P), np.inf)
    for U, W in ((A, B), (B, C), (C, A)):
        s = np.cross(n, W - U)
        inside = np.minimum(inside, np.sum((H - U) * s, 1) / np.maximum(np.linalg.norm(s, axis=1), 1e-30))
    # (an edge lying IN the plane isn't piercing it: both scans read it alike, as a coplanar pair)
    through[np.maximum(np.abs(a), np.abs(b)) < UNSURE] = -np.inf
    return through, inside


def solver_scan(X: np.ndarray, F: np.ndarray) -> dict:
    X, F = np.asarray(X, float).astype(np.float32).astype(float), np.asarray(F, np.int64)
    E = edges(F)
    ei, ti = candidates(X, F, E, UNSURE)
    P, T = E[ei], F[ti]
    hit = crosses(X[P[:, 0]], X[P[:, 1]], *(X[T[:, k]] for k in range(3)))
    through, inside = margins(X, P, T)
    # (only a pair the scene check does NOT see can stop the run: one it sees is exempt already)
    unsure = ~hit & (through > -UNSURE) & (inside > -UNSURE)
    keep = hit | unsure
    return {"edges": E, "pairs": np.c_[ei, ti][keep], "unsure": np.flatnonzero(unsure[keep])}
