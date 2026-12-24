"""Artist retopo: vertices that COME OUT where they are drawn (`Cage.land`).

Subdividing draws every point toward its neighbours: a rim comes out inside its points, a crease shallower than it was drawn. The
press puts free vertices back on the sculpt, but nothing puts back a pinned one (a brow's edge, the lips, an eye's rim). So the
drawn points are moved out by what the smoothing will take: the smoothing is one known sum of the points, solved backwards. The
free skin beside them is pressed in between, which moves them a little again, so it takes a few rounds.

`settle(V, F, pinned, want, sculpt, levels)`: V with the wanted vertices moved, and what is left. It follows retopo_press with after=1
and the levels it is told (`Cage.levels`): the subdivisions before the press take as much again. A point is never moved further than FAR: one that would have to be has nothing beside it to hold it."""
from __future__ import annotations

import numpy as np

from .artretopo_lines import smoothed
from .artretopo_onto import choose
from .artretopo_round import fit

REACH = 0.03                # as far as the press looks for the sculpt
FAR = 0.02
ROUNDS = 6


def _normals(V, F):
    n = np.zeros_like(V); f = np.cross(V[F[:, 2]] - V[F[:, 0]], V[F[:, 3]] - V[F[:, 1]])
    for j in range(4):
        np.add.at(n, F[:, j], f)
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-15)[:, None]


def _weights(w, F):
    """a vertex weight after one subdivision: corners keep theirs, edges and faces take the mean (`smoothed`'s order)"""
    E = np.unique(np.sort(np.stack([F, np.roll(F, -1, 1)], 2).reshape(-1, 2), axis=1), axis=0)
    return np.concatenate([w, w[E].mean(1), w[F].mean(1)])


def _wound(F) -> np.ndarray:
    """the faces all turned the same way round (the press does that first): a cage may be drawn with some of them backwards"""
    F = [list(q) for q in np.asarray(F).tolist()]; edge: dict = {}
    for k, q in enumerate(F):
        for x, y in zip(q, q[1:] + q[:1]):
            edge.setdefault((min(x, y), max(x, y)), []).append((k, x < y))
    turn = [None] * len(F)
    for s in range(len(F)):
        if turn[s] is None:
            turn[s] = False; todo = [s]
            while todo:
                k = todo.pop(); q = F[k]
                for x, y in zip(q, q[1:] + q[:1]):
                    for j, way in edge[(min(x, y), max(x, y))]:
                        if turn[j] is None:
                            turn[j] = turn[k] ^ (way == (x < y)); todo.append(j)
    return np.array([q[::-1] if t else q for q, t in zip(F, turn)])


def _onto(mesh, p, n, out=1):
    """the press for one vertex: along its normal, either way, by the press's own rule (artretopo_onto). out: -1 for a sculpt wound inside out"""
    hits = []
    for s in (1, -1):
        for t, k in zip(*mesh.rays(p, n * s, True)):
            if t < REACH:
                a, b, c = mesh.tri[k]; m = np.cross(b - a, c - a); hits.append((s * t, out * float(m @ n) / max(np.linalg.norm(m), 1e-30)))
    t = choose(hits)
    return p if t is None else p + n * t


def pressed(V, F, free, mesh, near=None, out=1, levels=1):
    """(the coarse pressed mesh, its faces, its press weights): `levels` subdivisions, then onto the sculpt (mesh; None: no press).
    near: the vertices to press (a mask over the subdivided mesh). out: as in _onto"""
    P, G = smoothed(V, F, levels); w = _shared(np.asarray(free, float), F, levels)
    if mesh is not None:
        N = _normals(P, G); do = np.nonzero((w > 1e-4) & (True if near is None else near))[0]
        P = P.copy(); P[do] = np.reshape([P[i] + w[i] * (_onto(mesh, P[i], N[i], out) - P[i]) for i in do], (-1, 3))         # none: all of it pinned
    return P, G, w


def finished(P, G, w, mesh, near=None, out=1):
    """the pressed mesh as it is delivered: moved out by what the last subdivision takes (artretopo_round), then subdivided once more"""
    if mesh is not None:
        def surface(X):
            S, H = smoothed(X, G, 1); return S[:len(X)], _normals(S, H)[:len(X)]

        def nearest(p):
            q, k = mesh.closest(p)[:2]; return q, out * mesh.face_normals[k]
        P = fit(P, w if near is None else np.where(near, w, 0.0), surface, nearest)
    return smoothed(P, G, 1)


def _shared(w, F, levels):
    """a weight per vertex on the mesh subdivided `levels` times"""
    for _ in range(levels):
        w, F = _weights(w, F), smoothed(np.zeros((len(w), 1)), F, 1)[1]
    return w


def settle(V, F, pinned, want: dict, mesh=None, levels=1) -> tuple[np.ndarray, dict]:
    """want: {pinned vertex: where it is to come out}. Returns (V, {vertex: mm left}). V[i] of a wanted vertex: its first guess"""
    V = np.array(V, float); F = _wound(F); ids = sorted(want); goal = np.array([want[i] for i in ids]); start = goal.copy()
    if not ids:
        return V, {}
    free = np.ones(len(V)); free[list(pinned)] = 0.0
    I = np.zeros((len(V), len(ids))); I[ids, range(len(ids))] = 1.0
    P1, G = smoothed(I, F, levels); w = _shared(free, F, levels); M = smoothed((1 - w)[:, None] * P1, G, 1)[0][ids]       # how each comes out with each
    touch = np.zeros(len(P1), bool); touch[ids] = True                     # only the skin within two edges of them matters
    for _ in range(2):
        touch[np.unique(G[touch[G].any(1)])] = True
    box = None; out = 1
    if mesh is not None:
        out = 1 if mesh.signed_volume() >= 0 else -1; lo, hi = goal.min(0) - 0.08, goal.max(0) + 0.08; box = mesh.submesh(((mesh.tri >= lo) & (mesh.tri <= hi)).all((1, 2)))
        box = box if len(box.F) else None
    solve = np.linalg.solve(M.T @ M + 1e-3 * np.eye(len(ids)), M.T); best = None
    for r in range(ROUNDS + 1):
        P, G1, w1 = pressed(V, F, free, box, touch, out, levels); miss = goal - finished(P, G1, w1, box, touch, out)[0][ids]; e = np.linalg.norm(miss, axis=1)
        if best is None or e.max() + e.mean() < best[0]:
            best = (e.max() + e.mean(), V.copy(), e)
        if r == ROUNDS or e.max() < 2e-4:
            break
        t = V[ids] + solve @ miss - start; far = np.linalg.norm(t, axis=1); V[ids] = start + t * np.minimum(1, FAR / np.maximum(far, 1e-12))[:, None]
    return best[1], {i: round(1e3 * x, 1) for i, x in zip(ids, best[2])}


def notes(V, left: dict, within: float = 1.0) -> list:
    """what to tell the artist: the landed vertices that still come out elsewhere"""
    bad = sorted((i for i in left if left[i] > within), key=lambda i: -left[i])
    return [] if not bad else [f"land: {len(bad)} of {len(left)} vertices come out more than {within} mm from where they were drawn, the worst {left[bad[0]]} mm at "
                               f"{np.round(V[bad[0]], 3).tolist()}: the smoothing takes more there than moving the point can give back. A supporting loop close by on "
                               "each side holds it, and no sharp turn between two of the points"]
