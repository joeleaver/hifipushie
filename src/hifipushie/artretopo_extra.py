"""Artist retopo: the bones a character may have beyond the standard ones: a tail, ears, eyelids (plain Python + numpy:
imported by the tools, and inside Blender as a sibling module). All optional, all in the rig's `joints`:

  "tail": [[x, y, z], ...]      root to tip, 2 points or more: a bone between each two, Tail1.. under Hips. One tail, where it is
                                (it need not lie on the centre line).
  "ears": [[x, y, z], ...]      the LEFT ear, root to tip: LeftEar1.. under Head, mirrored to the right.
  "lids": {"axis": [x, y, z], "upper": {"shut": deg, "wide": deg}, "lower": {...}, "c": [x, y, z], "R": radius}
                                the LEFT eye's, mirrored: LeftEyeLid (upper), LeftEyeLidLow (lower) under Head. Either lid may
                                be left out. axis: the hinge, across the eye (default: the eye's own, else straight across,
                                [1, 0, 0]; an eye that faces outward has a turned one, one set aslant a leaning one). shut / wide: degrees from rest to shut and to wide open.
                                c, R: only for an eyeball retopo_primitives does not know, or, where it knows several balls on a side (a
                                bead, a highlight), to say which is the eyeball: asked for, never guessed.
A LID TURNS ABOUT THE EYEBALL'S CENTRE: anywhere else it sinks into the ball or lifts off it on the way down, so a `c` off
the known left ball's centre is refused; the right lids turn about the right ball's own, which need be no exact mirror image. The bone's own x axis is the hinge, and a positive turn about it SHUTS the lid, upper
or lower, left or right.
THE HINGE IS ONE LINE FOR ALL (`hinged`). An eye set aslant says it where the eyeball is made, retopo_primitives eyes=[{c, R, "axis"}],
because the cage's lids and the press come before the joints and are shaped by it: Cage.lid, over_ball, the bones and the closed-lid
check all read it there. An eye that says none has a level one. Joints that lean more than AGREE from what the cage had are refused.

What follows them: a piece of its own rides its bone whole (retopo_primitives "bone": "LeftEyeLid"); body skin follows the
cage's groups `lid`, `lid_low`, `ear`, `tail` ({vertex: share}, both sides in one group). Bone heat is
no substitute: it left a tail's very tip two fifths on the hips, and cannot tell a lid from the brow. So a tail or ear with
neither is refused (`followed`); a lid with neither is named by the closed-lid check."""
from __future__ import annotations

import math

import numpy as np

try:
    from . import artretopo_skeleton as skeleton
except ImportError:                                 # inside Blender the modules lie side by side
    import artretopo_skeleton as skeleton

SIDES = (("Left", 1), ("Right", -1))
LIDS = {"upper": ("EyeLid", "lid"), "lower": ("EyeLidLow", "lid_low")}
SHUT, WIDE = 45.0, 15.0
AGREE = 5.0                         # degrees between two hinges that are still one: a lid pressed for a hinge that far off sinks 0.6 % of R deeper
OFF = 0.02                          # how far (x R) a lid's hinge may lie off the ball's centre
MIDDLE = 0.1                        # a ball whose centre lies this close (x R) to the middle is on neither side (a nose): an eye there would be one with its fellow


def _points(joints, key):
    try:
        P = np.asarray(joints[key], float)
    except (TypeError, ValueError):
        P = np.zeros(0)
    if P.ndim != 2 or P.shape[1] != 3 or len(P) < 2 or np.linalg.norm(np.diff(P, axis=0), axis=1).min() < 1e-6:
        raise ValueError(f'joints "{key}": a list of 2 or more different points [x, y, z] from the root to the tip')
    return P


def _hinge(axis, across=(1, 1, 1)):
    """the left lid's hinge as a unit vector, signed so that a positive turn brings what looks out of the eye down; and that
    level direction out of the eye. across: what turns the axis as it was given into the left eye's"""
    try:
        a = np.asarray(axis, float)
    except (TypeError, ValueError):
        a = np.zeros(0)
    if a.shape != (3,) or not np.isfinite(a).all() or np.linalg.norm(a) < 1e-9 or abs(a[2]) > (0.7 + 1e-9) * np.linalg.norm(a):
        raise ValueError(f'axis {axis} is not a hinge across an eye: give the line from corner to corner, [x, y, z], leaning 44 degrees '
                         "at most ([1, 0, 0] for a level eye that faces straight ahead)")
    a = a * across
    a = a / np.linalg.norm(a); out = np.cross(a, [0, 0, 1.0])
    if out @ [1, -1, 0] < 0:                    # the left eye looks ahead (-y), to the left (+x), or between
        a, out = -a, -out
    return a, out / np.linalg.norm(out)


def _apart(a, b) -> float:
    """degrees between two hinges, as lines"""
    return math.degrees(math.acos(min(1.0, abs(float(np.dot(a, b))))))


def hinged(eyes) -> list:
    """the eyes ([{c, R}], some with "axis": the line from corner to corner of THAT eye, either way along it), each axis a unit vector
    signed as the bones' x is: a positive turn about it shuts an upper lid. The eye across the midline from one that says its axis has
    the mirrored one; two that both say one and are no mirror images are refused (the bones are mirrored), and so are two on one side that
    would hand different ones to the eye across. An eye without stays without"""
    line = np.array([1, 1, 1.0]), np.array([-1, 1, 1.0]); right = [int(e["c"][0] < 0) for e in eyes]      # a line mirrors as a point does, a turn the other way
    left = [None if e.get("axis") is None else _hinge(e["axis"], line[r])[0] for e, r in zip(eyes, right)]; out = []
    for i, e in enumerate(eyes):
        own, by = left[i], None
        for j, f in enumerate(eyes):
            if left[j] is not None and right[i] != right[j] and np.linalg.norm(np.multiply(f["c"], line[1]) - e["c"]) < e["R"]:
                if by is not None and _apart(own, left[j]) > AGREE:
                    raise ValueError(f"the balls at {np.round(by['c'], 3).tolist()} and {np.round(f['c'], 3).tolist()} lie over each other on one side, and their axes {by['axis']} and "
                                     f"{f['axis']} differ: the eye across from them, at {np.round(e['c'], 3).tolist()}, can mirror only one. Give \"axis\" to the eyeball "
                                     "alone, or the same one to both")
                if own is not None and _apart(own, left[j]) > AGREE:
                    raise ValueError(f"the eyes at {np.round(e['c'], 3).tolist()} and {np.round(f['c'], 3).tolist()}: their axes {e['axis']} and {f['axis']} are no mirror "
                                     "images of each other, and the lids' bones are: give the left eye's alone")
                own, by = (left[j], f) if own is None else (own, by)
        out.append(e if own is None else {**e, "axis": (own * [1, -1, -1] if right[i] else own).tolist()})
    return out


def above(axis) -> np.ndarray:
    """the way up that is square to a hinge: where an upper lid comes from. Straight up for a level one, or none"""
    if axis is None:
        return np.array([0, 0, 1.0])
    h = np.asarray(axis, float); u = np.array([0, 0, 1.0]) - h[2] * h; return u / np.linalg.norm(u)


def _agreed(spec, ball, side):
    """the left lid's hinge the joints ask for, or else the eye's own; refused where the cage's lids were shaped for another"""
    own = None if ball is None or ball.get("axis") is None else np.asarray(ball["axis"]) * ([1, 1, 1] if side == "Left" else [1, -1, -1])
    if spec.get("axis") is None:
        return _hinge((1, 0, 0) if own is None else own)
    a, out = _hinge(spec["axis"]); off = 0 if ball is None else math.degrees(math.asin(min(1, abs(a[2])))) if own is None else _apart(a, own)
    if off > AGREE:
        had = "a level one: retopo_primitives was given no axis for the eyes" if own is None else f"the eye's own, {own.round(3).tolist()} in retopo_primitives"
        raise ValueError(f'joints "lids": axis {spec["axis"]} leans {off:.0f} degrees from the hinge the cage and the press shaped the lids for ({had}). Turned about another, '
                         "they sink into the ball and leave the eye's corners. Say it once, there: retopo_primitives eyes=[{c, R, \"axis\": [x, y, z]}, ...] with the other "
                         'arguments as before, then retopo_cage, retopo_press and the bake again, and leave "axis" out here; or, if the eye\'s own is right, just leave it out')
    return a, out


def _typed(c) -> list:
    """a centre as a message gives it, to be typed back: to the micrometre, well within OFF of a ball of 1 mm"""
    return np.round(np.asarray(c, float), 6).tolist()


def _listed(balls):
    return "; ".join(f"c {_typed(e['c'])} R {_typed(e['R'])}" for e in balls)


def _left(balls, want, R, others):
    """the ball the left lids hang on: the only one of its side, or the one the joints' c (and R, where two share a centre) say. Which of
    several is the eye can't be told from the balls: a bead or a highlight is a ball too. others: how many lie on the right"""
    if not balls:
        return None
    ball = _said(balls, want, R, "Left") if len(balls) > 1 else balls[0]; off = 0 if want is None else np.linalg.norm(want - ball["c"])
    if off > OFF * ball["R"]:
        if len(balls) > 1:
            raise ValueError(f'joints "lids": c {_typed(want)} is no ball\'s centre: the nearest on the left side is {off * 1000:.1f} mm off, and a lid hinged off '
                             f"its ball's centre sinks into it as it turns. The balls there: {_listed(balls)}. Give the centre of the one that is the eyeball")
        raise ValueError(f'joints "lids": c is {off * 1000:.1f} mm off the left eyeball\'s centre {_typed(ball["c"])}: a lid '
                         "hinged there sinks into the ball as it turns. " + ("Give that centre" if others > 1 else "Leave c out"))
    return ball


def _right(balls, want, left, R):
    """the right eyeball: the only ball of its side, or the one across from the left eye. The lids turn about its OWN centre, so it need be no exact
    mirror image; one that is not clearly the left one's fellow is refused. want: the joints' c, left: the left ball"""
    if not balls or want is None:
        return _said(balls, want, R, "Right") if len(balls) > 1 else balls[0] if balls else None
    c, r = (want, R) if left is None else (left["c"], left["R"]); c = np.multiply(c, [-1, 1, 1])
    if left is None and min(np.linalg.norm(c - e["c"]) / e["R"] for e in balls) > OFF:
        raise ValueError(f'joints "lids": no left eyeball is known, and c {_typed(want)} is not across from a ball on the right side ({_listed(balls)}): '
                         "give retopo_primitives the left eyeball, or c as the mirror image (x turned round) of the right eyeball's centre")
    off = [np.linalg.norm(c - e["c"]) + (0 if r is None else abs(float(r) - e["R"])) for e in balls]; k = int(np.argmin(off)); rest = off[:k] + off[k + 1:]
    apart = np.linalg.norm(c - balls[k]["c"]); astray = apart >= balls[k]["R"]
    if astray or (rest and off[k] > OFF * balls[k]["R"] and 2 * off[k] > min(rest)):
        why = f"the likeliest lies {apart * 1000:.1f} mm from there, its own radius or more" if astray else "two fit about as well"
        whose, keep = (("c", "give the left eyeball (none is known)") if left is None else ("the left one", "keep the left eyeball"))
        raise ValueError(f'joints "lids": which ball on the right side ({_listed(balls)}) is the eye across from {whose} can\'t be told: its centre should be near '
                         f"{_typed(c)}, the mirror image of {whose}, and {why}. Say it in retopo_primitives, not here: in eyes=[...] {keep} and give one right eyeball, "
                         f'fitted to the sculpt\'s right eye, its centre less than its radius from there (the mirror image itself: {{"c": {_typed(c)}'
                         + ("" if r is None else f', "R": {_typed(r)}') + "}), leaving out the balls there that are no eye; the other arguments as before. Then retopo_cage, "
                         "retopo_press and the bake again")
    return balls[k]


def _said(balls, want, R, side):
    """the one of several balls of a side that c and R say"""
    listed = _listed(balls)
    if want is None:
        raise ValueError(f'joints "lids": {len(balls)} balls lie on the {side.lower()} side ({listed}): say which one the lids turn about: "c": [x, y, z] in '
                         '"lids", the LEFT eyeball\'s centre (the right one is the ball across from it)')
    far = [np.linalg.norm(want - e["c"]) for e in balls]; near = [e for e, d in zip(balls, far) if d <= OFF * e["R"]]
    if len(near) > 1 and R is None:
        raise ValueError(f'joints "lids": {len(near)} balls on the {side.lower()} side have their centre at c ({listed}): give the eyeball\'s "R" in "lids" as well')
    return min(near, key=lambda e: abs(float(R) - e["R"])) if len(near) > 1 else balls[int(np.argmin(far))]


def _lids(spec, eyes) -> tuple[list, dict]:
    if not isinstance(spec, dict) or not any(k in spec for k in LIDS) or set(spec) - {*LIDS, "axis", "c", "R"}:
        raise ValueError('joints "lids": {"axis": [x, y, z], "upper": {"shut": deg, "wide": deg}, "lower": {...}}, one lid or both')
    turn = {}
    for k in LIDS:
        if k in spec:
            v = spec[k] or {}; t = {"shut": float(v.get("shut", SHUT)), "wide": float(v.get("wide", WIDE))}; turn[k] = t
            if set(v) - {"shut", "wide"} or not 0 < t["shut"] <= 180 or not 0 <= t["wide"] <= 90:
                raise ValueError(f'joints "lids" {k}: {{"shut": 0-180, "wide": 0-90}}, both degrees from the rest pose, both positive')
    bones, balls, eyes = [], {}, hinged(eyes)
    for side, sg in SIDES:
        flip = np.array([sg, 1, 1]); mine = [e for e in eyes if e["c"][0] * sg > MIDDLE * e["R"]]
        want = None if spec.get("c") is None else np.asarray(spec["c"], float) * flip
        ball = _left(mine, want, spec.get("R"), sum(e["c"][0] < -MIDDLE * e["R"] for e in eyes)) if sg > 0 else _right(
            mine, spec.get("c"), known, spec.get("R"))
        known = ball
        if ball is not None:
            c, R = np.asarray(ball["c"], float), float(ball["R"])
        elif want is None or not spec.get("R"):
            raise ValueError(f'joints "lids": no {side.lower()} eyeball is known: give retopo_primitives eyes=[{{c, R}}], or "c" and "R" here')
        else:
            c, R = want, float(spec["R"])
        axis, out = _agreed(spec, ball, side); x, look = axis * [1, sg, sg], out * flip                     # a turn mirrors as a turn does
        balls[side] = {"c": c.tolist(), "R": R, "look": look.tolist(), "axis": x.tolist()}
        bones += [{"bone": side + LIDS[k][0], "parent": "Head", "head": c.tolist(), "tail": (c + look * R * 1.1).tolist(),
                   "x": (x if k == "upper" else -x).tolist()} for k in LIDS if k in turn]
    return bones, {"turn": turn, "eyes": balls}


def resolve(joints: dict, eyes=()) -> dict:
    """the joints with `extra` (the bones to build, in order) and `lids` worked out, everything checked; unchanged when
    there is no tail, ear or lid. eyes: props.json's [{c, R}]"""
    J = dict(joints); extra = []
    if "tail" in J:
        P = _points(J, "tail")
        extra += [{"bone": f"Tail{k + 1}", "parent": f"Tail{k}" if k else "Hips", "head": P[k].tolist(), "tail": P[k + 1].tolist()}
                  for k in range(len(P) - 1)]
    if "ears" in J:
        P = _points(J, "ears")
        if P[0, 0] <= 0:
            raise ValueError(f'joints "ears": the root is at x = {P[0, 0]}: give the LEFT ear (+x), the right one is mirrored')
        extra += [{"bone": f"{s}Ear{k + 1}", "parent": f"{s}Ear{k}" if k else "Head", "head": (P[k] * [g, 1, 1]).tolist(),
                   "tail": (P[k + 1] * [g, 1, 1]).tolist()} for s, g in SIDES for k in range(len(P) - 1)]
    if "lids" in J:
        bones, J["lids"] = _lids(J["lids"], eyes); extra += bones
    return {**J, "extra": extra} if extra else J


def followed(joints: dict, groups: dict, pieces=()) -> list:
    """refuse a tail or ears that nothing would follow, and say when only a piece does. groups: low_groups.json; pieces: the
    props.json cut_parts ([{name, bone}]). A prop on such a bone (a bow, an earring) is no tail: it does not count"""
    said = []
    for bones, group, sg, _, _ in chains(joints):
        if np.any(groups.get(group, 0)):
            continue
        own = [p["name"] for p in pieces if p.get("bone") in bones]
        if own:
            said.append(f"{bones[0]}..: only the piece(s) {', '.join(own)} follow; the body's skin does not. If the {group} is body skin, draw the cage group `{group}`")
        else:
            raise ValueError(f'joints "{"ears" if sg else "tail"}": nothing follows {bones[0]}: the cage has no group `{group}`. In the cage '
                             f'code set c.groups["{group}"] = {{vertex: 1, ... , 0.5 on the root ring}}, then retopo_cage, retopo_press and the '
                             f'bake again; or make it a piece of its own (retopo_primitives parts, "bone": "{bones[0]}")')
    return said


def chains(joints: dict) -> list:
    """[(bones in order, cage group, side's sign or 0, the bone they hang from, the points)] of the tail and the ears; of a
    skeleton given as named bones, those with a group"""
    if "skeleton" in joints:
        return skeleton.drawn(joints["skeleton"])
    by = {e["bone"]: e for e in joints.get("extra", [])}; out = []
    for stem, group, sg, home in (("Tail", "tail", 0, "Hips"), ("LeftEar", "ear", 1, "Head"), ("RightEar", "ear", -1, "Head")):
        names = [f"{stem}{k}" for k in range(1, len(by) + 1) if f"{stem}{k}" in by]
        if names:
            out.append((names, group, sg, home, [by[n]["head"] for n in names] + [by[names[-1]]["tail"]]))
    return out


# ---- weights
def along(P, line) -> np.ndarray:
    """(point, bone): each point's share of the bones of a chain, by where it lies along the chain: whole on a bone at its
    middle, handed over evenly to the next one's middle"""
    P, L = np.asarray(P, float), np.asarray(line, float); d = np.diff(L, axis=0); size = np.linalg.norm(d, axis=1)
    at = np.r_[0, np.cumsum(size)]; t = np.clip(np.einsum("nki,ki->nk", P[:, None] - L[:-1], d) / size ** 2, 0, 1)
    k = np.linalg.norm(P[:, None] - (L[:-1] + t[..., None] * d), axis=2).argmin(1); s = at[k] + t[np.arange(len(P)), k] * size[k]
    mid = (at[1:] + at[:-1]) / 2; eye = np.eye(len(mid))
    return np.stack([np.interp(s, mid, eye[j]) for j in range(len(mid))], 1)


def ramp(t, lo, hi):
    u = np.clip((np.asarray(t, float) - lo) / (hi - lo), 0, 1); return u * u * (3 - 2 * u)


def give(W, cols, share, home, leave=()) -> np.ndarray:
    """W (vertex, bone) with `share` (vertex, len(cols)) on the bones `cols`, and what was there scaled into the rest. leave: bones
    that lose their hold as the share grows, to `home`: at a half they have none (a tail's root does not follow the thighs)"""
    W = W.copy(); share = share / np.maximum(share.sum(1, keepdims=True), 1); t = share.sum(1); on = t > 1e-3; share = share * on[:, None]
    W[:, cols] = 0; leave = list(leave)
    gone = W[:, leave] * np.minimum(1, 2 * t * on)[:, None]; W[:, leave] -= gone; W[:, home] += gone.sum(1)
    rest = W.sum(1); W[on & (rest < 1e-6), home] = 1
    W[on] *= ((1 - t[on]) / W[on].sum(1))[:, None]; W[:, cols] = share
    return W


CLEAR = 0.03                         # how far (x R) a lid's outer face is held off the ball: more than the sag of LOD1's edges across it
CORNER = (0.45, 0.65)                # a lid's corners: from here to there along its hinge (x R)


def over_ball(P, N, share, balls, beside=None, up=1, clear=CLEAR, turn=SHUT) -> np.ndarray:
    """P with the lids' skin kept clear of the eyeball (balls: [{c, R}], each point's nearest; "axis" where the
    eye is set aslant: `hinged`), moved only along the ball's own
    radius. Subdividing draws a coarse half shell inside the ball it was drawn round, pinned or not, and the ball then shows
    through the lid at every turn.
      the outer face and the edge: `clear` x R outside, at least.
      the lining behind the edge, within `clear` of the ball's surface: that far inside it. Flush, it flickers through the ball.
      the hand-over (share between 0 and 1, and the skin `beside` it: a mask) on the side the lid comes from (up: 1 an upper lid,
        -1 a lower): further out, because a point shared between the head and a lid turned by `turn` is drawn inward, to the
        middle of a chord. A shut lid leaves it bare under the brow. Deeper skin stays: it is hidden. Less at the lid's corners, the
        ends of its hinge: turning draws in only what lies square to the hinge, and the skin beside the eye lies nearly on the ball. Held as
        far out there as in the middle, the hand-over came through that skin as the lid went down: a flap at the eye's corner."""
    P, N, share = np.asarray(P, float), np.asarray(N, float), np.clip(np.asarray(share, float), 0, 1)
    if not len(balls):
        return P.copy()
    C_, R_ = np.array([b["c"] for b in balls], float), np.array([b["R"] for b in balls], float)
    balls = hinged(balls); k = (np.linalg.norm(P[:, None] - C_, axis=2) / R_).argmin(1); d = P - C_[k]; r = np.linalg.norm(d, axis=1); u = d / np.maximum(r, 1e-9)[:, None]
    r = r / R_[k]; face = (N * u).sum(1); whole = ramp(share, 0.9, 1.0); part = (share > 0.01) if beside is None else (share > 0.01) | np.asarray(beside, bool)
    drawn = np.abs(1 - share + share * np.exp(1j * math.radians(turn)))
    out = whole * ramp(face, -0.1, 0.3) * (r > 0.8) * np.maximum(1 + clear - r, 0)
    tuck = whole * ramp(-face, 0.1, 0.5) * (r < 1 + clear) * np.minimum(1 - clear - r, 0)
    end, rise = np.zeros(len(P)), u[:, 2].copy()              # how far along the hinge, and how far up square to it
    for b in np.unique(k):
        h = balls[b].get("axis")
        if h is not None:
            end[k == b] = np.abs(u[k == b] @ h); rise[k == b] = u[k == b] @ above(h); continue
        lid = (k == b) & (share > 0.9) & (r > 0.8) & (r < 1.3) & (np.abs(face) > 0.3)
        if lid.any():                                       # the eye says none: level, and square to the way the lid lies from the ball's centre
            m = u[lid].mean(0); h = np.array([-m[1], m[0], 0.0]); h /= max(np.linalg.norm(h), 1e-9); end[k == b] = np.abs(u[k == b] @ h)
    to = (1 + clear * (1 - ramp(end, *CORNER))) / np.sqrt(end ** 2 + (1 - end ** 2) * drawn ** 2)          # only what lies square to the hinge is drawn in
    over = part * (1 - whole) * ramp(rise * up, 0.3, 0.5) * ramp(r, 0.7, 0.85) * np.maximum(to - r, 0)
    return P + u * ((out + tuck + over) * R_[k])[:, None]


# ---- poses
def poses(joints: dict) -> dict:
    """the range of motion's poses for these bones: only what the rig has"""
    out = {}
    for names, group, sg, _, line in chains(joints):
        if sg < 0:
            continue
        d = np.subtract(line[-1], line[0]); d = d / np.linalg.norm(d); n = len(names)

        def swing(to, deg, spare):                      # turned toward a direction, the same step at every joint
            a = np.cross(d, to); a = np.cross(d, spare) if np.linalg.norm(a) < 0.2 else a
            return [(b, tuple((a / np.linalg.norm(a)).round(6).tolist()), deg / n) for b in names]
        if group == "tail":
            out["tail_up_90"] = swing((0, 0, 1.0), 90, (0, 1.0, 0)); out["tail_side_90"] = swing((1.0, 0, 0), 90, (0, 1.0, 0))
        else:
            for k, to, spare in (("ears_back_40", (0, 1.0, 0), (0, 0, -1.0)), ("ears_down_40", (0.7, 0, -0.7), (0, 1.0, 0))):
                left = swing(to, 40, spare)
                out[k] = left + [("Right" + b[4:], (a[0], -a[1], -a[2]), v) for b, a, v in left]
    if "turn" in (joints.get("lids") or {}):
        out.update({f"lids_{k}": lids_at(joints, v) for k, v in (("half", 0.5), ("shut", 1.0), ("wide", -1.0))})
    return out


def lids_at(joints: dict, part: float) -> list:
    """the lids `part` of the way from rest to shut (1) or to wide open (-1)"""
    return [(s + LIDS[k][0], "lx", part * t["shut" if part > 0 else "wide"]) for k, t in joints["lids"]["turn"].items() for s, _ in SIDES]


# ---- the closed-lid check, in words
ROUND = 0.004                        # how far (x R) off one ball the nearer 60 % of an eyeball's points may lie


def _sphere(Q):
    m = Q.mean(0); q = np.linalg.lstsq(np.c_[2 * (Q - m), np.ones(len(Q))], ((Q - m) ** 2).sum(1), rcond=None)[0]
    return q[:3] + m, float(np.sqrt(max(q[3] + q[:3] @ q[:3], 0)))


def sphere_of(P):
    """(centre, radius) of the ball most of the points lie on (an eyeball may be drawn in where the skin covers it, or be cut off at
    the back): from all of them and from 40 handfuls, each fitted again to the nearer 60 % until that settles; the best. None when
    they lie on no ball: a reshaped eyeball fits some other ball a little everywhere, and a check against that one is wrong"""
    P = np.asarray(P, float); rng = np.random.default_rng(0); many = max(4, int(0.6 * len(P))); best = (np.inf, None, 1.0)
    if len(P) < 8:
        return None
    for start in [np.arange(len(P))] + [rng.choice(len(P), 6, replace=False) for _ in range(40)]:
        keep = start
        for _ in range(20):
            c, R = _sphere(P[keep]); far = np.abs(np.linalg.norm(P - c, axis=1) - R); new = np.sort(np.argsort(far)[:many])
            if np.array_equal(new, keep):
                break
            keep = new
        off = float(np.sort(far)[:many].max())
        if off < best[0]:
            best = (off, c, R)
    off, c, R = best
    return (c, R) if off <= ROUND * R else None


SEEN, CUT = 0.5, 0.01                # % of the ball still seen that counts as shut; how deep (x R) a lid may sink or lift


def lid_lines(rep: dict) -> list:
    """what blender_artretopo_lids measured, as lines to act on"""
    L = []
    for side, r in rep.items():
        s, R = r["seen"], r["R_mm"]
        L.append(f"LIDS {side.lower()}: of the eyeball {s['rest']} % is seen at rest, {s['half']} % half shut, {s['shut']} % shut, {s['wide']} % wide "
                 f"open; the lid sinks {r['sinks_mm']} mm into the ball and lifts {r['lifts_mm']} mm off it at most (ball radius {R} mm)")
        if r["loose"]:
            L.append(f"  NOTHING FOLLOWS {', '.join(r['loose'])}: draw the lid's vertices as c.groups[\"lid\"] (upper) / [\"lid_low\"] in the cage, or "
                     "give a lid that is its own piece that \"bone\" in retopo_primitives; then retopo_armature")
            continue
        t = r["through"]
        if max(t.values()) > SEEN:
            L.append(f"  THE BALL POKES THROUGH THE LID ({', '.join(f'{k} {v} %' for k, v in t.items() if v)}, by up to {r['poke_mm']} mm): the lid's skin lies inside the ball. "
                     f"No angle cures it: press again (retopo_press holds the cage's lid groups outside every eyeball retopo_primitives knows; one known only from the joints' c and R it cannot), or give the skin that shows it the lid's "
                     "share; then press and bake again")
        if s["shut"] - t["shut"] > SEEN:
            b = r["best"]; turns = ", ".join(f"{k} shut {v}" for k, v in b["turn"].items())
            L.append(f"  NOT SHUT: the ball shows {r['where']}. " + (
                f"Turned further it does: joints lids {turns}" if b["seen"] <= SEEN and b["part"] > 1 else
                f"It was shut at {turns} and has turned past: set that" if b["seen"] <= SEEN else
                f"No turn shuts it (least {b['seen']} % at {turns}): the lid is too small. Carry its skin or piece further back under the "
                "brow and out to the corners, or add the other lid"))
        elif r["best"]["part"] < 0.8:
            L.append("  It is shut long before: joints lids " + ", ".join(f"{k} shut {v}" for k, v in r["best"]["turn"].items()) + " is enough")
        if r["sinks_mm"] > CUT * R:
            L.append(f"  CUTS INTO THE BALL ({r['sinking']} points, deepest {r['sinks_pose']}, at {r['sinks_at']}): skin shared between lid and head is drawn "
                     "inward as it turns. Give the lid's whole face share 1 and let the hand-over lie off the ball, under the brow; or it is "
                     "a piece on the wrong bone")
        if r["lifts_mm"] > CUT * R:
            L.append(f"  GAPES: the lid lifts off the ball ({r['lifts_pose']}): it does not turn about the ball's centre: check the eyeball's c and "
                     "R in retopo_primitives against the ball itself")
        if s["wide"] <= s["rest"] and any(t for t in r["wide_deg"].values()):
            L.append("  Wide open shows no more of the ball than rest: the brow covers it; give a smaller wide, or 0")
    return L
