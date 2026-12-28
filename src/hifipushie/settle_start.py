"""The fitted garment (pattern_form.on_form) as the solver gets it: `clear` moves it out to the solver's standoff from
the body, and keeps overlapping fronts apart while it does. The pattern gate reads this same start (pattern_gate_start),
so what is judged is what is simulated.

Why the second half exists: the fit ends with its laps separated (pattern_form.lap_finish), about 1.4 mm apart. Clearing
the body afterwards pushes the UNDER front out into the over one: the first shirt fitted for a settle had 0 crossings
from the fit and 26 after clearing (2026-12-28). The body's standoff is fixed, so only the OVER piece may give way."""
from __future__ import annotations

import numpy as np

SPARE = 0.0005   # m past the solver's offset + gap, so rounding never starts cloth inside it
LAP_STEP = 0.0005  # m the over piece moves out per round
LAP_ROUNDS = 24


def standoff(g: dict) -> float:
    """The distance from the body a start must keep: the solver's body offset plus its contact gap (garment key "zozo")."""
    zz = dict(g.get("zozo") or {})
    return float(zz.get("body_offset", 0.002)) + float(zz.get("contact_gap", 0.001))


def clear(M: dict, X: np.ndarray, body, g: dict) -> tuple[np.ndarray, dict]:
    """(X off the body by `standoff` + SPARE with its laps still apart, {closure: {"before", "after", "rounds"}}: the
    crossing vertices of each lap after clearing, and what is left)."""
    from . import cloth
    F, pid, names = np.asarray(M["F"], np.int64), np.asarray(M["piece"]), list(M["names"])
    bV, bT = np.asarray(body.V, float), np.asarray(body.T, np.int64)
    X, _ = cloth._clear_exact(np.asarray(X, float), F, np.ones(len(X), bool), bV, bT, gap=standoff(g) + SPARE,
                              rounds=24, signed=len(bT))
    X, rep = X.copy(), {}
    for c in M.get("closures") or []:
        o, u = c.get("over"), c.get("under")
        if o == u or o not in names or u not in names:
            continue
        ko, ku = names.index(o), names.index(u)
        before = None
        for r in range(LAP_ROUNDS + 1):
            hit = _crossing(cloth, X, F, pid, ko, ku)
            before = len(hit) if before is None else before
            if not len(hit) or r == LAP_ROUNDS:
                break
            X[hit] += LAP_STEP * _outward(X, F, pid == ko, bV, bT)[hit]
        rep[c.get("name", o)] = {"before": int(before), "after": int(len(hit)), "rounds": r}
    return X, rep


def _crossing(cloth, X, F, pid, ko: int, ku: int) -> np.ndarray:
    """Vertices of the over piece at a crossing: its own, and those nearest an under vertex that pokes through it."""
    from scipy.spatial import cKDTree
    vo = np.asarray(cloth._pair_crossing_verts(X, F, pid, ko, ku), np.int64).reshape(-1)
    vu = np.asarray(cloth._pair_crossing_verts(X, F, pid, ku, ko), np.int64).reshape(-1)
    if len(vu):
        over = np.flatnonzero(pid == ko)
        vo = np.r_[vo, over[cKDTree(X[over]).query(X[vu], k=min(3, len(over)))[1].reshape(-1)]]
    return np.unique(vo)


def _outward(X, F, mine, bV, bT) -> np.ndarray:
    """Unit directions away from the body at each vertex: from the nearest body vertex, along that vertex's normal."""
    from scipy.spatial import cKDTree
    n = np.zeros_like(bV)
    fn = np.cross(bV[bT[:, 1]] - bV[bT[:, 0]], bV[bT[:, 2]] - bV[bT[:, 0]])
    for k in range(3):
        np.add.at(n, bT[:, k], fn)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    out = np.zeros_like(X)
    idx = np.flatnonzero(mine)
    out[idx] = n[cKDTree(bV).query(X[idx])[1]]
    return out
