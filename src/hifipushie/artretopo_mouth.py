"""Artist retopo: the mouth, built into the cage so the jaw can open (Cage.mouth calls `build`).

The muzzle's concentric loops end in a small loop r2 (about half the root's size) whose bottom arc lies on the lip
crease. That arc (`lip`, three vertices; the corners r2[0] and r2[4] stay shared) is SPLIT: the lower lip keeps r2's
vertices, the upper lip gets copies `gap` (0.5 mm) above them, and both lines are PINNED (pressed, they land on one
point and weld shut). Put the arc ON the sculpt's lip crease first (`c.crease(x, z_lo, z_hi)` per lip vertex and
corner): the inset loop's bottom arc is only where the crease is on a flat-fronted muzzle. The upper lip and the nose pad close with a 4 x 2 grid pressed on from the front.

Behind the slit, the mouth bag (the "sock"): rings that are ELLIPSES with real height (`bag`: (shrink of the slit's
width, depth back, height) per ring; a flat copy of the closed slit folds over itself when the jaw opens), then a
2 x 2 cap. All of it pinned: it is designed, not pressed.

Groups written for the later steps:
- jaw: the lower lip, the loop below it, the lower half of every bag ring and the cap's front row (weight 1; every
  ring's two corners 0.5, so the corners stretch gradually) plus `jaw_extra` (chin vertices: weight 1). The rig's Jaw
  bone takes exactly these weights.
- mouth_inside: the last bag ring and the cap (painted dark, flat normals; weighted to the head and jaw only).
- freeze: the slit, the bag and the cap (not relaxed after pressing: they keep their designed shape).
Returns {"mouth": the slit loop (corner, lower lip, corner, upper lip), "upper": r2 with the upper lip copies,
"bag": [ring, ...], "cap": {grid}, "nose": {grid}}."""
from __future__ import annotations

import math

import numpy as np

BAG = ((0.95, 0.005, 0.0015), (0.75, 0.018, 0.016), (0.5, 0.04, 0.022))


def sock(cage, mouth, mc, shrink, depth, height):
    """one bag ring: an ellipse `shrink` x the slit's width wide and `height` tall, `depth` behind its centre;
    order follows the slit loop (corner, lower lip ..., corner, upper lip ...), whichever side its first corner is on: laid the
    other way round, the bag twists into a wall close behind the lips"""
    n = len(mouth); half = n // 2
    xs = [np.asarray(cage.V[i])[0] for i in mouth]; w = (max(xs) - min(xs)) / 2 * shrink
    side = 1 if xs[half] >= xs[0] else -1; out = []
    for k in range(n):
        lower = k <= half
        x = mc[0] + side * w * math.cos(math.pi - (math.pi * k / half if lower else math.pi * (2 - k / half)))
        z = (mc[2] - (height / 2) * math.sin(math.pi * k / half) if lower
             else mc[2] + (height / 2) * math.sin(math.pi * (k - half) / half))
        out.append(np.array([x, mc[1] + depth, z]))
    return out


def build(cage, r1, r2, lip, gap=0.0005, bag=BAG, jaw_extra=(), nose=None):
    if len(lip) != 3 or len(r2) != 12:
        raise ValueError("mouth: the small muzzle loop r2 has 12 vertices and the lip arc is 3 of them (e.g. [1, 2, 3])")
    r2u = list(r2)
    for k in lip:
        p = np.asarray(cage.V[r2[k]]).copy(); p[2] += gap
        r2u[k] = cage.add(p); cage.pinned.update([r2u[k], r2[k]])
    m = lip[1]
    nose_fn = nose or (lambda i, j, p: cage.front(p[0], p[2]))
    ng = cage.cap_grid(r2u[m:] + r2u[:m], 4, 2, nose_fn); cage.fill(ng, 4, 2)
    lo, hi = lip[0] - 1, lip[-1] + 1                                    # the corners
    mouth = [r2[lo]] + [r2[k] for k in lip] + [r2[hi]] + [r2u[k] for k in reversed(lip)]
    mc = np.mean([cage.V[i] for i in mouth], axis=0)
    ring = mouth; rings = []
    for shrink, depth, height in bag:
        ring = cage.bridge_new(ring, sock(cage, mouth, mc, shrink, depth, height), pin=True); rings.append(ring)
    cap = cage.cap_grid(ring[2:] + ring[:2], 2, 2, lambda i, j, p: p); cage.fill(cap, 2, 2)
    cage.pinned.update(cap.values())
    _groups(cage, mouth, rings, cap, [r1[k] for k in lip] + list(jaw_extra))
    return {"mouth": mouth, "upper": r2u, "bag": rings, "cap": cap, "nose": ng}


def notes(cage, near=0.004) -> list:
    """what to tell the artist: `mouth_inside` that reaches out onto the skin. It is painted dark, and fades over the faces beside
    it: from the lips' own line, a dark band over the whole upper lip"""
    inside = set(cage.groups.get("mouth_inside", ())); rim = sorted({i for q in cage.F if not inside.issuperset(q) for i in q if i in inside})
    if not rim or cage.body is None:
        return []
    P = np.array([cage.V[i] for i in rim]); off = np.linalg.norm(cage.body.closest(P) - P, axis=1); out = np.flatnonzero(off < near)
    return [f"mouth_inside: {len(out)} of its outermost vertices lie on the skin (first at {P[out[0]].round(3).tolist()}): the dark paint of the inside will "
            "run out over the lips from there. End the group a ring behind the lips (c.lips and c.mouth do)"] if len(out) else []


def _groups(cage, mouth, rings, cap, jaw_extra=()):
    """jaw, freeze and mouth_inside for an opening (corner, lower lip ..., corner, upper lip ...) and the bag behind it"""
    half = len(mouth) // 2; jaw = {i: 1.0 for i in jaw_extra}
    for r_ in [mouth] + rings:
        jaw.update({r_[k]: 1.0 for k in range(1, half)})
    jaw.update({v: 1.0 for (_, j), v in cap.items() if j == 0})
    for r_ in [mouth] + rings:                    # corners stretch gradually
        jaw.update({r_[k]: 0.5 for k in (0, half)})
    cage.groups["jaw"] = jaw
    cage.groups["freeze"] = set(mouth) | {i for r_ in rings for i in r_} | set(cap.values())
    cage.groups["mouth_inside"] = (set(rings[-1]) | set(cap.values())) - set(mouth)


def _share_opening(cage, rings, cap):
    """the bag's sides and its back wall follow the jaw by their height, all of it at the floor and none at the roof: with the lower half
    on the jaw and the upper on the head, the one row of quads between them took the whole opening (a curtain across the open mouth)"""
    for ids in rings[:-1] + [list(rings[-1]) + list(cap.values())]:
        z = np.array([cage.V[i][2] for i in ids]); lo, hi = z.min(), z.max()
        cage.groups["jaw"].update({i: float(w) for i, w in zip(ids, (hi - z) / max(hi - lo, 1e-9))})


def _beside(cage, P, out):
    """the loop `out` along the skin round a slit (P: its line's points, corner to corner), in the opening's order: each point square to
    the line where it leaves it, the two corners' straight on past the line's ends"""
    from .artretopo_loops import track
    t = np.gradient(P, axis=0) * [1, 0, 1]; t /= np.maximum(np.linalg.norm(t, axis=1), 1e-12)[:, None]; half = len(P) - 1
    up = np.sign(P[-1, 0] - P[0, 0]) * np.stack([-t[:, 2], 0 * t[:, 0], t[:, 0]], 1); mid = P.mean(0); Q = []
    for k, way in [(0, -t[0])] + [(k, -up[k]) for k in range(1, half)] + [(half, t[half])] + [(k, up[k]) for k in range(half - 1, 0, -1)]:
        q = P[k] + out * way; T = track(cage.body, P[k], cage.body.front(q[0], q[2]), [0, -1, 0], mid)
        gone = np.r_[0, np.cumsum(np.linalg.norm(np.diff(T, axis=0), axis=1))]; Q.append([np.interp(out, gone, T[:, j]) for j in range(3)])
    return np.array(Q)


def lips(cage, line, n=16, out=0.012, tuck=0.0005, roll=0.003, bag=((0.75, 0.018, 0.016), (0.5, 0.04, 0.022))) -> dict:
    """closed lips along a traced line, from one corner to the other: an opening of n vertices (corner, lower lip ..., corner, upper
    lip ...), all landed: the upper lip and the corners on the line, the lower lip `tuck` straight behind it. Shut to the eye, and still
    two lips: on the very same points, the rig, which joins what a UV seam cut apart, would sew the mouth up. Both
    turn straight back, `roll` deep, before the bag: a long roll, or one that slants, pulls on the line, landing then pushes the lips
    out over the skin beside them, and that folds and gapes at the corners.
    Round them runs a supporting loop, `out` along the skin and square to the line (about as far as the lips' vertices stand apart;
    nearer, it folds at a corner): loops drawn from further out come in at a slant
    and fold where the line climbs to its corner. Join your loops to THAT one.
    Returns {"mouth": the opening, "support": the loop round it, in the same order}"""
    from .artretopo_trace import spread
    if n < 8 or n % 4:
        raise ValueError(f"lips: n {n}: 8, 12, 16 ... vertices round the opening")
    if roll <= 0 or out <= 0 or tuck <= 0:
        raise ValueError(f"lips: out {out}, tuck {tuck}, roll {roll}: metres, each more than 0")
    half = n // 2; P = spread(line, half + 1)
    low = [cage.add(p + [0, tuck if 0 < k < half else 0, 0]) for k, p in enumerate(P)]; high = [cage.add(P[k]) for k in range(half - 1, 0, -1)]
    mouth = low + high; cage.pin(mouth); cage.land(mouth); support = [cage.add(p) for p in _beside(cage, P, out)]; cage.bridge(support, mouth)
    inner = np.array([cage.V[i] for i in mouth]) + [0, roll, 0]; ends = [0, half]
    inner[ends] += 0.03 * (P.mean(0) - P[[0, -1]]) * [1, 0, 0]              # the corners a little in: the inside narrows from there
    inner[1:half, 2] -= 0.001; inner[half + 1:, 2] += 0.001
    ring = cage.bridge_new(mouth, list(inner), pin=True); had = cage.groups.get("jaw", {}); had = dict(had) if isinstance(had, dict) else dict.fromkeys(had, 1.0)
    rings, cap = cage.bag(ring, bag); _groups(cage, mouth, [ring] + rings, cap); _share_opening(cage, rings, cap); cage.groups["jaw"] = {**had, **cage.groups["jaw"]}
    cage.groups["jaw"].update({support[k]: 1.0 for k in range(1, half)} | {support[k]: 0.5 for k in (0, half)})
    cage.seam(mouth); cage.follow("lower lip", low, line); cage.follow("upper lip", [low[0]] + high[::-1] + [low[-1]], line)
    return {"mouth": mouth, "support": support}
