"""Artist retopo: skin weights as a table, one row per vertex, one column per bone (numpy only: imported inside Blender by
blender_artretopo_skin / _rom, and tested without it).

places: the final mesh is cut along its UV seams, so one place on the skin can be two or three vertices. Only vertices on
an open edge are matched (a seam is an open edge on both sides): lips that touch in the rest pose are not a seam and must
be free to part.
limit: a game skin keeps four bones per vertex, and an exporter that finds more drops the rest abruptly: the shipped file then
moves differently from the one that was checked. Here
  1. along a chain (the spine; clavicle, shoulder helper, arm) a vertex's share goes to the two bones either side of its mean
     place, which bends almost the same with fewer bones;
  2. each vertex's fifth largest weight is taken off all of them, so a bone reaches exactly zero where it leaves the top four,
     and what was taken goes to the kept bones that MOVE that vertex most alike over the poses (rescaling the kept ones
     instead moved Duvet's skin 36 mm, against 22);
  3. the skin round the vertices that lost a bone is evened out along the edges, 1 and 2 kept true.
Measured on Duvet and Marmalade over the standard poses + 8 random ones: edges stretched past 1.8 x stay within 3-6 % of
the uncut rig's; the exporter's own cut nearly doubles them."""
import numpy as np

BONES = 4
FAINT = 1e-4            # a weight under this moves nothing you can see, and the glTF exporter leaves it out


def open_verts(faces) -> np.ndarray:
    """the vertices on an edge that only one face uses"""
    seen = {}
    for f in faces:
        for a, b in zip(f, [*f[1:], f[0]]):
            k = (a, b) if a < b else (b, a); seen[k] = seen.get(k, 0) + 1
    return np.array(sorted({i for k, n in seen.items() if n == 1 for i in k}), int)


def places(P, faces, tol: float = 1e-5) -> np.ndarray:
    """per vertex, the lowest-numbered vertex at the same place on a seam (itself, away from the seams); tol: how far
    apart counts as the same place, as a share of the mesh's largest side"""
    P = np.asarray(P, float); rep = np.arange(len(P)); rim = open_verts(faces)
    if not len(rim):
        return rep
    cell = 2 * tol * max(float(np.ptp(P, axis=0).max()), 1e-9); Q = (P[rim] - P.min(0)) / cell
    for shift in np.ndindex(2, 2, 2):           # two points within tol share a cell of at least one of the eight grids
        _, ix = np.unique(np.floor(Q + np.array(shift) / 2), axis=0, return_inverse=True); ix = ix.ravel()
        while True:                             # join each cell's vertices to the lowest place any of them has
            low = np.full(ix.max() + 1, len(P)); np.minimum.at(low, ix, rep[rim]); new = np.minimum(rep[rim], low[ix])
            if (new == rep[rim]).all():
                break
            np.minimum.at(rep, rep[rim], new); rep[rim] = np.minimum(rep[rim], new); rep = rep[rep]
    while (rep[rep] != rep).any():
        rep = rep[rep]
    return rep


def gap(co, rep) -> float:
    """the widest a seam stands open: the farthest a vertex lies from its place's first vertex"""
    d = np.nonzero(rep != np.arange(len(rep)))[0]; co = np.asarray(co, float)
    return float(np.linalg.norm(co[d] - co[rep[d]], axis=1).max()) if len(d) else 0.0


def along_chain(W, chain) -> np.ndarray:
    """W with the chain's share (its columns, in order) on the two bones either side of its mean place along the chain"""
    c = list(chain); share = W[:, c].sum(1); at = (W[:, c] * np.arange(len(c))).sum(1) / np.maximum(share, 1e-12)
    lo = np.clip(np.floor(at).astype(int), 0, len(c) - 2); t = at - lo; row = np.arange(len(W))
    X = np.zeros((len(W), len(c))); X[row, lo] = share * (1 - t); X[row, lo + 1] = share * t
    out = W.copy(); out[:, c] = X
    return out


def shed(W, P, M, near: float) -> np.ndarray:
    """W with at most four bones a row (rows that have no more stay as they are). M: (pose, bone, 4, 4), each bone's move
    from rest; near: how alike two bones' moves of a vertex have to be (metres) to count as the same. Bones that tie for the
    fifth place all go (a left and right pair on the midline fades out together), so a row may keep fewer than four"""
    W = np.where(W > 1e-6, W, 0); rows = np.nonzero((W > 0).sum(1) > BONES)[0]
    if not len(rows):
        return W
    n = int((W[rows] > 0).sum(1).max()); top = np.argsort(-W[rows], axis=1, kind="stable")[:, :n]
    w = np.take_along_axis(W[rows], top, 1); H = np.c_[P[rows], np.ones(len(rows))]
    at = np.stack([np.einsum("kvnij,vj->vnki", M[:, top[:, k:k + 1]], H)[..., :3] for k in range(n)], 1)
    at = at.reshape(len(rows), n, -1) / np.sqrt(len(M))                      # where each bone alone would take the vertex
    keep = np.maximum(w - w[:, BONES:BONES + 1], 0); off = w - keep
    apart = ((at[:, :, None] - at[:, None]) ** 2).sum(-1); K = keep[:, None, :] / (apart + near ** 2)
    tot = K.sum(2, keepdims=True); K = np.where(tot > 0, K / np.where(tot > 0, tot, 1), 0)
    new = keep + (off[:, :, None] * K).sum(1)
    tie = keep.sum(1) <= 0                      # five equal weights: nothing is kept, so four of them stay as they are
    new[tie] = np.where(np.arange(n) < BONES, w[tie], 0); new *= w.sum(1, keepdims=True) / new.sum(1, keepdims=True)
    out = W.copy(); full = np.zeros((len(rows), W.shape[1])); np.put_along_axis(full, top, new, 1); out[rows] = full
    return out


def _mean_round(X, E, deg):
    a = np.zeros_like(X); np.add.at(a, E[:, 0], X[E[:, 1]]); np.add.at(a, E[:, 1], X[E[:, 0]])
    return a / deg


def _held(X, W, kept) -> np.ndarray:
    """X with W's shares on the kept bones, the other bones in what room is left (as above: less the first one there is no
    room for, so a bone fades out)"""
    K = np.where(W[:, kept] > FAINT, W[:, kept], 0); X = X.copy(); X[:, kept] = 0; room = BONES - (K > 0).sum(1); on = room < BONES
    if not on.any():
        return X
    top = -np.sort(-np.c_[X, np.zeros((len(X), BONES + 1))], axis=1)[np.arange(len(X)), np.maximum(room, 0)][:, None]
    Y = np.maximum(X - np.where(on[:, None], top, 0), 0); s = Y.sum(1); left = 1 - K.sum(1); one = on & (s <= 1e-9) & (left > FAINT)
    Z = W.copy(); Z[:, kept] = 0; Y[one] = 0; Y[one, Z[one].argmax(1)] = 1; s = Y.sum(1)
    Y[on] *= (np.maximum(left[on], 0) / np.maximum(s[on], 1e-12))[:, None]; Y[:, kept] = np.where(on[:, None], K, 0)
    return Y


def limit(W, P, edges, M, chains=(), rounds: int = 10, reach: int = 3, near: float = 0.004, kept=()) -> tuple[np.ndarray, int]:
    """W (rows sum to 1) with at most four bones a row, and how many rows had more. Evened out for `rounds` where a bone
    was lost, fading over `reach` edges round it. One row per place: weld a seam's doubles first. near: a share of the height. kept: bones (three a row at the
    most) whose shares stay as given: the others make room"""
    W = np.asarray(W, float); P = np.asarray(P, float); E = np.asarray(edges, int).reshape(-1, 2); M = np.asarray(M, float)
    had = int(((W > FAINT).sum(1) > BONES).sum()); W = W / W.sum(1, keepdims=True)
    for c in chains:
        W = along_chain(W, c)
    near = near * max(float(np.ptp(P, axis=0).max()), 1e-9); count = np.bincount(E.ravel(), minlength=len(W))
    deg = np.maximum(count, 1)[:, None]; m = ((W > FAINT).sum(1) > BONES).astype(float)[:, None]; X = shed(W, P, M, near)
    if m.any():
        for _ in range(reach):
            m = np.maximum(m, 0.7 * _mean_round(m, E, deg))
        m[count == 0] = 0                       # a loose vertex has nothing to be evened out with
        for _ in range(rounds):
            X = shed(X * (1 - 0.5 * m) + _mean_round(X, E, deg) * 0.5 * m, P, M, near)
    if len(kept):
        X = _held(X, W, list(kept))
    X = np.where(X > FAINT, X, 0)               # what the exporter would leave out, so the file holds exactly this
    return X / X.sum(1, keepdims=True), had


def facing(normal, hits, lid=None):
    """which of the faces near a point it is a copy of: hits, (distance, the face's normal, how far the face follows an eyelid) each.
    The nearest that looks the same way and, told `lid` (how far the point itself follows one), follows as it does; then the nearest
    that does one of the two; then the nearest. Two sheets close together otherwise swap their weights: an eyelid and the brow over it,
    whose rims even look the same way"""
    order = sorted(range(len(hits)), key=lambda k: hits[k][0])
    way = [k for k in order if np.dot(hits[k][1], normal) > 0.3]; same = order if lid is None else [k for k in order if abs(hits[k][2] - lid) < 0.35]
    return next(iter([k for k in same if k in way] or (same if lid is not None else way) or way or order), None)


def twins(coarse, fine, reach=1.0) -> np.ndarray:
    """for each vertex of a coarse mesh the vertex it became in the finer one subdivided from it (subdividing keeps them first, in order), -1 where
    that moved further than `reach` x the usual way from one coarse vertex to the next. All -1: the fine mesh was not made from this one. The nearest place on
    the fine mesh is no answer at a shut mouth: the lips touch, and the upper one's vertices got the lower one's weights"""
    A, B = np.asarray(coarse, float), np.asarray(fine, float); n = len(A); none = np.full(n, -1)
    if len(B) < n or n < 2:
        return none
    step = np.median([np.sort(((A - p) ** 2).sum(1))[1] for p in A[::max(n // 500, 1)]]) ** 0.5; off = np.linalg.norm(B[:n] - A, axis=1)
    return none if np.median(off) > 0.5 * step else np.where(off <= reach * step, np.arange(n), -1)
