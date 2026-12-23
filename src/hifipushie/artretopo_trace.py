"""Artist retopo: a line read off the sculpt (`Cage.trace`), so that nobody types a brow's or a lip's points in by hand.

The artist gives a few rough points along an edge the eye reads (off a close-up or a slice) and says which way the skin bends
there: "ridge" (it stands out: a brow's edge, a pit's rim, a fold's lip) or "valley" (it runs in: the line between the lips, the
crease round a muzzle's ball, where an eyeball meets the face). Each rough point moves to the strongest such bend near it, and
the line runs from one to the next along the sculpt where the bend is strongest: a drawing program's magnetic lasso, on a mesh.

The bend at a vertex is measured over a patch `size` in radius (what is finer is left out): the degrees the skin turns from one
side of the patch to the other, + for a ridge. A stretch with next to none is told: there is no edge there to follow."""
from __future__ import annotations

import numpy as np

KINDS = {"ridge": 1.0, "valley": -1.0}
GLUE = 0.008                # a nick in the skin's edge this wide is stepped over
SAME = 1e-6                 # corners this close along a line are one corner
FLAT = 12.0                 # degrees across the patch: under this an eye sees a round form, not an edge


def _normals(V, F):
    n = np.zeros_like(V); f = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    for j in range(3):
        np.add.at(n, F[:, j], f)
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-15)[:, None]


def bends(V, F, size: float) -> np.ndarray:
    """per vertex, the degrees the surface turns across a patch of radius `size`: + stands out, - runs in. Along the way it
    turns the most, so that a straight edge and a rim that curves read alike. Where the sculpt is too coarse for that, the patch
    is its nearest corners"""
    from scipy.spatial import cKDTree
    N = _normals(V, F); kd = cKDTree(V); near = kd.query_ball_point(V, size); out = np.zeros(len(V))
    for i, js in enumerate(near):
        r = size
        if len(js) < 6:
            far, js = kd.query(V[i], min(9, len(V))); r = far.max()
        d = V[js] - V[i]; n = N[js].sum(0); n /= max(np.linalg.norm(n), 1e-15)
        t = np.cross(n, [1.0, 0, 0] if abs(n[0]) < 0.8 else [0, 1.0, 0]); t /= np.linalg.norm(t); b = np.cross(n, t)
        x, y, g = d @ t, d @ b, N[js]                        # the normals' slope over the patch: its shape operator
        A = np.c_[x, y, np.ones(len(js))]
        S = np.linalg.lstsq(A, np.c_[g @ t, g @ b], rcond=None)[0][:2]; w = np.linalg.eigvalsh((S + S.T) / 2)
        out[i] = np.degrees(w[np.argmax(np.abs(w))] * 2 * r)
    return out


def points(line, who: str) -> np.ndarray:
    """the line as an n x 3 array; refused when it isn't one"""
    P = np.asarray(line, float)
    if P.ndim != 2 or P.shape[1] != 3 or len(P) < 2 or not np.isfinite(P).all():
        raise ValueError(f"{who}: the line is 2 or more points [x, y, z], not an array of shape {P.shape}")
    return P


def spread(line, n: int, closed: bool = False, at=()) -> np.ndarray:
    """n points along a line, evenly by length. at: points the line must keep (its corners): each takes the nearest of the n,
    and the others spread evenly between them. closed: the line runs back to its first point, and the first of the n lies at
    at[0], or where the line starts. Open: both ends are kept"""
    line = points(line, "spread")
    L = np.asarray(line, float); at = np.atleast_2d(np.asarray(at, float)) if len(at) else np.zeros((0, 3))
    if closed and np.linalg.norm(L[0] - L[-1]) > 1e-9:
        L = np.vstack([L, L[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(L, axis=0), axis=1))]; T = s[-1]
    if n < 2 + closed or T <= 0 or len(at) > n:
        raise ValueError(f"spread: {n} points, {len(at)} of them given, on a line {T:.4f} long")

    def where(p):
        a, d = L[:-1], np.diff(L, axis=0); t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-18), 0, 1)
        k = int(np.linalg.norm(a + t[:, None] * d - p, axis=1).argmin()); return s[k] + t[k] * (s[k + 1] - s[k])
    fix = [where(p) for p in at]; first = fix[0] if closed and fix else 0.0
    fix = sorted((f - first) % T for f in fix) if closed else sorted(fix)
    fix = [0.0] + [f for k, f in enumerate(fix) if SAME < f < T - SAME and (k == 0 or f - fix[k - 1] > SAME)] + ([] if closed else [T])
    ends = fix + [T] if closed else fix; gaps = np.diff(ends); m = n if closed else n - 1
    if len(gaps) > m:
        raise ValueError(f"spread: {n} points can't keep {len(at)} given ones and the ends")
    share = np.ones(len(gaps), int)                          # each stretch one edge, the rest where the edges are longest
    for _ in range(m - len(gaps)):
        share[np.argmax(gaps / share)] += 1
    u = np.concatenate([np.linspace(a, b, k, endpoint=False) for a, b, k in zip(ends[:-1], ends[1:], share)] + ([] if closed else [[T]]))
    u = (u + first) % T if closed else u
    return np.stack([np.interp(u, s, L[:, j]) for j in range(3)], 1)


def trace(sculpt, points, kind: str = "ridge", closed: bool = False, size: float = 0.004, reach: float = 0.008, step: float = 0.002):
    """(the line, [weakest stretch's bend in degrees per stretch]). sculpt: a Sculpt; points: rough points [x, y, z] in order, each
    within `reach` of the edge"""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra
    from scipy.spatial import cKDTree
    if kind not in KINDS:
        raise ValueError(f"trace: kind {kind!r}: 'ridge' (the skin stands out along it) or 'valley' (it runs in)")
    P = np.asarray(points, float)
    if P.ndim != 2 or P.shape[1] != 3 or len(P) < 2 + closed or not np.isfinite(P).all():
        raise ValueError(f"trace: {2 + closed} or more points [x, y, z]")
    way = np.vstack([P, P[:1]]) if closed else P; m = sculpt.m
    fine = np.vstack([np.linspace(a, b, max(int(np.linalg.norm(b - a) / 0.01), 1) + 1) for a, b in zip(way[:-1], way[1:])])
    wide = 2 * reach + 0.35 * np.linalg.norm(np.diff(way, axis=0), axis=1).max()            # an edge bows between two points
    keep = cKDTree(fine).query(m.V, distance_upper_bound=wide)[0] < np.inf
    if keep.sum() < 10:
        raise ValueError(f"trace: the points lie off the sculpt (none of it within {wide:.3f} of them)")
    F = m.F[keep[m.F].all(1)]; used, F = np.unique(F, return_inverse=True); F = F.reshape(-1, 3); V = m.V[used]
    b = bends(V, F, size) * KINDS[kind]; kd = cKDTree(V); ids = []
    for k, p in enumerate(P):
        js = kd.query_ball_point(p, reach)
        if not js:
            raise ValueError(f"trace: point {k} {p.round(3).tolist()} is {kd.query(p)[0] * 1e3:.0f} mm off the sculpt: put it on it (c.front(x, z)), within {1e3 * reach:.0f} mm of the edge")
        js = np.array(js); ids.append(int(js[np.argmax(b[js] - 0.5 * b[js].max() * (np.linalg.norm(V[js] - p, axis=1) / reach) ** 2)]))
    E = np.unique(np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1), axis=0)
    good = np.clip(b / max(np.percentile(b[ids], 50), FLAT), 0, 1); cost = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1) / (0.03 + good[E].mean(1) ** 2)
    G = csr_matrix((cost, (E[:, 0], E[:, 1])), (len(V), len(V))); out = []; weak = []
    for k, (i, j) in enumerate(zip(ids, ids[1:] + ids[:1] if closed else ids[1:])):
        d, came = dijkstra(G, directed=False, indices=i, return_predecessors=True)
        if not np.isfinite(d[j]) or i == j:
            raise ValueError(f"trace: points {k} and {(k + 1) % len(P)} " + ("land on one place" if i == j else "aren't joined by the sculpt's surface") + ": move them")
        q = [j]
        while q[-1] != i:
            q.append(int(came[q[-1]]))
        q = q[::-1]; out.append(V[q[:-1]]); weak.append(float(np.percentile(b[q], 20)))
    L = np.vstack(out + [V[ids[:1] if closed else ids[-1:]]])
    for _ in range(3):                                       # the path steps from vertex to vertex: evened out, and back on the skin
        n = max(int(np.linalg.norm(np.diff(L, axis=0), axis=1).sum() / step), 2 + closed); L = spread(L, n + 1)
        Q = L.copy(); Q[1:-1] = (L[:-2] + 2 * L[1:-1] + L[2:]) / 4
        if closed:
            Q[0] = Q[-1] = (L[-2] + 2 * L[0] + L[1]) / 4
        L = m.closest(Q)[0]
    return (L[:-1] if closed else L), weak


def notes(name: str, points, kind: str, weak) -> list:
    """what to tell the artist: the stretches where nothing bends that way"""
    P = np.asarray(points, float).round(3).tolist()
    return [f"trace {name!r}: next to no {kind} between points {k} and {(k + 1) % len(P)} ({P[k]} to {P[(k + 1) % len(P)]}: the skin turns {w:.0f} deg there, "
            f"an edge {FLAT:.0f} or more): look at it close up; if the edge ends there, end the line there, or give a point more on the way" for k, w in enumerate(weak) if w < FLAT]


def meets(sculpt, centre, R: float, gap: float = 0.003) -> np.ndarray:
    """the closed line where an eyeball (centre, R) meets the skin round it: where the sculpt stands `gap` off the ball, in order,
    from its outermost point on (largest |x|), up first. The longest such line in front of the ball's middle; where none is, of all"""
    c = np.asarray(centre, float); m = sculpt.m; r = np.linalg.norm(m.V - c, axis=1) - (R + gap); F = m.F; s = r[F] > 0
    F = F[s.any(1) & ~s.all(1)]; link: dict = {}; at: dict = {}
    for t in F.tolist():
        cut = [(min(a, b), max(a, b)) for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])) if (r[a] > 0) != (r[b] > 0)]
        for a, b in cut:
            at[(a, b)] = m.V[a] + (m.V[b] - m.V[a]) * r[a] / (r[a] - r[b])
        link.setdefault(cut[0], []).append(cut[1]); link.setdefault(cut[1], []).append(cut[0])
    todo = set(link); loops = []
    while todo:
        e = next((x for x in todo if len(link[x]) == 1), None) or next(iter(todo)); q = [e]; todo.discard(e)
        while (n := next((x for x in link[q[-1]] if x in todo), None)) is not None:
            q.append(n); todo.discard(n)
        loops.append(np.array([at[x] for x in q]))
    loops = [q for q in _glued(loops) if len(q) > 5 and np.linalg.norm(q[0] - q[-1]) < GLUE]
    if not loops:
        raise ValueError(f"meets: no closed line where the skin stands {1e3 * gap:.1f} mm off a ball of {R:.3f} at {c.round(3).tolist()}: "
                         "is it the eye's own centre and radius (retopo_fit), and the gap wider than the margin the eye was cut out with?")
    front = [q for q in loops if q[:, 1].mean() < c[1]]       # a ball that also comes out behind the skin has a line there too
    L = max(front or loops, key=lambda q: np.linalg.norm(np.roll(q, -1, 0) - q, axis=1).sum())
    k = int(np.argmax(np.abs(L[:, 0]))); L = np.roll(L, -k, 0)
    return L if L[len(L) // 4][2] > L[3 * len(L) // 4][2] else np.vstack([L[:1], L[:0:-1]])


def _glued(chains) -> list:
    """chains of points whose ends lie within GLUE of each other made one, longest first: an eye cut out of the sculpt leaves nicks"""
    todo = sorted(chains, key=lambda q: -len(q)); out = []
    while todo:
        q = todo.pop(0)
        while todo:
            d = [(np.linalg.norm(p[e] - q[-1]), k, e) for k, p in enumerate(todo) for e in (0, -1)]; best, k, e = min(d)
            if best >= GLUE or best >= np.linalg.norm(q[0] - q[-1]):
                break
            p = todo.pop(k); q = np.vstack([q, p if e == 0 else p[::-1]])
        out.append(q)
    return out


def splice(ring, part) -> np.ndarray:
    """a closed line with the stretch between the ends of `part` (the shorter way round) replaced by `part`: an eye's edge that
    follows the brow where the brow hangs over it"""
    A, B = np.asarray(ring, float), np.asarray(part, float); i, j = (int(np.linalg.norm(A - e, axis=1).argmin()) for e in (B[0], B[-1]))
    if i == j:
        raise ValueError("splice: both ends of the part meet the ring at one place")
    ways = [np.roll(A, -i, 0)[:(j - i) % len(A) + 1], np.roll(A, -j, 0)[:(i - j) % len(A) + 1]]        # i to j, and j to i
    long = lambda q: np.linalg.norm(np.diff(q, axis=0), axis=1).sum()
    k = int(long(ways[0]) < long(ways[1]))                    # the way that stays
    return np.vstack([B, ways[1][1:-1]]) if k else np.vstack([B[::-1], ways[0][1:-1]])
