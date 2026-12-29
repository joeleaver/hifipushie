"""earfold: an ear whose surface passes through itself, opened by the least change of the identity.

GNM's 170 head components move the whole head; nothing in them keeps the thin folds of the ear apart, and no picture reads
the ear's inside. A fit that uses the components hard (Google's: many small ones at 3-5 sd) can push the antihelix through
the bowl beside it: a dark slit in the upper ear, on both sides (Tess, 2026-12-28: 168 crossing pairs of triangles; the
heads solved from the class mean: none).

`unfold(c)`: a head whose ears do not cross comes back unchanged. Otherwise the ears' INNER shape (what is left of each
ear after the best affine move of GNM's mean ear: its size, place and tilt are kept) is eased towards the mean ear's,
SHARE_STEP at a time, until nothing crosses, then one step further so the folds do not touch. The rest of the head's skin
is held in the same least squares: Tess's face moved 0.08 mm on average, the ears 1.1 mm.

The two ears cross independently, but GNM's components move them alike: easing only one moved the other as far, within 4 %
(11 heads at 2 sd), and with the other held 100 x harder the one stayed crossed at the full share in 3 heads of 4, 1e4 x in all 4.
So one ear alone cannot be opened; `after_move(c0, c)`, for a move made by hand, decides ear by ear and says what it did."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

SHARE_STEP = 0.1        # of the inner shape, eased per try
SHARE_MAX = 1.5         # past the mean ear's own inner shape (1.0) it is no longer this fault
EAR_WEIGHT = 1.0        # an ear vertex against a vertex of the rest of the skin in the least squares
PRIOR = 3e-3            # GNM's own prior on the change, against the skin's mean row: without it one component ran from 7.5 to 13 sd
_S: dict = {}


def crossings(V: np.ndarray, F: np.ndarray) -> np.ndarray:
    """(k, 2) pairs of triangles of F that share no vertex and whose surfaces cross."""
    T = np.asarray(V, float)[F]
    c = T.mean(1)
    r = np.linalg.norm(T - c[:, None], axis=2).max(1)
    P = cKDTree(c).query_pairs(2.0 * float(r.max()), output_type="ndarray")
    P = P[np.linalg.norm(c[P[:, 0]] - c[P[:, 1]], axis=1) <= r[P[:, 0]] + r[P[:, 1]]]
    P = P[~(F[P[:, 0]][:, :, None] == F[P[:, 1]][:, None, :]).any((1, 2))]
    hit = np.zeros(len(P), bool)
    for a, b in ((0, 1), (1, 0)):                  # an edge of one through the other
        A, B = T[P[:, a]], T[P[:, b]]
        e1, e2 = B[:, 1] - B[:, 0], B[:, 2] - B[:, 0]
        for i in range(3):
            o = A[:, i]
            d = A[:, (i + 1) % 3] - o
            h = np.cross(d, e2)
            q = (e1 * h).sum(1)
            q = np.where(np.abs(q) < 1e-18, np.nan, q)     # parallel: no crossing
            s = o - B[:, 0]
            k = np.cross(s, e1)
            u, v, t = (s * h).sum(1) / q, (d * k).sum(1) / q, (e2 * k).sum(1) / q
            hit |= (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)
    return P[hit]


def _space() -> dict:
    """GNM's basis at the ears, and the least-squares map from a wanted move of the ears to the identity change."""
    if not _S:
        from . import base_identity, blockin
        g = base_identity._gnm_data()
        B = np.asarray(g["vertex_identity_basis"], float)[:170]
        T = np.asarray(g["template_vertex_positions"], float)
        ear = np.asarray(g["groups"]["ears"], float) > 0.5
        rest = (np.asarray(g["skin"]) > 0.5) & ~ear
        Q = np.asarray(g["quads"])
        F = np.r_[Q[:, :3], Q[:, [0, 2, 3]]]
        F = F[ear[F].all(1)]
        at = np.cumsum(ear) - 1
        R, E = B[:, rest].reshape(170, -1), B[:, ear].reshape(170, -1)
        H = R @ R.T
        H += EAR_WEIGHT * E @ E.T
        H += PRIOR * np.trace(H) / 170 * np.eye(170)
        T0 = T[ear]
        _S.update(T=T0, B=B[:, ear], F=at[F], left=T0[:, 0] > 0, G=np.linalg.solve(H, EAR_WEIGHT * E),
                  mean=T0 + np.tensordot(np.asarray(blockin.data()["mean"], float), B[:, ear], 1))
    return _S


def ears(c) -> np.ndarray:
    """The ears' vertices of an identity (GNM's own metres)."""
    s = _space()
    return s["T"] + np.tensordot(np.asarray(c, float), s["B"], 1)


def crossing(c) -> int:
    """How many pairs of the ears' triangles pass through each other."""
    return len(crossings(ears(c), _space()["F"]))


def crossing_each(c) -> dict:
    """`crossing` ear by ear: {"left", "right"} (the head's own left, +X)."""
    s = _space()
    P = crossings(ears(c), s["F"])
    n = int(s["left"][s["F"][P[:, 0], 0]].sum())    # (the ears are a head apart: a pair is always within one)
    return {"left": n, "right": len(P) - n}


def unfold(c) -> tuple:
    """(identity, report): report is None where no ear crosses itself (the identity is then c's own values), else
    {"crossing", "left", "share", "ear_mm", "say"}."""
    c = np.asarray(c, float)
    n0 = crossing(c)
    if not n0:
        return c, None
    s = _space()
    V = ears(c)
    inner = np.zeros_like(V)
    for m in (s["left"], ~s["left"]):
        A = np.c_[s["mean"][m], np.ones(int(m.sum()))]
        inner[m] = V[m] - A @ np.linalg.lstsq(A, V[m], rcond=None)[0]
    d = -s["G"] @ inner.ravel()
    shares = np.arange(SHARE_STEP, SHARE_MAX + 1e-9, SHARE_STEP)
    left = [crossing(c + x * d) for x in shares[:1]]
    while left[-1] and len(left) < len(shares):
        left.append(crossing(c + shares[len(left)] * d))
    if left[-1]:                                    # never opened: the least crossing if that is less, and said
        i = int(np.argmin(left))
        if left[i] >= n0:
            return c, {"crossing": n0, "left": n0, "share": 0.0, "ear_mm": 0.0,
                       "say": f"EARS: the inner folds pass through each other ({n0} crossing pairs of triangles: a dark slit) and easing "
                              "their shape does not open them: left as they were, look at the ears"}
        share, n1 = float(shares[i]), left[i]
    else:
        share = float(shares[len(left) - 1] + SHARE_STEP)
        n1 = crossing(c + share * d)
        if n1:                                      # (the margin itself crosses elsewhere: stay where it was clear)
            share, n1 = share - SHARE_STEP, 0
    q = c + share * d
    mm = 1000.0 * float(np.linalg.norm(ears(q) - V, axis=1).mean())
    say = (f"EARS: the inner folds passed through each other ({n0} crossing pairs of triangles: a dark slit); their inner shape was eased "
           f"{100 * share:.0f} % towards GNM's mean ear ({mm:.1f} mm on average)" + ("" if not n1 else f"; {n1} pairs still cross: look at the ears"))
    return q, {"crossing": n0, "left": n1, "share": share, "ear_mm": mm, "say": say}


def after_move(c0, c) -> tuple:
    """(identity, report) of a move from c0 to c, judged ear by ear: only an ear that was open in c0 and is crossed in c is
    this move's to open. Easing cannot be kept to one ear (module docstring), so: the other ear is open in c or was in
    c0: unfold(c), both eased; it came crossed and still is: c as it is, and said, as opening the one would rewrite the other as much.
    report: None where the move shut no ear, else unfold's with "shut" (the ears the move shut) and "ears" ({ear: pairs}
    in the identity returned)."""
    c = np.asarray(c, float)
    was, now = crossing_each(c0), crossing_each(c)
    shut = [k for k in now if now[k] and not was[k]]
    if not shut:
        return c, None
    pairs = lambda n: " and ".join(f"the {k} ear ({n[k]} crossing pairs of triangles)" for k in n if n[k])
    say = f"EARS: this step shut the inner folds of {pairs({k: now[k] for k in shut})}: "
    old = [k for k in was if was[k] and now[k]]     # (an old fault the same move opened is nobody's to protect)
    if old:
        n = sum(now.values())
        return c, {"crossing": n, "left": n, "share": 0.0, "ear_mm": 0.0, "shut": shut, "ears": now,
                   "say": say + f"left as it is, because the {old[0]} ear came already crossed ({now[old[0]]} pairs now) and GNM moves both ears alike (opening one "
                          "rewrites the other as much): look at the ears, or take a smaller move"}
    q, rep = unfold(c)
    left = crossing_each(q)
    if not rep["share"]:
        say += "easing their shape does not open them, left as they were: look at the ears, or take a smaller move"
    else:
        say += (f"the inner shape of both ears (GNM moves them alike) was eased {100 * rep['share']:.0f} % towards GNM's mean ear "
                f"({rep['ear_mm']:.1f} mm on average); " + (f"still crossed: {pairs(left)}: look at the ears" if any(left.values()) else "both are open"))
    return q, {**rep, "shut": shut, "ears": left, "say": say}
