"""Artist retopo: an eye that stands out as a ball (`Cage.eye`): its rim, a supporting loop, and the pocket behind it.

On a sculpt the ball simply meets the face. So from the line where it does (artretopo_trace.meets) the skin runs on in its own slope, the
rim lies where it goes into the ball (SINK inside), and the pocket goes on in the same slope: a rim in front of the ball, or one that turns
there, is a ring round the eye like a goggle's. Where a brow hangs over the eye the rim is the brow's own lower edge (`brow`, a traced ridge) and the pocket goes up behind it,
with room for a lid between brow and ball. Outside in:
  hole (yours, any count) -> loops `hold` from the support (half way where the hole is near) -> support (on the skin) -> rim -> pocket -> the lid's outer ring, or closed inside the ball.
The support lies `out` aside of the RIM, which has already run on into the ball, so it is nearer than that to the line the eye shows: about half
of `out` on a flat face. Only where the skin comes steeply forward beside the eye (a muzzle) is it `out` from the line itself, up along that skin.
Where the brow IS the lid (no `lid`), its line has to reach as far along the hinge as the eye's own edge: `brow_note` says which end does not.
Rim and support are pinned and landed: they come out where they are drawn."""
from __future__ import annotations

import numpy as np

from .artretopo_extra import above, hinged

SHORT = 0.06                # of R: a brow that is the lid and ends this much short of the eye's edge climbs at that corner half shut, and leaves a notch wide
SINK = 0.001                # how far inside the ball the rim lies: nearly on it, so that the rim itself holds the edge the eye shows. Deeper, that edge
#                             lies on the free skin before the rim, 2-3 mm off and in waves. No ring shows: the pocket goes on in the skin's own slope
NEAR = 0.4                  # of R: where the hole's vertices lie this close to the edge, the rim has one straight across from each
HOOD = 0.05                 # the pocket under a brow runs this far outside the ball (of its radius): a lid at 3-5 % turns beneath it


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _outward(P, axis):
    """for each point of a closed loop, the way out of it, square to its own run and to the axis"""
    t = _unit(np.roll(P, -1, 0) - P) + _unit(P - np.roll(P, 1, 0)); o = _unit(np.cross(t, axis)); c = P.mean(0)
    return o if ((P - c) * o).sum() > 0 else -o


def _run_on(skin, p, before, after, way, c, r):
    """(from p on the skin, down its slope toward the ball, to where it is r from the ball's centre, straight in where it never is; the
    slope: the way the skin was going there)"""
    m = _unit(skin.normal_at(p)); s = _unit(np.cross(m, after - before)); s = -s if s @ way > 0 else s; w = p - c
    B, D = w @ s, (w @ s) ** 2 - (w @ w - r * r); t = -B - np.sqrt(D) if D > 0 else np.inf
    q = p + t * s if 0 <= t < 0.02 else c + r * _unit(w); return q, s


def _along(cage, p, before, after, way, out, steps=4):
    """`out` along the skin from p, away from the ball. Skin that comes steeply forward from under the eye (a muzzle) lies far from the point
    `out` straight aside: the skin in front of that is 10-20 mm on, and the nearest to it is p itself"""
    s, q = way, p
    for k in range(steps):
        m = _unit(cage.body.normal_at(q)); s = _unit(np.cross(m, after - before)) if k == 0 else _unit(s - (s @ m) * m)
        s = -s if s @ way < 0 else s; q = np.asarray(cage.closest(q + out / steps * s), float)
    return q


def _under(P, c, r):
    """points no further than r from c: the others straight in to it"""
    w = P - c; return c + w * np.minimum(1, r / np.linalg.norm(w, axis=1))[:, None]


def rim_points(edge, H, n, keep=(), near=0.0) -> np.ndarray:
    """n points round a closed edge: `keep` (a brow's ends), one straight across from each vertex of the hole (H, in order) nearer than
    `near`, and the others spread evenly where the hole is further off. Where it runs close by (a muzzle's side), points that only follow the
    edge's length lie a whole face aslant from the hole's, more so the more there are, and the skin between folds"""
    from .artretopo_trace import spread
    m = max(40 * n, 400); fine = spread(edge, m, closed=True);
    d = np.linalg.norm(np.asarray(H, float)[:, None] - fine[None], axis=2)
    at = [[int(np.linalg.norm(fine - p, axis=1).argmin()), None] for p in keep]                     # [place on the edge, the hole's vertex across]
    for k in np.argsort(d.min(1)):
        i = int(d[k].argmin()); by = min(at, key=lambda a: min((a[0] - i) % m, (i - a[0]) % m), default=None)
        if d[k, i] >= near or len(at) >= n:
            break
        if by is None or min((by[0] - i) % m, (i - by[0]) % m) > 0.5 * m / n:
            at.append([i, int(k)])
        elif by[1] is None:
            by[1] = int(k)
    at = sorted(at, key=lambda a: a[0]) or [[0, None]]; nxt = at[1:] + at[:1]
    gap = np.array([(b[0] - a[0]) % m or m for a, b in zip(at, nxt)], float)
    one = np.array([None not in (a[1], b[1]) and (a[1] - b[1]) % len(H) in (1, len(H) - 1) for a, b in zip(at, nxt)]); one &= not one.all()
    share = np.ones(len(at), int)
    for _ in range(n - len(at)):
        share[np.argmax(np.where(one, 0, gap / share))] += 1
    return np.array([fine[int(round(a[0] + g * j / s)) % m] for a, g, s in zip(at, gap, share) for j in range(s)])


def hinge_of(edge, c, axis=None):
    """(the hinge, the way out of the eye, up), square to each other: `axis`, the eye's own, or else level across the opening `edge`"""
    up = above(axis); m = np.mean(np.asarray(edge, float) - c, axis=0); h = _unit(np.cross(up, m) if axis is None else np.asarray(axis, float))
    f = np.cross(h, up); return h, f if f @ m > 0 else -f, up


def ends_short(line, edge, c, axis=None) -> list:
    """for both ends of a line across the eye: (which: "toward the nose" | "outward", metres it stops short of the opening's edge along the hinge (less than 0:
    past it), the place level with that end round the hinge and as far out, where the edge ends)"""
    h = hinge_of(edge, c, axis)[0]; line = np.asarray(line, float); x = (np.asarray(edge, float) - c) @ h; out = []
    for k in (0, -1):
        w = line[k] - c; s = np.sign((line[k] - line[-1 - k]) @ h) or 1.0; to = (s * x).max(); a = w - (w @ h) * h; r = np.linalg.norm(w)
        out.append(("outward" if s * h[0] * c[0] > 0 else "toward the nose", float(to - s * (w @ h)), c + s * to * h + np.sqrt(max(r * r - to * to, 0)) * _unit(a)))
    return out


def _level(cage, p, w, h):
    """the skin at p's own place along the hinge and level round it (w: from the ball's centre to p). The nearest skin would lie on past the eye's edge"""
    a = _unit(w - (w @ h) * h); r = w @ a; t = np.asarray(cage.body.m.rays(p - r * a, a), float); t = t[t > 0]
    return p + (t[np.argmin(abs(t - r))] - r) * a if len(t) else np.asarray(cage.closest(p), float)


def brow_note(cage, brow, edge, c, R) -> list:
    axis = next((e["axis"] for e in hinged(cage.eyes) if e.get("axis") is not None and np.linalg.norm(c - e["c"]) < 0.1 * R), None); h = hinge_of(edge, c, axis)[0]
    return [f"eye at {c.round(3).tolist()}: the brow's line ends {1e3 * s:.0f} mm short of the eye's own edge along the hinge, at its end {side} ({brow[k].round(3).tolist()}). A brow "
            f"that is the lid then climbs at that corner half shut, and leaves a notch when wide. If the brow goes on there, trace it on to about {_level(cage, p, p - c, h).round(3).tolist()}, level "
            "with the eye's edge, and no further: past it the skin beside the eye folds. Where the cage then has more folded quads there than before, stop a little shorter" for k, (side, s, p) in zip((0, -1), ends_short(brow, edge, c, axis)) if s > SHORT * R]


def build(cage, hole, centre, R, brow=None, n=12, out=0.008, gap=0.002, lid=None, hold=(0.02,)) -> dict:
    from .artretopo_trace import meets, splice
    c = np.asarray(centre, float); edge = meets(cage.body, c, R, gap); ends = (); cage.openings.append((c, edge))
    if brow is not None:
        brow = np.asarray(brow, float); cage.notes += brow_note(cage, brow, edge, c, R) if lid is None else []; edge = splice(edge, brow); ends = brow[[0, -1]]
    P = rim_points(edge, np.array([cage.V[i] for i in hole]), n, ends, NEAR * R); axis = _unit(P.mean(0) - c)
    hood = np.zeros(n, bool) if brow is None else np.array([np.linalg.norm(brow - p, axis=1).min() < 0.003 for p in P])
    way = _outward(P, axis); slope = -way; old = P.copy()
    for i in np.nonzero(~hood)[0]:                          # the skin, run on in its own slope until it is in the ball
        P[i], slope[i] = _run_on(cage.body, old[i], old[i - 1], old[(i + 1) % n], way[i], c, R - SINK)
    S = []
    for i, (p, o) in enumerate(zip(P, way)):                # seen from in front of the eye, so a brow's face and not its underside
        q = p + out * o
        try:
            h = cage.body.hit(q + 0.1 * axis, -axis); off = np.linalg.norm(h - q)
        except ValueError:
            h, off = None, np.inf
        if off < (3 * out if hood[i] else out):
            S.append(h)
        else:
            S.append(cage.closest(q) if hood[i] else _along(cage, old[i], old[i - 1], old[(i + 1) % n], o, out))
    S = np.array(S); d = _unit(P - c); rim = P
    pocket = np.where(hood[:, None], c + R * (1 + HOOD) * _unit(d + 0.14 * _unit(way - (way * d).sum(1)[:, None] * d)), _under(P + out * slope, c, 0.93 * R))
    H = np.array([cage.V[i] for i in hole]); flat = lambda X: np.stack([(X - c) @ e for e in _frame(axis)], 1)
    from .artretopo_poly import Poly
    loop = Poly(flat(H)); bad = [i for i, q in enumerate(flat(S)) if not loop.contains(q)]
    if bad:
        cage.notes.append(f"eye at {c.round(3).tolist()}: the supporting loop runs over the hole's own edge near {S[bad[0]].round(3).tolist()} ({len(bad)} of {n} points): "
                          f"make the hole wider there, or `out` less than {1e3 * out:.0f} mm")
    near = np.linalg.norm(S[:, None] - H[None], axis=2).min(1); i = int(near.argmin())
    if not bad and near[i] < 0.7 * out:
        cage.notes.append(f"eye at {c.round(3).tolist()}: the hole's edge runs {1e3 * near[i]:.0f} mm from the supporting loop near {S[i].round(3).tolist()}: move the hole's "
                          f"vertex away, {1.5e3 * out:.0f} mm or more, or the faces between fold")
    s, r, k = ([cage.add(p) for p in Q] for Q in (S, rim, pocket)); cage.pin(s, r, k); cage.land(s, r)
    cage.loops(hole, s, at=(), hold=hold); cage.bridge(s, r); cage.bridge(r, k); cage.seam(r)
    name = "eye" + ("L" if c[0] > 0 else "R"); cage.follow(name, r, rim, closed=True, within=0.003)
    if lid is not None:
        cage.join(k, lid, pin=True)
    else:
        back = [cage.add(c + 0.75 * R * _unit(axis + 0.6 * (_unit(p - c) - axis))) for p in pocket]; cage.bridge(k, back); cage.pin(back)
        ny = max((n // 2) // 3, 1); nx = n // 2 - ny; at = nx // 2; g = cage.cap_grid(back[at:] + back[:at], nx, ny, lambda i, j, p: p)
        cage.fill(g, nx, ny); cage.pin(list(g.values()))
    return {"support": s, "rim": r, "pocket": k, "line": edge, "under_brow": [i for i, h in zip(r, hood) if h]}


def _frame(axis):
    x = _unit(np.cross([0.0, 0, 1], axis) if abs(axis[2]) < 0.95 else np.array([1.0, 0, 0])); return x, np.cross(axis, x)
