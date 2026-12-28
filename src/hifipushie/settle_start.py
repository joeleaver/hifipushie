"""The fitted garment (pattern_form.on_form) as the solver gets it: `start(res, g)`. `clear` moves it out to the solver's
standoff from the body, sewn ends together, makes each stiff band closed round a limb again as the smooth band it is
(settle_band), opens cloth the fit squeezed on itself or pushed through its neighbour
(settle_open), and keeps overlapping fronts in order. The pattern gate reads this same start (pattern_gate_start), so what
is judged is what is simulated.

Why the second half exists: the fit ends with its laps apart by about 1.4 mm (pattern_form.lap_finish). Clearing the body
afterwards pushes the UNDER front out into the over one: the first shirt fitted for a settle had 0 crossings from the fit
and 160 crossing vertices after clearing (2026-12-28). The body's standoff is fixed, so only the OVER piece gives way.
Order is kept by the SIGNED gap, not by looking for crossings: a lap that swaps whole crosses nowhere."""
from __future__ import annotations

import hashlib
import json

import numpy as np

SPARE = 0.0005   # m past the solver's offset + gap, so rounding never starts cloth inside it
LAP_ROUNDS = 24
SWAP = 0.02      # m: an over vertex this far BEHIND the under piece is still that lap, swapped (past it, another layer)

NUDGE = 5e-6     # m: past what single precision can blur (settle_scan.UNSURE), far under anything the cloth would show
NUDGES = 8
PAST_EDGE = 0.005  # m outward of the under piece's edge: no longer over it (nearer still counts: two hems a few mm
# apart are one lap, and at 1 mm their ends could still swap)


def _offsets(g: dict) -> tuple[float, float]:
    zz = dict(g.get("zozo") or {})
    return float(zz.get("body_offset", 0.002)), float(zz.get("contact_gap", 0.001))


def standoff(g: dict) -> float:
    """The distance from the body a start must keep: the solver's body offset plus its contact gap (garment key "zozo")."""
    return sum(_offsets(g))


_LAST: dict = {}   # the last start by content: the gate, the job's folder and the look read the same one (20-130 s each)


def start(res: dict, g: dict) -> tuple[np.ndarray, dict, dict]:
    """`clear` of an on_form result, its stiff pieces found."""
    from . import cloth
    M, body = res["mesh"], res["body"]
    made = cloth.made_pieces(M, cloth.interfacing(res["pieces"], M))
    h = hashlib.sha1(json.dumps([g.get("zozo"), list(made), list(M["names"]), M.get("closures"), M.get("folds")], sort_keys=True, default=str).encode())
    for a in (res["A"], M["uv"], M["F"], M["piece"], M["sew"], M["stitch"], body.V, body.T):
        h.update(np.asarray(a).tobytes())
    if (k := h.hexdigest()) not in _LAST:
        out = clear(M, np.asarray(res["A"], float), body, g, made)
        _LAST.clear()
        _LAST[k] = out
    X, laps, opened = _LAST[k]
    return X.copy(), laps, opened


def off_body(M: dict, X: np.ndarray, body, gap: float) -> np.ndarray:
    """The whole garment moved out to `gap` from the body, sewn ends as one."""
    from . import cloth, settle_open
    F, all_ = np.asarray(M["F"], np.int64), np.ones(len(X), bool)
    bV, bT = np.asarray(body.V, float), np.asarray(body.T, np.int64)
    X = np.asarray(X, float)
    join = settle_open._joined(M, X)
    for _ in range(4):  # (moving a seam as one can leave its other side a little short: look again)
        out, moved = cloth._clear_exact(X, F, all_, bV, bT, gap=gap, rounds=24, signed=len(bT))
        if not moved:
            return X
        X = settle_open.as_one(X, out, join, all_)
    return cloth._clear_exact(X, F, all_, bV, bT, gap=gap, rounds=24, signed=len(bT))[0]


def apart(M: dict, X: np.ndarray, g: dict, made=()) -> np.ndarray:
    """Pairs at the edge of crossing, which the solver's two scans may read differently (settle_scan), moved NUDGE clear."""
    for _ in range(NUDGES):
        _, E, T = unsure(M, X, g, made)
        if not len(E):
            break
        X = X.copy()
        for e, t in zip(E, T):
            n = np.cross(X[t[1]] - X[t[0]], X[t[2]] - X[t[0]])
            n /= max(np.linalg.norm(n), 1e-30)
            a, b = ((X[v] - X[t[0]]) @ n for v in e)
            H = X[e[0]] + np.clip(a / (a - b), 0, 1) * (X[e[1]] - X[e[0]])
            out = H - X[t].mean(0)
            out -= (out @ n) * n
            out /= max(np.linalg.norm(out), 1e-12)
            back = e[int(abs(a) > abs(b))]                       # the end nearer the plane, back to the side of the other
            X[e] += NUDGE * out
            X[back] += NUDGE * n * np.sign(a if abs(a) > abs(b) else b)
    return X


def unsure(M: dict, X: np.ndarray, g: dict, made=()) -> tuple[int, np.ndarray, np.ndarray]:
    """(crossing pairs the solver's scene check will exempt, the edges and the triangles of the pairs it may not see), on
    the start as the runner parts it. A pressed fold lying on itself is left out: a tee ran with 13 such pairs in its
    neckband."""
    from . import cloth_zozo, folds, settle_scan
    F, piece = np.asarray(M["F"], np.int64), np.asarray(M["piece"])
    sew = np.r_[np.asarray(M["sew"], np.int64).reshape(-1, 2), np.asarray(M["stitch"], np.int64).reshape(-1, 2)]
    held = np.isin(piece, [list(M["names"]).index(n) for n in made])
    P, _, _ = cloth_zozo.part_stitches(X, F, sew, held, gap=float(dict(g.get("zozo") or {}).get("stitch_gap", 0.002)),
                                       fixed=np.zeros(len(X), bool))
    r = settle_scan.solver_scan(P, F)
    at = r["pairs"][r["unsure"]]
    E, T = r["edges"][at[:, 0]], F[at[:, 1]]
    if M.get("folds"):
        fold = np.asarray(folds.weights(M)) > 0
        k = ~((piece[E[:, 0]] == piece[T[:, 0]]) & (fold[E].any(1) | fold[T].any(1)))
        E, T = E[k], T[k]
    return len(r["pairs"]) - len(at), E, T


def clear(M: dict, X: np.ndarray, body, g: dict, made=()) -> tuple[np.ndarray, dict, dict]:
    """(X off the body by `standoff` + SPARE with every lap's over piece at least the contact gap outside its under piece,
    {closure: {"before_mm", "after_mm": the lap's least signed gap, "crossing", "rounds"}}, settle_open.relax's report).
    `made`: the stiff pieces (cloth.made_pieces), which keep their shape where cloth is opened; the report's "bands" says
    how each one that closes round a limb was built (settle_band.place)."""
    from . import cloth, settle_band, settle_open
    F, pid, names = np.asarray(M["F"], np.int64), np.asarray(M["piece"]), list(M["names"])
    X = off_body(M, X, body, standoff(g) + SPARE)
    X, bands = settle_band.place(M, X, body, standoff(g) + SPARE, made)
    X, opened = settle_open.relax(M, X, body, standoff(g) + SPARE, float(dict(g.get("zozo") or {}).get("stitch_gap", 0.002)), made)
    opened["bands"] = bands
    X, rep = X.copy(), {}
    laps = [(c.get("name", c["over"]), names.index(c["over"]), names.index(c["under"])) for c in M.get("closures") or []
            if c.get("over") != c.get("under") and c.get("over") in names and c.get("under") in names]
    if not laps:
        return apart(M, X, g, made), rep, opened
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
    return apart(M, X, g, made), rep, opened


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
