"""Artist retopo: the standard range-of-motion poses (plain Python, no Blender: blender_artretopo_rom imports it as a
sibling module, the tests import it from the package).

Each pose is [(bone, world axis, degrees)], [(bone, "lx", degrees)] or [(bone, "aim", direction)], applied parent-first
about each joint (blender_artretopo_rom.set_pose).

EVERY ARM POSE IS AIMED: it names the direction the arm points in the world, not a turn from the bind. A character
bound in an A-pose (retopo_repose: the arms turned out 65 deg) and one bound arms-down are asked for the same motion.
A turn from the bind is not: with the arms already 65 deg out, "arms_side_80" as a turn of 80 deg lifted them to
~145 deg, and "arms_forward_90" swung a raised arm across the chest (Max, 2026-12-21). The director's limits
(2026-11-17): arms "up" = each arm AIMED 30 deg off vertical, out to the side (straighter clips the head).
arms_down is the concept's pose: the arm turned back to where the sculpt had it before the repose (only when the
character was reposed: for an arms-down bind it is the rest pose).
A skeleton given as named bones (joints "skeleton") has its own poses: artretopo_animal."""
from __future__ import annotations

import math

try:
    from . import artretopo_animal as animal
    from . import artretopo_extra as extra
except ImportError:                                 # inside Blender the modules lie side by side
    import artretopo_animal as animal
    import artretopo_extra as extra


def _d(deg_from_down, out_deg=0.0, fwd=0.0):
    """a LEFT arm's direction: deg_from_down lifts it out to the side (0 = hanging, 90 = horizontal), fwd tips it
    forward (-y) by that many degrees after"""
    a = math.radians(deg_from_down); f = math.radians(fwd)
    x, z = math.sin(a), -math.cos(a)
    return (round(x * math.cos(f), 6), round(-math.sin(f), 6), round(z * math.cos(f), 6))


def _unit(v):
    n = math.sqrt(sum(x * x for x in v)); return tuple(round(x / n, 6) for x in v)


def _pair(bone, left):
    left = _unit(left)
    return [("Left" + bone, "aim", left), ("Right" + bone, "aim", (-left[0], left[1], left[2]))]


S30 = math.sin(math.radians(30)); C30 = math.cos(math.radians(30))
S10 = math.sin(math.radians(10)); C10 = math.cos(math.radians(10))
# seated, the hands held out in front of the chest: hips, shoulders and neck all bent at once, as in any vehicle or chair
_SIT = ([(f"{s}UpLeg", (1, 0, 0), -85) for s in ("Left", "Right")] + [(f"{s}Leg", (1, 0, 0), 60) for s in ("Left", "Right")]
        + _pair("Arm", (0.30, -0.80, -0.52)) + _pair("ForeArm", (-0.15, -0.95, 0.25)))
POSES = {
    "rest": [],
    "arms_side_80": _pair("Arm", _d(80)),
    "arms_up_150": _pair("Arm", (S30, 0.0, C30)),
    "arms_forward_90": _pair("Arm", (S10, -C10, 0.0)),            # level, 10 deg out: clear of a round chest
    "arms_back_40": _pair("Arm", (S10, math.sin(math.radians(40)), -math.cos(math.radians(40)))),
    "elbows_120": _pair("Arm", (S10, -S30, -C30)) + _pair("ForeArm", (S10, -S30, C30)),
    "leg_forward_80": [("LeftUpLeg", (1, 0, 0), -80)],
    "knee_up_100": [("LeftUpLeg", (1, 0, 0), -90), ("LeftLeg", (1, 0, 0), 100)],
    "leg_back_35": [("LeftUpLeg", (1, 0, 0), 35)],
    "leg_side_40": [("LeftUpLeg", (0, 1, 0), -40)],
    "crouch": [("LeftUpLeg", (1, 0, 0), -70), ("RightUpLeg", (1, 0, 0), -70), ("LeftLeg", (1, 0, 0), 110),
               ("RightLeg", (1, 0, 0), 110), ("LeftFoot", (1, 0, 0), -40), ("RightFoot", (1, 0, 0), -40)],
    "spine_forward_40": [("Spine", (1, 0, 0), 15), ("Spine1", (1, 0, 0), 15), ("Spine2", (1, 0, 0), 10)],
    "spine_side_30": [("Spine", (0, 1, 0), 10), ("Spine1", (0, 1, 0), 10), ("Spine2", (0, 1, 0), 10)],
    "spine_twist_45": [("Spine", (0, 0, 1), 15), ("Spine1", (0, 0, 1), 15), ("Spine2", (0, 0, 1), 15)],
    "head_turn_60": [("Neck", (0, 0, 1), 25), ("Head", (0, 0, 1), 35)],
    "head_turn_back_60": [("Neck", (0, 0, 1), -25), ("Head", (0, 0, 1), -35)],
    "sit": _SIT,
    "sit_head_turn": _SIT + [("Neck", (0, 0, 1), 25), ("Head", (0, 0, 1), 35)],
    "head_down_up": [("Neck", (1, 0, 0), 20), ("Head", (1, 0, 0), 20)],
    "mouth_open_20": [("Jaw", (1, 0, 0), 20)],
}
# the attachment poses: run on the FIRST pressed cage (retopo_rom poses="attach"), before any bake
ATTACH = ["arms_up_150", "arms_down", "arms_forward_90", "knee_up_100", "crouch", "head_turn_60"]


def unturn_dir(v, theta_deg, sd):
    """a direction on the sd arm in the reposed (A-posed) frame -> the same direction before the repose: the arm
    turned back down by theta about y (retopo_repose's turn, inverted)"""
    t = -sd * math.radians(theta_deg); c, s = math.cos(t), math.sin(t)
    return (v[0] * c - v[2] * s, v[1], v[0] * s + v[2] * c)


def arms_down(joints: dict, bind: dict | None) -> list:
    """the concept's arms: each arm aimed back where the sculpt had it (bind = rig.json's "bind": {theta}); for a
    character that was not reposed, the rest pose (an empty spec)"""
    if not bind or not bind.get("theta"):
        return []
    sh, el = joints["shoulder"], joints["elbow"]
    v = [el[k] - sh[k] for k in range(3)]; n = math.sqrt(sum(x * x for x in v)) or 1.0
    left = tuple(round(x, 6) for x in unturn_dir([x / n for x in v], bind["theta"], +1))
    return _pair("Arm", left)


def mirrored(spec, joints: dict | None = None) -> list:
    """the same pose on the other side: Left <-> Right (or the given skeleton's own pairs), directions and turns reflected in x = 0"""
    if "skeleton" in (joints or {}):
        return animal.mirrored(spec, animal.pairs(joints["skeleton"]))
    out = []
    for bone, ax, v in spec:
        b = "Right" + bone[4:] if bone.startswith("Left") else "Left" + bone[5:] if bone.startswith("Right") else bone
        if ax == "aim":
            v = (-v[0], v[1], v[2])
        elif ax != "lx":                       # a turn's axis is reflected as a turn is: along x it stays, across x it flips
            ax = (ax[0], -ax[1], -ax[2])
        out.append((b, ax, v))
    return out


def standard(joints: dict, bind: dict | None = None) -> dict:
    """the standard poses for this rig: POSES (mouth_open_20 only with a jaw) + arms_down when it was reposed + those of its
    tail, ears and lids (artretopo_extra.poses: joints as `resolve` gave them)"""
    if "skeleton" in joints:
        return animal.poses(joints["skeleton"])[0]
    out = {k: v for k, v in POSES.items() if k != "mouth_open_20" or "jaw" in joints}
    down = arms_down(joints, bind)
    if down:
        out["arms_down"] = down
    swung = extra.poses(joints)
    if "tail_up_90" in swung:                 # seated with the tail out of the way: thighs and tail both turned at the root
        swung["sit_tail_up"] = _SIT + swung["tail_up_90"]
    return {**out, **swung}


def attach(joints: dict) -> list:
    """the attachment poses' names"""
    return animal.attach(joints["skeleton"]) if "skeleton" in joints else ATTACH


def gate(joints: dict) -> set:
    """the poses after which the cage counts as tested (artretopo_made.attached)"""
    return animal.gate(joints["skeleton"]) if "skeleton" in joints else {"arms_up_150", "knee_up_100"}


def expand_names(want, joints: dict, bind: dict | None = None) -> list:
    """pose names as given, "attach" expanded to the attachment poses this rig has (arms_down only when reposed)"""
    std = standard(joints, bind); out = []; test = attach(joints)
    for p in want:
        for q in ([a for a in test if a in std] if p == "attach" else [p]):
            if isinstance(q, dict) or q not in out:          # each named pose once; custom pose specs pass through
                out.append(q)
    return out
