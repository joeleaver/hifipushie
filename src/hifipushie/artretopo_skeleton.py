"""Artist retopo: a skeleton given as named bones (retopo_armature bones=[...]): an animal, any number of legs, a rig a game has
already. Plain Python + numpy: imported by the tools, and inside Blender as a sibling module.

  bones: [{"name", "parent" (null for the root), "head": [x, y, z], "tail": [x, y, z], "skin": bool, "group": str, "joint": str}]
Metres, z up, facing -y, the creature's left at +x, in the sculpt's frame. The names, the parents and the heads are kept exactly.
  tail    where the bone ends. Left out: the next bone of its name (spine_01 -> spine_02 -> spine_end), else its only child, else
          the child most in line with it. A last bone has none to go to: give it, or end the chain with a marker.
  skin    false: a marker or a root that carries no skin. Bones named ..._end / End / tip / nub without children are markers by
          themselves, and so is a root that lies outside the body.
  group   the cage group (c.groups) that draws which skin follows this bone; bones in a row with the same group share it by place.
  joint   what the bone turns (JOINTS), where the reading from the shape (`read`) would be wrong.
Left and right: a name with an L / R, Left / Right, or a leg's two letters (FL / FR, HL / HR, RL / RR, LF / RF, LH / RH, ...) in it is the
pair of the one with the other. Only left ones given: the right ones are made. One without its fellow is said (`alone`). The legs, the neck, the tail and the ears are read from where the bones lie and said in the answer.

`resolve` gives {"bones": [...parents first, "pair" and "skin" filled in], "parts": read's, "notes": [...]}; it is kept in the
rig's joints as "skeleton", and what a two-legged rig assumes is asked of it instead: `drawn` (cage groups), `limbs` (chains)."""
from __future__ import annotations

import re

import numpy as np

KEYS = {"name", "parent", "head", "tail", "skin", "group", "joint"}
FRONT = {5: ("blade", "shoulder", "elbow", "knee", "fetlock"), 4: ("shoulder", "elbow", "knee", "fetlock"),
         3: ("shoulder", "elbow", "knee"), 2: ("shoulder", "knee"), 1: ("shoulder",)}
HIND = {5: ("hip", "stifle", "hock", "fetlock", "toe"), 4: ("hip", "stifle", "hock", "fetlock"), 3: ("hip", "stifle", "hock"),
        2: ("hip", "hock"), 1: ("hip",)}
JOINTS = ("blade", "shoulder", "elbow", "knee", "fetlock", "toe", "hip", "stifle", "hock", "head", "jaw", "neck", "spine", "tail", "ear", "other")
# a leg's two letters: front / hind / back / rear with left / right, either first ("RL" is the rear left, "LR" the left rear: both go with "RR")
_LEGS = [(a, b) for q in "FHBR" for a, b in ((f"{q}L", f"{q}R"), (f"L{q}", f"R{q}"))]
_OTHER = {}                                              # {a word for a side: the words for the other, the likelier first}
for _a, _b in [("L", "R"), ("LEFT", "RIGHT"), ("Left", "Right"), *_LEGS]:
    for _p, _q in {(_a, _b)} if "B" in _a else {(_a, _b), (_a.lower(), _b.lower())}:        # ("rb_hips", "bl_ear": prefixes of other things)
        _OTHER.setdefault(_p, []).append(_q); _OTHER.setdefault(_q, []).append(_p)
_LEFT = {"l", "left", *(a.lower() for a, _ in _LEGS)}
_CODES = "|".join(sorted((w for w in _OTHER if w.isupper() and len(w) < 3), key=len, reverse=True))
_SIDE = re.compile(rf"(?<![A-Za-z])({'|'.join(sorted(_OTHER, key=len, reverse=True))})(?![A-Za-z])|^(Left|Right|left|right)(?=[A-Z])"
                   rf"|(?<=[a-z0-9])(Left|Right)(?![a-z])|(?<=[a-z])({_CODES})(?![A-Za-z])")
_END = re.compile(r"(?:^|[._\- ]|(?<=[a-z0-9]))(end|End|END|tip|Tip|nub|Nub)$")
_LAST = re.compile(r"[._\- ]?(\d+|end|End|END|tip|Tip|nub|Nub)$")
MIDDLE = 0.02           # of the skeleton's largest side: a bone this close to x = 0 lies on the middle


def side_of(name: str) -> str | None:
    """"left" / "right" by the name, or None"""
    m = _SIDE.search(name); return None if not m else "left" if m.group(0).lower() in _LEFT else "right"


def other(name: str, among=()) -> str | None:
    """the name of the bone across, or None; where two would do (RR: RL or LR), the one that is `among` the names"""
    m = _SIDE.search(name); could = [name[:m.start()] + w + name[m.end():] for w in _OTHER[m.group(0)]] if m else [None]
    return next((n for n in could if n in among), could[0])


def _alone(bones, size) -> list:
    """what is said of bones without a fellow across: the sided ones, and those off the middle whose names say no side"""
    few = lambda L: ", ".join(map(repr, L[:8])) + (f" and {len(L) - 8} more" if len(L) > 8 else ""); off = MIDDLE * size
    one = [b["name"] for b in bones if side_of(b["name"]) and not b["pair"]]; none = [b["name"] for b in bones if not side_of(b["name"]) and abs(b["head"][0]) > off]
    out = []
    if one:
        out.append(f"no bone is the other side's fellow of {few(one)} ({other(one[0])!r} is not there): a missing bone or a misspelt name? Such a bone is posed "
                   "and fitted by itself, and what needs both sides is not run")
    if none:
        out.append(f"{few(none)} lie off the middle and their names say no side: they have no fellow across. Names pair by L / R, Left / Right, FL / FR, HL / HR "
                   "standing apart (leg_FL_01, leg.L, LeftLeg)")
    return out


def _point(b, key):
    try:
        p = np.asarray(b[key], float)
    except (TypeError, ValueError):
        p = np.zeros(0)
    if p.shape != (3,) or not np.isfinite(p).all():
        raise ValueError(f'bone {b["name"]!r}: "{key}" is a point [x, y, z] in metres, not {b[key]!r}')
    return p.tolist()


def _taken(bones) -> list:
    """the bones as given, each checked by itself"""
    if not isinstance(bones, (list, tuple)) or not bones:
        raise ValueError('bones: a list of {"name", "parent", "head": [x, y, z], "tail"?: [x, y, z]}, the root\'s parent null')
    out, seen = [], set()
    for k, b in enumerate(bones):
        if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not b["name"].strip() or "head" not in b:
            raise ValueError(f'bone {k}: {{"name", "parent", "head": [x, y, z]}} are needed, not {b!r}')
        n = b["name"]; odd = set(b) - KEYS
        if odd:
            raise ValueError(f"bone {n!r}: unknown {sorted(odd)}; a bone has {sorted(KEYS)}")
        if n in seen:
            raise ValueError(f"bone {n!r} is given twice")
        if len(n.encode()) > 63 or any(ord(c) < 32 for c in n):
            raise ValueError(f"bone {n!r}: a name is one line of at most 63 bytes (Blender cuts the rest off)")
        if b.get("joint") is not None and b["joint"] not in JOINTS:
            raise ValueError(f'bone {n!r}: joint {b["joint"]!r} is none of {list(JOINTS)}')
        if b.get("skin") is not None and not isinstance(b["skin"], bool):
            raise ValueError(f'bone {n!r}: "skin" is true or false')
        if not isinstance(b.get("parent"), (str, type(None))):
            raise ValueError(f'bone {n!r}: "parent" is the name of one bone, or null for the root, not {b["parent"]!r}')
        seen.add(n)
        out.append({"name": n, "parent": b.get("parent") or None, "head": _point(b, "head"),
                    **({"tail": _point(b, "tail")} if b.get("tail") is not None else {}),
                    **{q: b[q] for q in ("skin", "group", "joint") if b.get(q) is not None}})
    return out


def _mirrored(bones, notes) -> list:
    sides = {side_of(b["name"]) for b in bones}
    if "left" not in sides or "right" in sides:
        return bones
    flip = lambda p: [-p[0], p[1], p[2]]; made = []
    for b in bones:
        if side_of(b["name"]) == "left":
            up = b["parent"]
            made.append({**b, "name": other(b["name"]), "parent": other(up) if up and side_of(up) == "left" else up, "head": flip(b["head"]),
                         **({"tail": flip(b["tail"])} if "tail" in b else {})})
    notes.append(f"only left bones were given: {len(made)} right ones made as their mirror images")
    return bones + made


def _ordered(bones) -> list:
    """parents before their children, otherwise as given"""
    by = {b["name"]: b for b in bones}
    for b in bones:
        if b["parent"] and b["parent"] not in by:
            raise ValueError(f'bone {b["name"]!r}: its parent {b["parent"]!r} is not among the bones')
    roots = [b["name"] for b in bones if not b["parent"]]
    if len(roots) != 1:
        raise ValueError(f"one bone has no parent, the root; here {len(roots)}: {roots}" + ("" if roots else " (the parents go round in a circle)"))
    out, done = [], set()
    while len(out) < len(bones):
        ready = [b for b in bones if b["name"] not in done and (not b["parent"] or b["parent"] in done)]
        if not ready:
            raise ValueError(f"the parents go round in a circle: {[b['name'] for b in bones if b['name'] not in done]}")
        out += ready; done |= {b["name"] for b in ready}
    return out


def _children(bones) -> dict:
    kids = {b["name"]: [] for b in bones}
    for b in bones:
        if b["parent"]:
            kids[b["parent"]].append(b)
    return kids


def _next(b, kids, by):
    """the child a bone runs to"""
    stem = lambda n: _LAST.sub("", n)
    same = [k for k in kids if stem(k["name"]) == stem(b["name"])]
    if same:
        num = lambda k: int(m.group(1)) if (m := _LAST.search(k["name"])) and m.group(1).isdigit() else 10 ** 9
        return min(same, key=num)
    if len(kids) == 1:
        return kids[0]
    up = by.get(b["parent"]); h = np.array(b["head"])
    along = h - up["head"] if up else np.array([0, -1.0, 0]); size = np.linalg.norm(along) or 1
    lean = lambda k: float((np.array(k["head"]) - h) @ along / size / (np.linalg.norm(np.array(k["head"]) - h) or 1))
    return max(kids, key=lean)


def _tails(bones):
    by = {b["name"]: b for b in bones}; kids = _children(bones); lost = []
    for b in bones:
        mine = kids[b["name"]]; h = np.array(b["head"])
        if not mine and _END.search(b["name"]):
            b.setdefault("skin", False)
        if "tail" not in b:
            if mine:
                b["tail"] = list(_next(b, [k for k in mine if np.linalg.norm(np.array(k["head"]) - h) > 1e-4] or mine, by)["head"])
            elif b.get("skin") is False:                 # a marker: a short stub on along its parent
                up = np.array(by[b["parent"]]["head"]) if b["parent"] else h - [0, 0, 1.0]; d = h - up; size = np.linalg.norm(d)
                b["tail"] = (h + (d / size * 0.2 * size if size > 1e-6 else np.array([0, 0, 0.02]))).tolist()
            else:
                lost.append(b["name"])
        if "tail" in b and np.linalg.norm(np.array(b["tail"]) - h) < 1e-4:
            raise ValueError(f'bone {b["name"]!r}: its head and its tail are the same point: give another "tail"')
    if lost:
        raise ValueError(f'the last bones of their chains, {lost}, have no "tail": give where each ends ([x, y, z]), or end the chain with a marker '
                         'bone named ..._end, or say "skin": false for one that carries none')


def resolve(bones, inside=None) -> dict:
    """the skeleton worked out (see the module's docstring). inside: a function of points -> which lie in the body; without it
    nothing is said of where the bones lie"""
    notes = []; B = _mirrored(_taken(bones), notes); B = _ordered(B); _tails(B); names = {b["name"] for b in B}
    for b in B:
        o = other(b["name"], names); b["pair"] = o if o in names else None
    P = np.array([b["head"] for b in B]); size = float(np.ptp(np.r_[P, [b["tail"] for b in B]], axis=0).max())
    wrong = [b["name"] for b in B if (s := side_of(b["name"])) and (b["head"][0] < -MIDDLE * size if s == "left" else b["head"][0] > MIDDLE * size)]
    if wrong:
        raise ValueError(f"bones named left lie at x < 0, or right ones at x > 0: {wrong[:8]}. The frame here is z up, facing -y, its LEFT at +x: a skeleton "
                         "that faces the other way is turned half round (x and y both change sign), one with y up as [x, -z, y]")
    notes += _alone(B, size)
    if inside is not None:
        within = np.asarray(inside(P), bool)
        for b, ok in zip(B, within):
            if not ok and not b["parent"] and "skin" not in b:
                b["skin"] = False; notes.append(f"the root bone {b["name"]!r} lies outside the body: it carries no skin (\"skin\": true makes it)")
        held = [(b["name"], ok) for b, ok in zip(B, within) if b.get("skin", True)]; out = [n for n, ok in held if not ok]
        if len(out) * 2 > len(held):
            raise ValueError(f"{len(out)} of the {len(held)} bones that carry skin start outside the body ({out[:8]}...): the skeleton is not in the sculpt's frame. "
                             "Metres, z up, facing -y, left at +x; retopo_look mesh=low shows where the body stands")
        if out:
            notes.append(f"these bones start outside the body, their skin may be poor: {out}")
    for b in B:
        b.setdefault("skin", True)
    if not any(b["skin"] for b in B):
        raise ValueError("no bone carries skin")
    for b in B:
        if b.get("group") and not b["skin"]:
            raise ValueError(f'bone {b["name"]!r} has a "group" and carries no skin: one or the other')
    out = {"bones": B, "parts": read(B), "notes": notes}
    if wild := [b["name"] for b in B if b["name"] not in out["parts"]["joint"] and b["skin"]]:
        out["parts"]["other"] += [[n] for n in wild]
    return out


# ---- what the bones are, from where they lie
def _down(b, kids) -> list:
    """the bones from b to the end of its chain, by the child each runs to"""
    out = [b]
    while kids[out[-1]["name"]]:
        t = np.array(out[-1]["tail"]); out.append(min(kids[out[-1]["name"]], key=lambda k: np.linalg.norm(np.array(k["head"]) - t)))
    return out


def read(B) -> dict:
    """{"front", "hind", "mid": [[bones of the LEFT leg], ...] (one-sided ones as they are), "neck", "spine", "tail": [bones], "head", "jaw":
    bone or None, "ears", "other": [[bones], ...], "joint": {bone: what it turns}}. Bones that carry no skin are left out.
    A leg: a chain off the middle that reaches the ground. The front ones stand nearest the head. The head: the end of the middle
    chain that goes farthest forward and up. The tail: the one that ends farthest back"""
    by = {b["name"]: b for b in B}; kids = _children(B); pts = np.array([p for b in B for p in (b["head"], b["tail"])])
    size = float(np.ptp(pts, axis=0).max()); floor, top = pts[:, 2].min(), pts[:, 2].max(); mid = lambda b: abs(b["head"][0]) <= MIDDLE * size
    said = {b["name"]: b["joint"] for b in B if b.get("joint")}; skin = lambda c: [b["name"] for b in c if b["skin"]]
    path = lambda b: ([*path(by[b["parent"]]), b] if b["parent"] else [b])
    central = [b for b in B if mid(b) and all(mid(q) for q in path(b))]; inner = {b["name"] for b in central}
    legs, loose = [], []
    for b in B:
        if b["name"] in inner or b["parent"] not in inner:
            continue
        c = _down(b, kids); low = min(q["tail"][2] for q in c)
        want = said.get(b["name"]); leg = low < floor + 0.15 * (top - floor) if want is None else want in FRONT[5] + HIND[5]
        (legs if leg and skin(c) else loose).append(c)
    ends = [b for b in central if not [k for k in kids[b["name"]] if k["name"] in inner]]; score = lambda b: b["tail"][2] - b["tail"][1]
    named = [b for b in central if b["skin"] and (said.get(b["name"]) == "head" or (not any(v == "head" for v in said.values()) and _LAST.sub("", b["name"]).lower().endswith("head")))]
    is_jaw = lambda b: said.get(b["name"]) == "jaw" or (b["name"] not in said and re.search(r"jaw|mandible", b["name"], re.I))
    front_end = named[0] if named else max([b for b in ends if not is_jaw(b)] or ends, key=score)
    line = [b for b in path(front_end) if b["skin"]]; head = line[-1] if line else None; on = {b["name"] for b in path(front_end)}
    jaw = next((b["name"] for b in central if b["skin"] and is_jaw(b)), None)
    left = [c for c in legs if c[0]["head"][0] > 0 or not c[0]["pair"]]
    left.sort(key=lambda c: np.mean([q["head"][1] for q in c])); kind = lambda c: next((said[q["name"]] for q in c if q["name"] in said), None)
    front = [c for c in left if kind(c) in ("blade", "shoulder", "elbow")]; hind = [c for c in left if kind(c) in ("hip", "stifle", "hock")]
    rest = [c for c in left if c not in front and c not in hind]
    if rest and not hind:
        last = max(np.mean([q["head"][1] for q in c]) for c in rest); hind = [c for c in rest if last - np.mean([q["head"][1] for q in c]) < 0.1 * size and c[0]["parent"] == rest[-1][0]["parent"]]
        rest = [c for c in rest if c not in hind]
    if rest and not front:
        first = rest[0]; front = [c for c in rest if c[0]["parent"] == first[0]["parent"] and np.mean([q["head"][1] for q in c]) - np.mean([q["head"][1] for q in first]) < 0.1 * size]
        rest = [c for c in rest if c not in front]
    joint = {}
    for group, table in ((front, FRONT), (hind, HIND)):
        for c in group:
            bones = skin(c); what = table[min(len(bones), 5)]
            for n, j in zip(bones, what + (what[-1],) * (len(bones) - len(what))):
                joint[n] = said.get(n, j)
    at = front[0][0]["parent"] if front else None; names = [b["name"] for b in line]
    if at in names:
        cut = names.index(at) + 1
    else:                                       # no front legs on the way to the head: the neck starts past the last leg's root
        cut = max([names.index(c[0]["parent"]) + 1 for c in left if c[0]["parent"] in names] or [1])
    cut = min(cut, max(len(names) - 1, 0)); spine, neck = names[1:cut], names[cut:]
    if said:                                    # what was said of a bone of the line wins
        spine = [n for n in names if said.get(n) == "spine" or (n in spine and n not in said)]; neck = [n for n in names if said.get(n) in ("neck", "head") or (n in neck and n not in said)]
    other_mid = [b for b in central if b["parent"] in on and b["name"] not in on and b["name"] != jaw]
    chains = [_down(b, kids) for b in other_mid]
    hips = max([c[0]["head"][1] for c in left], default=None); back = lambda c: max(q["tail"][1] for q in c)
    called = [c for c in chains if said.get(c[0]["name"]) == "tail" or (c[0]["name"] not in said and "tail" in c[0]["name"].lower())]
    likely = called or [c for c in chains if c[0]["name"] not in said and hips is not None and back(c) > hips]
    tail = max(likely, key=back) if likely else None; ears, others = [], [skin(c) for c in chains if c is not tail]
    high = set(neck[-1:]) if head else set()
    for c in loose:
        if c[0]["pair"] and c[0]["head"][0] < 0:
            continue
        w = said.get(c[0]["name"]); (ears if w == "ear" or (w is None and c[0]["parent"] in high) else others).append(skin(c))
    parts = {"front": [skin(c) for c in front], "hind": [skin(c) for c in hind], "mid": [skin(c) for c in rest], "neck": neck, "spine": spine,
             "tail": skin(tail) if tail else [], "head": head["name"] if head else None, "jaw": jaw, "ears": [c for c in ears if c], "other": [c for c in others if c]}
    for key in ("neck", "spine", "tail"):
        joint.update({n: said.get(n, key) for n in parts[key]})
    joint.update({n: "ear" for c in parts["ears"] for n in c}); joint.update({n: "mid leg" for c in parts["mid"] for n in c})
    joint.update({n: "other" for c in parts["other"] for n in c}); joint.update({n: "trunk" for n in names[:1]})
    if parts["head"]:
        joint[parts["head"]] = "head"
    if jaw:
        joint[jaw] = "jaw"
    joint.update({by[n]["pair"]: j for n, j in list(joint.items()) if by[n]["pair"]}); parts["joint"] = joint
    return parts


# ---- what the skin's steps ask
def asked(props: dict) -> dict:
    """{a separate piece's name: the bone it was given by name} of a props.json. (A part's record always has a bone, Head by default; one without
    "asked" is older: only another bone than Head was surely asked for)"""
    out = {it.get("name", f"prop_{k}"): it["bone"] for k, it in enumerate(props["props"]) if it.get("bone")}
    return {**out, **{c["name"]: c["bone"] for c in props.get("cut_parts", []) if c.get("bone") and c.get("asked", c["bone"] != "Head")}}


def drawn(S: dict) -> list:
    """the chains whose skin a cage group draws, as artretopo_extra.chains gives them: [(bones in order, group, side's sign or 0, the
    bone they hang from, their points)]"""
    by = {b["name"]: b for b in S["bones"]}; out, used = [], set()
    for b in S["bones"]:
        if not b.get("group") or b["name"] in used:
            continue
        c = [b]
        while (nxt := next((k for k in S["bones"] if k["parent"] == c[-1]["name"] and k.get("group") == b["group"]), None)):
            c.append(nxt)
        used |= {q["name"] for q in c}; up = by.get(b["parent"])
        while up and not up["skin"]:
            up = by.get(up["parent"])
        if not up:
            raise ValueError(f'bone {b["name"]!r} has the group {b["group"]!r} and no bone above it that carries skin: the root needs no group')
        sg = 0 if not b["pair"] or by[b["pair"]].get("group") != b["group"] else 1 if b["head"][0] > 0 else -1
        out.append(([q["name"] for q in c], b["group"], sg, up["name"], [q["head"] for q in c] + [c[-1]["tail"]]))
    return out


def followed(S: dict, groups: dict):
    """refuse a bone whose cage group is not there"""
    for bones, group, *_ in drawn(S):
        if not np.any(groups.get(group, 0)):
            raise ValueError(f'bone {bones[0]!r}: the cage has no group {group!r}. In the cage code set c.groups["{group}"] = {{vertex: 1, ... , 0.5 on the '
                             "root ring}, then retopo_cage, retopo_press and the bake again; or leave \"group\" out (the skin is then shared out by the bones)")


def hanging(S: dict, home: str) -> list:
    """the legs that hang from a bone: what a tail's root on that bone must not follow"""
    p = S["parts"]; by = {b["name"]: b for b in S["bones"]}; legs = [n for c in p["front"] + p["hind"] + p["mid"] for n in c]
    legs += [by[n]["pair"] for n in legs if by[n]["pair"]]; top = {n for n in legs if by[n]["parent"] == home}
    return [n for n in legs if n in top or by[n]["parent"] in top]


def limbs(S: dict) -> list:
    """the chains of bones that bend one after another (the four-bone limit shares along them)"""
    p = S["parts"]; by = {b["name"]: b for b in S["bones"]}; one = p["front"] + p["hind"] + p["mid"]
    two = [[by[n]["pair"] for n in c if by[n]["pair"]] for c in one]; trunk = [n for n, j in p["joint"].items() if j == "trunk"]
    return [c for c in [trunk + p["spine"] + p["neck"], p["tail"], *one, *two] if len(c) > 1]


def said(S: dict) -> dict:
    """what was read, for the answer"""
    p = S["parts"]; j = p["joint"]; leg = lambda c: ", ".join(f"{n} = {j[n]}" for n in c)
    out = {"front_legs": [leg(c) for c in p["front"]], "hind_legs": [leg(c) for c in p["hind"]], "other_legs": p["mid"], "spine": p["spine"], "neck_and_head": p["neck"],
           "head": p["head"], "jaw": p["jaw"], "tail": p["tail"], "ears": p["ears"], "other": p["other"],
           "no_skin": [b["name"] for b in S["bones"] if not b["skin"]]}
    return {**{k: v for k, v in out.items() if v}, "pairs": sum(bool(b["pair"]) for b in S["bones"]) // 2, "notes": S["notes"]}
