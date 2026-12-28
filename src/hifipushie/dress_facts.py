"""DRESS FACTS: what a settled garment measures, for dress_build's answer. Measured facts and readings, never a verdict.

    drape_facts(drape) -> dict      lines(facts, before) -> [str], the previous build's number beside each
    readings(facts, sheet) -> [str] traps met before that these numbers look like, each worded as a reading

A drape is the dict dress_job pickles (`pack`): X (settled, or the fitted start), Vprev (six frames earlier), rest, F,
piece, names, wraps, sew, stitch, made, bodyV, bodyT, uv, closures, at (the body's landmarks), mm (its tape), rows (the gate's).
"""
from __future__ import annotations

import numpy as np

PREV_FRAMES = 6         # Vprev is this many frames before V (cloth_zozo)
ASKED = ("body_length", "back_length", "sleeve_end", "shoulder_width")
CM = 100.0
HIP_FLARE_MM = 100.0    # M1: the hip cut 160 mm wider round than the waist stood out in fins at the side hems; 6 mm did not
CUFF_PAST_MM = 10.0     # a sleeve ending further than this past the wrist reads as a cuff's end, not a sleeve's


def pack(res: dict, X, rest, rows: list, Vprev=None) -> dict:
    """The drape dict from an on_form result and a vertex array."""
    from . import cloth
    M, body = res["mesh"], res["body"]
    pcs = res["pieces"]["pieces"]
    return {"X": np.asarray(X, float), "Vprev": None if Vprev is None else np.asarray(Vprev, float),
            "rest": np.asarray(rest, float), "F": np.asarray(M["F"], np.int64), "piece": np.asarray(M["piece"], np.int64),
            "names": list(M["names"]), "wraps": {n: pcs[n]["wrap"].get("to", "torso") for n in M["names"]},
            "sew": np.asarray(M["sew"], np.int64).reshape(-1, 2), "stitch": np.asarray(M["stitch"], np.int64).reshape(-1, 2),
            "uv": np.asarray(M["uv"], float), "closures": M.get("closures") or [],
            "made": list(cloth.made_pieces(M, cloth.interfacing(res["pieces"], M))),
            "bodyV": np.asarray(body.V, float), "bodyT": np.asarray(body.T, np.int64),
            "at": {k: np.asarray(v, float) for k, v in body.at.items()}, "mm": dict(body.m["mm"]), "rows": rows}


def free_edge(d: dict) -> np.ndarray:
    """Vertices on an edge of the cloth that no seam or button closes: hems, neckline, front edges."""
    F = d["F"]
    E = np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1)
    u, n = np.unique(E, axis=0, return_counts=True)
    sewn = np.zeros(len(d["X"]), bool)
    sewn[d["sew"].ravel()] = True
    e = u[n == 1]
    return np.unique(e[~sewn[e].all(1)])


def _torso(d: dict) -> np.ndarray:
    return np.isin(d["piece"], [i for i, n in enumerate(d["names"]) if d["wraps"][n] in ("torso", "neck")])


def neckline(d: dict) -> dict:
    """The neckline's edge = the highest cloth in each 15 degrees round the neck's centre (a neckband's fold too: its raw
    edges are all sewn), no further out than 2.6 of the neck's half widths. "off": mm from it to the skin at the back, sides and front (the cloth stands away); "out": mm it lies
    outside the base of the neck at the back and sides (a neckline cut wide lies flat on the shoulder: off 3, out 30)."""
    from scipy.spatial import cKDTree
    at = d["at"]
    if not all(k in at for k in ("hps.L", "cf_neck", "cb_neck")):
        return {}
    c = np.array([at["cf_neck"][0], (at["cf_neck"][1] + at["cb_neck"][1]) / 2])
    reach = 2.6 * abs(at["hps.L"][0] - c[0])
    p = d["X"][_torso(d)]
    q = p[:, :2] - c
    near = (np.hypot(*q.T) < reach) & (p[:, 2] > at["cf_neck"][2] - reach)
    p, q = p[near], q[near]
    if not len(p):
        return {}
    az = np.degrees(np.arctan2(q[:, 0], q[:, 1]))  # 0 = the back (+Y), +-180 the front
    b = np.floor(az / 15).astype(int)
    ring = np.array([np.flatnonzero(b == k)[np.argmax(p[b == k, 2])] for k in np.unique(b)])
    dist = 1000 * cKDTree(d["bodyV"]).query(p[ring])[0]
    side = {"back": np.abs(az[ring]) < 45, "sides": (np.abs(az[ring]) >= 45) & (np.abs(az[ring]) < 135),
            "front": np.abs(az[ring]) >= 135}
    base = {"back": abs(at["cb_neck"][1] - c[1]), "sides": abs(at["hps.L"][0] - c[0])}
    far = {"back": np.abs(q[ring, 1]), "sides": np.abs(q[ring, 0])}
    mid = {"back": np.abs(az[ring]) < 20, "sides": np.abs(np.abs(az[ring]) - 90) < 20}
    return {"off": {k: round(float(np.median(dist[m]))) for k, m in side.items() if m.any()},
            "out": {k: round(1000 * float(np.median(far[k][m]) - base[k])) for k, m in mid.items() if m.any()}}


def widths(d: dict) -> dict:
    """{level: mm across the body pieces, side to side} at the underarm, the waist, the hips and 1 cm above the side hem,
    every level the garment reaches, and the widest place below the waist (fins); read on 2 cm slices."""
    t = _torso(d)
    X = d["X"][t]
    x = X[:, 0]
    out = {}
    side = np.abs(x) > 0.75 * np.abs(x[X[:, 2] < d["at"].get("armpit_z", np.inf)]).max(initial=0.0)
    hem = float(X[side, 2].min()) if side.any() else float(X[:, 2].min())
    for nm, z in (("underarm", d["at"].get("armpit_z", np.nan) - 0.03), ("waist", d["at"].get("waist_z", np.nan)),
                  ("hips", d["at"].get("hips_z", np.nan)), ("side hem", hem + 0.01)):
        s = np.abs(X[:, 2] - z) < 0.01
        if s.sum() > 8 and (nm == "side hem" or z > hem + 0.01):
            out[nm] = round(1000 * float(np.ptp(x[s])))
    low = [float(np.ptp(x[s])) for z in np.arange(hem + 0.01, d["at"].get("waist_z", hem) - 0.02, 0.01)
           if (s := np.abs(X[:, 2] - z) < 0.01).sum() > 8]
    if low:
        out["widest below the waist"] = round(1000 * max(low))
    return out


def stretch(d: dict) -> dict:
    """{piece: % its 99th-percentile triangle is stretched past its rest}: a stiff piece's rest is its own start."""
    from .cloth_zozo import _start_stretch
    s = 100 * (_start_stretch(d["rest"], d["X"], d["F"]) - 1)
    f = d["piece"][d["F"][:, 0]]
    return {n: round(float(np.percentile(s[f == i], 99)), 1) for i, n in enumerate(d["names"]) if (f == i).any()}


def seam_gaps(d: dict) -> dict:
    if not len(d["sew"]):
        return {}
    g = 1000 * np.linalg.norm(d["X"][d["sew"][:, 0]] - d["X"][d["sew"][:, 1]], axis=1)
    return {"p95_mm": round(float(np.percentile(g, 95)), 1), "max_mm": round(float(g.max()), 1)}


def sleeve_past_wrist(d: dict) -> float | None:
    """mm the sleeve's (or its cuff's) end stands past the wrist bone along the forearm, - = short of it; the mean of both
    arms' free edge below the elbow. None: the sleeve ends above the elbow."""
    at, X, out = d["at"], d["X"], []
    if "elbow.L" not in at or "wrist.L" not in at:
        return None
    free = free_edge(d)
    for s, sx in (("L", 1.0), ("R", -1.0)):
        ids = [i for i, n in enumerate(d["names"]) if d["wraps"][n] == f"arm.{s}"]
        v = free[np.isin(d["piece"][free], ids)]
        e, w = (at[k] * [sx, 1, 1] for k in ("elbow.L", "wrist.L"))
        ax = (w - e) / np.linalg.norm(w - e)
        t = (X[v] - w) @ ax
        t = t[t > -0.5 * np.linalg.norm(w - e)]
        if len(t):
            out.append(1000 * float(np.percentile(t, 90)))  # (a cuff's slit runs up the arm: its end is the far edge)
    return round(float(np.mean(out))) if out else None


def bands(d: dict) -> dict:
    """{stiff band closed round a limb (a cuff): how sharply it bends between neighbouring faces now and as it started}. A
    band can keep its lengths and still be creased, so stretch says nothing of it."""
    from . import settle_band
    if not d.get("closures"):
        return {}
    began = {r["id"]: r["ours"] for r in d["rows"] if isinstance(r.get("ours"), dict)}
    keep = lambda r: {"p95_deg": r["fold_p95_deg"], "max_deg": r["fold_max_deg"]} if r else None
    return {b["piece"]: dict(keep(settle_band.reads(d, d["X"], b)), start=keep(began.get(f"start_band_{b['piece']}")))
            for b in settle_band.bands(d, d["made"])}


def moving(d: dict) -> float | None:
    """mm a frame the liveliest twentieth of the cloth still moved when the sim ended."""
    if d.get("Vprev") is None:
        return None
    return round(1000 * float(np.percentile(np.linalg.norm(d["X"] - d["Vprev"], axis=1), 95)) / PREV_FRAMES, 2)


def drape_facts(d: dict) -> dict:
    rows = {r["id"]: r for r in d["rows"]}
    return {"asked": {k: {"built": rows[k]["ours"], "asked": rows[k]["target"]} for k in ASKED if k in rows and rows[k]["ours"]},
            "girths": {k[6:]: dict(r["ours"], asked=r["target"]) for k, r in rows.items()
                       if k.startswith("girth_") and isinstance(r["ours"], dict)},
            "stretch_pct": stretch(d), "made": d["made"], "bands": bands(d), "seams": seam_gaps(d),
            "neckline_mm": neckline(d), "width_mm": widths(d),
            "past_wrist_mm": sleeve_past_wrist(d), "moving_mm": moving(d)}


# ------------------------------------------------------------------ in words


def _num(v, was, unit: str = "") -> str:
    return f"{v}{unit}" + (f" (was {was}{unit})" if was is not None and was != v else "")


def _pairs(now: dict, was: dict, unit: str = "") -> str:
    return ", ".join(f"{k} {_num(v, was.get(k), unit)}" for k, v in now.items())


def built(ours) -> str:
    """A gate row's own numbers, said once: "646 mm", both sleeves alike as one."""
    if not isinstance(ours, dict):
        return "nothing" if ours is None else str(ours)
    vals = {k.removesuffix("_mm").replace("_", " "): v for k, v in ours.items()}
    same = len(set(map(str, vals.values()))) == 1
    return f"{next(iter(vals.values()))} mm" if same else ", ".join(f"{k} {v} mm" for k, v in vals.items())


def lines(f: dict, before: dict | None = None) -> list:
    """The facts, one a line; before: the previous finished build's facts, its number beside each that changed."""
    b = before or {}
    out = []
    for k, v in f["asked"].items():
        was = ((b.get("asked") or {}).get(k) or {}).get("built")
        out.append(f"{k.replace('_', ' ')}: {built(v['built'])}" + (f", asked {str(v['asked']).removeprefix("sheet's target: ")}" if v["asked"] else ", nothing asked")
                   + (f" (was {built(was)})" if was is not None and was != v["built"] else ""))
    if f["girths"]:
        g0 = b.get("girths") or {}
        out.append("room over the body, on the flat pattern: " + ", ".join(
            f"{k.replace('_', ' ')} {_num(v.get('ease_pct'), (g0.get(k) or {}).get('ease_pct'), ' %')}" for k, v in f["girths"].items()))
    made = set(f["made"])
    soft = {k: v for k, v in f["stretch_pct"].items() if k not in made}
    hard = {k: v for k, v in f["stretch_pct"].items() if k in made}
    s0 = b.get("stretch_pct") or {}
    out.append("stretch, worst 1 % of each piece: " + _pairs(soft, s0, " %"))
    if hard:
        out.append("  stiff pieces against their fitted shape: " + _pairs(hard, s0, " %"))
    for k, v in (f.get("bands") or {}).items():
        was, at0 = (b.get("bands") or {}).get(k) or {}, v.get("start")
        out.append(f"  {k} bends {_num(v['p95_deg'], was.get('p95_deg'))} degrees from face to face (worst 5 %), its sharpest crease "
                   f"{_num(v['max_deg'], was.get('max_deg'))}" + (f"; it started at {at0['p95_deg']} and {at0['max_deg']}" if at0 else ""))
    if f["seams"]:
        out.append("seam gaps: " + _pairs({"most under": f["seams"]["p95_mm"], "widest": f["seams"]["max_mm"]},
                                          {"most under": (b.get("seams") or {}).get("p95_mm"),
                                           "widest": (b.get("seams") or {}).get("max_mm")}, " mm"))
    if f["neckline_mm"]:
        n0 = b.get("neckline_mm") or {}
        out.append("neckline: stands off the skin " + _pairs(f["neckline_mm"]["off"], n0.get("off") or {}, " mm")
                   + "; lies outside the base of the neck " + _pairs(f["neckline_mm"]["out"], n0.get("out") or {}, " mm"))
    if f["width_mm"]:
        out.append("width side to side: " + _pairs(f["width_mm"], b.get("width_mm") or {}, " mm"))
    if f["past_wrist_mm"] is not None:
        v = f["past_wrist_mm"]
        w0 = b.get("past_wrist_mm")
        out.append(f"sleeve ends {abs(v)} mm {'past' if v >= 0 else 'short of'} the wrist bone"
                   + (f" (was {w0:+d})" if w0 is not None and w0 != v else ""))
    if f["moving_mm"] is not None:
        out.append(f"still moving at the end: {_num(f['moving_mm'], b.get('moving_mm'))} mm a frame"
                   + (" (over 0.5: not at rest yet)" if f["moving_mm"] > 0.5 else ""))
    return out


def readings(f: dict, kind: str = "") -> list:
    """Traps these numbers look like: a reading to check in the picture, never a verdict."""
    out = []
    g = f["girths"]
    if "hips" in g and "waist" in g:
        flare = float(g["hips"]["garment_mm"]) - float(g["waist"]["garment_mm"])
        if flare > HIP_FLARE_MM:
            out.append(f"the cut is {flare:.0f} mm wider round the hips than the waist: such a cut stood out as fins at the "
                       "side hems before. If you see them, give the waist more ease or the hips less")
    from .settle_band import FOLD_DEG
    if creased := [k for k, v in (f.get("bands") or {}).items() if v["p95_deg"] > FOLD_DEG]:
        out.append(f"{', '.join(creased)}: a smooth band bends under {FOLD_DEG:.0f} degrees from face to face, so the sim creased "
                   "it: look at it close (dress_look with a focus)")
    past = f["past_wrist_mm"]
    if past is not None:
        if kind == "shirt" and past < CUFF_PAST_MM:
            out.append("the cuff ends at the wrist or above it; a dress shirt's cuff usually ends about 2 cm lower")
        elif kind != "shirt" and past > CUFF_PAST_MM:
            out.append("the sleeve runs onto the hand; a long sleeve without a cuff usually ends at the wrist")
    return out
