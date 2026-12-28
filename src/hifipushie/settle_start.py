"""The fitted garment (pattern_form.on_form) as the solver gets it: `clear` moves it out to the solver's standoff from
the body, and keeps overlapping fronts in order while it does. The pattern gate reads this same start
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


def _offsets(g: dict) -> tuple[float, float]:
    zz = dict(g.get("zozo") or {})
    return float(zz.get("body_offset", 0.002)), float(zz.get("contact_gap", 0.001))


def standoff(g: dict) -> float:
    """The distance from the body a start must keep: the solver's body offset plus its contact gap (garment key "zozo")."""
    return sum(_offsets(g))


def clear(M: dict, X: np.ndarray, body, g: dict) -> tuple[np.ndarray, dict]:
    """(X off the body by `standoff` + SPARE with every lap's over piece at least the contact gap outside its under piece,
    {closure: {"before_mm", "after_mm": the lap's least signed gap, "crossing", "rounds"}})."""
    from . import cloth
    F, pid, names = np.asarray(M["F"], np.int64), np.asarray(M["piece"]), list(M["names"])
    bV, bT = np.asarray(body.V, float), np.asarray(body.T, np.int64)
    X, _ = cloth._clear_exact(np.asarray(X, float), F, np.ones(len(X), bool), bV, bT, gap=standoff(g) + SPARE,
                              rounds=24, signed=len(bT))
    X, rep = X.copy(), {}
    want = _offsets(g)[1] + SPARE
    ref = None
    for c in M.get("closures") or []:
        o, u = c.get("over"), c.get("under")
        if o == u or o not in names or u not in names:
            continue
        if ref is None:
            from .pattern_form import _body_surface
            ref = _body_surface(body)
        ko, ku = names.index(o), names.index(u)
        over = np.flatnonzero(pid == ko)
        before = None
        for r in range(LAP_ROUNDS + 1):
            gap, out = _lap_gap(X, F, pid, ku, over, ref)
            least = float(gap.min()) if np.isfinite(gap).any() else None
            before = least if r == 0 else before
            cross = _crossing(cloth, X, F, pid, ko, ku)
            short = np.where(np.isfinite(gap), want - gap, 0.0)
            # (the gap reads vertex to vertex; where a ripple between vertices still crosses, the over piece steps on out)
            step = np.where(short > 1e-6, short, np.where(np.isin(over, cross), SPARE, 0.0))
            if not (step > 0).any() or r == LAP_ROUNDS:
                break
            X[over] += step[:, None] * out
        rep[c.get("name", o)] = {"before_mm": None if before is None else round(1000 * before, 2),
                                 "after_mm": None if least is None else round(1000 * least, 2),
                                 "crossing": int(len(cross)), "rounds": r}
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
    return np.where((tang < LAP_REACH) & (d < LAP_DEPTH) & (d > -SWAP), d, np.inf), n


def _crossing(cloth, X, F, pid, ko: int, ku: int) -> np.ndarray:
    """Vertices of the over piece at a crossing: its own, and those nearest an under vertex that pokes through it."""
    from scipy.spatial import cKDTree
    vo = np.asarray(cloth._pair_crossing_verts(X, F, pid, ko, ku), np.int64).reshape(-1)
    vu = np.asarray(cloth._pair_crossing_verts(X, F, pid, ku, ko), np.int64).reshape(-1)
    if len(vu):
        over = np.flatnonzero(pid == ko)
        vo = np.r_[vo, over[cKDTree(X[over]).query(X[vu], k=min(3, len(over)))[1].reshape(-1)]]
    return np.unique(vo)
