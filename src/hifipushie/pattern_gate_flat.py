"""The pattern gate's rows read on the flat pattern (pattern_gate.py has the statuses and the record): every piece there
and joined, the pieces the design sheet needs, the tubes closed, seam sides that match, trued seam ends, and the girths
against the body's tape (the lengths: pattern_gate_lengths.py)."""
from __future__ import annotations

import json

import numpy as np

from . import cloth_check as cc, pattern, validated

GIRTH_SLACK = 0.005  # a girth is read to about half a per cent (outline polylines, the tape)
# where a sleeve piece's side seams leave its cap: our block, Simon's shirt sleeve, a two-piece sleeve's top and under
UPPER_ARM = (("underarmB", "underarmF"), ("bicepsLeft", "bicepsRight"), ("tsF", "tsB"), ("usF", "usB"))
INNER_ROLES = ("facing", "lining", "pocket", "interfacing", "belt", "placket", "sleeve_placket")  # no part of the tube
ROUND_BANDS = ("neckband", "cuff", "hem_band")
HALVES = ("hood", "collar_stand", "collar_fall", "neckband")  # cut in two halves, they join at the centre back
FREE_MIN = 0.010  # m: an unsewn bit of outline shorter than this is a slit's tip or a notch, not an edge
FREE_CORNER_DEG = 35.0  # an unsewn edge that turns more than this at a point is two edges
OVER = 0.10  # a girth this much past its fit's band is another size or another body, not a looser fit
ARM_MAX = 1.0  # (no kind states a sleeve's band; the widest dropped-shoulder sleeve drafted here is +39 %)


def row(id_: str, status: str, ours, target, why: str = "", **kw) -> dict:
    return {"id": id_, "status": status, "ours": ours, "target": target, "why": why, **kw}


def _edges(side) -> list:
    return [side] if isinstance(side, str) else list(side)


def _names(side) -> list:
    return [e.split(":", 1)[0] for e in _edges(side)]


def _to(pc: dict) -> str:
    return (pc.get("wrap") or {}).get("to", "torso")


def _role(nm: str, pc: dict) -> str:
    from .garment_design import role_of
    return role_of(nm, pc)


def _band(nm: str, pc: dict) -> bool:
    """A collar, cuff or other band by its role. (cloth_check._made_like also takes any piece with a fold or roll line,
    which a shirt's front has: its fronts would go unread.)"""
    r = _role(nm, pc).lower()
    return any(m in r or m in nm.lower() for m in cc.MADE_ROLES)


def _tube(Bp: dict, to: str) -> list:
    """The shell pieces wrapped on `to` ("torso" | "arm"): not facings, pockets, plackets; not cuffs and other bands."""
    return [n for n, pc in Bp["pieces"].items() if _to(pc).split(".")[0] == to and _role(n, pc) not in INNER_ROLES
            and not _band(n, pc)]


def complete_row(Bp: dict) -> dict:
    """Every piece a seam names exists, every piece is joined to the rest (one garment, not two), sleeves and legs come
    in pairs."""
    pcs, bad = Bp["pieces"], []
    for s in Bp["seams"]:
        gone = sorted({n for side in s for n in _names(side)} - set(pcs))
        if gone:
            bad.append(f"seam {s[0]} || {s[1]} names a piece that is not there: {', '.join(gone)}")
    group = {n: n for n in pcs}

    def root(n):
        while group[n] != n:
            n = group[n]
        return n
    for a, b in list(Bp["seams"]) + list(Bp.get("stitches") or []):
        ns = [n for n in _names(a) + _names(b) if n in pcs]
        for n in ns[1:]:
            group[root(n)] = root(ns[0])
    parts: dict = {}
    for n in pcs:
        parts.setdefault(root(n), []).append(n)
    if len(parts) > 1:
        bad.append("not joined to each other by any seam: " + " | ".join(", ".join(v) for v in parts.values()))
    for limb in ("arm", "leg"):
        n = [sum(_to(pc) == f"{limb}.{s}" for pc in pcs.values()) for s in "LR"]
        if n[0] != n[1]:
            bad.append(f"{n[0]} pieces on the left {limb}, {n[1]} on the right")
    return row("complete", "FAIL" if bad else "PASS", f"{len(pcs)} pieces, {len(Bp['seams'])} seams, {len(parts)} joined "
                "group(s)", "every piece there and joined into one garment, limbs in pairs", "; ".join(bad))


def _choices(detail: str) -> list:
    from .garment_design import kb
    return [c for c in (kb()["details"].get(detail) or {}).values() if isinstance(c, dict)]


def detail_rows(Bp: dict, design: dict | None, dropped=()) -> list:
    """The pieces and seams the design sheet's choices need (garment_kb "evidence"): a rib neckband that is chosen must
    be there. design: garment_design.resolve's result. dropped: the garment's own "drop" list, said and not failed."""
    if design is None:
        return [row("details", "UNMEASURED", "no design sheet", "the pieces its choices need",
                     "without a sheet nothing says which pieces this garment must have")]
    pcs = Bp["pieces"]
    allp = dict(pcs, **((Bp.get("fused") or {}).get("pieces") or {}))
    have = {_role(n, pc) for n, pc in allp.items()}
    joined = [({_role(n, pcs[n]) for n in _names(a) if n in pcs}, {_role(n, pcs[n]) for n in _names(b) if n in pcs})
              for a, b in Bp["seams"]]
    drop_roles = {_role(str(d), None) for d in dropped}
    bad, let, unread, n_ok = [], [], set(), 0
    for d, info in design["details"].items():
        for ev in info["kb"].get("evidence") or []:
            what = next(iter(ev))
            v = ev[what]
            if what == "piece":
                ok, say = v in have, f"no {v} piece"
            elif what == "no_piece":
                ok, say = v not in have, f"there is a {v} piece"
            elif what == "seam":
                ok = any((v[0] in a and v[1] in b) or (v[1] in a and v[0] in b) for a, b in joined)
                say = f"no seam joins {v[0]} to {v[1]}"
            else:
                unread.add(what)
                continue
            if ok:
                n_ok += 1
            else:
                gone = {v} if isinstance(v, str) else set(v)
                (let if what != "no_piece" and gone & drop_roles else bad).append(f"{d} {info['choice']!r}: {say}")
        if info["choice"] == "none":  # (chosen away, and drafted all the same: Simon's shirt keeps its collar and stand)
            others = {ev["piece"] for c in _choices(d) for ev in c.get("evidence") or [] if "piece" in ev}
            still = sorted((others - set(INNER_ROLES)) & {_role(n, pc) for n, pc in pcs.items()})
            if still:
                bad.append(f"{d} 'none': the pattern still has {', '.join(still)} (garment key \"drop\")")
        if d == "cuff" and info["choice"] != "none" and not any(_to(p).startswith("arm.") for p in pcs.values()):
            bad.append(f"cuff {info['choice']!r}: there is no sleeve")
    out = [row("details", "FAIL" if bad else "WARN" if let else "PASS", f"{n_ok} needed pieces / seams found, "
                f"{len(bad)} missing", "what each choice in the design sheet needs",
                "; ".join(bad + [f"{x} (in the garment's drop list)" for x in let]))]
    if unread:
        out.append(row("details_not_read", "INFO", sorted(unread), None, "the sheet's other evidence (folds, laps, "
                        "interfacing, dimensions) is not checked here: look at the pieces"))
    return out


def _facing(P: np.ndarray, ix) -> np.ndarray:
    """Unit outward normal of the outline run ix (its end-to-end chord): (0, -1) is an edge facing down, a hem."""
    ccw = 0.5 * float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])) > 0
    d = P[ix[-1]] - P[ix[0]]
    n = np.array([d[1], -d[0]]) * (1.0 if ccw else -1.0)
    return n / max(float(np.linalg.norm(n)), 1e-12)


def free_runs(Bp: dict, nm: str, corner: float = FREE_CORNER_DEG) -> list:
    """The parts of piece nm's outline in no seam, cut where they turn more than `corner` degrees: [[outline indices
    in order]], each at least FREE_MIN long."""
    cover = cc._seam_of_segments(Bp)
    P = np.asarray(Bp["pieces"][nm]["P"], float)
    n = len(P)
    free = [(nm, frozenset((i, (i + 1) % n))) not in cover for i in range(n)]
    start = next((i for i in range(n) if not free[i - 1]), 0)  # (a wholly free outline starts anywhere)
    runs, run = [], []
    for k in range(n):
        i = (start + k) % n
        if not free[i]:
            run = []
            continue
        if run and float(np.dot(-cc._dir_at(P, i, -1, 0.01), cc._dir_at(P, i, 1, 0.01))) < np.cos(np.radians(min(corner, 180.0))):
            run = []  # (a corner: a front's edge and its hem are two edges)
        if not run:
            run = [i]
            runs.append(run)
        run.append((i + 1) % n)
    return [r for r in runs if float(np.linalg.norm(np.diff(P[r], axis=0), axis=1).sum()) >= FREE_MIN]


def _selftest_free_runs():
    """Known answer: two 0.3 x 0.5 panels sewn along one side leave each three edges, one of them facing sideways;
    sewn on both sides, the top and the hem."""
    bp = {"pieces": {"front": cc._panel("front", 0.5), "back": cc._panel("back", 0.5)}, "seams": [("front:bl>tl", "back:bl>tl")]}
    side = lambda n: sum(abs(_facing(bp["pieces"][n]["P"], r)[0]) > 0.9 for r in free_runs(bp, n))
    assert [(len(free_runs(bp, n)), side(n)) for n in ("front", "back")] == [(3, 1), (3, 1)]
    bp["seams"].append(("front:br>tr", "back:br>tr"))
    assert [(len(free_runs(bp, n)), side(n)) for n in ("front", "back")] == [(2, 0), (2, 0)]


validated.known_answer(_selftest_free_runs)(free_runs)


def _finished(pc: dict, ix: list, opens: bool, sleeveless: bool, bare_neck: bool) -> bool:
    """Whether a free outline run is an edge a garment ends in: a hem (it faces down), a neckline with no collar,
    band or hood to go on it, a front's own opening (opens: this piece buttons or is worn open), a sleeveless armhole. Anything else (but a `_vent`) is a seam
    nobody sewed: of two edges meant for each other one always faces sideways or up."""
    P = np.asarray(pc["P"], float)
    Q, n = P[ix], _facing(P, ix)
    if n[1] < -0.7:
        return True
    at = {k: P[i] for k, i in pc["names"].items() if not k.startswith("_")}
    on = {k for k, i in pc["names"].items() if i in ix}
    base = lambda k: k.split(".")[0]
    mid = [at[k] for k in on if base(k) in ("cfNeck", "cbNeck")]
    neck = [abs(at[k][0]) for k in at if base(k) in ("hps", "neck")]
    if bare_neck and mid and neck and Q[:, 1].min() > min(m[1] for m in mid) - 0.005 and abs(Q[:, 0]).max() < max(neck) + 0.006:
        return True
    if opens:
        far = 1.0 if P[:, 0].max() > -P[:, 0].min() else -1.0
        if (far * Q[:, 0]).min() < (far * P[:, 0]).min() + 0.02 and (far * Q[:, 0]).mean() < 0.5 * (far * P[:, 0]).max():
            return True
    arm = [at[k][1] for k in at if k.startswith("armhole")]
    return bool(sleeveless and arm and any(k.startswith("armhole") for k in on) and abs(n[0]) > 0.7
                and Q[:, 1].min() > min(arm) - 0.01)


def _vent(pc: dict, ix: list) -> bool:
    """A free stretch of outline (its corners included) that runs from a point the draft calls a vent to the hem."""
    ends = [[k.lower() for k, i in pc["names"].items() if i == e] for e in (ix[0], ix[-1])]
    return all(any("vent" in k or "hem" in k or "wrist" in k for k in e) for e in ends) and any("vent" in k for e in ends for k in e)


def _lapped(Bp: dict, held_only: bool = True) -> dict:
    """{piece: outline indices} of the slit edges a closure of kind "lap" lays over each other: only where the slit opens
    into the seam of a band that is itself fastened (its button holds the slit; nothing else would).
    held_only=False: every such slit, held or not."""
    pcs, out = Bp["pieces"], {}
    bands = {c["over"] for c in Bp.get("closures") or [] if c.get("kind") != "lap" and c.get("over") == c.get("under")
             and any(c.get("closed") or [])}
    ends = lambda sd: {(nm, int(i)) for _, nm, ix, _ in cc._side(pcs, sd) for i in ix}
    held = set()
    for a, b in Bp["seams"]:
        for sd, other in ((a, b), (b, a)):
            if set(_names(other)) & bands:
                held |= ends(sd)
    for c in Bp.get("closures") or []:
        edges = [ends(sd) for sd in c.get("seam") or []] if c.get("kind") == "lap" else []
        if len(edges) == 2 and (not held_only or all(e & held for e in edges)):
            for nm, i in edges[0] | edges[1]:
                out.setdefault(nm, set()).add(i)
    return out


def closed_row(Bp: dict, design: dict | None = None) -> dict:
    """Every seam that should be there: no body or sleeve piece has an edge left over that is not a finished one
    (`_finished`) or a slit lapped by the band below it (`_lapped`), and every band's ends are joined."""
    pcs, bad, lapped, slit = Bp["pieces"], [], _lapped(Bp), _lapped(Bp, held_only=False)
    # (a fastening joins like to like, front to front, a cuff to itself; a pocket stitched on a front closes nothing)
    fast = {n for s in Bp.get("stitches") or [] for side in s for n in _names(side)
            if len({_role(m, pcs.get(m)) for sd in s for m in _names(sd)}) == 1}
    fast |= {c.get(k) for c in Bp.get("closures") or [] for k in ("over", "under")}
    worn_open = ((design or {}).get("details", {}).get("front_closure") or {}).get("choice") == "open"
    torso, arms = _tube(Bp, "torso"), _tube(Bp, "arm")
    front = lambda nm: _role(nm, pcs[nm]) == "front"
    bare_neck = not any(_role(n, pc) in HALVES for n, pc in pcs.items())
    for nm in torso + arms:
        pc = pcs[nm]
        vents = {i for r in free_runs(Bp, nm, 360.0) if _vent(pc, r) for i in r}
        for ix in free_runs(Bp, nm):
            if not set(ix) <= vents and not set(ix) <= lapped.get(nm, set()) and not _finished(pc, ix, front(nm) and (nm in fast or worn_open), not arms, bare_neck):
                mm = 1000 * float(np.linalg.norm(np.diff(np.asarray(pc["P"], float)[ix], axis=0), axis=1).sum())
                bad.append(f"{nm}: {cc._pname(pc, ix[0])} to {cc._pname(pc, ix[-1])} ({mm:.0f} mm) is not sewn"
                           + (", and no fastened band holds this slit's edges over each other" if set(ix) & slit.get(nm, set()) else ""))
    folded = {f.get("piece") for f in Bp.get("folds") or [] if f.get("line") == "fold" and float(f.get("angle", 180)) >= 359}
    split = worn_open or any(front(nm) and nm in fast for nm in torso)
    for nm, pc in pcs.items():  # a band runs all the way round; a cuff buttons, a neck or hem band stops at a split front
        role = _role(nm, pc)
        if role in ROUND_BANDS and nm not in fast and not (split and role != "cuff"):
            like = {n for n, p in pcs.items() if _role(n, p) == role}  # (itself, or the bands it runs on into)
            if not any(nm in _names(a) + _names(b) and set(_names(a)) <= like and set(_names(b)) <= like
                       for a, b in Bp["seams"]):
                bad.append(f"{nm}: its ends are not joined")
        if role in ROUND_BANDS and nm not in fast and nm in folded and free_runs(Bp, nm):
            bad.append(f"{nm}: folded in half, and one of its long edges is not sewn")
        mate = f"{nm[:-2]}.R" if nm.endswith(".L") and role in HALVES else None
        if mate in pcs and not any({nm, mate} == set(_names(a) + _names(b)) for a, b in Bp["seams"]):
            bad.append(f"{nm}: not sewn to {mate}")
    want = "every edge sewn but hems, the neckline, a front's opening, sleeveless armholes, vents and a slit its cuff laps"
    if not torso and not arms or _tube(Bp, "leg"):
        return row("closed", "UNMEASURED", "; ".join(bad) or None, want,
                    "only torso and arm pieces are read here (no trousers yet)")
    return row("closed", "FAIL" if bad else "PASS", f"{len(torso)} body, {len(arms)} sleeve pieces, {len(bad)} edges open",
                want, "; ".join(bad))


def seam_row(Bp: dict, kind: str = "", ease_bands: dict | None = None) -> dict:
    """cloth_check.seams, each seam on the ease the draft declared for it (seam_notes), a sleeve cap on its kind's rule
    (garment_kb cap_ease, which the declared cap ease is drawn from), the rest on cloth_check's bands."""
    from . import garment_design
    cap = ((garment_design.kb()["kinds"].get(kind) or {}) if kind else {}).get("cap_ease")
    notes, bad, off, detail = Bp.get("seam_notes") or {}, [], 0, []
    rows = cc.seams(Bp, kind, ease_bands)
    for r in rows:
        n = notes.get(json.dumps([r["a"], r["b"]]))
        lo, hi = r["band"]
        if r["kind"] != "declared":  # (the garment's own seam_ease wins)
            if cap and (r["kind"].startswith("cap") or n and str(n.get("why", "")).startswith("sleeve cap ease")):
                lo, hi = cap
            elif n:  # (one written from 0 up is a size, whichever side carries it: Simon's cuff, longer than its hem)
                lo, hi = n["ease"]
                lo = -hi if lo >= 0 and r["ease"] < 0 else lo
        ok = lo - 1e-6 <= r["ease"] <= hi + 1e-6
        line = (f"{r['a']} || {r['b']}: {r['len_a_mm']:.1f} vs {r['len_b_mm']:.1f} mm, ease {100 * r['ease']:+.1f} % "
                f"(allowed {100 * lo:+.1f}..{100 * hi:+.1f})")
        if r["notches_off"]:
            line += "; notches apart: " + ", ".join(f"{a} / {b} {d} mm" for a, b, d in r["notches_off"])
        detail.append(line)
        if not ok or r["notches_off"]:
            bad.append(line)
            off += 1
    if not rows:
        return row("seams", "FAIL", "0 seams", "sewn sides that match", "the pattern has no seam")
    return row("seams", "FAIL" if bad else "PASS", f"{len(rows)} seams, {off} that do not match",
                f"each pair within its allowed ease, notches within {cc.NOTCH_MM:.0f} mm", "; ".join(bad), detail=detail)


def truing_row(Bp: dict, corners=()) -> dict:
    jn = cc.junctions(Bp, corners=tuple(corners or ()))
    made = {n for n, pc in Bp["pieces"].items() if cc._made_like(n, pc)}
    bad = [r for r in jn if not r["ok"] and not any(x.split(":", 1)[0] in made for x in r["at"].split(" | "))]
    why = "; ".join(f"{r['at']}: {r['deg_a']} + {r['deg_b']} deg, turns {r['turn_deg']}" for r in bad[:12])
    if bad:
        why += '. Garment key "auto_true": true trues them; "truing_corners" names a corner meant as one'
    return row("truing", "FAIL" if bad else "PASS", f"{len(jn)} seam ends, {len(bad)} with a corner",
                f"the edge runs on across a seam within {cc.TRUE_DEG:.0f} deg", why)


def _upper_arm(pc: dict):
    return next(([pc["names"][a], pc["names"][b]] for a, b in UPPER_ARM if a in pc["names"] and b in pc["names"]), None)


def grade_girth(ease: float, band, knit: bool, most: float) -> tuple[str, str]:
    """(status, why) of a girth's ease (garment / body - 1). FAIL when the cloth cannot go round (a woven under the
    body; a knit under it by more than its declared fit takes up in stretch: a fitted tee -5 %, a regular one 0), and
    past `most` (girth_most): drafted at another scale or for another body. Off the fit's band between those: WARN."""
    floor = min(0.0, float(band[0])) if knit and band else 0.0
    if ease < floor - GIRTH_SLACK:
        return "FAIL", f"smaller than the body allows ({'knit' if knit else 'woven'}: at least {100 * floor:+.0f} %)"
    if ease > most + GIRTH_SLACK:
        return "FAIL", f"too big to be this fit on this body (at most {100 * most:+.0f} %): another scale or another body's tape?"
    if band and not band[0] - GIRTH_SLACK <= ease <= band[1] + GIRTH_SLACK:
        return "WARN", "goes round the body, but off the declared fit's band"
    return "PASS", "" if band else "no fit band for this girth: only checked against the body"


def girth_most(reg: str, band) -> float:
    """The most ease a girth may have: OVER past its fit's band, or past the widest band any kind has for it."""
    if band:
        return float(band[1]) + OVER
    from .garment_design import kb
    his = [f[reg][1] for k in kb()["kinds"].values() if isinstance(k, dict) for f in (k.get("fit") or {}).values() if reg in f]
    return float(max(his)) + OVER


def _selftest_grade_girth():
    """Known answers: +10 % passes a regular tee's 4..16, +32 % (the tape x 1.2) fails it; -3 % fails a woven and a
    regular knit, passes a fitted one."""
    g = lambda e, band, knit: grade_girth(e, band, knit, girth_most("chest", band))[0]
    assert g(0.20, (0.04, 0.16), True) == "WARN" and g(0.32, (0.04, 0.16), True) == g(1.2, None, False) == "FAIL"
    assert g(0.10, (0.04, 0.16), True) == "PASS" and g(0.01, (0.04, 0.16), True) == "WARN"
    assert g(-0.03, (0.04, 0.16), True) == g(-0.03, None, False) == g(-0.03, (-0.05, 0.06), False) == "FAIL"
    assert g(-0.03, (-0.05, 0.06), True) == "PASS" and g(-0.07, (-0.05, 0.06), True) == "FAIL"


validated.known_answer(_selftest_grade_girth)(grade_girth)


def girth_rows(Bp: dict, body, design: dict | None, knit: bool) -> list:
    """The flat pattern round the body at chest, waist, hips, seat (cloth.sizing) and each upper arm, against the tape."""
    from . import cloth
    bands = (design or {}).get("fit_bands") or {}
    mm = body.m["mm"]
    say = lambda reg: (f"{100 * bands[reg][0]:+.0f}..{100 * bands[reg][1]:+.0f} % ({design['fit']} {design['kind']})"
                       if bands.get(reg) else "no smaller than the body")
    out = []
    rows = cloth.sizing({"pieces": Bp, "body": body})["rows"]
    need = {"chest", "waist", "hips", "seat"} & (set(bands) | {"chest", "waist", "hips"})
    for reg in ("chest", "waist", "hips", "seat"):
        if reg not in need:
            continue
        v = rows.get(reg)
        # (a hem band or a waistband never reaches the chest: only body pieces that stop short leave a girth unread)
        short = [n for n in (v or {}).get("partial") or [] if not _band(n, Bp["pieces"][n])]
        if v is None or short:
            if _tube(Bp, "torso") and reg != "chest" and v is None:
                out.append(row(f"girth_{reg}", "INFO", None, None, "the garment ends before this girth"))
            elif _tube(Bp, "torso") and reg in ("hips", "seat"):
                out.append(row(f"girth_{reg}", "INFO", {k: float(x) for k, x in v["pieces_mm"].items()}, None, "the hem crosses this girth"))
            else:
                out.append(row(f"girth_{reg}", "UNMEASURED", v and {k: float(x) for k, x in v["pieces_mm"].items()}, say(reg),
                                "not every body piece reaches this girth on the flat pattern, so it was not summed"))
            continue
        st, why = grade_girth(v["ease"], bands.get(reg), knit, girth_most(reg, bands.get(reg)))
        out.append(row(f"girth_{reg}", st, {"garment_mm": float(v["garment_mm"]), "body_mm": float(v["body_mm"]),
                                             "ease_pct": round(100 * float(v["ease"]), 1)}, say(reg), why))
    for s in "LR":
        arm = [n for n in _tube(Bp, "arm") if _to(Bp["pieces"][n]) == f"arm.{s}"]
        if not arm:
            continue
        pr = {n: _upper_arm(Bp["pieces"][n]) for n in arm}
        if not mm.get("biceps") or any(v is None for v in pr.values()):
            out.append(row(f"girth_upper_arm.{s}", "UNMEASURED", None, "no smaller than the arm",
                            f"no underarm points this check knows on {', '.join(n for n in arm if pr[n] is None)}"))
            continue
        w = 1000 * sum(float(np.linalg.norm(np.subtract(*np.asarray(Bp["pieces"][n]["P"], float)[pr[n]]))) for n in arm)
        ease = w / mm["biceps"] - 1
        # (the kinds' fits state no arm band: a knit fit that is cut smaller than the chest may be as much so here)
        lo = min(0.0, float(bands["chest"][0])) if knit and bands.get("chest") else 0.0
        st, why = grade_girth(ease, (lo, ARM_MAX), knit, ARM_MAX)
        out.append(row(f"girth_upper_arm.{s}", st, {"garment_mm": round(w, 1), "body_mm": round(mm["biceps"], 1),
                                                     "ease_pct": round(100 * float(ease), 1)}, f"{100 * lo:+.0f}..{100 * ARM_MAX:+.0f} %", why))
    return out


def flat_rows(Bp: dict, body, kind: str = "", design: dict | None = None, knit: bool = False, g: dict | None = None,
              readings: dict | None = None) -> list:
    """Every row read on the flat pattern. g: the garment (its "design" is the sheet as written, with its targets);
    readings: the reference's {item: reading} (pattern_gate's refs). A piece the seams name but the pattern lacks leaves the rest UNMEASURED."""
    from .pattern_gate_lengths import length_rows, target_rows
    g = g or {}
    sheet = g.get("design")
    rows = [complete_row(Bp)] + detail_rows(Bp, design, g.get("drop") or ())
    if any(n not in Bp["pieces"] for s in Bp["seams"] for side in s for n in _names(side)):
        return rows + [row(i, "UNMEASURED", None, None, "a seam names a missing piece (row complete)")
                       for i in ("closed", "seams", "truing", "girths", "lengths")]
    return rows + [closed_row(Bp, design), seam_row(Bp, kind, g.get("seam_ease")),
                   truing_row(Bp, g.get("truing_corners"))] + girth_rows(Bp, body, design, knit) \
        + length_rows(Bp, body, sheet, readings) + target_rows(Bp, body, sheet)
