"""Artist retopo: cut skin away from a triangle mesh and close the holes so nothing shows where it was (retopo_repose).

`open_rims`: after faces are deleted, trims the edge until every hole the cut made is one simple loop (no tooth, no two
holes sharing a vertex); the sculpt's own holes are left as they are unless the cut runs into them.
`close`: each loop is laid on an ellipse of its own length and proportions, filled with evenly spaced points at the
sculpt's edge length and triangulated there (the loop is convex, so nothing can fold), then the new points go where the
surface bends least while leaving the skin round it in the direction that skin already has (a thin plate: the second
Laplacian solved to zero). So a flank closes round, a stump closes as a dome, and no ledge marks the loop. Colours run
across the hole from its rim (first Laplacian)."""
from __future__ import annotations

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu
from scipy.spatial import Delaunay

from .artretopo_arm import edges, graph


def _directed(F):
    return np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])


def boundary(F, n) -> np.ndarray:
    """the open edges, as the faces run along them"""
    D = _directed(F); k = np.minimum(D[:, 0], D[:, 1]) * n + np.maximum(D[:, 0], D[:, 1])
    _, first, c = np.unique(k, return_index=True, return_counts=True)
    return D[first[c == 1]]


def open_rims(F, n, was) -> tuple[np.ndarray, list]:
    """(faces kept, [loop of vertices, in the order a fill's faces run]). was: the open edges before anything was cut"""
    from scipy.sparse.csgraph import connected_components
    old = np.unique(np.sort(was, axis=1) @ [n, 1]) if len(was) else np.array([], int)
    keep = F
    while True:
        B = boundary(keep, n)
        if not len(B):
            return keep, []
        _, lab = connected_components(graph(B, n), directed=False)
        new = ~np.isin(np.sort(B, axis=1) @ [n, 1], old); B = B[np.isin(lab[B[:, 0]], np.unique(lab[B[new, 0]]))]
        if not len(B):
            return keep, []
        deg = np.bincount(B.ravel(), minlength=n); pinch = (deg != 0) & (deg != 2)
        key = np.sort(B, axis=1) @ [n, 1]
        tooth = sum(np.isin(np.sort(keep[:, e], axis=1) @ [n, 1], key).astype(int) for e in ([0, 1], [1, 2], [2, 0])) > 1
        bad = tooth | pinch[keep].any(1)
        if not bad.any():
            break
        keep = keep[~bad]
    nxt = {}
    for a, b in B.tolist():
        nxt.setdefault(a, []).append(b); nxt.setdefault(b, []).append(a)
    ahead = {a: b for a, b in B.tolist()}; loops = []; seen = set()
    for a in sorted(nxt):
        if a in seen:
            continue
        loop = [a]; seen.add(a); cur = nxt[a][0]
        while cur != a:
            loop.append(cur); seen.add(cur); x, y = nxt[cur]; cur = y if x == loop[-2] else x
        with_faces = sum(ahead.get(u) == v for u, v in zip(loop, loop[1:] + loop[:1]))
        loops.append(loop[::-1] if with_faces * 2 >= len(loop) else loop)      # the fill runs the other way
    return keep, loops


def _ellipse(P, step):
    """the loop's places on an ellipse of its proportions and length, and the even points inside it"""
    X = P - P.mean(0); w, U = np.linalg.eigh(X.T @ X); q = X @ U[:, ::-1][:, :2]
    ratio = float(np.clip(np.ptp(q[:, 1]) / max(np.ptp(q[:, 0]), 1e-12), 1 / 8, 1))
    seg = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1); s = np.concatenate([[0], np.cumsum(seg)[:-1]]) / seg.sum()
    t = np.linspace(0, 2 * np.pi, 20001); c = np.stack([np.cos(t), ratio * np.sin(t)], 1)
    a = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]); c = c * seg.sum() / a[-1]
    k = int(np.argmax(q[:, 0])); s = (s - s[k]) % 1.0                                    # its far end on the long axis
    rim = np.stack([np.interp(s * a[-1], a, c[:, j]) for j in (0, 1)], 1)
    A, B = c[:, 0].max(), c[:, 1].max(); gx = np.arange(-A, A + step, step); gy = np.arange(-B, B + step, step * 0.8660254)
    g = np.stack(np.meshgrid(gx, gy, indexing="ij"), -1); g[:, 1::2, 0] += step / 2; g = g.reshape(-1, 2)
    ia, ib = max(A - 0.7 * step, 1e-9), max(B - 0.7 * step, 1e-9)
    g = g[(g[:, 0] / ia) ** 2 + (g[:, 1] / ib) ** 2 < 1]
    return rim, g if len(g) else np.zeros((1, 2))


def close(V, F, C, loops, step, soft: int = 2):
    """fill the loops; soft: how many rings of the skin round each hole may move with it, to hide the join. Returns
    (V, F, C, mask of the vertices made or moved)"""
    V = [np.asarray(V, float)]; F = [F]; n = n0 = len(V[0]); C0 = None if C is None else np.asarray(C, float)
    for loop in loops:
        rim, inner = _ellipse(V[0][loop], step); tri = Delaunay(np.concatenate([rim, inner])).simplices
        P = np.concatenate([rim, inner]); u, v = P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]]
        area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]; tri = np.where((area < 0)[:, None], tri[:, [0, 2, 1]], tri)
        have = set(map(tuple, np.sort(_directed(tri), axis=1).tolist())); k = len(loop)
        if any((min(i, (i + 1) % k), max(i, (i + 1) % k)) not in have for i in range(k)):
            raise ValueError(f"a hole of {k} edges near {V[0][loop].mean(0).round(3).tolist()} could not be closed: the "
                             "sculpt's skin is too broken there; clean it, or move the cut")
        ids = np.concatenate([loop, n + np.arange(len(inner))]); F.append(ids[tri])
        V.append(np.full((len(inner), 3), V[0][loop].mean(0))); n += len(inner)
    V, F = np.concatenate(V), np.concatenate(F); made = np.arange(n) >= n0
    if not loops:
        return V, F, C, made
    E = edges(F); A = graph(E, n); A = A + A.T; deg = np.asarray(A.sum(1)).ravel()
    L = (sparse.diags(1 / np.maximum(deg, 1)) @ A - sparse.identity(n)).tocsr()

    def solve(M, free, X):
        """X with the free rows solved so that M X = 0 there"""
        i = np.flatnonzero(free); o = np.flatnonzero(~free); lu = splu(M[i][:, i].tocsc()); Y = X.copy()
        Y[i] = lu.solve(-(M[i][:, o] @ X[o])); return Y

    if C0 is not None:
        C = np.concatenate([C0, np.full((n - n0, C0.shape[1]), 255.0)])
        rim = np.unique(np.concatenate(loops)); C[rim] = (A[rim] @ (C * ~made[:, None])) / np.maximum(A[rim] @ (~made * 1.0), 1)[:, None]
        C = np.clip(np.round(solve(L, made, C)), 0, 255).astype(np.uint8)
    V = solve(L, made, V); free = made.copy(); free[np.concatenate(loops)] = True
    own = boundary(F, n); stay = np.zeros(n, bool); stay[own.ravel()] = True        # the sculpt's own open edges hold still
    for _ in range(max(soft - 1, 0)):
        free |= (A @ free.astype(float)) > 0
    free &= ~stay | made
    W = L.T @ L
    V = solve(W.tocsr(), free, V)
    return V, F, C, free
