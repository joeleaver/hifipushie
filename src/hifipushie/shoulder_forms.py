"""The forms a raised arm shows, laid on the filled skin of its corrective: the trapezius bunched between neck and
shoulder tip, the deltoid's cap and the groove round it, the chest's cord and the back's fold running up into the arm
with the armpit's hollow between them, the shoulder blade's lower corner swung out. A skinned shoulder has none of them.

Made as a sculptor would: strokes (a ridge or a groove along a line) between landmarks. A landmark is a point of the
body AT REST, named in the body's own measures, so it falls on the same anatomy on every build; the stroke runs
between where those points of the skin have gone in the pose. FORMS' numbers are for the arm straight up; a lower
arm takes `grow` of them. Before the strokes the parts that travel with the arm are moved whole (MASSES); a
broad-shouldered body gets more of them (BROAD, SWELLS). References: scans of people with raised arms (docs/notes/codified.md)."""
from __future__ import annotations

import numpy as np

from . import rig
from .form_strokes import first_skin, grow, lay, spread, to_line
from .skin_fill import _sstep

# A landmark: ("f" | "b", x, z) on the trunk's front or back: x in shoulder half widths out from the middle, z in upper-arm
# lengths up from the shoulder joint; ("a", t, deg) on the upper arm: t along it from the shoulder joint, deg round it from
# its outer side towards the front (180: the side that lies on the ribs).
# {form: (landmarks, height, half width (both in upper-arm lengths), (elevation it starts at, elevation it is whole at, its share
# with the arm straight up))}
FORMS = {
    "deltoid": ([("b", 0.92, 0.20), ("a", 0.12, 0), ("a", 0.38, 0)], 0.060, 0.24, (30, 85, 0.2)),
    "deltoid_back": ([("a", 0.14, -75), ("a", 0.42, -45)], 0.075, 0.13, (30, 85, 0.4)),
    "deltoid_front": ([("a", 0.14, 70), ("a", 0.42, 40)], 0.055, 0.12, (30, 85, 0.5)),
    "deltoid_groove": ([("b", 0.76, 0.16), ("b", 0.84, 0.0), ("b", 0.88, -0.18)], -0.020, 0.12, (40, 90, 0.5)),
    "notch": ([("f", 0.66, 0.12), ("b", 0.66, 0.22)], -0.085, 0.14, (40, 85, 0.0)),
    "triceps": ([("a", 0.35, 200), ("a", 0.70, 200)], 0.040, 0.15, (30, 85, 0.6)),
    "chest_cord": ([("f", 0.50, -0.26), ("f", 0.82, -0.18), ("a", 0.30, 110)], 0.040, 0.09, (50, 120, 1.0)),
    "chest_groove": ([("f", 0.72, 0.02), ("f", 0.90, -0.02), ("a", 0.30, 70)], -0.025, 0.055, (40, 90, 0.6)),
    "hollow": ([("a", 0.10, 140), ("a", 0.34, 135)], -0.045, 0.08, (60, 140, 1.0)),
    "blade": ([("b", 0.62, -0.36), ("b", 0.80, -0.52)], 0.022, 0.13, (50, 150, 1.0)),
    "blade_edge": ([("b", 0.34, -0.10), ("b", 0.42, -0.50)], -0.015, 0.08, (50, 130, 1.0)),
}
FAIR = (0.40, 0.16)  # the armpit's skin evened out: over how far round it, and how smooth (upper-arm lengths)
TOP_FAIR = (0.75, 0.14)  # and with the arm overhead: the corner between the shoulder's top and the arm
LAST_FAIR = (0.60, 0.12)  # a broad body's armpit once more, after the webs and strokes
# Webs: skin that spans between two places in a straight line in the pose, where a skinned one is pinched in: a round
# bar just under both landmarks and the skin pushed out onto it. {name: (two landmarks, bar radius, bulge, grow)}
WEBS = {
    "back": (("b", 0.92, -0.62), ("a", 0.50, 205), 0.15, 0.05, (60, 140)),
    "chest": (("f", 0.80, -0.42), ("a", 0.42, 120), 0.11, 0.02, (60, 140)),
}
# the trapezius: a round bar under the skin from the neck's side to the shoulder tip, the skin pushed out onto it
TRAP = {"neck": (0.26, 0.10, 0.30), "tip": (0.92, 0.06, 0.10), "r": 0.17, "lift": 0.05, "grow": (80, 150)}

# Masses: what the bones carry with them that a turned joint does not: the whole neighbourhood (trunk and arm alike, so
# nothing crosses) moved. {name: (centre from the posed shoulder joint (out, front, up), move, radius, all upper-arm lengths, grow)}
MASSES = {
    "top": ((-0.18, 0.0, 0.12), (-0.02, 0.0, 0.15), 0.36, (115, 175)),   # the shoulder's top, bunched up beside the jaw
    "corner": ((-0.13, 0.0, 0.20), (-0.05, 0.0, 0.12), 0.20, (115, 175)),  # where it curves up into the arm
    "root": ((0.28, 0.0, -0.02), (0.19, 0.0, 0.0), 0.33, (115, 175)),    # the arm's root, as wide as the arm
    "lat": ((0.15, 0.0, -0.45), (0.075, 0.0, 0.0), 0.42, (100, 175)),    # the shoulder blade and back muscle swung out
    "arm": ((0.25, 0.0, 0.75), (-0.05, 0.0, 0.0), 0.30, (115, 175)),
}
# A broad-shouldered body (the shoulder joint's distance out from the middle, in upper-arm lengths: women and the child
# measured 0.64-0.68, men 0.74-0.75) has a wider gap from neck to arm overhead, which the masses leave as a flat shelf, and
# a blade further from the arm. BROAD's masses are added to the others in its share, and its swells: the skin round a
# point pushed away from it {name: (centre, amount (out, front, up), radius, grow)}: the deltoid bunched into the gap.
BROAD_FROM = (0.69, 0.73)
BROAD = {
    "blade": ((-0.15, -0.32, -0.45), (0.12, -0.04, 0.03), 0.28, (90, 170)),  # its lower corner swung out and back
    "root": ((0.28, 0.0, 0.10), (0.04, 0.0, 0.0), 0.34, (115, 175)),
}
SWELLS = {"deltoid": ((-0.02, 0.0, 0.26), (1.25, 0.4, 0.9), 0.32, (115, 175))}

SPREAD = 0.10   # upper-arm lengths over which the bar's push is evened out along the skin (a stroke's: a quarter of it)


def _frame(bones: list[dict], side: str) -> dict:
    at = {b["name"]: np.asarray(b["head"], float) for b in bones}
    P = rig.PREFIX
    s, f = at[P + side + "Arm"], at[P + side + "ForeArm"]
    ln = float(np.linalg.norm(f - s))
    sg = 1.0 if s[0] > 0 else -1.0
    d = (f - s) / ln
    out = np.array([sg, 0.0, 0.0]) - d * (sg * d[0])
    out /= np.linalg.norm(out)
    front = np.array([0.0, -1.0, 0.0])
    front = front - (front @ d) * d - (front @ out) * out
    return {"s": s, "d": d, "len": ln, "sg": sg, "out": out, "front": front / np.linalg.norm(front),
            "half": abs(s[0]), "neck": at[P + "Neck"][2], "names": [b["name"] for b in bones]}


def broad_share(bones: list[dict]) -> float:
    """0 for a body with a woman's or a child's shoulders, 1 for a man's (BROAD_FROM)."""
    fr = _frame(bones, "Left")
    return float(_sstep((fr["half"] / fr["len"] - BROAD_FROM[0]) / (BROAD_FROM[1] - BROAD_FROM[0])))


def landmark(fr: dict, V: np.ndarray, N: np.ndarray, lm: tuple) -> int:
    """The skin vertex (at rest) a landmark names."""
    if lm[0] == "a":
        c = fr["s"] + lm[1] * fr["len"] * fr["d"]
        t = np.radians(lm[2])
        ray = np.cos(t) * fr["out"] + np.sin(t) * fr["front"]
        far = 0.5 * fr["len"]
    else:
        c = np.array([fr["sg"] * lm[1] * fr["half"], fr["s"][1], fr["s"][2] + lm[2] * fr["len"]])
        ray = np.array([0.0, -1.0 if lm[0] == "f" else 1.0, 0.0])
        far = 1.0 * fr["len"]
    return first_skin(V, N, c, ray, far)


def _bar(V, F, P, line, r, ln, share, up):
    """The move that brings the skin inside a round bar (radius r along `line`) out onto it, evened along the skin.
    up: how much of the push goes straight up besides out of the bar (a slot closes from below)."""
    d, q = to_line(P, line)
    k = 0.04 * ln
    push = (k * np.logaddexp(0.0, (r - d) / k)) * (d < 2 * r) * share
    way = (P - q) / (d[:, None] + 1e-9) + [0, 0, up]
    return spread(V, F, push[:, None] * way / (np.linalg.norm(way, axis=1)[:, None] + 1e-6), SPREAD * ln)


def shape(bones: list[dict], side: str, V: np.ndarray, F: np.ndarray, T: np.ndarray, M: np.ndarray, elev: float,
          collar: np.ndarray, only: set | None = None) -> np.ndarray:
    """The posed skin T (its rest V, F) with the forms laid on it. elev: the arm's elevation from hanging (deg);
    collar: the 4x4 the shoulder tip rides."""
    from .correctives import vertex_normals
    fr = _frame(bones, side)
    ln, Nr, P = fr["len"], vertex_normals(V, F), T.copy()
    own = V[:, 0] * fr["sg"] > -0.02
    joint = collar[:3, :3] @ fr["s"] + collar[:3, 3]
    way = np.array([fr["sg"], -1.0, 1.0]) * ln
    face = _sstep((V[:, 2] - fr["neck"]) / (0.3 * ln) - 0.6)  # the head stays itself: its eyes, teeth and hair are other pieces
    Q = P
    for name, (c, move, r, span) in MASSES.items():
        if only is None or name in only:
            near = np.exp(-(np.linalg.norm(Q - joint - way * c, axis=1) / (r * ln)) ** 2)
            P = P + (grow(elev, span) * near * own * (1 - face))[:, None] * way * move
    broad = broad_share(bones)
    head = _sstep((V[:, 2] - fr["neck"]) / (0.25 * ln))  # none of the head goes with a shoulder
    limb = _sstep((V[:, 0] * fr["sg"] / fr["half"] - 0.15) / 0.50) * (1 - head)
    Q = P
    for name, (c, move, r, span) in BROAD.items():
        if only is None or name in only:
            near = np.exp(-(np.linalg.norm(Q - joint - way * c, axis=1) / (r * ln)) ** 2)
            P = P + (broad * grow(elev, span) * near * own * (1 - head))[:, None] * way * move
    for name, (c, amount, r, span) in SWELLS.items():
        if only is None or name in only:
            off = P - (joint + way * c)
            near = np.exp(-(np.linalg.norm(off, axis=1) / (r * ln)) ** 2)
            P = P + (broad * grow(elev, span) * near * limb)[:, None] * off * amount
    for lm, (reach, smooth), span in ((("a", 0.20, 180), FAIR, (40, 90)), (("a", 0.02, 0), TOP_FAIR, (110, 165))):
        far = np.linalg.norm(V - V[landmark(fr, V, Nr, lm)], axis=1) / (reach * ln)
        P += (1 - _sstep(far))[:, None] * grow(elev, span) * (spread(V, F, P, smooth * ln) - P)
    if only is None or "trap" in only:
        g = grow(elev, TRAP["grow"])
        rest = lambda c: fr["s"] * [0, 1, 1] + [fr["sg"] * c[0] * fr["half"], c[1] * ln, c[2] * ln]
        a, b = rest(TRAP["neck"]), collar[:3, :3] @ rest(TRAP["tip"]) + collar[:3, 3]
        mid = 0.5 * (a + b) + [0, 0, TRAP["lift"] * ln]
        t = np.linspace(0, 1, 13)[:, None]
        line = (1 - t) ** 2 * a + 2 * t * (1 - t) * (2 * mid - 0.5 * (a + b)) + t ** 2 * b
        P += _bar(V, F, P, line, TRAP["r"] * ln, ln, g * own, 1.0)
    N = vertex_normals(P, F)
    for name, (a, b, r, bulge, span) in WEBS.items():
        if only is not None and name not in only:
            continue
        ia, ib = landmark(fr, V, Nr, a), landmark(fr, V, Nr, b)
        a, b = P[ia] - r * ln * N[ia], P[ib] - r * ln * N[ib]
        n = N[ia] + N[ib]
        t = np.linspace(0, 1, 13)[:, None]
        line = (1 - t) * a + t * b + 4 * t * (1 - t) * bulge * ln * n / np.linalg.norm(n)
        P += _bar(V, F, P, line, r * ln, ln, grow(elev, span) * own, 0.0)
    forms = [([landmark(fr, V, Nr, x) for x in lms], h * grow(elev, span), w)
             for name, (lms, h, w, span) in FORMS.items() if only is None or name in only]
    P = lay(V, F, P, forms, ln, own, 0.25 * SPREAD)
    if not broad:
        return P
    reach, smooth = LAST_FAIR
    far = np.linalg.norm(V - V[landmark(fr, V, Nr, ("a", 0.20, 180))], axis=1) / (reach * ln)
    return P + (1 - _sstep(far))[:, None] * broad * grow(elev, (110, 165)) * (spread(V, F, P, smooth * ln) - P)
