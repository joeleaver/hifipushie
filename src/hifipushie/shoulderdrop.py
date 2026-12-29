"""base.style.human.shoulder_drop: the one human mesh's shoulders lowered (degrees) by a turn of the collar bones.

MakeHuman's rest shoulders are high and level: the collar bones rise outward. A drop turns each collar bone down about its
inner end (the breastbone stays) and takes the arm along unturned, so the arms keep their angle and only stand lower and
a little further in; the skin between is rebuilt from its own rest edges (skin_fill.fill). It runs on the finished
template, after the head is seated: the head's own vertices are not touched
(the bridge under its seam gives up to 8 mm), nor is anything of a model without the key.
Set it with `lower`, which also moves arm joints the spec pins."""
from __future__ import annotations

import numpy as np

REACH = 0.20 / 1.7715  # x stature: the skin rebuilt round each collar bone (looked at on a man of 1.77 m at 10 and 18 deg)
SPREAD = 0.4           # the turns' smoothing length x that
CENTRE = 0.25          # the region's centre, this share of the way from the collar bone's inner end to the shoulder joint
ARM = ("shoulder", "elbow", "wrist", "finger", "thumb")  # the joints that ride on the collar bone


def _under(parents: dict, root: str) -> set:
    out = {root}
    while True:
        more = {n for n, p in parents.items() if p in out} - out
        if not more:
            return out
        out |= more


def drop(P: np.ndarray, faces: list, J: dict, bones: dict, weights: tuple, fixed: np.ndarray, deg: float) -> tuple:
    """(P, J, bones) with both collar bones turned `deg` down. weights: (bone names, (n, k) indices, (n, k) weights) over
    MakeHuman's bones; fixed: (n,) vertices that stay where they are (the head's)."""
    from . import makehuman
    from .skin_fill import _rot, fill
    P = np.asarray(P, float)
    names, wi, w = weights
    parents = {n: b.get("parent") for n, b in makehuman.skeleton()["bones"].items()}
    M = np.tile(np.eye(4)[:3], (len(P), 1, 1))
    J, bones, dist = {k: np.asarray(v, float) for k, v in J.items()}, dict(bones), np.full(len(P), np.inf)
    reach = REACH * float(np.ptp(P[:, 2]))
    for s, sg in ((".L", 1.0), (".R", -1.0)):
        root, joint = np.asarray(bones["clavicle" + s][0], float), J["shoulder" + s]
        R = _rot(np.array([0.0, sg, 0.0]), deg)
        arm = _under(parents, "upperarm01" + s)
        girdle = _under(parents, "clavicle" + s) - arm
        turned = lambda X: root + (np.asarray(X, float) - root) @ R.T  # noqa: E731
        shift = turned(joint) - joint
        share = lambda bs: (w * np.isin(wi, [i for i, n in enumerate(names) if n in bs])).sum(1)  # noqa: E731
        g, a = share(girdle), share(arm)
        M[:, :, :3] += g[:, None, None] * (R - np.eye(3))
        M[:, :, 3] += g[:, None] * (root - R @ root) + a[:, None] * shift
        dist = np.minimum(dist, np.linalg.norm(P - (root + CENTRE * (joint - root)), axis=1))
        J.update({n: v + shift for n, v in J.items() if n.endswith(s) and n.startswith(ARM)})
        bones.update({n: tuple(np.asarray(x, float) + shift for x in bones[n]) for n in arm if n in bones})
        bones.update({n: tuple(turned(x) for x in bones[n]) for n in girdle if n in bones})
    M[fixed] = np.eye(4)[:3]
    dist[fixed] = np.inf
    F = np.array([t for q in faces for t in ([q[0], q[1], q[2]], *([[q[0], q[2], q[3]]] if len(q) == 4 else []))], int)
    P0 = np.einsum("nij,nj->ni", M, np.c_[P, np.ones(len(P))])
    return fill(P, F, P0, M[:, :, :3], dist, reach, SPREAD)[0], J, bones


def lower(spec: dict, deg: float) -> dict:
    """`proportion` for the shoulders alone."""
    return proportion(spec, shoulder_drop=deg)


def _pieces(spec: dict, loose: set, body: set, pos: dict) -> list[tuple]:
    """The spec's own joints in pieces, joined by its bones: [(joints, [(joint, the joint it hangs on, length)], the
    body's joints among those)]. A lanyard round the neck is one piece that hangs on none, a sleeve's end one on the arm."""
    near: dict = {n: [] for n in loose}
    for bn in (spec.get("bones") or {}).values():
        a, b = bn.get("a"), bn.get("b")
        for u, v in ((a, b), (b, a)):
            if u in loose and (v in loose or v in body):
                near[u].append((v, max(float(np.linalg.norm(pos[u] - pos[v])), 1e-4)))
    out, left = [], set(loose)
    while left:
        todo, mine = [min(left)], set()
        while todo:
            n = todo.pop()
            if n not in mine:
                mine.add(n)
                todo += [v for v, _ in near[n] if v in loose]
        left -= mine
        links = [(n, v, d) for n in sorted(mine) for v, d in near[n]]
        out.append((sorted(mine), links, sorted({v for _, v, _ in links} & body)))
    return out


def _carry(names: list, links: list, held: dict, near: dict) -> dict:
    """{joint: move} of one worn piece. Hung on the body at joints that move alike, or at none, it goes whole, as rigidly as
    it was made; hung at joints that move apart (a strap from shoulder to hip) the move runs evenly along it between."""
    side = lambda n: n.endswith((".L", ".R"))  # noqa: E731
    ends = np.array(list(held.values()))
    if len(ends) > 1 and np.ptp(ends, axis=0).max() > 1e-4:
        at = {n: i for i, n in enumerate(names)}
        A, B = np.zeros((len(names), len(names))), np.zeros((len(names), 3))
        for n, v, d in links:
            A[at[n], at[n]] += 1 / d
            if v in at:
                A[at[n], at[v]] -= 1 / d
            else:
                B[at[n]] += held[v] / d
        X = np.linalg.solve(A, B)
        return {n: X[i] * ([1, 1, 1] if side(n) else [0, 1, 1]) for n, i in at.items()}
    d = np.array(ends[0] if len(ends) else np.median([near[n] for n in names], axis=0), float)
    if len({n[-2:] if side(n) else "" for n in names}) > 1 or not side(names[0]):  # over the middle: it stays there
        d[0] = 0.0
    return {n: d for n in names}


def proportion(spec: dict, shoulder_drop: float | None = None, neck_lift: float | None = None) -> dict:
    """A copy of a one-mesh human's spec with base.style.human.shoulder_drop (degrees) and / or base.head.neck_lift
    (metres) set, and the joints the spec itself pins (arms posed by hand: Garrett) carried along: pinned joints
    overrule the template's, so the keys alone would leave them, and the skin warped to them, where they were. An
    arm moves whole, its shoulder ONTO the template's (a pinned shoulder 13 mm over its body, left from an earlier
    body, was a hump beside Garrett's neck); any other joint of the body by its own joint's move; what is worn (joints of
    the spec's own: a sleeve's end, a lanyard) piece by piece (`_pieces`, `_carry`): with the body's joints it hangs on,
    else with those nearest most of it, never bent between them. To undo, `revert` the model (history): setting a
    value back to 0 brings the body back, but a stale shoulder stays on its body and a worn piece that hangs on no joint may
    go with another joint than it came by (a hood's string: 17 mm out)."""
    import copy

    from . import onemesh, onemesh_head
    if not onemesh.applies(spec.get("base")):
        raise ValueError('shoulder_drop: only the one human mesh has it (base.body.source "human")')
    out = copy.deepcopy(spec)
    if shoulder_drop is not None:
        out["base"].setdefault("style", {}).setdefault("human", {})["shoulder_drop"] = float(shoulder_drop)
    if neck_lift is not None:
        out["base"].setdefault("head", {})["neck_lift"] = float(neck_lift)
    a, b = (onemesh_head.template(s["base"])["J"] for s in (spec, out))
    pins = {n: np.asarray(j["pos"], float) for n, j in (spec.get("joints") or {}).items() if "pos" in j}
    move = {}
    for n in set(pins) | set(a):
        sh = "shoulder" + n[-2:]
        if n.startswith(ARM) and sh in a:
            move[n] = b[sh] - pins.get(sh, a[sh])
        elif n in a:
            move[n] = b[n] - a[n]
    loose = set(pins) - set(move)
    at = lambda n, k: float(np.linalg.norm(pins.get(k, a[k]) - pins[n]))  # noqa: E731
    near = {n: move[min((k for k in a if n[-2:] not in (".L", ".R") or k[-2:] == n[-2:] or k[-2:] not in (".L", ".R")),
                        key=lambda k: at(n, k))] for n in loose}
    for names, links, held in _pieces(spec, loose, set(move), {**a, **pins}):
        move.update(_carry(names, links, {k: move[k] for k in held}, near))
    for n in pins:
        out["joints"][n]["pos"] = [round(float(x), 4) for x in pins[n] + move[n]]
    return out
