"""The pattern gate's rows read on the flat pattern (pattern_gate.py has the statuses and the record): every piece there
and joined, the pieces the design sheet needs, the tubes closed, seam sides that match, trued seam ends, and the girths
against the body's tape."""
from __future__ import annotations

import json

import numpy as np

from . import cloth_check as cc, pattern, validated

GIRTH_SLACK = 0.005  # a girth is read to about half a per cent (outline polylines, the tape)
# where a sleeve piece's side seams leave its cap: our block, Simon's shirt sleeve, a two-piece sleeve's top and under
UPPER_ARM = (("underarmB", "underarmF"), ("bicepsLeft", "bicepsRight"), ("tsF", "tsB"), ("usF", "usB"))
INNER_ROLES = ("facing", "lining", "pocket", "interfacing", "belt", "placket", "sleeve_placket")  # no part of the tube
ROUND_BANDS = ("neckband", "cuff", "hem_band")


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


def _tube(Bp: dict, to: str) -> list:
    """The shell pieces wrapped on `to` ("torso" | "arm"): not facings, pockets, plackets; not cuffs and other bands."""
    return [n for n, pc in Bp["pieces"].items() if _to(pc).split(".")[0] == to and _role(n, pc) not in INNER_ROLES
            and not cc._made_like(n, pc)]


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


def open_edges(Bp: dict, nm: str, y: float) -> int:
    """How many of piece nm's outline segments crossing the level y are in no seam."""
    cover = cc._seam_of_segments(Bp)
    P = np.asarray(Bp["pieces"][nm]["P"], float)
    n = len(P)
    return sum((P[i, 1] - y) * (P[(i + 1) % n, 1] - y) < 0 and (nm, frozenset((i, (i + 1) % n))) not in cover
               for i in range(n))


def _selftest_open_edges():
    """Known answer: two 0.3 x 0.5 panels sewn along one side leave each its other side open; sewn on both, none."""
    bp = {"pieces": {"front": cc._panel("front", 0.5), "back": cc._panel("back", 0.5)}, "seams": [("front:bl>tl", "back:bl>tl")]}
    assert [open_edges(bp, n, 0.25) for n in ("front", "back")] == [1, 1]
    bp["seams"].append(("front:br>tr", "back:br>tr"))
    assert [open_edges(bp, n, 0.25) for n in ("front", "back")] == [0, 0]


validated.known_answer(_selftest_open_edges)(open_edges)


def closed_row(Bp: dict, design: dict | None = None) -> dict:
    """The seams that make body, sleeves and bands tubes: side edges at the chest and waist, a sleeve's own seam, the
    shoulders, the armholes when there are sleeves, a neckband's own ends. A front may stay open where it has buttons, or is worn open."""
    pcs, bad = Bp["pieces"], []
    cover = cc._seam_of_segments(Bp)
    fast = {n for s in Bp.get("stitches") or [] for side in s for n in _names(side)}
    fast |= {c.get(k) for c in Bp.get("closures") or [] for k in ("over", "under")}
    worn_open = ((design or {}).get("details", {}).get("front_closure") or {}).get("choice") == "open"
    torso, arms = _tube(Bp, "torso"), _tube(Bp, "arm")
    for nm in torso:
        pc = pcs[nm]
        for line in ("chest", "waist"):
            L = (pc.get("lines") or {}).get(line)
            if L is None:
                continue
            k = open_edges(Bp, nm, float(np.mean(np.asarray(L, float)[:, 1])) - 0.002)
            if k > (1 if _role(nm, pc) == "front" and (nm in fast or worn_open) else 0):
                bad.append(f"{nm}: {k} edge(s) open at the {line}")
        arcs = [("shoulder", "hps")] + ([("armhole", "shoulder")] if arms else [])
        for a, b in arcs:
            for m in ("", ".m"):
                if a + m not in pc["names"] or b + m not in pc["names"]:
                    continue
                via = f">armholePitch{m}" if a == "armhole" and f"armholePitch{m}" in pc["names"] else ""
                ix = pattern.arc_indices(pc, f"{a}{m}{via}>{b}{m}")
                if any((nm, frozenset((int(i), int(j)))) not in cover for i, j in zip(ix[:-1], ix[1:])):
                    bad.append(f"{nm}: {a}{m} to {b}{m} is not sewn")
    for nm in arms:
        pr = _upper_arm(pcs[nm])
        if pr is not None:
            P = np.asarray(pcs[nm]["P"], float)
            y0 = float(P[pr, 1].min())
            if open_edges(Bp, nm, y0 - 0.5 * (y0 - float(P[:, 1].min()))):
                bad.append(f"{nm}: open along the arm")
    split = worn_open or any(_role(nm, pcs[nm]) == "front" and nm in fast for nm in torso)
    for nm, pc in pcs.items():  # a band runs all the way round; a cuff buttons, a neck or hem band stops at a split front
        role = _role(nm, pc)
        if role in ROUND_BANDS and nm not in fast and not (split and role != "cuff"):
            like = {n for n, p in pcs.items() if _role(n, p) == role}  # (itself, or the bands it runs on into)
            if not any(nm in _names(a) + _names(b) and set(_names(a)) <= like and set(_names(b)) <= like
                       for a, b in Bp["seams"]):
                bad.append(f"{nm}: its ends are not joined")
    if not torso and not arms:
        return row("closed", "UNMEASURED", "no body or sleeve pieces", "every side, shoulder and sleeve seam there",
                    "only garments with torso or arm pieces are read here (no trousers yet)")
    return row("closed", "FAIL" if bad else "PASS", f"{len(torso)} body, {len(arms)} sleeve pieces, {len(bad)} edges open",
                "every side, shoulder, armhole and sleeve seam there", "; ".join(bad))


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


def grade_girth(ease: float, band, knit: bool) -> tuple[str, str]:
    """(status, why) of a girth's ease (garment / body - 1). FAIL only when the cloth cannot go round: a woven under
    the body; a knit under it by more than its declared fit takes up in stretch (a fitted tee -5 %, a regular one 0).
    Off the fit's band but round the body: WARN."""
    floor = min(0.0, float(band[0])) if knit and band else 0.0
    if ease < floor - GIRTH_SLACK:
        return "FAIL", f"smaller than the body allows ({'knit' if knit else 'woven'}: at least {100 * floor:+.0f} %)"
    if band and not band[0] - GIRTH_SLACK <= ease <= band[1] + GIRTH_SLACK:
        return "WARN", "goes round the body, but off the declared fit's band"
    return "PASS", "" if band else "no fit band for this girth: only checked against the body"


def _selftest_grade_girth():
    """Known answers: +10 % passes a regular tee's 4..16; -3 % fails a woven and a regular knit, passes a fitted one."""
    g = lambda *a: grade_girth(*a)[0]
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
        short = [n for n in (v or {}).get("partial") or [] if not cc._made_like(n, Bp["pieces"][n])]
        if v is None or short:
            if _tube(Bp, "torso") and reg != "chest" and v is None:
                out.append(row(f"girth_{reg}", "INFO", None, None, "the garment ends before this girth"))
            elif _tube(Bp, "torso") and reg in ("hips", "seat"):
                out.append(row(f"girth_{reg}", "INFO", {k: float(x) for k, x in v["pieces_mm"].items()}, None, "the hem crosses this girth"))
            else:
                out.append(row(f"girth_{reg}", "UNMEASURED", v and {k: float(x) for k, x in v["pieces_mm"].items()}, say(reg),
                                "not every body piece reaches this girth on the flat pattern, so it was not summed"))
            continue
        st, why = grade_girth(v["ease"], bands.get(reg), knit)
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
        st, why = grade_girth(ease, (lo, float("inf")), knit)
        out.append(row(f"girth_upper_arm.{s}", st, {"garment_mm": round(w, 1), "body_mm": round(mm["biceps"], 1),
                                                     "ease_pct": round(100 * float(ease), 1)}, f"at least {100 * lo:+.0f} %", why))
    return out


def flat_rows(Bp: dict, body, kind: str = "", design: dict | None = None, knit: bool = False, g: dict | None = None) -> list:
    """Every row read on the flat pattern. A piece the seams name but the pattern lacks leaves the rest UNMEASURED."""
    g = g or {}
    rows = [complete_row(Bp)] + detail_rows(Bp, design, g.get("drop") or ())
    if any(n not in Bp["pieces"] for s in Bp["seams"] for side in s for n in _names(side)):
        return rows + [row(i, "UNMEASURED", None, None, "a seam names a missing piece (row complete)")
                       for i in ("closed", "seams", "truing", "girths")]
    return rows + [closed_row(Bp, design), seam_row(Bp, kind, g.get("seam_ease")),
                   truing_row(Bp, g.get("truing_corners"))] + girth_rows(Bp, body, design, knit)
