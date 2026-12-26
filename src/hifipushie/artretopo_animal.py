"""Artist retopo: the range-of-motion poses of a skeleton given as named bones (artretopo_skeleton): four legs, or however many it has.
Plain Python, no Blender. The bones are found by what they turn (S["parts"]["joint"]), so any names do.

A pose is [(bone, world axis, degrees)], applied parents first, as in artretopo_poses. About x a negative turn swings what hangs down
forward; about y a negative one swings it out to the left. A leg's joints bend the way the animal's do: a front leg's elbow forward and its
knee back, a hind leg's stifle back and its hock forward. The left leg moves alone in the pictures; the weights are fitted to both.

  front_forward_45, front_back_40, front_fold (lifted, every joint bent), front_side_20, elbow_60, knee_90
  hind_forward_45, hind_back_35, hind_fold, hind_side_25, stifle_60, hock_60
  neck_down_50, neck_up_25, neck_turn_50, spine_arch_30, spine_hollow_20, spine_bend_30, spine_twist_20
  tail_up_60, tail_side_60, ears_back_40, ears_down_40, jaw_open_20
  trot (diagonal legs), leap_gather, leap_reach; legs between the front and the hind ones: mid<k>_forward_30, mid<k>_back_30;
  anything else that carries skin (an udder, a wing): <bone>_swing_25 fore and aft, <bone>_sway_25 sideways."""
from __future__ import annotations

import math
import re

X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
# what is worked out only for people, and why it is not run here
PEOPLE = "arms_*, elbows_120, leg_*, knee_up_100, crouch, sit*, wheel_grip, the clavicle's share, bend helpers and eyelids are for the two-legged rig"


def _leg(S, chain, **deg) -> list:
    """turns about x for a leg's joints by name; a leg without that joint leaves it out"""
    j = S["parts"]["joint"]; out = []; seen = set()
    for n in chain:
        if j.get(n) in deg and j[n] not in seen:
            out.append((n, X, deg[j[n]])); seen.add(j[n])
    return out


def _share(names, axis, deg) -> list:
    return [(n, axis, round(deg / len(names), 4)) for n in names]


def _swing(S, names, to, deg, spare) -> list:
    """a chain turned toward a direction, the same step at every joint; one that already points there turns toward `spare`"""
    by = {b["name"]: b for b in S["bones"]}; d = [q - r for q, r in zip(by[names[-1]]["tail"], by[names[0]]["head"])]
    cross = lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]); size = lambda v: math.sqrt(sum(q * q for q in v))
    a = cross(d, to); a = cross(d, spare) if size(a) < 0.2 * size(d) else a
    return _share(names, tuple(round(q / size(a), 6) for q in a), deg)


def mirrored(spec, pair: dict) -> list:
    """the same pose on the other side"""
    return [(pair.get(b) or b, a if a in ("lx", "aim") else (a[0], -a[1], -a[2]), (-v[0], v[1], v[2]) if a == "aim" else v) for b, a, v in spec]


def pairs(S: dict) -> dict:
    return {b["name"]: b["pair"] for b in S["bones"] if b["pair"]}


def poses(S: dict) -> tuple[dict, list]:
    """({name: pose}, [what this skeleton has no joints for])"""
    p, two, skipped = S["parts"], pairs(S), []; out = {"rest": []}; both = lambda s: s + mirrored([e for e in s if e[0] in two], two)
    over = lambda s: mirrored(s, two)
    front, hind = (p[k][0] if p[k] else [] for k in ("front", "hind")); j = p["joint"]; has = lambda c, w: any(j.get(n) == w for n in c)

    at = {b["name"]: b["head"][0] for b in S["bones"]}; out_ = lambda c: -1 if at[c[0]] < 0 else 1        # (the only leg may be the right one)

    def reach(chain, deg):                              # the whole leg, the blade taking a third of a front one's
        return _leg(S, chain, blade=deg / 3, shoulder=deg * 2 / 3) if has(chain, "blade") and has(chain, "shoulder") else _leg(S, chain, blade=deg, shoulder=deg, hip=deg)
    fold = {"front": _leg(S, front, shoulder=-35, elbow=-50, knee=95, fetlock=45), "hind": _leg(S, hind, hip=-35, stifle=60, hock=-70, fetlock=50)}
    half = {k: [(b, a, v / 2) for b, a, v in s] for k, s in fold.items()}
    if front:
        out.update({"front_forward_45": reach(front, -45), "front_back_40": reach(front, 40), "front_fold": fold["front"], "front_side_20": [(front[0], Y, -20 * out_(front))]})
        out.update({k: s for k, s in (("elbow_60", _leg(S, front, elbow=-60)), ("knee_90", _leg(S, front, knee=90))) if s})
    else:
        skipped.append("no front legs were found: front_*, elbow_60, knee_90")
    if hind:
        out.update({"hind_forward_45": reach(hind, -45), "hind_back_35": reach(hind, 35), "hind_fold": fold["hind"], "hind_side_25": [(hind[0], Y, -25 * out_(hind))]})
        out.update({k: s for k, s in (("stifle_60", _leg(S, hind, stifle=60)), ("hock_60", _leg(S, hind, hock=-60))) if s})
    else:
        skipped.append("no hind legs were found: hind_*, stifle_60, hock_60")
    more = [(kind, c) for kind in ("front", "hind") for c in p[kind][1:]] + [("mid", c) for c in p["mid"]]        # a third leg to a side, or one that has no fellow
    for k, (_, c) in enumerate(more, 1):
        out[f"mid{k}_forward_30"], out[f"mid{k}_back_30"] = [(c[0], X, -30)], [(c[0], X, 30)]
    if p["neck"]:
        out.update({"neck_down_50": _share(p["neck"], X, 50), "neck_up_25": _share(p["neck"], X, -25), "neck_turn_50": _share(p["neck"], Z, 50)})
    else:
        skipped.append("no neck or head was found: neck_*")
    if p["spine"]:
        out.update({"spine_arch_30": _share(p["spine"], X, 30), "spine_hollow_20": _share(p["spine"], X, -20),
                    "spine_bend_30": _share(p["spine"], Z, 30), "spine_twist_20": _share(p["spine"], Y, 20)})
    else:
        skipped.append("no spine bones lie between the root and the front legs: spine_*")
    if p["tail"]:
        out.update({"tail_up_60": _swing(S, p["tail"], Z, 60, Y), "tail_side_60": _swing(S, p["tail"], X, 60, Z)})
    else:
        skipped.append("no tail: tail_*")
    if p["ears"]:
        ears = p["ears"][0]
        out.update({"ears_back_40": both(_swing(S, ears, Y, 40, (0, 0, -1))), "ears_down_40": both(_swing(S, ears, (0.7, 0, -0.7), 40, Y))})
    else:
        skipped.append("no ears: ears_*")
    if p["jaw"]:
        out["jaw_open_20"] = [(p["jaw"], X, 20)]
    else:
        skipped.append("no jaw: jaw_open_20")
    for c in [*p["other"], *p["ears"][1:]]:
        stem = re.sub(r"[^\w.\-]", "_", c[0])                 # (a pose's name is its picture's too)
        out[f"{stem}_swing_25"], out[f"{stem}_sway_25"] = both(_swing(S, c, Y, 25, Z)), both(_swing(S, c, X, 25, Z))
    if alone := [n for c in (front, hind) for n in c if n not in two]:
        skipped.append(f"these leg bones have no fellow on the other side by name, {alone}: trot, leap_gather, leap_reach (both sides' legs move in them)")
    elif not (front and hind):
        skipped.append("front and hind legs are both needed: trot, leap_gather, leap_reach")
    else:
        out["trot"] = reach(front, -30) + _leg(S, front, knee=20) + over(reach(front, 28)) + reach(hind, 25) + over(reach(hind, -28) + _leg(S, hind, hock=-20))
        nose = lambda deg: _share(p["neck"], X, deg) if p["neck"] else []
        out["leap_gather"] = nose(12) + both(half["front"]) + both(reach(hind, -30) + _leg(S, hind, stifle=20))
        out["leap_reach"] = nose(-15) + both(reach(front, -50)) + both(reach(hind, 40))
    return out, skipped


GATE = ("front_fold", "hind_fold")                       # a cage whose legs have done these may be drawn again (artretopo_made)


def attach(S: dict) -> list:
    """the attachment test: where a limb joins the trunk, at its worst"""
    have = poses(S)[0]
    return [k for k in ("front_forward_45", "front_fold", "hind_back_35", "hind_fold", "neck_down_50", "leap_gather") if k in have]


def gate(S: dict) -> set:
    """the poses that show the limbs move: those the skeleton has, or every attachment pose where it has no legs"""
    return set(GATE) & set(attach(S)) or set(attach(S)) or {"rest"}


def close(S: dict, size: float) -> dict:
    """the close-ups: {pose, or pose#tag: (from where the camera looks, at what, how wide)}. The left leg is the one that moves, so it is
    seen from the left, a little from the front (a hind one from behind)"""
    p = S["parts"]; by = {b["name"]: b for b in S["bones"]}; j = p["joint"]; out = {}
    at = lambda c, *want: next((by[n]["head"] for w in want for n in c if j.get(n) == w), by[c[0]]["head"]); mean = lambda a, b: [(u + v) / 2 for u, v in zip(a, b)]
    left, behind, above = (1, -0.45, 0.15), (1, 0.45, 0.15), (0.7, -0.7, 0.6)
    if p["front"]:
        c = p["front"][0]; root = at(c, "shoulder")
        out.update({"front_forward_45": (left, root, 0.5 * size), "front_back_40": (left, root, 0.5 * size), "front_side_20": ((0.1, -1, 0.1), root, 0.5 * size),
                    "front_fold": (left, at(c, "elbow"), 0.45 * size), "elbow_60": (left, at(c, "elbow"), 0.4 * size), "knee_90": (left, at(c, "knee"), 0.4 * size)})
    if p["hind"]:
        c = p["hind"][0]; root = at(c, "hip")
        out.update({"hind_forward_45": (behind, root, 0.5 * size), "hind_back_35": (behind, root, 0.5 * size), "hind_side_25": ((0.1, 1, 0.1), root, 0.5 * size),
                    "hind_fold": (left, at(c, "stifle", "hock"), 0.45 * size), "stifle_60": (left, at(c, "stifle"), 0.4 * size), "hock_60": (left, at(c, "hock"), 0.4 * size)})
    if p["neck"]:
        n = mean(by[p["neck"][0]]["head"], by[p["neck"][-1]]["head"])
        out.update({"neck_down_50": (left, n, 0.6 * size), "neck_up_25": (left, n, 0.6 * size), "neck_turn_50": (above, n, 0.6 * size)})
    if p["tail"]:
        t = by[p["tail"][0]]["head"]; out.update({"tail_up_60": (behind, t, 0.4 * size), "tail_side_60": ((0.3, 1, 0.3), t, 0.4 * size)})
    if p["ears"]:
        h = by[p["head"]]["head"] if p["head"] else at(p["ears"][0]); out.update({"ears_back_40": (above, h, 0.35 * size), "ears_down_40": ((0.2, -1, 0.2), h, 0.35 * size)})
    if p["jaw"]:
        out["jaw_open_20"] = (left, by[p["jaw"]]["tail"], 0.3 * size)
    return out
