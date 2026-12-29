"""Strokes on a posed skin: the tools shoulder_forms.py and hinge_forms.py model a bent joint's forms with. A stroke is a
ridge or a groove along a line between vertices of the skin, evened out along it whatever the mesh."""
from __future__ import annotations

import numpy as np

from .skin_fill import _cot_laplacian, _sstep


def grow(e: float, span: tuple) -> float:
    late = 1.0 if len(span) < 3 else 1 + (span[2] - 1) * _sstep((e - span[1]) / (170.0 - span[1]))
    return float(_sstep((e - span[0]) / (span[1] - span[0])) * late)


def to_line(P: np.ndarray, line: np.ndarray) -> tuple:
    """(distance, nearest point) of each P on a line of points."""
    best, at = np.full(len(P), np.inf), np.zeros_like(P)
    for a, b in zip(line[:-1], line[1:]):
        ab = b - a
        q = a + np.clip((P - a) @ ab / max(ab @ ab, 1e-12), 0, 1)[:, None] * ab
        d = np.linalg.norm(P - q, axis=1)
        at, best = np.where((d < best)[:, None], q, at), np.minimum(d, best)
    return best, at


def spread(V: np.ndarray, F: np.ndarray, X: np.ndarray, length: float) -> np.ndarray:
    """A field on the skin smoothed over `length` (m): an even lump, whatever the mesh."""
    from scipy import sparse
    from scipy.sparse.linalg import splu
    A = _cot_laplacian(V, F)
    fa = 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
    area = np.maximum(np.bincount(F.ravel(), np.repeat(fa / 3, 3), len(V)), 1e-12)
    L = sparse.diags(np.asarray(A.sum(1)).ravel()) - A
    lu = splu((sparse.diags(area) + 0.5 * length ** 2 * L).tocsc())
    return lu.solve(area[:, None] * lu.solve(area[:, None] * X))


def first_skin(V: np.ndarray, N: np.ndarray, c: np.ndarray, ray: np.ndarray, far: float) -> int:
    """The vertex where a ray from c inside the body first meets the skin (normals N), within `far`."""
    X = V - c
    along = X @ ray
    off = np.linalg.norm(X - along[:, None] * ray, axis=1)
    cost = off + np.where((along > 0) & (along < far) & (N @ ray > 0.1), 0.0, 1.0)
    near = np.flatnonzero(cost < cost.min() + 0.004)
    return int(near[np.argmin(along[near])])


def lay(V: np.ndarray, F: np.ndarray, P: np.ndarray, forms: list[tuple], ln: float, own: np.ndarray,
        even: float) -> np.ndarray:
    """The posed skin P (rest V) with strokes laid on it: forms [(vertices of its line, height, half width)], in units of
    ln (m); own: (n,) the skin they may touch; even: the length they are evened over (ln)."""
    from .correctives import vertex_normals
    N = vertex_normals(P, F)
    mv = np.zeros(len(P))
    for idx, h, w in forms:
        dist = to_line(P, P[idx])[0] / (w * ln)
        n = N[idx].mean(0)
        face = np.clip(N @ (n / max(np.linalg.norm(n), 1e-9)) * 2 + 0.6, 0, 1)  # not the far side
        mv += h * ln * np.exp(-dist ** 2) * face * own
    return P + spread(V, F, mv[:, None] * N, even * ln)
