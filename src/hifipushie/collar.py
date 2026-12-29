"""The collar bone's share of a raised arm, for animations that leave it still. A person never lifts an arm by the shoulder
joint alone: the collar bone and shoulder blade rise with it (correctives_fill.COLLAR), and the raised arm's correctives
are made for that. A clip that turns only the Arm joint gets a shape no body has. `share` is the step an engine runs on
the pose before its correctives: it gives the Shoulder joint the rise it is short of and takes the same off the Arm joint, so
the arm still points where the clip put it. `recipe` says it in words for the rig notes.

It can't know a clip that means a still collar bone, and the hand ends up a few cm from where the clip had it, as the
shoulder joint itself moves: an arm placed by IK (a hand on a ladder) is solved after it."""
from __future__ import annotations

import numpy as np

from . import rig
from .correctives_fill import COLLAR, _rot, collar_rise


def _turn(turns: dict, name: str) -> np.ndarray:
    if name not in turns:
        return np.eye(3)
    ax, deg = turns[name]
    ax = np.asarray(ax, float)
    return _rot(ax / np.linalg.norm(ax), float(deg))


def _axis_deg(R: np.ndarray) -> tuple:
    """(unit axis, degrees 0..180) of a rotation."""
    w = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    s, c = np.linalg.norm(w), np.trace(R) - 1
    deg = float(np.degrees(np.arctan2(s, c)))
    if s > 1e-9:
        return w / s, deg
    ax = np.linalg.eigh((R + R.T) / 2)[1][:, -1]  # no turn, or a half one
    return ax, deg


def share(bones: list[dict], turns: dict) -> dict:
    """Turns ({joint: (axis, degrees)}, rest frame) with each raised arm's collar bone risen as far as a person's."""
    out = dict(turns)
    at = {b["name"]: np.asarray(b["head"], float) for b in bones}
    for side, sg in (("Left", 1.0), ("Right", -1.0)):
        sh, arm, fore = (rig.PREFIX + side + j for j in ("Shoulder", "Arm", "ForeArm"))
        if arm not in turns or not {sh, arm, fore} <= at.keys():
            continue
        S, A = _turn(turns, sh), _turn(turns, arm)
        d, c = S @ A @ (at[fore] - at[arm]), at[arm] - at[sh]
        elev = np.degrees(np.arccos(np.clip(-d[2] / np.linalg.norm(d), -1, 1)))
        if sg * d[0] < 0 and d[2] > 0 and abs(d[0]) > abs(d[1]):  # past straight up, leaning in over the head
            elev = 360 - elev
        up = lambda v: np.degrees(np.arctan2(v[2], sg * v[0]))
        short = collar_rise(elev) - (up(S @ c) - up(c))
        if short > 0.1:
            S2 = _rot(np.array([0.0, -sg, 0.0]), short) @ S
            out[sh], out[arm] = _axis_deg(S2), _axis_deg(S2.T @ S @ A)
    return out


def recipe() -> dict:
    """The rig notes' row: the table and the step in words."""
    return {"joints": ["Shoulder", "Arm"], "elevation_deg_to_collar_rise_deg": [list(r) for r in COLLAR],
            "step": "Every frame, after the animation and before the twist, bend and corrective drivers, per side: elevation = "
                    "the upper arm's angle from hanging straight down, in the chest's frame (over 180 where it leans in "
                    "over the head); wanted = the table at it (linear between rows, held past the ends); have = how far "
                    "the Shoulder joint has already lifted the collar bone from its rest, seen from the front. If wanted > "
                    "have, turn the Shoulder joint up by the difference about the front-back axis and give the Arm joint "
                    "the opposite, so the arm's direction does not change. Hand IK, if any, runs after it. Clips that "
                    "already move the collar bone enough are left as they are."}
