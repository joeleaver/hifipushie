"""The pattern gate's rows read on the FITTED START (pattern_gate.py has the statuses and the record): what the solver
would be handed. Sewn throughout, clear of the body, not crushed on itself, not tangled, not stretched past what the
solver can start from."""
from __future__ import annotations

import json

import numpy as np

from .pattern_gate_flat import row

# CRUSHED CLOTH IS GRADED BY DISTANCE. start_self_check lists same-sheet cloth nearer than the 1 mm contact gap, read here
# after the solver's own first step (cloth_zozo.part_stitches parts coincident seam ends). It predicts trouble and
# doesn't prove it, so nearer than anything known to run = FAIL and from there to the gap = WARN. DRAPED cloth: shirt s7
# failed at frame 0 with 0.22 mm on its back; three fine settles ran with 0.3-0.8 mm, October's shirt with 0.56. MADE
# pieces (cuffs, stands: stiff, resting as they start): October's shirt ran all 144 frames with its stand at 0.042 mm.
CRUSH_RAN_MM = 0.3
CRUSH_RAN_MADE_MM = 0.04
LAP_SWAPPED_MM = -0.1  # the over piece this far inside the under one is the wrong way round (pattern_form.lap_gaps' "ok")
# Cloth passing through cloth: where two edges are sewn together the closed seam may cross (the M0 tee ran with 2 such
# spots at its sleeves' underarm seams); anywhere else it is tangled (cloth_workflow.sewn_crossings: jeans hems folded
# through themselves, the sim crawled to its time limit). "At a seam" = within this of a sewn vertex, on the flat piece.
AT_SEAM = 0.03
CAPPED_RAN = 28  # faces stretched to twice their length: starts with 26-28 ran, one with 31 failed (start_strain_check)


SEAM_OPEN_MM = 10.0  # a fit ends with its seams shut (the M0 tee 0.0 mm; the worst fit on record, a jacket's covered
# collar, 4.6: pattern_form); a side sewn back to front or a sleeve off its armhole stands centimetres open


def band_row(nm: str, b: dict) -> dict:
    """Whether a stiff band closed round a limb starts as a band (settle_band.place's report on it)."""
    from . import settle_band as sb
    ok, why = b["built"] and sb.smooth(b), b.get("why", "")
    return row(f"start_band_{nm}", "PASS" if ok else "FAIL", {k: v for k, v in b.items() if k != "why"},
               f"a smooth band at its pattern's lengths: folds under {sb.FOLD_DEG:.0f} deg (p95), edges within {sb.LENGTH_PCT:.0f} %",
               "" if ok else "a stiff piece rests as it starts, so it would stay crumpled: " + (why or "it came out folded or stretched")
               + (". Give it more room round (a shirt cuff: pattern.options.cuffEase)" if "to go round" in why else
                  ". Make it less tall or a little roomier (a shirt cuff: pattern.options.cuffLength, cuffEase)" if "of height" in why else ""))


def start_rows(res: dict, g: dict, lifts: bool = False) -> list:
    """The fitted start as a job would hand it to ZOZO (settle_start.start, the settle's own step: off the body, crushed
    cloth opened, laps in order), then cloth_job.preflight's reads. lifts: the job gives over-stretched vertices a local
    limit (in.npz releaseIdx, as M0's settle did)."""
    from . import cloth, cloth_job, cloth_workflow, cloth_zozo, folds, settle_start
    M, Bp, body = res["mesh"], res["pieces"], res["body"]
    F, piece, names = np.asarray(M["F"], np.int64), np.asarray(M["piece"]), list(M["names"])
    sew = np.asarray(M["sew"], np.int64).reshape(-1, 2)
    out = []
    virt = {i for i, s in enumerate(Bp["seams"])
            if ((Bp.get("seam_notes") or {}).get(json.dumps(s)) or {}).get("virtual")}
    unsewn = [f"{s[0]} || {s[1]}" for i, s in enumerate(Bp["seams"])
              if i not in virt and i not in set(np.asarray(M["sew_seam"]).tolist())]
    gone = sorted(set(Bp["pieces"]) - set(names))
    X = np.asarray(res["A"], float)
    finite = bool(np.isfinite(X).all())
    if finite:
        X, laps, opened = settle_start.start(res, g)
    gap = 1000 * np.linalg.norm(X[sew[:, 0]] - X[sew[:, 1]], axis=1) if len(sew) else np.zeros(1)
    wide = {}
    for k, d in zip(np.asarray(M["sew_seam"]).tolist(), gap):
        if not d <= SEAM_OPEN_MM:  # (nan too)
            wide[k] = max(wide.get(k, 0.0), float(d))
    apart = [f"{Bp['seams'][k][0]} || {Bp['seams'][k][1]} stands {d:.0f} mm open" for k, d in sorted(wide.items())]
    out.append(row("start_sewn", "FAIL" if unsewn or gone or apart else "PASS",
                    {"seams": len(Bp["seams"]) - len(unsewn), "pieces": len(names), "gap_p95_mm": round(float(np.percentile(gap, 95)), 1),
                     "gap_max_mm": round(float(gap.max()), 1)},
                    f"every piece and seam in the mesh, no seam over {SEAM_OPEN_MM:.0f} mm open",
                    "; ".join([f"no piece {n} in the mesh" for n in gone] + [f"no threads for {u}" for u in unsewn]
                              + apart)))
    if not finite:
        return out + [row("start_finite", "FAIL", "vertices that are not numbers", "a start", "the fit failed")]
    zz = dict(g.get("zozo") or {})
    bV, bT = np.asarray(body.V, float), np.asarray(body.T, np.int64)
    made = cloth.made_pieces(M, cloth.interfacing(Bp, M))
    out.append(row("start_opened", "INFO", {"spots": opened["spots"], "left": opened["left"], "vertices": opened["moved"],
                                            "most_mm": opened["moved_mm"]}, None,
                   "cloth the fit crushed or pushed through cloth was opened before the sim" if opened["spots"] else ""))
    out += [band_row(nm, b) for nm, b in (opened.get("bands") or {}).items()]
    lim = cloth.strain_limit_of(g)
    arrays = dict(X=X, F=F, uv=np.asarray(M["uv"], float), piece=piece, sew=sew,
                  stitch=np.asarray(M["stitch"], np.int64).reshape(-1, 2), bodyV=bV, bodyT=bT)
    if M.get("folds"):
        arrays["fold"] = folds.weights(M)
    pf = cloth_job.preflight(arrays, {"placement": "smooth", "pieces": names, "made": made, "zozo": zz, "strain_limit": lim,
                                      "declared": cloth.declared_pieces(Bp, names)})
    near = pf["body_pairs"] + pf["collider_vertex_pairs"]
    out.append(row("start_body", "FAIL" if near else "PASS",
                    {"nearest_mm": round(min(pf["body_mm"], pf["collider_vertex_mm"], 1e3), 2), "too_near": near},
                    "2 mm off the body", "the solver stops at frame 0 on cloth inside its body offset" if near else ""))
    for nm, lap in laps.items():
        bad = lap["crossing"] or (lap["after_mm"] is not None and lap["after_mm"] < LAP_SWAPPED_MM)
        out.append(row(f"start_lap_{nm}", "FAIL" if bad else "PASS", {"least_gap_mm": lap["after_mm"], "crossing": lap["crossing"]},
                       "the over piece outside the under one", "the lap starts through itself or the wrong way round" if bad else ""))
    # cloth against itself, as the solver has it once its coincident seam ends are parted
    is_made = np.isin(piece, [names.index(n) for n in made])
    Xp, _, _ = cloth_zozo.part_stitches(X, F, np.r_[sew, arrays["stitch"]], is_made,
                                          gap=float(zz.get("stitch_gap", 0.002)), fixed=np.zeros(len(X), bool))
    pr = cloth_job.start_self_check(dict(arrays, X=Xp))["pairs"]
    where = sorted({names[piece[v]] for _, v, *_ in pr})
    near_ = {m: min((float(p[0]) for p in pr if bool(is_made[p[1]]) == m), default=None) for m in (False, True)}
    crushed = [f"{w} {near_[m]:.3f} mm" for m, w, least in ((False, "draped", CRUSH_RAN_MM), (True, "made", CRUSH_RAN_MADE_MM))
               if near_[m] is not None and near_[m] < least]
    out.append(row("start_crushed", "PASS" if not pr else "FAIL" if crushed else "WARN",
                    {"pairs": len(pr), "draped_mm": near_[False] and round(near_[False], 3),
                     "made_mm": near_[True] and round(near_[True], 3), "pieces": where},
                    f"none under 1 mm; draped cloth under {CRUSH_RAN_MM} mm or a made piece under {CRUSH_RAN_MADE_MM} mm fails",
                    "" if not pr else "nearer than any start known to run: " + ", ".join(crushed) if crushed
                    else "inside the contact gap: a sign of trouble, not proof (such starts have run)"))
    E, T = cloth._crossing_hits(X, {**M, "F": F, "sew": sew, "stitch": arrays["stitch"]})
    tangled, at_seam = _tangles(E, T, arrays, piece, names)
    pairs = sorted(set(tangled))
    folded = set(cloth_workflow.sewn_crossings(pairs, dict(M, sew=[], stitch=[])))  # (a pressed fold lies on itself)
    tangled = [p for p in tangled if p not in folded]
    out.append(row("start_crossing", "FAIL" if tangled else "WARN" if at_seam else "PASS",
                    {"tangled": len(tangled), "at_seams": at_seam, "pieces": [" x ".join(p) for p in sorted(set(tangled))]},
                    "no cloth through cloth",
                    "cloth passes through cloth away from any seam" if tangled else
                    "only where edges are sewn together: the M0 tee ran with 2" if at_seam else ""))
    exempt, E, T = settle_start.unsure(M, X, g, made)
    out.append(row("start_unsure", "FAIL" if len(E) else "PASS",
                    {"pairs": len(E), "crossing": exempt, "pieces": sorted({names[piece[v]] for v in np.r_[E.ravel(), T.ravel()]})},
                    "no edge within 0.1 um of piercing a triangle",
                    "the solver's two scans of the start can read such a pair differently, and it then stops at frame 0" if len(E) else ""))
    st = pf["strain"]
    capped, over = int(st.get("capped", 0)), 100 * float(st.get("over_frac", 0.0))
    ours = {"over_limit_pct": round(over, 1), "limit_pct": round(100 * lim), "doubled": capped,
            "worst": [f"{p} x{s:.2f}" for s, _, p in st.get("worst", [])[:3]]}
    if capped > CAPPED_RAN:
        s_, why = "FAIL", f"{capped} faces at twice their length or more; no start with over {CAPPED_RAN} is known to run"
    elif st["ok"]:
        s_, why = "PASS", ""
    elif lifts:
        s_, why = "WARN", "runs only because the job lifts these vertices (releaseIdx): the caller says it does"
    else:
        s_, why = "FAIL", ("as the solver runs by default this start fails at frame 0. If your job gives these vertices a "
                           "local limit (releaseIdx), say so: pattern_gate(..., lifts=True)")
    out.append(row("start_stretch", s_, ours, "at most 3 % of the faces past the cloth's stretch limit", why))
    if res.get("form_under") is not None or res.get("under") is not None:
        out.append(row("over_garment", "UNMEASURED", None, "room for the garment under it, no cloth through it",
                        "this garment is worn over another; ease over it and cloth through it are not measured here"))
    return out


def _tangles(E, T, arrays: dict, piece, names: list) -> tuple[list, int]:
    """Crossing (edge, triangle) hits split into [(piece, piece)] away from every seam and the count at a seam."""
    from scipy.spatial import cKDTree
    uv, tangled, at_seam = arrays["uv"], [], 0
    sewn = np.unique(np.r_[arrays["sew"].ravel(), arrays["stitch"].ravel()]).astype(int)
    trees = {k: cKDTree(uv[sewn[piece[sewn] == k]]) for k in np.unique(piece[sewn])} if len(sewn) else {}
    near = lambda vs: any(piece[v] in trees and trees[piece[v]].query(uv[v])[0] < AT_SEAM for v in vs)
    for e, t in zip(E, T):
        if near(e) and near(t):
            at_seam += 1
        else:
            tangled.append(tuple(sorted((names[piece[e[0]]], names[piece[t[0]]]))))
    return tangled, at_seam
