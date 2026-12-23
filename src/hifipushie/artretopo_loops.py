"""Artist retopo: loops of a face, between a coarse loop and a finer one (`Cage.join`), and concentric over a rounded form or into a
pit (`Cage.loops`). All quads.

join: two loops of different counts. The finer one has an even number more; an edge of the coarse loop then meets THREE edges of
the finer one, in four quads with two new vertices inside. Which edges those are, where the loops start on each other and which
way round they run is worked out from their shapes (`match`: the least total distance, `_alike`).

loops: the rings between lie on the SCULPT, at fractions of the way along its skin: each track is cut by the plane through its
two ends and the axis the loops go round, so it runs over a ball's shoulder and down into the crease under it, or down a pit's
wall, where a straight blend pressed from the front would jump the overhang."""
from __future__ import annotations

import numpy as np

DESIGNED = ("freeze", "mouth_inside", "lid", "lid_low")          # groups a vertex is in or not: never handed on by halves


def _one_size(P):
    P = np.asarray(P, float); P = P - P.mean(0); return P / max(np.sqrt((P ** 2).sum(1).mean()), 1e-12)


def _alike(A, B, slim=3.0):
    """the two loops as `match` compares them: on one centre at one size; where they lie, when one is much longer than it is high (the loop
    round closed lips) and the other isn't. Blown up to the other's size a mouth low in its hole ends half-way up the hole's flanks, and
    rings drawn from there cross beside its corners"""
    long = [(s := np.linalg.svd(_one_size(x), compute_uv=False))[0] / max(s[1], 1e-9) >= slim for x in (A, B)]
    if long[0] == long[1] or slit(A) or slit(B):
        return _one_size(A), _one_size(B)
    size = np.sqrt(((np.asarray(A) - np.mean(A, 0)) ** 2).sum(1).mean()); return np.asarray(A, float) / size, np.asarray(B, float) / size


def _area(P):
    P = np.asarray(P, float); return np.cross(P, np.roll(P, -1, 0)).sum(0) / 2


def slit(P) -> bool:
    """a loop with next to no area inside (closed lips): its shape can't say which way round it runs"""
    n = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1).sum(); return bool(np.linalg.norm(_area(np.asarray(P) - np.mean(P, 0))) < 0.01 * n * n)


def match(A, B) -> tuple[list, list]:
    """A: the coarse loop's points, B: the finer one's. (order of B's indices from A[0] on, A's edges that meet three of B's)"""
    n, m = len(A), len(B); t = (m - n) // 2
    if m < n or (m - n) % 2 or t > n:
        raise ValueError(f"loops of {n} and {m} vertices can't be joined in quads: the finer one needs an even number more, and at most three times as many")
    a, b = _alike(A, B); best = (np.inf, None, None)
    ways = (1,) if slit(A) or slit(B) else (1, -1)
    thirds = [a + (np.roll(a, -1, 0) - a) * k / 3 for k in (1, 2)]
    for way in ways:
        for s in range(m):
            o = [(s + way * k) % m for k in range(m)]; C = {(0, 0): (0.0, ())}
            for i in range(n):                                # C: triples so far -> least cost up to a[i]
                new: dict = {}
                for (_, u), (c, picks) in C.items():
                    p = i + 2 * u
                    if p >= m:
                        continue
                    c0 = c + ((a[i] - b[o[p]]) ** 2).sum()
                    if c0 < new.get((i + 1, u), (np.inf,))[0]:
                        new[(i + 1, u)] = (c0, picks)
                    if u < t and p + 2 < m:
                        c3 = c0 + ((thirds[0][i] - b[o[p + 1]]) ** 2).sum() + ((thirds[1][i] - b[o[p + 2]]) ** 2).sum()
                        if c3 < new.get((i + 1, u + 1), (np.inf,))[0]:
                            new[(i + 1, u + 1)] = (c3, (*picks, i))
                C = new
            c, picks = C.get((n, t), (np.inf, ()))
            if c / m < best[0]:
                best = (c / m, o, list(picks))
    return best[1], best[2]


def beside(A, B, order, triple, curved=False) -> np.ndarray:
    """for each of B in `order`: the place on loop A it is joined to. curved: on a smooth curve through A's points, not on the straight
    edges between them (rings that start on straight edges come out as a polygon)"""
    A = np.asarray(A, float); n = len(A); out = []
    for i in range(n):
        o, a, b, c = (A[(i + k) % n] for k in (-1, 0, 1, 2)); L = np.linalg.norm(b - a); out.append(a)
        if i in triple:
            ta, tb = (L * (q - p) / max(np.linalg.norm(q - a) + np.linalg.norm(a - p), 1e-12) if curved else b - a for p, a, q in ((o, a, b), (a, b, c)))
            out += [(2 * t ** 3 - 3 * t ** 2 + 1) * a + (t ** 3 - 2 * t ** 2 + t) * ta + (3 * t ** 2 - 2 * t ** 3) * b + (t ** 3 - t ** 2) * tb for t in (1 / 3, 2 / 3)]
    return np.array(out)


def _facing(cage, a, b) -> bool:
    """whether the faces already there run a -> b along this edge (the new ones must then run b -> a)"""
    return any((x, y) == (a, b) for q in cage.F for x, y in zip(q, q[1:] + q[:1]))


def _enough(a, b, who):
    if min(len(a), len(b)) < 3:
        raise ValueError(f"{who}: loops of {len(a)} and {len(b)} vertices: each has 3 or more")


def join(cage, a, b, place=None, pin=False, plan=None) -> list:
    """quads between loops a and b, any order; returns the vertices added. place(p): where an added one goes (default: the nearest
    of the sculpt; pin=True: left where it is, invented)"""
    a, b = list(a), list(b); _enough(a, b, "join"); fine_first = len(a) > len(b)
    if fine_first:
        a, b = b, a
    P = lambda ids: np.array([cage.V[i] for i in ids]); order, triple = plan or match(P(a), P(b)); b = [b[k] for k in order]
    side = beside(P(a), P(b), order, triple); quads, new, j = [], [], 0
    for i in range(len(a)):
        p, q = a[i], a[(i + 1) % len(a)]
        if i in triple:
            r = [b[(j + k) % len(b)] for k in range(4)]
            mid = [(side[(j + k) % len(b)] + np.asarray(cage.V[r[k]])) / 2 for k in (1, 2)]
            m = [cage.add(x if pin else (place or cage.closest)(x)) for x in mid]; new += m; j += 3
            if pin:
                cage.pin(m)
            quads += [[p, q, m[1], m[0]], [p, m[0], r[1], r[0]], [m[0], m[1], r[2], r[1]], [m[1], q, r[3], r[2]]]
            for v, k in zip(m, (1, 2)):
                _hand_on(cage, v, [(p, (3 - k) / 6), (q, k / 6), (r[k], 0.5)])
        else:
            quads.append([p, q, b[(j + 1) % len(b)], b[j]]); j += 1
    turn = _facing(cage, a[0], a[1]) or _facing(cage, b[1], b[0])
    cage.F.extend(q[::-1] if turn else q for q in quads)
    return new


def _weight(g, i) -> float:
    """how much of a group vertex i is, whichever kind the group is: {vertex: weight}, or a set or list of vertices"""
    return float(g.get(i, 0.0)) if isinstance(g, dict) else float(i in g)


def _enter(cage, name, v, w):
    """vertex v into a group by weight w. A set or list keeps its kind as long as all of v belongs; a share makes it {vertex: weight}"""
    g = cage.groups[name]
    if not isinstance(g, dict) and w < 1 - 1e-6:
        g = cage.groups[name] = dict.fromkeys(g, 1.0)
    if isinstance(g, dict):
        g[v] = float(w)
    elif isinstance(g, list):
        g.append(v)
    else:
        cage.groups[name] = g = g if isinstance(g, set) else set(g); g.add(v)


def _hand_on(cage, v, parts, designed=False):
    """a vertex between others takes its share of each group from them; of one a vertex is in or not, only when all of them are in it
    (head_only always; the DESIGNED ones when asked: a new row of a lid is the lid's)"""
    for name in list(cage.groups):
        got = [(k, _weight(cage.groups[name], i)) for i, k in parts]; w = sum(k * x for k, x in got)
        whole = name in DESIGNED or name == "head_only"
        if w > 1e-6 and (not whole or ((designed or name not in DESIGNED) and all(x > 0 for _, x in got))):
            _enter(cage, name, v, w)


def track(sculpt, p, q, axis, centre, n: int = 60) -> np.ndarray:
    """n + 1 points, evenly spaced, along the skin from p to q (both on it or near it): the shorter way round the outline that the
    plane through p, q and the axis cuts; straight when that finds no skin"""
    p, q, axis = (np.asarray(x, float) for x in (p, q, axis)); d = q - p; straight = np.linspace(p, q, n + 1); L = np.linalg.norm(d)
    nn = np.cross(axis, d)
    if np.linalg.norm(nn) < 0.2 * L:                          # down a pit's wall: the plane through its middle
        nn = np.cross(axis, (p + q) / 2 - centre)
    if L < 1e-9 or np.linalg.norm(nn) < 1e-9:
        return straight
    nn = nn / np.linalg.norm(nn); nn -= nn @ d / L ** 2 * d; nn /= np.linalg.norm(nn); u = d / L; v = np.cross(nn, u); best = None
    for R, closed in sculpt.m.outlines(p, nn, u, v):          # an open one too: an eye cut out far from here leaves every slice through it open
        i, j = (int(np.linalg.norm(R - e, axis=1).argmin()) for e in ((0.0, 0.0), (L, 0.0)))
        off = np.linalg.norm(R[i]) + np.linalg.norm(R[j] - [L, 0])
        if i == j or off > max(0.012, 0.35 * L):
            continue
        ways = (np.roll(R, -i, 0)[:(j - i) % len(R) + 1], np.roll(R[::-1], i + 1, 0)[:(i - j) % len(R) + 1]) if closed else (R[i:j + 1] if i < j else R[j:i + 1][::-1],)
        for w in ways:
            s = np.linalg.norm(np.diff(w, axis=0), axis=1).sum() + 3 * off
            if best is None or s < best[0]:
                best = (s, w)
    if best is None or best[0] > 4 * L:
        return straight
    from .artretopo_trace import spread
    w = best[1]; W = p + w[:, :1] * u + w[:, 1:] * v; W = np.vstack([p, W[1:-1], q])
    return spread(W, n + 1)


def loops(cage, a, b, at=(0.33, 0.67), hold=(), pin=False, coarse=0) -> list:
    """rings between loops a and b (b the finer, or equal), each with b's count, everything joined, a to b. coarse: the first so many
    keep a's count: b's comes in after them. Where a lies in a crease (under a chin), the small quads that change the count fold there. at: fractions of the way
    along the skin. hold: supporting rings this far (metres) from b, furthest first; where the way is short, half of what is left.
    Returns the rings, from a to b, each in b's own order (a coarse one in a's)"""
    _enough(a, b, "loops"); at = [float(t) for t in at]; hold = [float(h) for h in hold]
    if not at + hold or any(not 0 < t < 1 for t in at) or sorted(set(at)) != at:
        raise ValueError(f"loops: at {at}: fractions of the way from the first loop to the second, rising, between 0 and 1")
    if any(h <= 0 for h in hold) or sorted(set(hold), reverse=True) != hold:
        raise ValueError(f"loops: hold {hold}: distances from the second loop in metres, falling")
    if not 0 <= coarse <= len(at + hold):
        raise ValueError(f"loops: coarse {coarse}: how many of the {len(at + hold)} rings keep the first loop's count")
    if len(a) > len(b):
        raise ValueError(f"loops: the first loop has {len(a)} vertices, the second {len(b)}: the coarser one comes first (`at` counts from it, `hold` from the finer one)")
    A, B = (np.array([cage.V[i] for i in x]) for x in (a, b)); order, triple = match(A, B); b = list(b); side = beside(A, B, order, triple, curved=True)
    axis = _area(A - A.mean(0)); axis /= max(np.linalg.norm(axis), 1e-12); T = [track(cage.body, side[k], B[o], axis, A.mean(0)) for k, o in enumerate(order)]
    n = len(T[0]) - 1; rings = [[None] * len(b) for _ in at + hold]; near = [(i, w) for i in range(len(a)) for w in ((0, 1 / 3, 2 / 3) if i in triple else (0,))]
    for k, o in enumerate(order):
        L = max(np.linalg.norm(np.diff(T[k], axis=0), axis=1).sum(), 1e-9); ts = list(at)
        for h in hold:
            ts.append(max(1 - h / L, ((ts[-1] if ts else 0.0) + 1) / 2))
        i0, w = near[k]
        for m, (ring, t) in enumerate(zip(rings, ts)):
            if m < coarse and w:
                continue
            i = min(int(t * n), n - 1); v = ring[o] = cage.add(T[k][i] + (t * n - i) * (T[k][i + 1] - T[k][i]))
            _hand_on(cage, v, [(a[i0], (1 - t) * (1 - w)), (a[(i0 + 1) % len(a)], (1 - t) * w), (b[o], t)])
    rings[:coarse] = [[ring[o] for o, (_, w) in zip(order, near) if not w] for ring in rings[:coarse]]
    if pin:
        cage.pin(*rings)
    for k, (p, q) in enumerate(zip([a] + rings, rings + [b])):
        join(cage, p, q, pin=pin, plan=(order, triple) if k == coarse else (list(range(len(p))), []))
    return rings


def slide(cage, loop, line):
    """the loop's vertices onto a closed line, evenly along it: a hole cut out of quads is ragged, and what is drawn into it folds
    at its teeth. Begun and turned so that they move least; a loop that crosses itself comes out in order"""
    from .artretopo_trace import spread
    held = [i for i in loop if i in cage.pinned]
    if held:
        raise ValueError(f"slide: {len(held)} of the loop's vertices are pinned (first: {held[0]}): drawn already, they stay")
    A = np.array([cage.V[i] for i in loop]); P = spread(line, len(loop), closed=True)
    P = min((np.roll(Q, r, 0) for Q in (P, P[::-1]) for r in range(len(P))), key=lambda Q: ((Q - A) ** 2).sum())
    for i, q in zip(loop, P):
        cage.put(i, q)


def even(cage, ids, rounds=5):
    """free vertices each toward the middle of its neighbours, along the skin, all at once and `rounds` times: a hole slid onto a line leaves
    slivers and quads bent inward round it, and low detail shows every one. The ones not named stay, and pinned ones can't be named"""
    ids = list(dict.fromkeys(int(i) for i in ids)); held = [i for i in ids if i in cage.pinned]; nb = {i: set() for i in ids}
    if held:
        raise ValueError(f"even: {len(held)} of the vertices are pinned (first: {held[0]}): drawn already, they stay")
    for q in cage.F:
        for x, y in zip(q, q[1:] + q[:1]):
            for i, j in ((x, y), (y, x)):
                if i in nb:
                    nb[i].add(j)
    for _ in range(rounds):
        for i, p in [(i, (np.asarray(cage.V[i]) + np.mean([cage.V[j] for j in n], axis=0)) / 2) for i, n in nb.items() if n]:
            cage.put(i, cage.closest(p))


def cut_out(cage, pick) -> list:
    """take away the faces whose middle pick([x, y, z]) says yes to, or those that touch any of a set of vertices; returns the loops
    round what is left open by it, longest first, each in order. Where the cut reaches the mesh's own border, its loop runs along that border"""
    from .artretopo_land import _wound
    if not callable(pick):
        ids = set(pick); touch = lambda q: bool(ids & set(q))
    else:
        touch = lambda q: bool(pick(np.mean([cage.V[i] for i in q], axis=0)))
    gone = [q for q in cage.F if touch(q)]
    if not gone:
        raise ValueError("cut_out: no face lies there")
    E = {(x, y) for q in _wound(gone).tolist() for x, y in zip(q, q[1:] + q[:1])}; edge: dict = {}
    for x, y in E:
        if (y, x) not in E:
            if x in edge:
                raise ValueError(f"cut_out: what is taken away touches itself at {np.round(cage.V[x], 3).tolist()}: take the faces between too")
            edge[x] = y
    keep = {id(q) for q in gone}; cage.F = [q for q in cage.F if id(q) not in keep]; out = []
    while edge:
        s = next(iter(edge)); loop = [s]
        while (y := edge.pop(loop[-1])) != s:
            loop.append(y)
        out.append(loop)
    used = {i for q in cage.F for i in q}; out = [q for q in out if used & set(q)]
    return sorted(out, key=lambda q: -np.linalg.norm(np.diff([cage.V[i] for i in q + q[:1]], axis=0), axis=1).sum())
