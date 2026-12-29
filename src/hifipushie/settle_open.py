"""Cloth the fit squeezed on itself or pushed through its neighbour, opened before the solver gets it (settle_start.clear).

The fit limits how far a thread STRETCHES, not how short it gets, and doesn't look for cloth through cloth. So where cloth
crowds (the underarm, a sleeve gathered into its cuff) a few edges end at a quarter of their pattern length, a vertex
stands 0.1 mm from its own sheet, or a sheet goes through itself or the next one; clearing the body then pushes more of
it through. The solver fails at frame 0 on such cloth and the gate rightly refuses it, though the design is sound: 3 of
the first 5 plain tees, a centimetre apart in one measurement, were refused for it (2026-12-28).

`relax` works on the cloth round each such spot, and nothing further away moves: within RINGS edges every edge is
brought to SHORT..LONG x its pattern length, near sheets are pushed apart and crossing ones pulled back out
(settle_untangle), sewn ends moving as one and the body's standoff holding. Made pieces (stiff, resting as they start)
move only out of themselves, holding their fitted lengths; elsewhere the soft cloth gives way. Laps of two pieces are
settle_start's own step. A start with no spot is returned as it came, and so is one it can't better: what counts is
every crossing in the garment plus every spot of crushed cloth."""
from __future__ import annotations

import numpy as np

WANT = 0.0012   # m: a same-piece vertex nearer than this to its own sheet is opened (the solver's contact gap is 1 mm)
SHORT, LONG = 0.75, 1.01  # x the pattern length
RINGS = 5
ROUNDS = 16     # look again, relax the spots found, up to this often
SWEEPS = 60
LOOK = 5        # sweeps between two looks at where cloth crosses cloth
JOIN = 0.0005   # m: sewn ends this near each other are one point
MOST = 1500     # spots: past this the fit didn't come out (a sleeve that never settled: 1502 crossings), nothing to open
STEP = 0.0005   # m: the most a vertex moves in one sweep
STILL = 0.0001  # m: a round that moves nothing further than this and opens nothing is the last


def crushed(X: np.ndarray, M: dict, stitch_gap: float = 0.002) -> np.ndarray:
    """(k, 2) vertex and face of one piece nearer than WANT and facing alike, as cloth_job.start_self_check reads the
    parted start."""
    from . import cloth_job, cloth_zozo, folds
    F, piece = np.asarray(M["F"], np.int64), np.asarray(M["piece"])
    sew, st = (np.asarray(M[k], np.int64).reshape(-1, 2) for k in ("sew", "stitch"))
    none = np.zeros(len(X), bool)
    parted, _, _ = cloth_zozo.part_stitches(X, F, np.r_[sew, st], none, gap=stitch_gap, fixed=none)
    arrays = dict(X=parted, F=F, uv=np.asarray(M["uv"], float), piece=piece, sew=sew, stitch=st)
    if M.get("folds"):
        arrays["fold"] = folds.weights(M)
    return np.array([p[1:3] for p in cloth_job.start_self_check(arrays, gap=WANT)["pairs"]], np.int64).reshape(-1, 2)


def crossings(X: np.ndarray, M: dict, laps=()) -> tuple[np.ndarray, np.ndarray]:
    """Edges (k, 2) and triangles (k, 3) of every crossing away from a pressed fold and from the `laps` (piece pairs)."""
    from . import cloth, folds
    F, piece = np.asarray(M["F"], np.int64), np.asarray(M["piece"])
    sew, st = (np.asarray(M[k], np.int64).reshape(-1, 2) for k in ("sew", "stitch"))
    fold = np.asarray(folds.weights(M)) > 0 if M.get("folds") else np.zeros(len(X), bool)
    E, T = cloth._crossing_hits(X, {**M, "F": F, "sew": sew, "stitch": st})
    E, T = np.asarray(E, np.int64).reshape(-1, 2), np.asarray(T, np.int64).reshape(-1, 3)
    a, b = piece[E[:, 0]], piece[T[:, 0]]
    use = ~((a == b) & (fold[E].any(1) | fold[T].any(1)))
    for i, j in laps:
        use &= ~(((a == i) & (b == j)) | ((a == j) & (b == i)))
    return E[use], T[use]


def relax(M: dict, X: np.ndarray, body, gap: float, stitch_gap: float = 0.002, made=()) -> tuple[np.ndarray, dict]:
    """(X with its spots opened, {"spots": found at first, "left": at the end, "moved_mm", "moved": vertices, "rounds"}).
    `gap`: the distance from the body to keep; `made`: the stiff pieces. The best state seen is the one returned."""
    X = np.asarray(X, float)
    F, uv, piece, names = np.asarray(M["F"], np.int64), np.asarray(M["uv"], float), np.asarray(M["piece"]), list(M["names"])
    loose = ~np.isin(piece, [names.index(n) for n in made])
    laps = [(names.index(c["over"]), names.index(c["under"])) for c in M.get("closures") or []
            if c.get("over") != c.get("under") and c.get("over") in names and c.get("under") in names]

    def crossed(Y):  # (what relax may work on: every crossing but one between two different stiff pieces)
        e, t = crossings(Y, M, laps)
        k = loose[e[:, 0]] | loose[t[:, 0]] | (piece[e[:, 0]] == piece[t[:, 0]])
        return e[k], t[k]

    def look(Y):
        n = crushed(Y, M, stitch_gap)
        return n[loose[n[:, 0]]], *crossed(Y)
    near, E_, T_ = look(X)
    found = _count(near, E_, T_)
    rep = {"spots": found, "left": found, "moved_mm": 0.0, "moved": 0, "rounds": 0}
    if not 0 < found <= MOST:
        return X, rep
    E = np.unique(np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1), axis=0)
    L = np.linalg.norm(uv[E[:, 0]] - uv[E[:, 1]], axis=1)
    stiff = ~loose[E].any(1)
    L[stiff] = np.linalg.norm(X[E[stiff, 0]] - X[E[stiff, 1]], axis=1)
    lo, hi = np.where(stiff, 1.0, SHORT) * L, np.where(stiff, 1.0, LONG) * L
    join, bV, bT = _joined(M, X), np.asarray(body.V, float), np.asarray(body.T, np.int64)
    best, Y, free, seen = X, X.copy(), np.zeros(len(X), bool), near
    for r in range(ROUNDS):
        seed = np.zeros(len(X), bool)
        seed[near[:, 0]] = True
        seed[F[near[:, 1]].ravel()] = True
        own = np.zeros(len(X), bool)  # (a stiff piece moves only where it goes through itself)
        both = ~loose[E_[:, 0]] & ~loose[T_[:, 0]]
        own[E_[both].ravel()] = True
        own[T_[both].ravel()] = True
        seed[E_.ravel()] = True
        seed[T_.ravel()] = True
        free |= (_rings(seed, E, join) & loose) | (_rings(own, E, join) & ~loose)
        # (cloth sewn to a stiff piece that stays keeps its seam: moved alone it opened a cuff's by 8 mm)
        free &= ~np.isin(join, join[~loose & ~free])
        # (every pair found so far is kept apart: with only the last look's, a vertex by a held band went to and fro
        # between two faces for all the rounds)
        seen = np.unique(np.r_[seen, near], axis=0)
        was, Y = Y, _lengths(Y, F, E, lo, hi, free, seen, join, bV, bT, gap, crossed)
        near, E_, T_ = look(Y)
        rep["rounds"] = r + 1
        if (left := _count(near, E_, T_)) < rep["left"]:
            best, rep["left"] = Y.copy(), left
        elif np.linalg.norm(Y - was, axis=1).max() < STILL:
            break
        if not left:
            break
    by = np.linalg.norm(best - X, axis=1)
    rep.update(moved_mm=round(1000 * float(by.max()), 2), moved=int((by > 1e-6).sum()))
    return best, rep


def _count(near, E, T) -> int:
    return len(np.unique(near[:, 0])) + len(np.unique(np.r_[E.ravel(), T.ravel()]))


def _joined(M: dict, X: np.ndarray) -> np.ndarray:
    """One number per point: sewn ends standing together share it (a dart's or a pleat's three too)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    sw = np.r_[np.asarray(M["sew"], np.int64).reshape(-1, 2), np.asarray(M["stitch"], np.int64).reshape(-1, 2)]
    sw = sw[np.linalg.norm(X[sw[:, 0]] - X[sw[:, 1]], axis=1) < JOIN]
    return connected_components(coo_matrix((np.ones(len(sw)), (sw[:, 0], sw[:, 1])), (len(X), len(X))), directed=False)[1]


def as_one(X: np.ndarray, out: np.ndarray, join: np.ndarray, free: np.ndarray) -> np.ndarray:
    """X moved to `out`, sewn ends together, as the one of them that has to move most: cleared from the body each by
    itself, seams opened up to 5.8 mm (2026-12-28)."""
    by = out - X
    far = np.argsort(np.linalg.norm(by, axis=1), kind="stable")
    whole = np.zeros((join.max() + 1, 3))
    whole[join[far]] = by[far]
    return X + whole[join] * free[:, None]


def _rings(seed: np.ndarray, E: np.ndarray, join: np.ndarray) -> np.ndarray:
    """The vertices within RINGS edges of the seed, across seams."""
    on = np.zeros(join.max() + 1, bool)
    on[join[seed]] = True
    J = join[E]
    for _ in range(RINGS):
        on[J[on[J].any(1)].ravel()] = True
    return on[join]


def _lengths(X, F, E, lo, hi, free, near, join, bV, bT, gap, crossed):
    """SWEEPS rounds of: every edge at a free vertex toward lo..hi, each near pair apart, crossing cloth pulled out,
    sewn ends together; the body's standoff after every tenth."""
    from . import cloth, settle_untangle
    from .rig_template import _closest_on_triangles
    use = free[E].any(1)
    E, lo, hi, n = E[use], lo[use], hi[use], join.max() + 1
    w = free[E].astype(float)
    w /= w.sum(1, keepdims=True)
    X = X.copy()
    pv, pd = np.zeros(0, np.int64), np.zeros((0, 3))
    for s in range(SWEEPS):
        if s % LOOK == 0:
            E_, T_ = crossed(X)
            pv, pd = settle_untangle.pull(X, E_, T_, F, free)
        d = X[E[:, 1]] - X[E[:, 0]]
        l = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
        off = (l - np.clip(l, lo, hi))[:, None] * d / l[:, None]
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
        move = move / np.maximum(hits, 1.0)[:, None] * 1.5
        # (the pull is added whole, not averaged with a vertex's six edges: it must win where the lengths are content)
        out, n_ = np.zeros((n, 3)), np.zeros(n)
        _add(out, n_, join[pv], pd * STEP)
        move += out / np.maximum(n_, 1.0)[:, None]
        step = move[join]
        step[~free] = 0.0
        X += step * np.minimum(1.0, STEP / np.maximum(np.linalg.norm(step, axis=1), 1e-12))[:, None]
        if s % 10 == 9:
            out, _ = cloth._clear_exact(X, F, free, bV, bT, gap=gap, rounds=6, signed=len(bT))
            X = as_one(X, out, join, free)
    return X


def _add(move, hits, at, by):
    np.add.at(move, at, by)
    np.add.at(hits, at, (np.linalg.norm(by, axis=1) > 1e-9).astype(float))
