"""Cloth the fit squeezed on itself, opened before the solver gets it (settle_start.clear's last step).

The fit limits how far a thread STRETCHES, not how short it gets, so where cloth crowds (the underarm, a hem over the
hips) a few edges end at a quarter of their pattern length and a vertex stands 0.1 mm from its own sheet, or a clearing
from the body pushes one through it. The solver fails at frame 0 on such cloth and the gate rightly refuses it, though
the design is sound: four of six plain tees, a centimetre apart in one measurement, were refused for it (2026-12-28).

`relax` gives the cloth round each such spot its own lengths back: within RINGS edges of it every edge is brought to
SHORT..LONG x its pattern length and near sheets are pushed apart, while sewn ends move as one and the body's standoff
holds. Made pieces (stiff, resting as they start) stay. Nothing further away moves, and a start with no such spot is returned as it came."""
from __future__ import annotations

import numpy as np

WANT = 0.0012   # m: a same-piece vertex nearer than this to its own sheet is opened (the solver's contact gap is 1 mm)
SHORT, LONG = 0.75, 1.01  # x the pattern length
RINGS = 5
ROUNDS = 12     # look again, relax the spots found, up to this often
SWEEPS = 60
JOIN = 0.0005   # m: sewn ends this near each other are one point
MOST = 400      # spots: past this the fit didn't come out (a sleeve that never settled: 1502 crossings), nothing to open
STEP = 0.0005   # m: the most a vertex moves in one sweep


def spots(X: np.ndarray, M: dict, stitch_gap: float = 0.002) -> tuple[np.ndarray, np.ndarray]:
    """((k, 2) vertex and face of one piece nearer than WANT and facing alike, as cloth_job.start_self_check reads the
    parted start; the vertices of every same-piece crossing away from a pressed fold)."""
    from . import cloth, cloth_job, cloth_zozo, folds
    F, piece = np.asarray(M["F"], np.int64), np.asarray(M["piece"])
    sew, st = (np.asarray(M[k], np.int64).reshape(-1, 2) for k in ("sew", "stitch"))
    none = np.zeros(len(X), bool)
    parted, _, _ = cloth_zozo.part_stitches(X, F, np.r_[sew, st], none, gap=stitch_gap, fixed=none)
    arrays = dict(X=parted, F=F, uv=np.asarray(M["uv"], float), piece=piece, sew=sew, stitch=st)
    fold = none
    if M.get("folds"):
        arrays["fold"] = folds.weights(M)
        fold = np.asarray(arrays["fold"]) > 0
    near = np.array([p[1:3] for p in cloth_job.start_self_check(arrays, gap=WANT)["pairs"]], np.int64).reshape(-1, 2)
    E, T = cloth._crossing_hits(X, {**M, "F": F, "sew": sew, "stitch": st})
    E, T = np.asarray(E, np.int64).reshape(-1, 2), np.asarray(T, np.int64)
    T = T if T.ndim == 2 else F[T]
    T = T.reshape(-1, 3)
    own = (piece[E[:, 0]] == piece[T[:, 0]]) & ~fold[E].any(1) & ~fold[T].any(1)
    return near, np.unique(np.r_[E[own].ravel(), T[own].ravel()])


def relax(M: dict, X: np.ndarray, body, gap: float, stitch_gap: float = 0.002, made=()) -> tuple[np.ndarray, dict]:
    """(X with its squeezed spots opened, {"spots": vertices found at first, "left": at the end, "moved_mm", "rounds"}).
    `gap`: the distance from the body to keep; `made`: the pieces that stay. The best state seen is the one returned: never worse than it came."""
    X = np.asarray(X, float)
    F, uv = np.asarray(M["F"], np.int64), np.asarray(M["uv"], float)
    loose = ~np.isin(M["piece"], [list(M["names"]).index(n) for n in made])
    near, crossed = _loose(spots(X, M, stitch_gap), loose)
    found = _count(near, crossed)
    rep = {"spots": found, "left": found, "moved_mm": 0.0, "rounds": 0}
    if not 0 < found <= MOST:
        return X, rep
    E = np.unique(np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1), axis=0)
    L = np.linalg.norm(uv[E[:, 0]] - uv[E[:, 1]], axis=1)
    join, bV, bT = _joined(M, X), np.asarray(body.V, float), np.asarray(body.T, np.int64)
    best, Y, free = X, X.copy(), np.zeros(len(X), bool)
    for r in range(ROUNDS):
        seed = np.zeros(len(X), bool)
        seed[near[:, 0]] = True
        seed[F[near[:, 1]].ravel()] = True
        seed[crossed] = True
        free |= _rings(seed, E, join) & loose
        Y = _lengths(Y, F, E, L, free, near, join, bV, bT, gap)
        near, crossed = _loose(spots(Y, M, stitch_gap), loose)
        rep["rounds"] = r + 1
        if (left := _count(near, crossed)) < rep["left"]:
            best, rep["left"] = Y.copy(), left
        if not left:
            break
    rep["moved_mm"] = round(1000 * float(np.linalg.norm(best - X, axis=1).max()), 2)
    return best, rep


def _loose(found, loose):
    return found[0][loose[found[0][:, 0]]], found[1][loose[found[1]]]


def _count(near, crossed) -> int:
    return len(np.unique(np.r_[near[:, 0], crossed]))


def _joined(M: dict, X: np.ndarray) -> np.ndarray:
    """One number per point: sewn ends standing together share it (a dart's or a pleat's three too)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    sw = np.r_[np.asarray(M["sew"], np.int64).reshape(-1, 2), np.asarray(M["stitch"], np.int64).reshape(-1, 2)]
    sw = sw[np.linalg.norm(X[sw[:, 0]] - X[sw[:, 1]], axis=1) < JOIN]
    return connected_components(coo_matrix((np.ones(len(sw)), (sw[:, 0], sw[:, 1])), (len(X), len(X))), directed=False)[1]


def _rings(seed: np.ndarray, E: np.ndarray, join: np.ndarray) -> np.ndarray:
    """The vertices within RINGS edges of the seed, across seams."""
    on = np.zeros(join.max() + 1, bool)
    on[join[seed]] = True
    J = join[E]
    for _ in range(RINGS):
        on[J[on[J].any(1)].ravel()] = True
    return on[join]


def _lengths(X, F, E, L, free, near, join, bV, bT, gap):
    """SWEEPS rounds of: every edge at a free vertex toward SHORT..LONG x its length, each near pair apart, sewn ends
    together; the body's standoff after every tenth."""
    from . import cloth
    from .rig_template import _closest_on_triangles
    use = free[E].any(1)
    E, L, n = E[use], L[use], join.max() + 1
    w = free[E].astype(float)
    w /= w.sum(1, keepdims=True)
    X = X.copy()
    for s in range(SWEEPS):
        d = X[E[:, 1]] - X[E[:, 0]]
        l = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
        off = (l - np.clip(l, SHORT * L, LONG * L))[:, None] * d / l[:, None]
        move, hits = np.zeros((n, 3)), np.zeros(n)
        _add(move, hits, join[E[:, 0]], off * w[:, :1])
        _add(move, hits, join[E[:, 1]], -off * w[:, 1:])
        if len(near):
            v, T = near[:, 0], F[near[:, 1]]
            bary, d_ = _closest_on_triangles(X[v], X[T[:, 0]], X[T[:, 1]], X[T[:, 2]])
            away = X[v] - (bary[:, :, None] * X[T]).sum(1)
            short = np.maximum(WANT - d_, 0.0)[:, None] * away / np.maximum(d_, 1e-9)[:, None]
            _add(move, hits, join[v], 0.5 * short)
            for k in range(3):
                _add(move, hits, join[T[:, k]], -0.5 * short * bary[:, k:k + 1])
        step = (move / np.maximum(hits, 1.0)[:, None] * 1.5)[join]
        step[~free] = 0.0
        X += step * np.minimum(1.0, STEP / np.maximum(np.linalg.norm(step, axis=1), 1e-12))[:, None]
        if s % 10 == 9:
            out, _ = cloth._clear_exact(X, F, free, bV, bT, gap=gap, rounds=6, signed=len(bT))
            # (sewn ends move as the one that has to move most: cleared each by itself, a seam opened 1.3 mm)
            by = out - X
            far = np.argsort(np.linalg.norm(by, axis=1), kind="stable")
            whole = np.zeros((n, 3))
            whole[join[far]] = by[far]
            X = X + whole[join] * free[:, None]
    return X


def _add(move, hits, at, by):
    np.add.at(move, at, by)
    np.add.at(hits, at, (np.linalg.norm(by, axis=1) > 1e-9).astype(float))
