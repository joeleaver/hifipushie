"""Skin rebuilt from its own rest edges between parts that hold it: what a person's pose correctives (correctives_fill.py)
and a body's lowered shoulders (shoulderdrop.py) share. Geometry only: no rig, so a body's build does not depend on one."""
from __future__ import annotations

import numpy as np

HOLD = 40.0     # the hold at the region's rim, in units of 1 / radius^2 of vertex area
OPEN = 0.35     # inside this x the radius nothing holds the skin
HOLD_MIN = 1e-4  # but this share of HOLD: a scrap of skin with no way to the rim must still stand somewhere


def _sstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def _rot(ax, deg):
    ax = np.asarray(ax, float) / np.linalg.norm(ax)
    t = np.radians(deg)
    K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K


def _cot_laplacian(V, F):
    from scipy import sparse
    n = len(V)
    I, J, Wv = [], [], []
    for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        ea = V[F[:, b]] - V[F[:, a]]
        eb = V[F[:, c]] - V[F[:, a]]
        cr = np.linalg.norm(np.cross(ea, eb), axis=1)
        cot = (ea * eb).sum(1) / np.maximum(cr, 1e-12)
        cot = np.clip(cot, 0.0, 5.0)  # clamped: obtuse slivers make negative weights and an unstable solve
        I += [F[:, b], F[:, c]]
        J += [F[:, c], F[:, b]]
        Wv += [0.5 * cot, 0.5 * cot]
    I, J, Wv = np.concatenate(I), np.concatenate(J), np.concatenate(Wv) + 1e-8
    Wm = sparse.coo_matrix((Wv, (I, J)), shape=(n, n)).tocsr()
    Wm.sum_duplicates()
    return Wm


def _polar(M):
    U, _, Vt = np.linalg.svd(M)
    d = np.sign(np.linalg.det(U @ Vt))
    U = U.copy()
    U[:, :, 2] *= d[:, None]
    return U @ Vt


def fill(V: np.ndarray, F: np.ndarray, P0: np.ndarray, M: np.ndarray, dist: np.ndarray, radius: float,
         spread: float, stretch: np.ndarray | None = None, along: np.ndarray | None = None,
         ) -> tuple[np.ndarray, np.ndarray]:
    """(target, region mask). V, F the welded rest skin; P0 its LBS pose; M (n, 3, 3) its blended skinning turns;
    dist (n,) each vertex's distance from the joint (rest); radius: the region ends there;
    stretch: (n,) how much longer than at rest each vertex's skin should be `along` a rest direction (`corner`)."""
    from scipy import sparse
    from scipy.sparse.linalg import splu

    sel = dist < radius
    used = np.zeros(len(V), bool)
    used[np.asarray(F).ravel()] = True
    sel &= used
    P = P0.copy()
    if sel.sum() < 4:
        return P, sel
    A = _cot_laplacian(V, F)
    L = (sparse.diags(np.asarray(A.sum(1)).ravel()) - A).tocsr()
    fa = 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
    area = np.bincount(np.asarray(F).ravel(), np.repeat(fa / 3, 3), len(V))
    fi, co = np.flatnonzero(sel), np.flatnonzero(~sel)
    Lff, Lfc = L[fi][:, fi], L[fi][:, co]
    R0 = _polar(M)
    sp = spread * radius
    lu = splu((sparse.diags(area[fi]) + sp * sp * Lff).tocsc())
    B = R0.reshape(-1, 9)
    R = R0.copy()
    R[fi] = _polar(lu.solve(area[fi, None] * B[fi] - sp * sp * (Lfc @ B[co])).reshape(-1, 3, 3))
    c = A.tocoo()
    E = V[c.row] - V[c.col]
    if stretch is not None:
        E = E + (0.5 * (stretch[c.row] + stretch[c.col]) * (E @ along))[:, None] * along
    b = np.zeros((len(V), 3))
    np.add.at(b, c.row, 0.5 * c.data[:, None] * np.einsum("nij,nj->ni", R[c.row] + R[c.col], E))
    hold = HOLD / radius ** 2 * area * (HOLD_MIN + _sstep((dist / radius - OPEN) / (1 - OPEN)) ** 2)
    lu = splu((Lff + sparse.diags(hold[fi])).tocsc())
    P[fi] = lu.solve(b[fi] - Lfc @ P0[co] + hold[fi, None] * P0[fi])
    return P, sel
