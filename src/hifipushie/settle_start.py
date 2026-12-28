"""The fitted garment (pattern_form.on_form) as the solver gets it: `clear` moves it out to the solver's standoff from
the body, opens cloth the fit squeezed on itself (settle_open), and keeps overlapping fronts in order while it does. The pattern gate reads this same start
(pattern_gate_start), so what is judged is what is simulated.

Why the second half exists: the fit ends with its laps apart by about 1.4 mm (pattern_form.lap_finish). Clearing the body
afterwards pushes the UNDER front out into the over one: the first shirt fitted for a settle had 0 crossings from the fit
and 160 crossing vertices after clearing (2026-12-28). The body's standoff is fixed, so only the OVER piece gives way.
Order is kept by the SIGNED gap, not by looking for crossings: a lap that swaps whole crosses nowhere."""
from __future__ import annotations

import numpy as np

SPARE = 0.0005   # m past the solver's offset + gap, so rounding never starts cloth inside it
LAP_ROUNDS = 24
SWAP = 0.02      # m: an over vertex this far BEHIND the under piece is still that lap, swapped (past it, another layer)

PAST_EDGE = 0.005  # m outward of the under piece's edge: no longer over it (nearer still counts: two hems a few mm
# apart are one lap, and at 1 mm their ends could still swap)


def _offsets(g: dict) -> tuple[float, float]:
    zz = dict(g.get("zozo") or {})
    return float(zz.get("body_offset", 0.002)), float(zz.get("contact_gap", 0.001))


def standoff(g: dict) -> float:
    """The distance from the body a start must keep: the solver's body offset plus its contact gap (garment key "zozo")."""
    return sum(_offsets(g))


def clear(M: dict, X: np.ndarray, body, g: dict, made=()) -> tuple[np.ndarray, dict]:
    """(X off the body by `standoff` + SPARE with every lap's over piece at least the contact gap outside its under piece,
    {closure: {"before_mm", "after_mm": the lap's least signed gap, "crossing", "rounds"}}). `made`: the stiff pieces
    (cloth.made_pieces), which keep the shape the fit gave them where loose cloth is opened (settle_open.relax)."""
    from . import cloth, settle_open
    F, pid, names = np.asarray(M["F"], np.int64), np.asarray(M["piece"]), list(M["names"])
    bV, bT = np.asarray(body.V, float), np.asarray(body.T, np.int64)
    X, _ = cloth._clear_exact(np.asarray(X, float), F, np.ones(len(X), bool), bV, bT, gap=standoff(g) + SPARE,
                              rounds=24, signed=len(bT))
    X, _ = settle_open.relax(M, X, body, standoff(g) + SPARE, float(dict(g.get("zozo") or {}).get("stitch_gap", 0.002)), made)
    X, rep = X.copy(), {}
    laps = [(c.get("name", c["over"]), names.index(c["over"]), names.index(c["under"])) for c in M.get("closures") or []
            if c.get("over") != c.get("under") and c.get("over") in names and c.get("under") in names]
    if not laps:
        return X, rep
    from .pattern_form import _body_surface
    ref, want = _body_surface(body), _offsets(g)[1] + SPARE
    rep = {nm: {"before_mm": None, "after_mm": None, "crossing": 0, "rounds": 0} for nm, _, _ in laps}
    # (every lap each round, not one lap after another: a piece moved out of one lap may be the under piece of the next)
    for r in range(LAP_ROUNDS + 1):
        moved = False
        for nm, ko, ku in laps:
            over = np.flatnonzero(pid == ko)
            gap, out = _lap_gap(X, F, pid, ku, over, ref)
            least = round(1000 * float(gap.min()), 2) if np.isfinite(gap).any() else None
            cross = _crossing(cloth, X, F, pid, ko, ku)
            if r == 0:
                rep[nm]["before_mm"] = least
            rep[nm].update(after_mm=least, crossing=int(len(cross)))
            short = np.where(np.isfinite(gap), want - gap, 0.0)
            # (the gap reads vertex to vertex; where a ripple between vertices still crosses, the over piece steps on out)
            step = np.where(short > 1e-6, short, np.where(np.isin(over, cross), SPARE, 0.0))
            if (step > 0).any() and r < LAP_ROUNDS:
                X[over] += step[:, None] * out
                rep[nm]["rounds"] = r + 1
                moved = True
        if not moved:
            break
    return X, rep


def _lap_gap(X, F, pid, ku: int, over, ref) -> tuple[np.ndarray, np.ndarray]:
    """(signed distance of each `over` vertex outside the under piece, inf where it doesn't lap it; the outward direction
    there), as pattern_form.lap_gaps reads it, but reaching SWAP behind the under piece."""
    from .pattern_form import LAP_DEPTH, LAP_REACH, _Surface
    ut = F[pid[F[:, 0]] == ku]
    uv_ = np.unique(ut)
    ix = -np.ones(len(X), int)
    ix[uv_] = np.arange(len(uv_))
    S = _Surface(X[uv_], ix[ut], ref=ref)
    d, n, _ = S.signed(X[over])
    i = S.tree.query(X[over])[1]
    tang = np.linalg.norm((X[over] - S.V[i]) - d[:, None] * n, axis=1)
    # past the under piece's own edge there is nothing to lap: read there, the edge's plane carried on would push a lap
    # whose under edge turns outward (an over vertex is past it when it lies outward of its nearest EDGE vertex)
    e = np.sort(np.r_[ut[:, [0, 1]], ut[:, [1, 2]], ut[:, [2, 0]]], axis=1)
    e, n_ = np.unique(e, axis=0, return_counts=True)
    inward = np.zeros((len(uv_), 3))
    for a, b in ((0, 1), (1, 2), (2, 0)):
        for p_, q_ in ((a, b), (b, a)):
            np.add.at(inward, ix[ut[:, p_]], X[ut[:, q_]] - X[ut[:, p_]])
    edge = np.zeros(len(uv_), bool)
    edge[ix[e[n_ == 1].ravel()]] = True
    away = (X[over] - S.V[i]) - d[:, None] * n
    inw = inward[i] - np.sum(inward[i] * n, 1)[:, None] * n
    inw /= np.linalg.norm(inw, axis=1, keepdims=True) + 1e-12
    past = edge[i] & (np.sum(away * inw, 1) < -PAST_EDGE)
    return np.where((tang < LAP_REACH) & (d < LAP_DEPTH) & (d > -SWAP) & ~past, d, np.inf), n


def _crossing(cloth, X, F, pid, ko: int, ku: int) -> np.ndarray:
    """Vertices of the over piece at a crossing: its own, and those nearest an under vertex that pokes through it."""
    from scipy.spatial import cKDTree
    vo = np.asarray(cloth._pair_crossing_verts(X, F, pid, ko, ku), np.int64).reshape(-1)
    vu = np.asarray(cloth._pair_crossing_verts(X, F, pid, ku, ko), np.int64).reshape(-1)
    if len(vu):
        over = np.flatnonzero(pid == ko)
        vo = np.r_[vo, over[cKDTree(X[over]).query(X[vu], k=min(3, len(over)))[1].reshape(-1)]]
    return np.unique(vo)
