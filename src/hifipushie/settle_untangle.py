"""Cloth that passes through cloth, pulled back out the way it went in.

    pull(X, E, T, F, free) -> (k,) vertices, (k, 3) unit moves      which way each vertex at a crossing goes

Two sheets that cross do so along a line. Volino and Magnenat-Thalmann ("Resolving surface collisions through
intersection contour minimization", SIGGRAPH 2006) move the sheets the way that shortens that line fastest: it needs no
inside or outside, no order of the layers and no history, and it works for open sheets, a sheet through itself and a
sheet through its neighbour. Giving crushed cloth its lengths back (settle_open) does not do this: it holds the sheet's
shape, and a corner that has gone through stays through (the guide's own tee, 27 crossings to 1, 2026-12-28).

At a crossing, edge e (direction E) of one sheet pierces triangle T (normal N) of the other. The line leaves the pierce
point into each face beside e along R (in T's plane, into that face). Moving e by D slides the point by
D - (D.N / E.N) E, so the line shortens fastest for D along the sum over e's faces of R - (E.R / E.N) N. In the middle of
the line the two faces cancel; only its ends pull. So the sums are added over the whole line (crossings that share a
face) and both sheets move as one patch each, in opposite directions."""
from __future__ import annotations

import numpy as np

STEEP = 0.1   # |E.N| under this is read as this: an edge lying along the triangle would ask for an endless move


def pull(X: np.ndarray, E: np.ndarray, T: np.ndarray, F: np.ndarray, free: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """E (k, 2) edges through T (k, 3) triangles, as cloth._crossing_hits gives them. A sheet with no free vertex at the
    line leaves the whole move to the other."""
    if not len(E):
        return np.zeros(0, np.int64), np.zeros((0, 3))
    number = {tuple(sorted(map(int, f))): i for i, f in enumerate(F)}
    beside = {}
    want = {tuple(sorted(map(int, e))) for e in E}
    cand = np.flatnonzero(np.isin(F, np.unique(E)).sum(1) >= 2)
    for i in cand:
        a, b, c = map(int, F[i])
        for u, v, o in ((a, b, c), (b, c, a), (c, a, b)):
            k = (u, v) if u < v else (v, u)
            if k in want:
                beside.setdefault(k, []).append((int(i), o))
    # one graph node a face: faces beside e are one sheet, T is the other. `side` = which sheet, by walking the line
    link, G = {}, []
    for e, t in zip(E, T):
        t_ = number[tuple(sorted(map(int, t)))]
        fs = beside[tuple(sorted(map(int, e)))]
        for i, _ in fs:
            link.setdefault(i, []).append((t_, 1))
            link.setdefault(t_, []).append((i, 1))
        for (i, _), (j, _) in zip(fs, fs[1:]):
            link[i].append((j, 0))
            link[j].append((i, 0))
        G.append((fs[0][0], _shortens(X, e, t, [o for _, o in fs])))
    line, side = {}, {}
    for s in link:
        if s in side:
            continue
        side[s], line[s], todo = 0, s, [s]
        while todo:
            i = todo.pop()
            for j, other in link[i]:
                if j not in side:
                    side[j], line[j] = side[i] ^ other, s
                    todo.append(j)
    total = {}
    for i, g in G:
        total[line[i]] = total.get(line[i], 0.0) + (g if side[i] == 0 else -g)
    # the vertices at the line: e's own ends and T's corners, each with its sheet
    at = {}
    for (e, t), (i, _) in zip(zip(E, T), G):
        for v in map(int, e):
            at.setdefault((line[i], v), side[i])
        for v in map(int, t):
            at.setdefault((line[i], v), side[i] ^ 1)
    vs, ds = [], []
    for (ln, v), s in at.items():
        n = np.linalg.norm(total[ln])
        if free[v] and n > 1e-9:
            vs.append(v)
            ds.append(total[ln] / n * (1 if s == 0 else -1))
    return np.asarray(vs, np.int64), np.asarray(ds, float).reshape(-1, 3)


def _shortens(X, e, t, opposite: list) -> np.ndarray:
    """The move of edge e against triangle t that shortens their line fastest."""
    a, b = X[e[0]], X[e[1]]
    d = (b - a) / max(np.linalg.norm(b - a), 1e-12)
    n = np.cross(X[t[1]] - X[t[0]], X[t[2]] - X[t[0]])
    n = n / max(np.linalg.norm(n), 1e-30)
    en = float(d @ n)
    en = np.copysign(max(abs(en), STEEP), en)
    out = np.zeros(3)
    for o in opposite:
        m = np.cross(d, X[o] - a)          # the face's normal
        r = np.cross(n, m)
        ln = np.linalg.norm(r)
        if ln < 1e-15:
            continue                       # (the two faces lie in one plane: no line)
        r /= ln
        into = X[o] - a - ((X[o] - a) @ d) * d
        r = r if r @ into > 0 else -r
        out += r - (d @ r) / en * n
    return out
