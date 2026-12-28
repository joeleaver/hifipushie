"""The pattern gate's length rows, and one row per numeric target the design sheet declares (pattern_gate.py has the
statuses and the record). A hem, a sleeve's end and the shoulder's width can be read on the flat pattern, so they are:
against every value stated for them, the sheet's own (`targets`, else the block's length / the sleeve op's length) and
the reference reading's. Nothing stated, or a stated value that can't be compared, is UNMEASURED.

Frame (as cloth.sizing's): pattern y = 0 is the body's side neck point, hanging straight down. The tape is the body's.
"""
from __future__ import annotations

import numpy as np

from . import cloth_check as cc, design_targets as dt
from .pattern_gate_flat import _role, _to, _tube, row

LEVELS = {"waist": "hpsToWaistBack", "hips": "hpsToHipLineBack", "seat": "hpsToSeatBack", "crotch": "hpsToCrotchBack"}
SAID_TOL = 0.015   # m: a stated length. (A solved draft meets it to 5 mm, but the drafts move some tapes by up to a
# centimetre before they use them: cloth.length_level)
READ_TOL = 0.030   # m: a length read off a picture (the checklist's 15-20 mm) against cloth that is still flat
WIDTH_TOL = 0.030  # m, shoulder to shoulder: the drafts here stand 0-22 mm outside the tape; a dropped one, 100 mm
LENGTHS = ("body_length", "back_length", "sleeve_end", "shoulder_width")


def _dy(Bp: dict, nm: str, body) -> float:
    """What piece nm's own y is off the garment's: a skirt hung from another piece or drawn from a body level."""
    pcs, pc = Bp["pieces"], Bp["pieces"][nm]
    w, dy = pc.get("wrap") or {}, 0.0
    if w.get("align"):
        mine, other, op = w["align"]
        dy = float(pcs[other]["P"][pcs[other]["names"][op]][1] - pc["P"][pc["names"][mine]][1])
    if w.get("level"):
        dy += float(body.at[f"{w['level']}_z"]) - float(w.get("drop", 0.0)) - float(body.at["hps.L"][2])
    return dy


def _hem(Bp: dict, body, side: str) -> float | None:
    """m below the side neck point to the hem at the centre (side: "cf" | "cb") of the body pieces, any hem band left
    out. A draft that stops at the waist names its hem's middle cfWaist / cbWaist."""
    ys = []
    for n in _tube(Bp, "torso"):
        P, nm = np.asarray(Bp["pieces"][n]["P"], float), Bp["pieces"][n]["names"]
        i = nm.get(f"{side}Hem")
        if i is None and f"{side}Waist" in nm and P[nm[f"{side}Waist"], 1] < P[:, 1].min() + 0.01:
            i = nm[f"{side}Waist"]
        if i is not None:
            ys.append(float(P[i, 1]) + _dy(Bp, n, body))
    return -min(ys) if ys else None


def band_height(Bp: dict, role: str) -> float:
    """The finished height of a neckband, cuff or hem band at its middle: half its cut when it is folded. 0: none."""
    for n, pc in Bp["pieces"].items():
        if _role(n, pc) == role:
            P = np.asarray(pc["P"], float)
            folded = any(f.get("piece") == n and f.get("line") == "fold" and float(f.get("angle", 180)) >= 359
                         for f in Bp.get("folds") or [])
            return cc._chord(P[:, ::-1], 0.5 * float(P[:, 0].min() + P[:, 0].max()) + 1e-6) * (0.5 if folded else 1.0)
    return 0.0


def _shoulders(Bp: dict) -> list:
    """|x| of the body pieces' outermost shoulder points."""
    return [abs(float(pc["P"][i][0])) for n in _tube(Bp, "torso") for pc in [Bp["pieces"][n]]
            for k, i in pc["names"].items() if k.split(".")[0] in ("shoulder", "shoulderDrop")]


def _dropped(Bp: dict) -> float:
    """m the front's shoulder seam runs past the shoulder point (a dropped shoulder)."""
    for n in _tube(Bp, "torso"):
        pc = Bp["pieces"][n]
        if _role(n, pc) == "front" and {"shoulderDrop", "shoulder", "hps"} <= set(pc["names"]):
            p = lambda k: np.asarray(pc["P"][pc["names"][k]], float)
            return float(np.linalg.norm(p("shoulderDrop") - p("hps")) - np.linalg.norm(p("shoulder") - p("hps")))
    return 0.0


def _sleeves(Bp: dict) -> dict:
    """{"L" | "R": m from the cap's top to the sleeve's hem}, no cuff, no dropped shoulder."""
    out = {}
    for n in _tube(Bp, "arm"):
        if _role(n, Bp["pieces"][n]) == "sleeve":
            y = np.asarray(Bp["pieces"][n]["P"], float)[:, 1]
            s = _to(Bp["pieces"][n])[-1]
            out[s] = max(out.get(s, 0.0), float(y.max() - y.min()))
    return out


def _level_m(v: dict, mm: dict, item: str) -> float | None:
    """A normalised body_length / sleeve_length in metres on this body; None: the body has no such tape."""
    if "m" in v:
        return v["m"]
    if item == "body_length":
        t = mm.get(LEVELS[v["to"]])
        return None if t is None else t / 1000 + v["below"]
    from .pattern_blocks import SHORT_SLEEVE
    if not mm.get("shoulderToWrist"):
        return None
    sw = mm["shoulderToWrist"] / 1000
    se = mm["shoulderToElbow"] / 1000 if mm.get("shoulderToElbow") else 0.55 * sw
    return {"short": SHORT_SLEEVE * se, "elbow": se, "three_quarter": 0.5 * (se + sw), "long": sw}[v["to"]] + v["below"]


def _sheet_length(sheet: dict, item: str, mm: dict) -> float | None:
    """The length the sheet gives the draft itself (block option "length", op sleeve's "length"), None without one."""
    if item == "body_length":
        src = sheet.get("block_options") or {}
    else:
        src = next((o for o in reversed(sheet.get("ops") or []) if isinstance(o, dict) and o.get("op") == "sleeve"), {})
    v, bonus = src.get("length"), float(src.get("length_bonus") or 0.0)
    if not v:
        return None
    try:
        L = _level_m(dt._level(v, dt.items()[item]["levels"], item), mm, item)
    except dt.TargetError:
        return None
    return L if L is None else L + bonus if item == "body_length" else L * (1 + bonus) if isinstance(v, str) else L


def _row(id_: str, ours: dict, wants: list, lacks: list) -> dict:
    """ours: {where: metres}. wants: [(who says it, metres, tolerance)]; lacks: what was said and can't be compared."""
    mm = {k: round(1000 * v) for k, v in ours.items()}
    if not ours:
        return row(id_, "UNMEASURED", None, None, "the pattern has no named point this is read at")
    target = "; ".join(f"{who}: {1000 * w:.0f} +- {1000 * tol:.0f} mm" for who, w, tol in wants) or None
    off = [f"{k} is {1000 * (v - w):+.0f} mm off what the {who} says" for who, w, tol in wants for k, v in ours.items()
           if abs(v - w) > tol + 1e-9]
    if off:
        return row(id_, "FAIL", mm, target, "; ".join(off))
    if lacks or not wants:
        return row(id_, "UNMEASURED", mm, target, "; ".join(lacks) or "nothing says what it should be: give it in the "
                    "design sheet (targets) or a reference reading (refs)")
    return row(id_, "PASS", mm, target)


def _read(ref: dict, anchor: tuple, base: float | None, span: float | None) -> tuple[list, list]:
    """A reading `t` of the way along `anchor` (two body points `span` apart, the first `base` along the tape)."""
    if not ref.get("visible"):
        return [], []
    got = tuple(str(a).split(".")[0] for a in ref.get("anchor") or ())
    if ref.get("t") is None or got != anchor or not base or not span:
        return [], [f"the reading shows it, but not as a place between {anchor[0]} and {anchor[1]} this can compare"]
    return [("reference", base + float(ref["t"]) * span, READ_TOL)], []


def length_rows(Bp: dict, body, sheet: dict | None, readings: dict | None) -> list:
    """body_length, back_length (with a reading), sleeve_end and shoulder_width."""
    sheet, readings = sheet or {}, readings or {}
    mm, kind, out = body.m["mm"], sheet.get("kind"), []
    tg = {k: dt.normalise(k, v, kind) for k, v in (sheet.get("targets") or {}).items()}
    m = lambda k: mm[k] / 1000 if mm.get(k) else None
    torso, sleeves = _tube(Bp, "torso"), _sleeves(Bp)

    def said(item: str, extra: float) -> tuple[list, list]:
        """What the sheet says; extra: the band or cuff its `targets` count in and its own draft length doesn't."""
        w, no = [], []
        if item in tg:
            L = _level_m(tg[item], mm, item)
            w, no = ([("sheet's target", L - extra, SAID_TOL)], []) if L is not None else ([], [f"the body has no tape to {tg[item]}"])
        L = _sheet_length(sheet, item, mm)
        return w + ([("sheet's own length", L, SAID_TOL)] if L is not None else []), no

    if torso:
        band = band_height(Bp, "hem_band")
        cb, cf = _hem(Bp, body, "cb"), _hem(Bp, body, "cf")
        w, no = said("body_length", band)
        r = _row("body_length", {} if cb is None else {"centre_back_mm": cb}, w, no if w or no else [])
        rw, rno = _read(readings.get("body_length") or {}, ("waist", "knee"), m("hpsToWaistBack"), m("waistToKnee"))
        if rw or rno:
            q = _row("body_length", {} if cf is None else {"centre_front_mm": cf + band}, rw, rno)
            r = q if not (w or no) else _worse(r, q)
        out.append(r)
        rw, rno = _read(readings.get("back_length") or {}, ("waist", "knee"), m("hpsToWaistBack"), m("waistToKnee"))
        if rw or rno:
            out.append(_row("back_length", {} if cb is None else {"centre_back_mm": cb + band}, rw, rno))
    ref = readings.get("sleeve_end") or {}
    if sleeves:
        extra = band_height(Bp, "cuff") + _dropped(Bp)
        w, no = said("sleeve_length", extra)
        se, sw = m("shoulderToElbow"), m("shoulderToWrist")
        rw, rno = _read(ref, ("elbow", "wrist"), se, sw - se if se and sw else None)
        out.append(_row("sleeve_end", {f"sleeve.{s}_mm": v for s, v in sorted(sleeves.items())},
                        w + [(who, L - extra, tol) for who, L, tol in rw], no + rno))
    elif ref.get("visible") or "sleeve_length" in tg:
        out.append(row("sleeve_end", "FAIL", "no sleeve", "a sleeve", "the sheet or the reference has one"))
    ref = readings.get("shoulder_width") or {}
    if torso and (sleeves or ref.get("visible") or "shoulder" in tg):
        # (nothing said: a set-in shoulder ends at the body's own shoulder point; dropped is a choice someone states)
        x, w, no = _shoulders(Bp), [], []
        drop = tg.get("shoulder", 0.0)
        if m("shoulderToShoulder"):
            if "shoulder" in tg or not ref.get("visible"):
                w = [("sheet's shoulder" if "shoulder" in tg else "body's own shoulder", m("shoulderToShoulder") + 2 * drop, WIDTH_TOL)]
        else:
            no = ["the body has no shoulder-to-shoulder tape"]
        if ref.get("visible"):
            if ref.get("width_m") is None:
                no = no + ["the reading shows it, but gives no width_m to compare"]
            else:
                w.append(("reference", float(ref["width_m"]), WIDTH_TOL))
        out.append(_row("shoulder_width", {"across_mm": 2 * max(x)} if x else {}, w, no))
    return out


def _worse(a: dict, b: dict) -> dict:
    """Two rows of one item as one: the worse status, both numbers."""
    rank = ("PASS", "UNMEASURED", "FAIL").index
    both = lambda k: "; ".join(str(r[k]) for r in (a, b) if r[k])
    return row(a["id"], max(a["status"], b["status"], key=rank), {**(a["ours"] or {}), **(b["ours"] or {})}, both("target"), both("why"))


def target_rows(Bp: dict, body, sheet: dict | None) -> list:
    """One row per other number in the sheet's `targets`: eases, neckline, cap ease, band heights, hem shape. (Its
    choices are the details row's, `fit` the girths', the lengths length_rows'.) What can't be read is UNMEASURED."""
    tg = (sheet or {}).get("targets") or {}
    if not tg:
        return []
    from . import cloth
    kind, I, out, vals = sheet.get("kind"), dt.items(), [], {}
    pcs = Bp["pieces"]
    girths = cloth.sizing({"pieces": Bp, "body": body})["rows"]
    for g, it in dt.EASE_ITEMS.items():
        if g in girths:
            vals[it] = float(girths[g]["ease"])
    caps = [r["ease"] for r in cc.seams(Bp, kind or "") if str(r["kind"]).startswith("cap_")]
    if caps:
        vals["cap_ease"] = max(caps, key=lambda e: abs(e - float(tg.get("cap_ease", 0.0))))
    for it, role in (("neckband_width", "neckband"), ("cuff_height", "cuff"), ("hem_band_height", "hem_band")):
        vals[it] = band_height(Bp, role) or None
    front = next((pc for n, pc in pcs.items() if _role(n, pc) == "front"), {"names": {}})
    p = lambda k: np.asarray(front["P"][front["names"][k]], float) if k in front["names"] else None
    hps, cf, hem = p("hps"), p("cfNeck"), p("cfHem")
    side = next((p(k) for k in ("bballEnd", "slashStart", "hem") if k in front["names"]), None)
    roles = {_role(n, pc) for n, pc in pcs.items()}

    def one(id_, ours, lo, hi):
        ok = ours is not None and lo - 1e-9 <= ours <= hi + 1e-9
        out.append(row(f"target:{id_}", "UNMEASURED" if ours is None else "PASS" if ok else "FAIL",
                        None if ours is None else round(float(ours), 4), [round(float(lo), 4), round(float(hi), 4)],
                        "nothing on this pattern to read it at" if ours is None else "" if ok else "not what the sheet's target asks for"))
    for item, raw in tg.items():
        if item in dt.choice_items(kind) or item in ("fit", "body_length", "sleeve_length", "shoulder"):
            continue
        v, tol = dt.normalise(item, raw, kind), float(I[item].get("tolerance", 0.0))
        if item == "neckline":
            st = ("hood" if "hood" in roles else "collar" if roles & {"collar_stand", "collar_fall", "collar"} else "open")
            want = v["style"] if v["style"] in ("hood", "collar") else "open"
            out.append(row("target:neckline.style", "PASS" if st == want else "FAIL", st, v["style"],
                            "" if st == want else "not what the sheet's target asks for"))
            for k, x in (("width", None if hps is None or cf is None else 2 * abs(hps[0] - cf[0])),
                         ("depth", None if hps is None or cf is None else hps[1] - cf[1])):
                if v.get(k) is not None:
                    one(f"neckline.{k}", x, v[k] - tol, v[k] + tol)
        elif item == "hem_shape":
            lo, hi = I[item]["ranges"][v["shape"]] if v.get("rise") is None else (v["rise"] - tol, v["rise"] + tol)
            one(item, None if side is None or hem is None else side[1] - hem[1], lo, hi)
        else:
            one(item, vals.get(item), v - tol, v + tol)
    return out
