"""Artist retopo: an eye that stands out as a ball (`Cage.eye`): its rim, a supporting loop, and the pocket behind it.

On a sculpt the ball simply meets the face. So from the line where it does (artretopo_trace.meets) the skin runs on in its own slope, the
rim lies SINK deep INSIDE the ball, and only there does it turn into the pocket: a turn takes a few mm, and one that lies at the ball's
surface or in front of it is a ring round the eye like a goggle's. Where a brow hangs over the eye the rim is the brow's own lower edge (`brow`, a traced ridge) and the pocket goes up behind it,
with room for a lid between brow and ball. Outside in:
  hole (yours, any count) -> loops `hold` from the support (half way where the hole is near) -> support (on the skin, `out` from the line) -> rim -> pocket -> the lid's outer ring, or closed inside the ball.
Rim and support are pinned and landed: they come out where they are drawn."""
from __future__ import annotations

import numpy as np

SINK = 0.003                # how far inside the ball the rim lies where the ball meets the face: a rim turns over a few mm, and the turn is not to be seen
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


def _under(P, c, r):
    """points no further than r from c: the others straight in to it"""
    w = P - c; return c + w * np.minimum(1, r / np.linalg.norm(w, axis=1))[:, None]


def build(cage, hole, centre, R, brow=None, n=12, out=0.008, gap=0.003, lid=None, hold=(0.02,)) -> dict:
    from .artretopo_trace import meets, splice, spread
    c = np.asarray(centre, float); edge = meets(cage.body, c, R, gap); ends = ()
    if brow is not None:
        brow = np.asarray(brow, float); edge = splice(edge, brow); ends = brow[[0, -1]]
    P = spread(edge, n, closed=True, at=ends); axis = _unit(P.mean(0) - c)
    hood = np.zeros(n, bool) if brow is None else np.array([np.linalg.norm(brow - p, axis=1).min() < 0.003 for p in P])
    way = _outward(P, axis); slope = -way; old = P.copy()
    for i in np.nonzero(~hood)[0]:                          # the skin, run on in its own slope until it is in the ball
        P[i], slope[i] = _run_on(cage.body, old[i], old[i - 1], old[(i + 1) % n], way[i], c, R - SINK)
    S = []
    for p, o in zip(P, way):                                # seen from in front of the eye, so a brow's face and not its underside
        q = p + out * o
        try:
            h = cage.body.hit(q + 0.1 * axis, -axis); S.append(h if np.linalg.norm(h - q) < 3 * out else cage.closest(q))
        except ValueError:
            S.append(cage.closest(q))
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
