"""The toile's FRONT NECKLINE: ONE smooth curve on the toile's surface from the neck seam at the side neck point down to
the gorge point (R3i, C515). A drafted jacket's neckline has no corner: it runs from centre back over the side neck
point (HPS) and curves down into the gorge. R3f-4..R3h cut the front's neck STRAIGHT IN THE FRONT VIEW (x(z) from the
HPS to the gorge point): beside the neck the surface is nearly edge-on to the front view (the shoulder's top), so a
line straight there is a corner on the body: the neck edge turned -67 deg in the surface at the HPS, and the collar's
30 mm stand carried that corner up into the roll as a +125 deg cone (C513).

THE CURVE (curve(t, G)): a circle arc that leaves the toile's neck seam (the neck tape's cut, CB -> round the side ->
the front) along the seam's own direction (no corner where the seam ends) and reaches the gorge point G (step 2's roll
trace's top, on the toile), put on the surface: of the curves leaving that way, the one whose largest turn is least.
It leaves at the side neck point (HPS) when its radius keeps the turn within the limit, else as little behind it as
does (on the jacket, R3i: the seam runs forward along the neck's side, the gorge 40 mm straight below the HPS: the arc
turns ~90 deg). The gorge is a corner of the front's edge (the roll line leaves it). cutter(t, C) is the cut's level
set (the side of the nearest curve point, + toward the shoulder) where the front is above the gorge point; x_of(C) its
front-view x(z) for readers.
THE LIMIT: NECK_TURN_MAX_DEG, the neck edge's turn IN THE SURFACE between chords TURN_ARC_M before and after any point
from CB to TURN_ARC_M short of the gorge point (a radius on the body of at least ~TURN_ARC_M / the limit in radians:
~29 mm); surface_turns measures it (toile_flap reports it on the collar's neck edge, toile_gate's collar row fails it).
Nothing here knows a garment."""
from __future__ import annotations

import numpy as np

NECK_TURN_MAX_DEG = 25.0  # deg: the neck edge's largest turn in the surface (chords TURN_ARC_M either side): a radius
#                           of at least ~23 mm on the body (a drafted front neck turns ~90 deg from the HPS to the gorge)
NECK_READ_MAX_DEG = 35.0  # deg: the gate on the neck edge as READ on the surface (the arc, planned at the limit in its
#                           plane, reads ~1.3 x on the curved toile: R3i 33 for 25)
TURN_ARC_M = 0.01         # m: the chords the turn is read between
LEAVE_STEP_M = 0.002      # m: the arc's leave point searched back from the side neck point in these steps
LEAVE_MAX_M = 0.04        # m: ... at most this far
NEAR_M = 0.025            # m: the cutter decides only this near the curve
N_CURVE = 30              # points on the curve


class NecklineRefused(ValueError):
    """A front neckline the toile can't give (named)."""


def _arc(P):
    return np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]


def _at(P, a):
    s = _arc(P)
    a = np.clip(a, 0, s[-1])
    return np.array([np.interp(a, s, P[:, k]) for k in range(3)])


def surface_turns(t, P, arc=TURN_ARC_M, step=0.002, ends=(0.0, 0.0)):
    """(arc lengths, signed turn deg) along polyline P on the toile: the chords arc before / after each point projected
    into the toile's tangent plane there, the angle between them signed about its normal. ends: arc lengths left out
    at the start / the end (a corner meant there, such as the gorge)."""
    P = np.asarray(P, float)
    L = _arc(P)[-1]
    s = np.arange(arc + ends[0], L - arc - ends[1] + 1e-9, step)
    if not len(s):
        return s, s
    p, q, r = (np.array([_at(P, a) for a in s + d]) for d in (-arc, 0.0, arc))
    n = t.grad(q)
    u, v = q - p, r - q
    u -= (u * n).sum(1, keepdims=True) * n
    v -= (v * n).sum(1, keepdims=True) * n
    ang = np.degrees(np.arctan2((np.cross(u, v) * n).sum(1), (u * v).sum(1)))
    return s, ang


def arc(L0, T0, G, n=N_CURVE):
    """(n, 3) the circle arc from L0 leaving along T0 (unit) through G, and its radius (m): the curve of least largest
    turn that leaves L0 that way and reaches G (in the plane of T0 and G - L0)."""
    d = G - L0
    a = float(d @ T0)
    w = d - a * T0
    b = float(np.linalg.norm(w))
    if b < 1e-9:
        return L0 + np.linspace(0, 1, n)[:, None] * d, np.inf
    e2 = w / b
    R = (a * a + b * b) / (2 * b)
    th = np.linspace(0, np.arctan2(a, R - b), n)[:, None]
    return L0 + R * np.sin(th) * T0 + R * (1 - np.cos(th)) * e2, R


def curve(t, G) -> np.ndarray:
    """(N_CURVE, 3): the front neckline on the toile from where it leaves the neck seam to the gorge point G (module
    doc): a circle arc leaving the seam along it, put on the surface; it leaves at the side neck point when the arc's
    radius keeps the turn within NECK_TURN_MAX_DEG, else as little behind it (LEAVE_STEP_M steps) as does; refused if
    none within LEAVE_MAX_M. t.info["front_neck"]["curve"] its numbers."""
    from .toile_collar import neck_half
    Q, i = neck_half(t, t.closed_mesh)  # (CB -> round the left side -> the front)
    sQ = _arc(Q)
    G = np.asarray(G, float)
    r_min = TURN_ARC_M / np.radians(NECK_TURN_MAX_DEG)
    for back in np.arange(0.0, LEAVE_MAX_M + 1e-9, LEAVE_STEP_M):
        a = float(sQ[i]) - back
        L0 = _at(Q, a)
        T0 = _at(Q, a + 0.003) - _at(Q, a - 0.003)
        T0 /= np.linalg.norm(T0) + 1e-12
        C, R = arc(L0, T0, G)
        if R >= r_min:
            break
    else:
        raise NecklineRefused(f"front neckline: no arc from the neck seam within {LEAVE_MAX_M * 1000:.0f} mm behind the "
                              f"side neck point reaches the gorge point turning at most {NECK_TURN_MAX_DEG:g} deg per "
                              f"{TURN_ARC_M * 1000:g} mm (radius {R * 1000:.0f} < {r_min * 1000:.0f} mm)")
    if G[2] >= L0[2]:
        raise NecklineRefused(f"front neckline: the gorge point (z {G[2]:.3f}) is not below the side neck point "
                              f"(z {L0[2]:.3f}): the lapel's roll trace's top must lie below the neck")
    C[1:-1] = t.onto(C[1:-1])
    s, tn = surface_turns(t, np.r_[Q[: int(np.searchsorted(sQ, a))], C], ends=(0.0, TURN_ARC_M))
    z_mono = bool(np.all(np.diff(C[:, 2]) < 1e-4))
    hps = Q[i]
    t.info.setdefault("front_neck", {})["curve"] = {
        "leaves_behind_side_neck_mm": round(back * 1000, 1), "radius_mm": round(R * 1000, 1),
        "below_side_neck_point_mm": round(float(hps[2] - C[np.argmin(np.abs(C[:, 1] - hps[1])), 2]) * 1000, 1)
        if C[-1, 1] < hps[1] else None,
        "length_mm": round(float(_arc(C)[-1]) * 1000, 1), "z_falls": z_mono,
        "turn_max_deg": round(float(np.abs(tn).max()), 1) if len(tn) else None, "limit_deg": NECK_TURN_MAX_DEG}
    if not z_mono:
        raise NecklineRefused("front neckline: the arc from the neck seam to the gorge point rises somewhere (its x(z) "
                              "would not be single valued)")
    return C


def x_of(C):
    """x(z) of curve C seen from the front (z falls along C): for readers of the front's edge."""
    o = np.argsort(C[:, 2])
    zs, xs = C[o, 2], C[o, 0]
    return lambda z: np.interp(z, zs, xs)


def cutter(t, C):
    """phi(P) (>= 0 kept) for front points above the gorge point: the side of the nearest curve point (densified),
    + toward the shoulder (n x the curve's direction); points whose nearest is the curve's first point are kept (the
    neck seam behind it is the neck cut's); ahead of it the side decides (the seam beyond the leave point is cut off); NaN farther than NEAR_M from the curve (the
    caller's front-view edge decides there: R3i, the side alone cut holes in the shoulder at the gorge's height)."""
    a = _arc(C)
    D = np.array([_at(C, x) for x in np.linspace(0, a[-1], 200)])
    T = np.gradient(D, axis=0)
    T /= np.linalg.norm(T, axis=1, keepdims=True)
    S = np.cross(t.grad(D), T)
    S /= np.linalg.norm(S, axis=1, keepdims=True)
    if S[:, 0].mean() < 0:
        S = -S

    def phi(P):
        P = np.asarray(P, float)
        out = np.empty(len(P))
        for j in range(0, len(P), 4096):
            B = P[j:j + 4096]
            k = np.argmin(((B[:, None, :] - D[None]) ** 2).sum(-1), axis=1)
            v = ((B - D[k]) * S[k]).sum(1)
            behind = (k == 0) & (((B - D[0]) * T[0]).sum(1) < 0)
            far = np.linalg.norm(B - D[k], axis=1) > NEAR_M
            out[j:j + 4096] = np.where(far, np.nan, np.where(behind, np.maximum(v, 1.0), v))
        return out
    return phi
