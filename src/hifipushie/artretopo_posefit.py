"""Artist retopo: the skin weights worked out over every test pose at once (numpy only: imported inside Blender by
blender_artretopo_skin, tested without it).

Bone heat and the passes after it look at the rest pose alone, so where three bones meet (an arm's root, a thigh under a round
belly, a head with no neck) triangles turn over and the skin creases in some pose, and no single rule clears all poses. Here
the posed skin is the measure. For all poses together:
  fit      moves each vertex's shares among the bones it and its near neighbours already follow, so that edges keep their
           length (a stretch counts more than a squash), no triangle turns over (its posed normal against its rest normal
           carried along by the bones), folds stay round (each vertex sits among its neighbours as it did at rest) and the body
           stays as thick as it was (a raised thigh does not push the belly in).
           Shares change smoothly over the skin and are held to where they started, so a pose nobody drew (a trunk
           that must not follow the arm) stays as it was.
  untwist  what is still turned over: each corner of such a triangle steps toward a neighbour's shares, kept only when it
           eases the triangles round it.
  turned   the check itself, also the range of motion's.
Everything is measured in the mesh's own mean edge length, so a figure of any size gives the same answer."""
import numpy as np

try:
    from .artretopo_skin import FAINT, shed
except ImportError:                                 # inside Blender the modules lie side by side
    from artretopo_skin import FAINT, shed

STRETCH, SQUASH, TURN, ROUND, THICK, EVEN, HOLD = 1.6, 0.7, 3.0, 3.0, 3.0, 5.0, 0.05
STEPS = 100
BATCH = 10                                          # poses a step looks at
FLAT = 0.35                                         # a triangle under this share of its rest area, seen along its own normal, is pushed open
NEARLY = 0.08                                       # untwist's own margin (a cosine): just not turned over is not enough


def triangles(faces, both: bool = True) -> np.ndarray:
    """the faces as triangles; both: a quad cut along either diagonal (four triangles), as an exporter may pick any"""
    out = []
    for f in faces:
        f = list(map(int, f))
        if len(f) == 4 and both:
            a, b, c, d = f; out += [(a, b, c), (a, c, d), (b, c, d), (a, b, d)]
        else:
            out += [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]
    return np.array(out, int).reshape(-1, 3)


def _x(a, b):                                       # the cross product, several times faster than numpy's on big arrays
    return np.stack([a[..., 1] * b[..., 2] - a[..., 2] * b[..., 1], a[..., 2] * b[..., 0] - a[..., 0] * b[..., 2],
                     a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]], -1)


def _cross(X, T):
    a = X[..., T[:, 0], :]; return _x(X[..., T[:, 1], :] - a, X[..., T[:, 2], :] - a)


def cosines(W, P, T, M) -> np.ndarray:
    """(pose, triangle): the posed normal against the rest normal carried by the bones; under 0 the triangle is turned over"""
    H = np.c_[P, np.ones(len(P))]; n0 = _cross(P, T); out = np.zeros((len(M), len(T)))
    for k, m in enumerate(M):
        B = np.einsum("vb,bij->vij", W, m[:, :3]); n = _cross(np.einsum("vij,vj->vi", B, H), T)
        r = np.einsum("tij,tj->ti", B[T].mean(1)[..., :3], n0)
        size = np.linalg.norm(n, axis=1) * np.linalg.norm(r, axis=1)
        out[k] = np.where(size > 1e-18, (n * r).sum(1) / np.maximum(size, 1e-18), 1)
    return out


def turned(W, P, T, M) -> np.ndarray:
    """(pose, triangle): which triangles are turned over"""
    return cosines(W, P, T, M) < 0


def _simplex(w, ok, total):
    """each row's nearest shares that are not negative and sum to `total` (a column); ok: the places a row may use"""
    s = -np.sort(-np.where(ok, w, -1e9), axis=1); c = np.cumsum(s, 1) - total; n = np.arange(1, w.shape[1] + 1)
    k = (s - c / n > 0).sum(1); t = np.take_along_axis(c, k[:, None] - 1, 1) / k[:, None]
    return np.where(ok, np.maximum(w - t, 0), 0)


def across(P, faces) -> np.ndarray:
    """(vertex, the vertex facing it through the body): the nearest one within about 15 degrees of straight in from it, its own
    normal the other way. Vertices with none (an open rim, a hollow) are left out"""
    T = triangles(faces, False); n = np.zeros((len(P), 3)); c = _cross(P, T)
    for k in range(3):
        np.add.at(n, T[:, k], c)
    n = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-18)).astype(np.float32); p = P.astype(np.float32); out = []
    for a in range(0, len(p), 512):
        d = p[None] - p[a:a + 512, None]; l = np.maximum(np.linalg.norm(d, axis=2), 1e-9)
        l = np.where((-np.einsum("ijk,ik->ij", d, n[a:a + 512]) > 0.966 * l) & (n[a:a + 512] @ n.T < -0.5), l, np.inf)
        j = l.argmin(1); i = np.nonzero(np.isfinite(l[np.arange(len(j)), j]))[0]; out.append(np.c_[i + a, j[i]])
    return np.concatenate(out)


def _spread(has, E, rings):
    for _ in range(rings):
        new = has.copy(); np.logical_or.at(new, E[:, 0], has[E[:, 1]]); np.logical_or.at(new, E[:, 1], has[E[:, 0]]); has = new
    return has


def _solve(W, P, faces, M, free, own, steps, thick, kept=(), turn=1.0, rings=4, most=8):
    """W with the free rows' shares moved for `steps` (Adam, then back onto shares that sum to 1). own: a row keeps to the
    bones it has; otherwise it may also take its neighbours' within `rings` edges, `most` bones at the most. kept: bones whose shares stay as they are. turn: how much more a turned triangle counts.
    thick: across(P, faces)"""
    Q = np.array([f for f in faces if len(f) == 4], int).reshape(-1, 4); T = triangles(faces)
    side = np.unique(np.sort(np.concatenate([np.c_[f, np.roll(f, -1)] for f in faces]), 1), axis=0)
    kept = list(kept); has = W > FAINT; has[:, kept] = False; can = has if own else _spread(has & True, side, rings)
    near = W.copy()
    for _ in range(0 if own else rings):                         # which of the neighbours' bones matter most here
        a = np.zeros_like(near); np.add.at(a, side[:, 0], near[side[:, 1]]); np.add.at(a, side[:, 1], near[side[:, 0]])
        near = near + a / np.maximum(np.bincount(side.ravel(), minlength=len(W)), 1)[:, None]
    rank = np.where(has, 1e6, 0) + np.where(can, near, -1); C = max(1, min(most, int(can.sum(1).max())))
    bone = np.argsort(-rank, 1, kind="stable")[:, :C]; ok = np.take_along_axis(can, bone, 1)
    free = free & (ok.sum(1) > 1)
    if not free.any() or not len(M):
        return W
    # the free vertices and all that share a face or two with them
    zone = _spread(free[:, None], side, 2)[:, 0]; thick = thick[free[thick].any(1)]; zone[thick] = True
    ids = np.nonzero(zone)[0]; at = -np.ones(len(W), int); at[ids] = np.arange(len(ids))
    cut = lambda a: at[a[zone[a].all(1) & free[a].any(1)]]
    ring = at[side[zone[side].all(1)]]; whole = np.bincount(ring.ravel(), minlength=len(ids)) == np.bincount(side.ravel(), minlength=len(W))[ids]
    unit = np.linalg.norm(P[side[:, 0]] - P[side[:, 1]], axis=1).mean(); p = (P[ids] / unit).astype(np.float32)
    t, e = cut(T), cut(np.unique(np.sort(np.r_[side, Q[:, [0, 2]], Q[:, [1, 3]]], 1), axis=0))
    n, K = len(ids), len(M); fr = free[ids]; bone, ok = bone[ids], ok[ids]
    w = np.take_along_axis(W[ids], bone, 1).astype(np.float32) * ok; total = w.sum(1, keepdims=True); w0 = w.copy()
    # what does not move: the kept bones' part, and whatever a row beyond the free ones holds past `most` bones
    A = M[:, :, :3].astype(np.float32).copy(); A[..., 3] /= unit; rest = W[ids].astype(np.float32)
    np.put_along_axis(rest, bone, np.where(ok, 0, np.take_along_axis(rest, bone, 1)), 1)
    B = np.einsum("nb,kbij->knij", rest, A); R1 = B[..., :3]; X1 = np.einsum("knij,nj->kni", R1, p) + B[..., 3]; del B
    A = A[:, bone]; Rb = A[..., :3]; Y = np.einsum("kncij,nj->knci", Rb, p) + A[..., 3]
    t0, t1 = at[thick].T; deep = np.maximum(np.linalg.norm(p[t0] - p[t1], axis=1), 1)
    l0 = np.maximum(np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1), 0.1); n0 = _cross(p, t)
    area = np.maximum(np.linalg.norm(n0, axis=1), 1e-3); n0 = n0 / area[:, None]
    deg = np.maximum(np.bincount(ring.ravel(), minlength=n), 1).astype(np.float32)[:, None]; off = (np.arange(K) * n)[:, None]
    lots = max(1, round(K / BATCH))                              # each step sees every `lots`-th pose, in turn

    def add(i, x):                                               # x (pose, item, 3) summed onto the vertices i
        k = len(x); i = (off[:k] + i).ravel()
        return np.stack([np.bincount(i, x[..., c].ravel(), n * k) for c in range(3)], -1).reshape(k, n, 3).astype(np.float32)

    r0, r1 = ring.T; mean = lambda x: (add(r0, x[:, r1]) + add(r1, x[:, r0])) / deg
    lap0 = np.zeros_like(p); np.add.at(lap0, r0, p[r1]); np.add.at(lap0, r1, p[r0]); lap0 = lap0 / deg - p
    # one share next to another: compared bone by bone, over all bones
    full = np.zeros((n, W.shape[1]), np.float32); row = np.arange(n)[:, None]
    m1 = np.zeros_like(w); m2 = np.zeros_like(w); held = whole[:, None]
    for it in range(steps):
        now = slice(it % lots, None, lots); y = Y[now]
        X = X1[now] + np.einsum("nc,knci->kni", w, y); R = R1[now] + np.einsum("nc,kncij->knij", w, Rb[now])
        d = X[:, e[:, 0]] - X[:, e[:, 1]]; l = np.linalg.norm(d, axis=2); q = l / l0 - 1
        g = (np.where(q > 0, STRETCH ** 2, SQUASH ** 2) * q / l0 / np.maximum(l, 1e-4))[..., None] * d
        G = add(e[:, 0], g) - add(e[:, 1], g)
        d = X[:, t0] - X[:, t1]; l = np.linalg.norm(d, axis=2); g = (THICK * (l / deep - 1) / np.maximum(l, 1e-4))[..., None] * d
        G += add(t0, g) - add(t1, g)
        c = np.einsum("ktij,tj->kti", (R[:, t[:, 0]] + R[:, t[:, 1]] + R[:, t[:, 2]]) / 3, n0)
        c /= np.maximum(np.linalg.norm(c, axis=2, keepdims=True), 1e-6)
        a = X[:, t[:, 0]]; u, v = X[:, t[:, 1]] - a, X[:, t[:, 2]] - a; s = (_x(u, v) * c).sum(2) / area
        h = (-TURN * turn * np.maximum(FLAT - s, 0) * (1 + 2 * (s < 0)) / area)[..., None]
        g1, g2 = _x(v, c) * h, _x(c, u) * h; G += add(t[:, 1], g1) + add(t[:, 2], g2) - add(t[:, 0], g1 + g2)
        b = (mean(X) - X - np.einsum("knij,nj->kni", R, lap0)) * held * ROUND
        x = b / deg; G += add(r0, x[:, r1]) + add(r1, x[:, r0]) - b
        g = np.einsum("kni,knci->nc", G, y - X[:, :, None]) * (np.sqrt(K) / len(X))
        full[:] = 0; full[row, bone] = w; a = np.zeros_like(full)
        for j in range(full.shape[1]):
            if full[:, j].any():
                q = full[:, j]; a[:, j] = np.bincount(r0, q[r1], n) + np.bincount(r1, q[r0], n)
        g += EVEN * (w * deg - np.take_along_axis(a, bone, 1)) + HOLD * (w - w0)
        m1 = 0.9 * m1 + 0.1 * g; m2 = 0.99 * m2 + 0.01 * g * g; up = 1 - 0.9 ** (it + 1), 1 - 0.99 ** (it + 1)
        size = np.sqrt((m2 / up[1]).sum(1, keepdims=True)) + 0.02          # one step size a vertex: its shares move together
        new = _simplex(w - 0.03 * (1 - 0.8 * it / steps) * m1 / up[0] / size, ok, total); w = np.where(fr[:, None], new, w).astype(np.float32)
    out = W.copy(); rest[row, bone] += np.where(ok, w, 0); out[ids[fr]] = rest[fr]
    out = np.where(out > FAINT, out, 0)
    return out / out.sum(1, keepdims=True)


def untwist(W, P, T, M, edges, free, kept=(), rounds: int = 40) -> np.ndarray:
    """W with the last turned-over triangles eased one corner at a time, four bones a row and the kept bones' shares kept"""
    W = W.copy(); kept = list(kept); at = {}; near = {}; H = np.c_[P, np.ones(len(P))]; n0 = _cross(P, T)
    size = 0.004 * max(float(np.ptp(P, axis=0).max()), 1e-9)
    for a, b in edges:
        near.setdefault(int(a), []).append(int(b)); near.setdefault(int(b), []).append(int(a))
    for k, t in enumerate(T):
        for i in t:
            at.setdefault(int(i), []).append(k)

    def cos(tr, w):                                              # w (triangle, corner, bone)
        B = np.einsum("tcb,kbij->ktcij", w, M[:, :, :3]); X = np.einsum("ktcij,tcj->ktci", B, H[T[tr]])
        n = _x(X[:, :, 1] - X[:, :, 0], X[:, :, 2] - X[:, :, 0]); r = np.einsum("ktij,tj->kti", B.mean(2)[..., :3], n0[tr])
        return (n * r).sum(-1) / np.maximum(np.linalg.norm(n, axis=-1) * np.linalg.norm(r, axis=-1), 1e-18)

    cost = lambda c: (np.maximum(NEARLY - c, 0) ** 2).sum() + 0.02 * (c < NEARLY).sum()
    for _ in range(rounds):
        bad = np.nonzero((cosines(W, P, T, M) < NEARLY).any(0))[0]; moved = False
        for i in [int(i) for i in np.unique(T[bad]) if free[i]]:
            tr = np.array(at[i]); w = W[T[tr]]; me = T[tr] == i; best = cost(cos(tr, w)); keep = None
            tries = np.array([W[i] * (1 - s) + W[j] * s for j in near[i] for s in (0.12, 0.3, 0.6)])
            if kept:
                part = tries[:, kept].sum(1, keepdims=True); had = W[i, kept].sum()
                tries = tries[part[:, 0] < 0.999] * ((1 - had) / (1 - part[part[:, 0] < 0.999])); tries[:, kept] = W[i, kept]
            if not len(tries):
                continue
            for q in shed(tries, np.repeat(P[i:i + 1], len(tries), 0), M, size):
                w[me] = q; c = cost(cos(tr, w))
                if c < best - 1e-6:
                    best, keep = c, q
            if keep is not None:
                W[i] = keep; moved = True
        if not moved:
            break
    return W


def fit(W, P, faces, M, free=None, limit=None, kept=(), steps: int = STEPS, firm=()) -> tuple[np.ndarray, dict]:
    """W (rows sum to 1) fitted over the poses M (pose, bone, 4, 4), at most four bones a row, and the turned-over triangles
    per stage; a later stage that leaves more turned over than the one before is not taken. free: the rows that may move (all).
    kept: bones whose shares stay as given (a jaw's: the lips are drawn). Where a triangle turns over all the same they give way,
    at the corners there, and also in a row that is not free; a row neither free nor on a kept bone never moves.
    limit: the four-bone limit, W -> W (artretopo_skin.limit with its mesh);
    None: W has four at the most already and each row keeps to its own bones (a LOD whose weights came from a fitted body).
    firm: those of the kept bones that never give way (a lid's: it stays a piece of its ball, and what folds behind it is under the brow)"""
    W = np.asarray(W, float); P = np.asarray(P, float); M = np.asarray(M, float); T = triangles(faces)
    free = np.ones(len(W), bool) if free is None else np.asarray(free, bool)
    loose = np.bincount(T.ravel(), minlength=len(W)) == 0; free = free & ~loose                 # in no face: nothing to fit it by
    held = W[:, list(kept)].sum(1); yields = (free | (held > FAINT)) & ~loose                   # what may move once kept shares give way
    free = free & (held < 0.999)                     # all on a kept bone: nothing left to move
    thick = across(P, faces); count = lambda w: int(turned(w, P, T, M).sum())
    said = {"turned_over_before": count(W)}
    if limit is not None:
        W = limit(_solve(W, P, faces, M, free, False, int(steps), thick, kept))
    W = _solve(W, P, faces, M, free, True, int(steps) // 2, thick, kept); said["turned_over_fitted"] = count(W)
    edges = np.unique(np.sort(np.concatenate([np.c_[f, np.roll(f, -1)] for f in faces]), 1), axis=0)
    # the fewest turned over is kept; as many: the first named (untwist's margin; after it, the one with less done to it)
    W = min(untwist(W, P, T, M, edges, free, kept), W, key=count)
    for turn in (4, 12, 36):                         # still turned over: the skin round there again, the turn counting for more
        bad = np.zeros((len(W), 1), bool); bad[T[turned(W, P, T, M).any(0)]] = True
        close = _spread(bad, edges, 4)[:, 0] & free
        if not close.any():
            break
        again = _solve(W, P, faces, M, close, True, int(steps) // 2, thick, kept, turn)
        W = min(W, untwist(again, P, T, M, edges, close, kept), key=count)
    if len(kept):                                    # a lip's corner that still turns over: there alone the kept shares give way
        W = min(W, untwist(W, P, T, M, edges, yields, firm), key=count)
    said["turned_over"] = count(W)
    return W, said
