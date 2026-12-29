"""A MADE piece that closes round a limb or the neck (a cuff, a collar band) as the smooth band it is, for the settle's
start (settle_start.clear). A made piece rests in the shape it starts in, so a crumpled start stays crumpled.

    bands(M, made) -> [{"piece", "over", "under", "sewn", ...}]     the made pieces closed on themselves
    place(M, X, body, gap, made) -> (X, {piece: report})            each built, the cloth sewn to it brought along

The fit is a soft cloth's: it knows neither that a stiff band bends only one way nor that its two ends lie one over the
other. So the band is not repaired but made again, from its own flat pattern:

- ITS LENGTHS ARE GIVEN, ONLY ITS BEND IS CHOSEN. The pattern is rolled along its sewn edge: a straight strip becomes a
  cylinder, a strip cut on a curve a cone. Both keep every length of the flat (the mesh's chords come out a little under).
- IT KEEPS ITS SHAPE AND BRIDGES HOLLOWS. Its section is the convex outline of the limb over the band's height, let out
  evenly until it is as long as the pattern from button to buttonhole. On a limb that tapers it turns a little on its
  button, as a real one does (`Strip.about`).
- IT LAPS AS IT IS BUTTONED. Past the button the over end lies LAYER outside the under end.
- IT RESTS ON THE LIMB: lowered, whole, onto the limb's upper side.
- The fit says only where it is: how far along the limb, and which way round. A band too short for the limb there slides
  along it to the nearest place it goes round smooth (of those within NEAR of it, the one truest to its
  lengths); there is none: it is left as fitted and its report says why.

The cloth sewn to it then follows: moved with its sewn edge, the move fading out over REACH, and brought back to its own
pattern lengths with the band held (settle_open's step, which pulls crossings out too)."""
from __future__ import annotations

import numpy as np

LAYER = 0.002      # m between the band's two ends where they lap: the solver's contact gap (1 mm) and what a chord cuts off
BLEND = 0.03       # m along the band over which the over end comes down onto the ring
STRAIGHT = 0.001   # m: a sewn edge this near a line is a straight strip's
SLIDE, SLIDE_STEP = 0.04, 0.004   # m along the limb a band may slide to where it goes round
CHORD = 0.0003     # m a mesh of straight edges cuts inside the curve it stands for (1 cm edges round a wrist)
SLICES = 7         # sections of the limb read over the band's height
TURN = 720         # points round a section
EVEN = (0.6, 0.45, 0.3, 0.2, 0.1, 0.0)   # rad: a stiff strip spreads its bends as widely as its length has room for
SEATS = 40         # moves tried to seat a band clear of the limb
# What a band is: folds within what a 1 cm mesh makes of a smooth turn round a wrist (~20 deg an edge), edges at the pattern's
# lengths. The crumpled cuffs of 2026-12-28 read 48-73 deg with edges 30 % off (and settled worse, 66-81).
FOLD_DEG, LENGTH_PCT = 30.0, 5.0
# (the first place that passed may only just: a cuff started 4.93 % off. One this true ends the search; else look NEAR on)
TRUE_PCT, NEAR = LENGTH_PCT / 2, 0.008
LOWER = 0.03       # m: how far a band is lowered at most
REACH = 0.30       # m of pattern over which the sewn cloth follows: a sleeve pushed up 2 cm gives way along its whole length
SWEEP_ROUNDS = 12


def bands(M: dict, made) -> list:
    """The made pieces that close on themselves by a fastened closure, sewn to other cloth along an edge."""
    F, piece, names = np.asarray(M["F"], np.int64), np.asarray(M["piece"]), list(M["names"])
    sw = np.r_[np.asarray(M["sew"], np.int64).reshape(-1, 2), np.asarray(M["stitch"], np.int64).reshape(-1, 2)]
    out = []
    for c in M.get("closures") or []:
        n = c.get("over")
        v = [p for p, k in zip(c.get("v") or [], c.get("closed") or []) if k]
        if n != c.get("under") or n not in made or not v:
            continue
        k = names.index(n)
        a, b = sw[piece[sw[:, 0]] == k], sw[piece[sw[:, 1]] == k][:, ::-1]
        pairs = np.r_[a, b]
        pairs = pairs[piece[pairs[:, 1]] != k]
        if len(np.unique(pairs[:, 0])) >= 4:
            out.append({"piece": n, "over": int(v[0][0]), "under": int(v[0][1]), "sewn": pairs,
                        "verts": np.flatnonzero(piece == k), "faces": F[piece[F[:, 0]] == k]})
    return out


class Strip:
    """The band's flat pattern read for rolling: `about(taper)` gives each point's (s, t) and the radius R they are read
    on. s runs along the sewn edge from the middle between button and buttonhole, t in from that edge; s / R is an angle.
    A strip cut on a curve has a radius of its own. Read about another centre on its middle line (1 / R changed by
    `taper`) it is rolled as another cone: the lap opens at one edge and closes at the other, the band turning on its
    button, and every length is still the flat's. R > 0: it narrows away from the sewn edge; inf: a cylinder."""

    def __init__(self, uv: np.ndarray, edge: np.ndarray, over: np.ndarray, under: np.ndarray):
        c = edge.mean(0)
        d = np.linalg.svd(edge - c)[2][0]
        n = np.array([-d[1], d[0]])
        if (uv.mean(0) - c) @ n < 0:
            d, n = -d, -n
        x, y = (edge - c) @ d, (edge - c) @ n
        self.own, at = 0.0, c + ((0.5 * (over + under) - c) @ d) * d + y.mean() * n
        if np.ptp(y) > STRAIGHT:
            q = np.linalg.lstsq(np.c_[x, y, np.ones(len(x))], x * x + y * y, rcond=None)[0]
            o = q[:2] / 2
            r = float(np.sqrt(q[2] + o @ o))
            sign = 1.0 if o[1] > 0 else -1.0             # the circle's centre on the strip's side: it narrows
            o = c + o[0] * d + o[1] * n
            m = 0.5 * (over + under) - o                 # the middle line: from the centre through the closed ring's middle
            n = -sign * m / np.linalg.norm(m)
            d = np.array([n[1], -n[0]])
            self.own, at = sign / r, o - sign * r * n
        self.uv, self.at, self.d, self.n, self.over, self.under = uv, at, d, n, over, under
        self.lap = float(np.ptp((uv - at) @ d)) - float(np.linalg.norm(over - under))

    def about(self, taper: float = 0.0):
        """(s, t of every point, s of the over fastening, s of the under one, R)"""
        k = self.own + taper
        P = np.r_[self.uv, [self.over, self.under]] - self.at
        x, y = P @ self.d, P @ self.n
        if abs(k) < 1e-9:
            return x[:-2], y[:-2], float(x[-2]), float(x[-1]), np.inf
        R = 1.0 / k
        s = R * np.arctan2(x * np.sign(R), (R - y) * np.sign(R))
        t = R - np.sign(R) * np.hypot(x, R - y)
        return s[:-2], t[:-2], float(s[-2]), float(s[-1]), R


def limb_axis(X: np.ndarray, t: np.ndarray) -> np.ndarray:
    """The band's height direction as fitted, sewn edge to free edge."""
    a = np.linalg.lstsq(np.c_[t, np.ones(len(t))], X, rcond=None)[0][0]
    return a / np.linalg.norm(a)


def sections(body, at: np.ndarray, a: np.ndarray, heights) -> list:
    """The limb's outline (k, 3) at each height along `a` from `at`: of the closed curves that plane cuts from the body,
    the one nearest the axis."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    V, T = np.asarray(body.V, float), np.asarray(body.T, np.int64)
    out = []
    for h in heights:
        d = (V - at) @ a - h
        cut = T[(d[T] > 0).any(1) & (d[T] <= 0).any(1)]
        if not len(cut):
            out.append(np.zeros((0, 3)))
            continue
        E = np.sort(np.stack([cut[:, [0, 1]], cut[:, [1, 2]], cut[:, [2, 0]]], 1).reshape(-1, 2), 1)
        E = E[(d[E[:, 0]] > 0) != (d[E[:, 1]] > 0)]        # two cut edges a triangle, in order
        U, ix = np.unique(E, axis=0, return_inverse=True)
        ix = ix.reshape(-1, 2)
        P = V[U[:, 0]] + (d[U[:, 0]] / (d[U[:, 0]] - d[U[:, 1]]))[:, None] * (V[U[:, 1]] - V[U[:, 0]])
        n, lab = connected_components(coo_matrix((np.ones(len(ix)), (ix[:, 0], ix[:, 1])), (len(U), len(U))), directed=False)
        c = at + h * a
        out.append(P[lab == min(range(n), key=lambda i: np.linalg.norm(P[lab == i].mean(0) - c))])
    return out


def _evened(points: np.ndarray, even: float) -> tuple[np.ndarray, float]:
    """The outline round `points` (k, 2) as its reach in each of TURN directions (its support function), its bends
    spread over about `even` radians; and how far that comes inside the points' own convex outline, at most. Averaging
    the outline with itself turned a little keeps it convex and as long as it was."""
    f = np.arange(TURN) * 2 * np.pi / TURN
    h = (points @ np.array([np.cos(f), np.sin(f)])).max(0)
    if even <= 0:
        return h, 0.0
    k = np.fft.fftfreq(TURN, 1.0 / TURN)
    e = np.real(np.fft.ifft(np.fft.fft(h) * np.exp(-0.5 * (k * even) ** 2)))
    return e, float((h - e).max())


def _outline(h: np.ndarray, by: float, n: int = TURN) -> tuple[np.ndarray, np.ndarray]:
    """The convex curve of reach h + by (counterclockwise): (points, outward normals), evenly spaced along it."""
    f = np.arange(TURN) * 2 * np.pi / TURN
    N = np.c_[np.cos(f), np.sin(f)]
    d = (np.roll(h, -1) - np.roll(h, 1)) / (4 * np.pi / TURN)
    P = (h + by)[:, None] * N + d[:, None] * np.c_[-N[:, 1], N[:, 0]]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.roll(P, -1, 0) - P, axis=1))]
    q = np.linspace(0, s[-1], n, endpoint=False)
    f = lambda A: np.c_[np.interp(q, s, np.r_[A[:, 0], A[0, 0]]), np.interp(q, s, np.r_[A[:, 1], A[0, 1]])]
    N = f(N)
    return f(P), N / np.linalg.norm(N, axis=1)[:, None]


class _Ring:
    """One section curve carrying the whole strip: `at(s, t)` is the band's point at the pattern's (s, t)."""

    def __init__(self, reach, frame, R, s, over, under, way: int, mid: float):
        self.reach, self.frame, self.R, self.way, self.mid = reach, frame, R, way, mid
        self.s0, self.s1 = (over, under) if over < under else (under, over)     # the button's two places along the strip
        self.lo, self.hi = float(s.min()), float(s.max())
        self.over_low = over < under
        self.length = self.s1 - self.s0
        self.flap = (over - self.lo if self.over_low else self.hi - over) + (self.hi - under if self.over_low else under - self.lo)
        self.let_out(0.0)

    def let_out(self, turn: float) -> None:
        """Let out until it is as long as the pattern from button to buttonhole, the lap at `turn`."""
        a, b = 0.0, 0.3
        for _ in range(32):
            m = 0.5 * (a + b)
            if self._measure(m, turn)[1] < self.length:
                a = m
            else:
                b = m
        self.by = 0.5 * (a + b)

    def _measure(self, by, turn):
        """(the curve over the whole strip and its measure s, its length from button to buttonhole) let out by `by`,
        the button at `turn` (0..1) of the way round."""
        P, N = _outline(self.reach, by)
        n = len(P)
        per = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1).sum()
        # walk round from before the low end to past the high one; g = rough distance along, to raise the over end
        pad = (self.s0 - self.lo) + 0.01, (self.hi - self.s1) + 0.01
        i = np.arange(-int(np.ceil(pad[0] / per * n)) - 1, n + int(np.ceil(pad[1] / per * n)) + 2)
        g = i * per / n
        j = (int(round(turn * n)) + self.way * i) % n
        from_over = g + (self.s0 - self.lo) if self.over_low else (per + self.hi - self.s1) - g
        x = np.clip((from_over - self.flap - 0.004) / BLEND, 0, 1)
        up = LAYER * (1 - x * x * (3 - 2 * x)) if self.flap > 1e-6 else np.zeros(len(g))
        C = P[j] + up[:, None] * N[j]
        D = self._lift(C)
        step = np.linalg.norm(np.diff(D, axis=0), axis=1)
        m = np.r_[0, np.cumsum(step)] * (abs(self.R) if np.isfinite(self.R) else 1.0)
        k0 = int(np.flatnonzero(i == 0)[0])
        m -= m[k0]
        return (D, m + self.s0), float(m[k0 + n])

    def _lift(self, C):
        """A section point as the ruling through it: itself in 3D (a cylinder), or its direction from the apex."""
        o, x, y, a = self.frame
        Q = o + C[:, :1] * x + C[:, 1:] * y + self.mid * a
        if not np.isfinite(self.R):
            return Q
        rho = abs(self.R - self.mid)                        # from the apex to the middle of the strip
        w = Q - (o + self.mid * a)
        h = np.sqrt(max(rho ** 2 - np.mean(np.sum(w * w, 1)), 1e-8))
        self.apex = o + (self.mid + np.sign(self.R) * h) * a
        d = Q - self.apex
        return d / np.linalg.norm(d, axis=1)[:, None]

    def at(self, s, t, turn):
        (D, m), _ = self._measure(self.by, turn)
        d = np.c_[[np.interp(s, m, D[:, k]) for k in range(3)]].T
        if not np.isfinite(self.R):
            return d + (t - self.mid)[:, None] * self.frame[3]
        return self.apex + (np.abs(self.R - t))[:, None] * d / np.linalg.norm(d, axis=1)[:, None]


def _gaps(X, f, body) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(points on the band: its vertices, edge middles and face middles; each one's distance from the body, under 0
    inside it; the way out)."""
    from .rig_template import _closest_on_triangles
    from scipy.spatial import cKDTree
    V, T = np.asarray(body.V, float), np.asarray(body.T, np.int64)
    P = np.r_[X[np.unique(f)], *(0.5 * (X[f[:, i]] + X[f[:, (i + 1) % 3]]) for i in range(3)), X[f].mean(1)]
    T = T[np.linalg.norm(V[T].mean(1) - P.mean(0), axis=1) < np.linalg.norm(P - P.mean(0), axis=1).max() + 0.06]
    best, out = np.full(len(P), np.inf), np.zeros((len(P), 3))
    if not len(T):
        return P, best, out
    near = cKDTree(V[T].mean(1)).query(P, k=min(24, len(T)))[1].reshape(len(P), -1)
    for k in range(near.shape[1]):
        t = T[near[:, k]]
        b, d = _closest_on_triangles(P, V[t[:, 0]], V[t[:, 1]], V[t[:, 2]])
        by = P - (b[:, :, None] * V[t]).sum(1)
        n = np.cross(V[t[:, 1]] - V[t[:, 0]], V[t[:, 2]] - V[t[:, 0]])
        side = np.where(np.sum(by * n, 1) < 0, -1.0, 1.0)
        new = d < np.abs(best)
        best[new] = (d * side)[new]
        out[new] = (by * side[:, None] / np.maximum(d, 1e-9)[:, None])[new]
    return P, best, out


def _clear_by(X, f, body) -> float:
    return float(_gaps(X, f, body)[1].min())


def _seat(Y, v, f, body, gap: float) -> tuple[np.ndarray, float]:
    """The band moved and tipped as one, never bent, until it stands `gap` off the body all round, or as near to that as
    it gets: (vertices, its least distance)."""
    Y = Y.copy()
    best, most = Y[v].copy(), -np.inf
    for _ in range(SEATS):
        P, d, out = _gaps(Y, f, body)
        if d.min() > most:
            best, most = Y[v].copy(), float(d.min())
        if d.min() >= gap:
            break
        c = Y[v].mean(0)
        k = d < gap + CHORD
        A = np.c_[out[k], np.cross(P[k] - c, out[k]) / 0.03]        # (a turn counts as what it moves 3 cm out)
        w = np.maximum(gap + 0.5 * CHORD - d[k], 0.0)
        u = np.linalg.lstsq(np.r_[A, 0.05 * np.eye(6)], np.r_[w, np.zeros(6)], rcond=None)[0]
        r = u[3:] / 0.03
        Y[v] += u[:3]
        th = np.linalg.norm(r)
        if th > 1e-12:
            q, n = Y[v] - (c + u[:3]), r / th
            Y[v] = c + u[:3] + q * np.cos(th) + np.cross(n, q) * np.sin(th) + n * (q @ n)[:, None] * (1 - np.cos(th))
    return best, most


def _limb(body, at, a, heights):
    """(axis, a point on it) of the limb between those heights along `a` from `at`: the line through its own sections'
    middles; None where there is no limb."""
    for _ in range(3):
        S = [p.mean(0) for p in sections(body, at, a, heights) if len(p)]
        if len(S) < 3:
            return None
        S = np.array(S)
        a2 = np.linalg.svd(S - S.mean(0))[2][0]
        a2 = a2 * np.sign(a2 @ a)
        at = S.mean(0) + ((at - S.mean(0)) @ a2) * a2
        a = a2
    return a, at


def ring(M: dict, X: np.ndarray, body, gap: float, b: dict) -> tuple[np.ndarray | None, dict]:
    """(the band's vertices built, report); None where it can't go round the limb."""
    uv, v = np.asarray(M["uv"], float), b["verts"]
    strip = Strip(uv[v], uv[np.unique(b["sewn"][:, 0])], uv[b["over"]], uv[b["under"]])
    pos = {int(q): i for i, q in enumerate(v)}
    sew_i, sew_x = np.array([pos[int(q)] for q in b["sewn"][:, 0]]), X[b["sewn"][:, 1]]
    tall, girth = float(strip.about()[1].max()), float(np.linalg.norm(uv[b["over"]] - uv[b["under"]]))
    mid, heights = tall / 2, np.linspace(0, tall, SLICES)
    most = max(strip.lap, 0.0) / (tall * girth)              # (turned on its button till half its lap is left at one edge)
    tapers = sorted(np.linspace(-most, most, 9), key=abs) if most > 0 else [0.0]
    a0, foot = limb_axis(X[v], strip.about()[1]), sew_x.mean(0)
    lapped = LAYER * 2 * np.pi * (max(strip.lap, 0.0) / 2 + BLEND / 2) / girth    # (what the over end's wider way round takes)
    need, roomy, found, first = np.inf, False, [], np.inf
    for by in sorted(np.arange(-SLIDE, SLIDE + 1e-9, SLIDE_STEP), key=abs):
        if abs(by) > first + NEAR + 1e-9:
            break
        if (limb := _limb(body, foot + by * a0, a0, heights)) is None:
            continue
        a, o = limb
        cut = [p for p in sections(body, o, a, heights)]
        x = np.cross(a, [0.0, 0.0, 1.0] if abs(a[2]) < 0.9 else [0.0, 1.0, 0.0])
        x /= np.linalg.norm(x)
        y = np.cross(a, x)
        for taper in tapers:
            s, t, over, under, R = strip.about(taper)
            wide = 1.0 if not np.isfinite(R) else (R - mid) / R    # its girth at mid height over that at the sewn edge
            q = np.concatenate([np.c_[(p - o) @ x, (p - o) @ y] * (1.0 if not np.isfinite(R) else (R - mid) / (R - h))
                                for p, h in zip(cut, heights)])
            for even in EVEN:
                reach, inside = _evened(q, even)
                around = 2 * np.pi * (reach.mean() + gap + CHORD + inside) + lapped
                if around <= abs(over - under) * wide:
                    break
            else:
                need = min(need, girth + around / wide - abs(over - under))
                continue
            roomy, best = True, None
            for way in (1, -1):
                r = _Ring(reach, (o, x, y, a), R, s, over, under, way, mid)
                for turn in np.arange(0, 1, 1 / 72):
                    off = np.mean(np.sum((r.at(s[sew_i], t[sew_i], turn) - sew_x) ** 2, 1))
                    if best is None or off < best[0]:
                        best = (off, r, turn)
            Y = X.copy()
            best[1].let_out(best[2])
            Y[v] = best[1].at(s, t, best[2])
            Y[v], clear = _seat(Y, v, b["faces"], body, gap)
            if clear >= gap:
                r = reads(M, Y, b)
                found.append((not smooth(r), r["length_off_pct"], Y, by, taper, a, best[0]))
                if smooth(r):
                    first = min(first, abs(by))
                    if r["length_off_pct"] <= TRUE_PCT:
                        break
        if found and not found[-1][0] and found[-1][1] <= TRUE_PCT:
            break
    if not found:
        round_ = f"it is {1000 * girth:.0f} mm round when fastened"
        return None, {"built": False, "why":
                      f"{round_}, long enough for the limb there, but it can't stand clear of it: the limb changes too much over the "
                      f"band's {1000 * tall:.0f} mm of height" if roomy else "no limb it clears was found inside it" if not np.isfinite(need) else
                      f"{round_}; to go round the limb there it needs {np.ceil(1000 * need):.0f} mm at least"}
    # (a smooth one before one that clears the limb only creased round a corner of it, then the truest to its lengths)
    *_, Y, by, taper, a, off = min(found, key=lambda f: f[:2])
    down = np.array([0.0, 0.0, -1.0]) + a[2] * a             # it rests on the limb's upper side, keeping its place along it
    lo, hi = 0.0, LOWER
    if np.linalg.norm(down) > 0.2:
        down /= np.linalg.norm(down)
        for _ in range(9):
            m = 0.5 * (lo + hi)
            Z = Y.copy()
            Z[v] += m * down
            lo, hi = (m, hi) if _clear_by(Z, b["faces"], body) >= gap else (lo, m)
        Y[v] += lo * down
    return Y[v], dict({"built": True, "slid_mm": round(1000 * float(by), 1), "taper_per_m": round(float(taper), 2),
                       "lowered_mm": round(1000 * lo, 1), "from_fit_mm": round(1000 * float(np.sqrt(off)), 1)}, **reads(M, Y, b))


def reads(M: dict, X: np.ndarray, b: dict) -> dict:
    """What makes it a band: the angle between neighbouring faces, its edges against the pattern, its lap."""
    f, uv = b["faces"], np.asarray(M["uv"], float)
    n = np.cross(X[f[:, 1]] - X[f[:, 0]], X[f[:, 2]] - X[f[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-15)[:, None]
    e = np.sort(np.r_[f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], 1)
    U, ix, k = np.unique(e, axis=0, return_inverse=True, return_counts=True)
    of = np.argsort(ix.reshape(-1), kind="stable")
    at = np.r_[0, np.cumsum(k)][:-1][k == 2]
    w = np.tile(np.arange(len(f)), 3)[of]
    fold = np.degrees(np.arccos(np.clip(np.sum(n[w[at]] * n[w[at + 1]], 1), -1, 1)))
    l = np.linalg.norm(X[U[:, 0]] - X[U[:, 1]], axis=1) / np.linalg.norm(uv[U[:, 0]] - uv[U[:, 1]], axis=1) - 1
    return {"fold_p95_deg": round(float(np.percentile(fold, 95)), 1), "fold_max_deg": round(float(fold.max()), 1),
            "length_off_pct": round(100 * float(np.abs(l).max()), 2),
            "button_gap_mm": round(1000 * float(np.linalg.norm(X[b["over"]] - X[b["under"]])), 2)}


def smooth(r: dict) -> bool:
    return r["fold_p95_deg"] <= FOLD_DEG and r["length_off_pct"] <= LENGTH_PCT


def pulled_shut(M: dict, b: dict) -> bool:
    """Its two ends sewn to one point (by the edges of a slit sewn to each other) though its fastening laps them."""
    uv = np.asarray(M["uv"], float)
    sw = np.asarray(M["sew"], np.int64).reshape(-1, 2)
    strip = Strip(uv[b["verts"]], uv[np.unique(b["sewn"][:, 0])], uv[b["over"]], uv[b["under"]])
    s, lap = dict(zip(b["verts"].tolist(), strip.about()[0])), strip.lap
    to = {}
    for i, j in b["sewn"]:
        to.setdefault(int(j), []).append(s[int(i)])
    return any(int(i) in to and int(j) in to and abs(to[int(i)][0] - to[int(j)][0]) > max(s.values()) - min(s.values()) - lap / 2
               for i, j in sw) if lap > 0.002 else False


def place(M: dict, X: np.ndarray, body, gap: float, made) -> tuple[np.ndarray, dict]:
    """Every closed made band built, and the cloth sewn to it brought to it at its own lengths."""
    X, rep, held = np.asarray(X, float).copy(), {}, np.zeros(len(X), bool)
    todo = bands(M, made)
    goal = {}
    for b in todo:
        if pulled_shut(M, b):
            rep[b["piece"]] = dict({"built": False, "why": "the cloth it is sewn to holds its two ends at one point while its button laps "
                                    'them: a slit above a band is a closure of kind "lap", not sewn edge to edge'}, **reads(M, X, b))
            continue
        P, rep[b["piece"]] = ring(M, X, body, gap, b)
        if P is None:
            rep[b["piece"]].update(reads(M, X, b))
            continue
        X[b["verts"]] = P
        held[b["verts"]] = True
        for i, j in b["sewn"]:
            goal[int(j)] = X[i]
    if goal:
        X = _bring(M, X, body, gap, held, goal)
    return X, rep


def _bring(M, X, body, gap, held, goal):
    """The cloth sewn to the bands: its sewn edge on the band, the move spread as smoothly as it can over REACH of
    pattern, then its own lengths."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.csgraph import dijkstra
    from scipy.sparse.linalg import splu
    from . import settle_open
    F, uv, piece = np.asarray(M["F"], np.int64), np.asarray(M["uv"], float), np.asarray(M["piece"])
    E = np.unique(np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1), axis=0)
    L = np.linalg.norm(uv[E[:, 0]] - uv[E[:, 1]], axis=1)
    at = np.array(sorted(goal))
    # (sewn cloth moves as one: the graph runs on across its other seams at no distance)
    sw = np.r_[np.asarray(M["sew"], np.int64).reshape(-1, 2), np.asarray(M["stitch"], np.int64).reshape(-1, 2)]
    sw = sw[~held[sw].any(1) & (sw[:, 0] != sw[:, 1])]
    I, J, W = np.r_[E[:, 0], sw[:, 0]], np.r_[E[:, 1], sw[:, 1]], np.r_[L, np.full(len(sw), 1e-5)]
    G = coo_matrix((W, (I, J)), (len(X), len(X))).tocsr()
    near = dijkstra(G, directed=False, indices=at, min_only=True, limit=REACH) < REACH
    near &= ~held
    fixed = np.zeros(len(X), bool)
    fixed[at] = True
    w = 1.0 / np.maximum(W, 1e-4)
    A = coo_matrix((np.r_[w, w], (np.r_[I, J], np.r_[J, I])), (len(X), len(X))).tocsr()
    A = diags(np.asarray(A.sum(1)).ravel()) - A
    by = np.zeros((len(X), 3))
    by[at] = np.array([goal[i] for i in at]) - X[at]
    free = near & ~fixed
    fi = np.flatnonzero(free)
    if len(fi):
        by[fi] = splu(A[fi][:, fi].tocsc()).solve(-(A[fi][:, at] @ by[at]))
    X = X + by
    names = list(M["names"])
    laps = [(names.index(c["over"]), names.index(c["under"])) for c in M.get("closures") or []
            if c.get("over") != c.get("under") and c.get("over") in names and c.get("under") in names]
    crossed = lambda Y: settle_open.crossings(Y, M, laps)
    join = settle_open._joined(M, X)
    none = np.zeros((0, 2), np.int64)
    for _ in range(SWEEP_ROUNDS):
        X = settle_open._lengths(X, F, E, settle_open.SHORT * L, settle_open.LONG * L, free, none, join, np.asarray(body.V, float),
                                 np.asarray(body.T, np.int64), gap, crossed)
    return X
