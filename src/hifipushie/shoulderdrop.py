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
    """A copy of a one-mesh human's spec with shoulder_drop set to `deg`, and whatever arm joints the spec itself pins
    (arms posed by hand: Garrett) moved with the shoulders: pinned joints overrule the template's, so the key alone
    would leave them, and the skin warped to them, where they were."""
    import copy

    from . import onemesh, onemesh_head
    if not onemesh.applies(spec.get("base")):
        raise ValueError('shoulder_drop: only the one human mesh has it (base.body.source "human")')
    out = copy.deepcopy(spec)
    st = out["base"].setdefault("style", {}).setdefault("human", {})
    st["shoulder_drop"] = float(deg)
    a, b = (onemesh_head.template(s["base"])["J"] for s in (spec, out))
    for n, j in (out.get("joints") or {}).items():
        side = n[-2:]
        if side in (".L", ".R") and n.startswith(ARM) and "pos" in j:
            d = b["shoulder" + side] - a["shoulder" + side]
            j["pos"] = [round(float(x), 4) for x in np.asarray(j["pos"], float) + d]
    return out
