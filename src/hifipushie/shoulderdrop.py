"""base.style.human.shoulder_drop: the one human mesh's shoulders lowered (degrees) by a turn of the collar bones.

MakeHuman's rest shoulders are high and level: the collar bones rise outward. A drop turns each collar bone down about its
inner end (the breastbone stays) and takes the arm along unturned, so the arms keep their angle and only stand lower and
a little further in; the skin between is rebuilt from its own rest edges (correctives_fill.fill). It runs on the finished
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
    from . import correctives_fill, makehuman
    from .correctives import _rot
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
    return correctives_fill.fill(P, F, P0, M[:, :, :3], dist, reach, SPREAD)[0], J, bones


def lower(spec: dict, deg: float) -> dict:
    """`proportion` for the shoulders alone."""
    return proportion(spec, shoulder_drop=deg)


def proportion(spec: dict, shoulder_drop: float | None = None, neck_lift: float | None = None) -> dict:
    """A copy of a one-mesh human's spec with base.style.human.shoulder_drop (degrees) and / or base.head.neck_lift
    (metres) set, and the limb joints the spec itself pins (arms posed by hand: Garrett) carried along: pinned joints
    overrule the template's, so the keys alone would leave them, and the skin warped to them, where they were. An
    arm moves whole, its shoulder ONTO the template's (a pinned shoulder 13 mm over its body, left from an earlier
    body, was a hump beside Garrett's neck); a leg joint by its own joint's move; a joint of the spec's own (a
    sleeve's end) with the body's joint nearest it, pinned or not. Setting a value back to 0 undoes it, but for a
    stale shoulder: that stays on its body."""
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
    pins = {n: np.asarray(j["pos"], float) for n, j in (spec.get("joints") or {}).items()
            if n.endswith((".L", ".R")) and "pos" in j}
    move = {}
    for n, p in pins.items():
        sh = "shoulder" + n[-2:]
        if n.startswith(ARM):
            move[n] = b[sh] - pins.get(sh, a[sh])
        elif n in a:
            move[n] = b[n] - a[n]
    for n in set(pins) - set(move):
        near = min((k for k in a if k[-2:] == n[-2:] or k[-2:] not in (".L", ".R")),
                   key=lambda k: float(np.linalg.norm(pins.get(k, a[k]) - pins[n])))
        move[n] = move.get(near, b[near] - a[near])
    for n, d in move.items():
        out["joints"][n]["pos"] = [round(float(x), 4) for x in pins[n] + d]
    return out
