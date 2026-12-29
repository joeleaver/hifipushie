"""The forms a bent knee, elbow and wrist show, laid on the skin of their correctives as shoulder_forms.py does a raised arm's:
strokes between landmarks of the limb AT REST. A knee is a flat kneecap between two corners with a dip above it, the
calf and the thigh swell where they press together; an elbow is a bony point, the forearm bulges just past
the crook and the biceps draws up into a belly; a wrist turns at the blunt corner
of its small bones, not in an arc. References: scans of people (docs/notes/codified.md)."""
from __future__ import annotations

import numpy as np

from . import rig
from .form_strokes import first_skin, grow, lay, spread
from .shoulder_forms import broad_share
from .skin_fill import _sstep

# {joint: {form: (landmarks, height, half width (both in lengths of the segment above the joint), (bend it starts at,
# bend it is whole at))}}. A landmark: ("u" | "l", t, deg): on the segment above or below the joint, t of the upper one's
# length from the joint, deg round it from the outside of the bend (kneecap, elbow point) towards the limb's outer side (180: the crook).
FORMS = {
    "Leg_flex": {
        "kneecap": ([("u", 0.05, -10), ("u", 0.05, 10)], 0.045, 0.075, (15, 85)),
        "tendon": ([("l", 0.04, -12), ("l", 0.04, 12)], -0.018, 0.045, (15, 85)),
        "shin_corner": ([("l", 0.12, 0), ("l", 0.15, 0)], 0.022, 0.06, (15, 85)),
        "above": ([("u", 0.19, -30), ("u", 0.19, 30)], -0.020, 0.08, (15, 85)),
        "quads": ([("u", 0.34, 0), ("u", 0.50, 0)], 0.030, 0.14, (15, 85)),
        "beside_out": ([("l", 0.02, 38), ("l", 0.08, 34)], -0.018, 0.045, (15, 85)),
        "beside_in": ([("l", 0.02, -38), ("l", 0.08, -34)], -0.016, 0.045, (15, 85)),
        "hams": ([("u", 0.10, 180), ("u", 0.32, 180)], 0.150, 0.15, (60, 130)),
        "calf": ([("l", 0.10, 180), ("l", 0.30, 180)], 0.140, 0.14, (60, 130)),
    },
    "ForeArm_flex": {
        "point": ([("l", 0.0, 0), ("l", 0.03, 0)], 0.062, 0.070, (5, 70)),
        "above_point": ([("u", 0.14, -15), ("u", 0.14, 15)], -0.018, 0.07, (5, 70)),
        "beside_out": ([("u", 0.02, 50), ("l", 0.05, 45)], -0.008, 0.05, (5, 70)),
        "beside_in": ([("u", 0.02, -50), ("l", 0.05, -45)], -0.008, 0.05, (5, 70)),
        "forearm_out": ([("l", 0.18, 150), ("l", 0.38, 130)], 0.060, 0.13, (5, 70)),
        "forearm_in": ([("l", 0.20, -130), ("l", 0.38, -130)], 0.036, 0.12, (5, 70)),
        "biceps": ([("u", 0.38, 180), ("u", 0.56, 180)], 0.070, 0.15, (5, 70)),
        "triceps": ([("u", 0.40, 0), ("u", 0.60, 0)], 0.020, 0.14, (5, 70)),
    },
    "Hand_flex": {
        "carpus": ([("l", 0.06, -35), ("l", 0.06, 35)], 0.034, 0.075, (5, 60)),
        "above": ([("u", 0.17, -30), ("u", 0.17, 30)], -0.010, 0.09, (5, 60)),
        "hand_back": ([("l", 0.22, -20), ("l", 0.22, 20)], -0.012, 0.07, (5, 60)),
        "heel": ([("l", 0.13, 150), ("l", 0.13, -150)], 0.022, 0.06, (5, 60)),
    },
    "Hand_extend": {
        "heel": ([("l", 0.10, -35), ("l", 0.10, 35)], 0.035, 0.06, (5, 60)),
        "above": ([("u", 0.10, -25), ("u", 0.10, 25)], -0.015, 0.06, (5, 60)),
        "back": ([("u", 0.0, 150), ("u", 0.0, -150)], -0.016, 0.035, (5, 60)),
    },
}
# {motion: [(landmark, reach, length smoothed over)]}: where the fold behind the joint runs out at the limb's sides its skin
# puckers; it is smoothed there first (both in upper lengths).
FAIR = {"Leg_flex": [(("u", 0.0, 115), 0.17, 0.06), (("u", 0.0, -115), 0.17, 0.06)],
        "ForeArm_flex": [(("u", 0.0, 115), 0.17, 0.06), (("u", 0.0, -115), 0.17, 0.06), (("u", 0.0, 180), 0.20, 0.07)]}
# {motion: (width (upper lengths), angle between the segments it starts at, whole at)}: a deep fold shuts to a line. (The
# angle itself, not the turn from rest: a body whose arms rest bent folds as sharply after a smaller turn.) Left alone its skin
# ends in a slot with a flat floor (9 mm wide in Tess's crook), which reads as a torn pocket.
SHUT = {"ForeArm_flex": (0.11, 40, 95)}
SLENDER = 0.55  # a woman's or a child's muscles swell this much of a man's (shoulder_forms.broad_share)
MUSCLES = ("biceps", "triceps", "forearm_out", "forearm_in")
LOWER = {"Leg": ("UpLeg", "Foot"), "ForeArm": ("Arm", "Hand"), "Hand": ("ForeArm", "HandMiddle1")}
EVEN = 0.025  # the length a stroke is evened over
REACH = 0.9   # and how far from the joint one may touch (upper lengths)


def shape(bones: list[dict], k: dict, V: np.ndarray, F: np.ndarray, J: np.ndarray, W: np.ndarray, T: np.ndarray) -> np.ndarray:
    """The key's target T (posed; rest V, F, weights J, W) with its joint's forms on it."""
    from .correctives import vertex_normals
    names = [b["name"] for b in bones]
    P, jn = rig.PREFIX + k["side"], k["motion"].split("_")[0]
    if k["motion"] not in FORMS or P + LOWER[jn][1] not in names:
        return T
    up, at, lo = (np.asarray(bones[names.index(P + x)]["head"], float) for x in (LOWER[jn][0], jn, LOWER[jn][1]))
    ln = float(np.linalg.norm(at - up))
    ax = np.asarray(k["axis"], float)
    dirs = {"u": (up - at) / ln, "l": (lo - at) / np.linalg.norm(lo - at)}
    out = -np.cross(ax, dirs["l"])
    lat = ax * (1.0 if k["side"] == "Left" else -1.0)
    Nr = vertex_normals(V, F)

    def mark(seg, t, deg):
        d, a = dirs[seg], np.radians(deg)
        ray = np.cos(a) * out + np.sin(a) * lat
        ray = ray - (ray @ d) * d
        return first_skin(V, Nr, at + t * ln * d, ray / np.linalg.norm(ray), 0.5 * ln)

    limb = {names.index(P + LOWER[jn][0])}
    for i, b in enumerate(bones):
        if b["parent"] in limb:
            limb.add(i)
    own = (W * np.isin(J, list(limb))).sum(1) * (np.linalg.norm(V - at, axis=1) < REACH * ln)
    T = T.copy()
    for lm, reach, smooth in FAIR.get(k["motion"], []):
        near = 1 - _sstep(np.linalg.norm(V - V[mark(*lm)], axis=1) / (reach * ln))
        T += near[:, None] * grow(k["deg"], (30, 90)) * (spread(V, F, T, smooth * ln) - T)
    lean = SLENDER + (1 - SLENDER) * broad_share(bones)
    return lay(V, F, T, [([mark(*x) for x in lms], h * grow(k["deg"], span) * (lean if name in MUSCLES else 1.0), w)
                         for name, (lms, h, w, span) in FORMS[k["motion"]].items()], ln, own, EVEN)


def shut(k: dict, P: np.ndarray, sel: np.ndarray, pivot: np.ndarray, up: np.ndarray, down: np.ndarray, ln: float) -> np.ndarray:
    """P with the fold's skin near the plane between the two segments drawn onto it. up, down: the segments' posed unit
    directions, both running down the limb; ln: the upper one's length."""
    if k["motion"] not in SHUT:
        return P
    width, *span = SHUT[k["motion"]]
    bend = float(np.degrees(np.arccos(np.clip(up @ down, -1, 1))))
    n, inner = up + down, down - up
    n, inner = n / np.linalg.norm(n), inner / np.linalg.norm(inner)
    X = P - pivot
    h = X @ n
    near = 1 - _sstep(np.abs(h) / (width * ln))
    return P - (0.92 * grow(bend, tuple(span)) * near * sel * _sstep((X @ inner) / (0.06 * ln)) * h)[:, None] * n
