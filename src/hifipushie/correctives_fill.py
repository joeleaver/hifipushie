"""The FILL target of a pose corrective: the skin round a joint rebuilt from its own rest shape under a smoothed turn.

LBS turns each vertex by its blend of the bones' turns: right far from the joint, but in the blend zone the positions
no longer fit those turns (a raised shoulder gets a gash, a bent wrist a corner, a seated hip a cut). The fill keeps
the turns and throws the positions away: every edge of the skin should be its rest edge turned by the skin's own
turn there (LBS's rotation, spread over the surface so it changes evenly), and the positions that fit those edges
best are solved for (a Poisson solve: gradient-domain deformation, Yu et al. 2004), held to LBS more and more firmly
away from the joint. The turns are given, not solved, so a tube cannot find the straw's kink that as-rigid-as-possible
did (correctives.RELAX), and there is no edge to the region: the hold fades in.

A knee and an elbow are bone under the skin: outside the bend their skin turns suddenly (an elbow at one line, a
knee at two, with the kneecap between) and stretches over the bone's end (`corner`), or they round off like a hose."""
from __future__ import annotations

import numpy as np

from . import hinge_forms, rig, rig_bend, rig_twist, shoulder_forms
from .skin_fill import _rot, fill

# {motion: (joint, axis, sign, key angles, the region's radius x the length of FILL_SEGMENT's bone, the turns' smoothing
# length x that radius)}. "palm": the axis across the hand (index -> little finger knuckle); "hinge": the rest bend's
# own. A shorter smoothing keeps the bone's shape (elbow, knee: with `corner`); 0.45 rounds (shoulder, wrist, hip).
FILL = {
    "Arm_raise": ("Arm", (0.0, 1.0, 0.0), -1.0, (50.0, 85.0, 112.0), 0.75, 0.45),
    "Hand_flex": ("Hand", "palm", 1.0, (60.0,), 0.40, 0.45),
    "Hand_extend": ("Hand", "palm", -1.0, (60.0,), 0.40, 0.45),
    "UpLeg_flex": ("UpLeg", (1.0, 0.0, 0.0), -1.0, (90.0,), 0.55, 0.45),
    "Leg_flex": ("Leg", "hinge", 1.0, (55.0, 90.0, 130.0), 0.40, 0.08),  # (55: a half bend lent the shape pressed flat at 90 had a shelf behind it)
    "ForeArm_flex": ("ForeArm", "hinge", 1.0, (60.0, 100.0, 135.0), 0.45, 0.20),
}
# {motion: angles} at which correctives.MOTIONS' own key takes the fill's place (where the rig has its bend helper): the filled knee lost 12 blind
# pairs of 12 at 90 deg (its joint thins, a gap opens behind it) and wins past it, where the old one folds through itself.
KEPT = {"Leg_flex": (90.0,)}
FILL_SEGMENT = {"Arm": ("Arm", "ForeArm"), "Hand": ("ForeArm", "Hand"), "UpLeg": ("UpLeg", "Leg"),
                "Leg": ("Leg", "Foot"), "ForeArm": ("ForeArm", "Hand")}
WORN_REACH = (0.06, 0.12)  # m off the skin: a worn part takes the skin's whole fill move under [0], none past [1]
CORNER = 3.0    # outside a hinge the skin is asked to stretch by this x what a full corner takes (it gives about a
#                 third of it: the skin at the limb's sides, which does not stretch, holds it back),
CORNER_DEG = 110.0  # (of a bend no sharper than this)
CORNER_LEN = 1.8    # spread over this x the limb's radius each way along it,
CORNER_TURN = 0.4   # and turns within this x the radius
CAP = {"Leg": 0.75}  # a deep-bent knee turns twice, half each time, this x the radius above and below the joint: the
#                      kneecap's flat face lies between (one turn made a point of it on every build); an elbow is a point
COLLAR = ((30.0, 0.0), (80.0, 8.0), (120.0, 18.0), (170.0, 34.0))  # (the arm's elevation from hanging, how far the
#   collar bone has risen by then), deg: what a person's shoulder does; the arm's keys are solved with it so
STILL = 170.0  # an arm lifted so far (from hanging) by its own joint alone, the collar bone left still, has a key of its own:
#   that joint only ever turns past the other keys when the collar bone has not taken its share
STILL_RISE = 1.0  # there the skin over the shoulder is drawn as if the collar bone had risen, by this share of what it should
RAISED_TOP = 0.95    # upper-arm lengths: the region of a raised arm's fill above the shoulder joint
RAISED_BLEND = 0.8   # and the height over which it takes over from the one below
MIDLINE = 0.04  # m each side of the body's middle over which a left and a right move share the skin


def is_person(spec: dict) -> bool:
    """Whether a model's body is a person's: MakeHuman's mesh and its hand-made weights, alone ("makehuman") or as the
    one human mesh with GNM's head ("human": Tess, Garrett). Creatures and the stylised template are not."""
    return ((spec.get("base") or {}).get("body") or {}).get("source") in ("makehuman", "human")


def corner(V: np.ndarray, M: np.ndarray, pivot: np.ndarray, up: np.ndarray, down: np.ndarray, axis: np.ndarray,
           deg: float, radius: float, cap: float = 0.0) -> tuple:
    """(turns, stretch, along) for `fill`: the skin over a bent knee or elbow, pulled long over the bone's end. up, down:
    unit directions of the parent's and the joint's segment at rest. A tube of radius r bent by t needs
    r (2 tan(t/2) - t) more skin outside for a full corner: CORNER x that is asked for at the outermost line, none at the
    limb's sides, and the turns M there go from the parent's to the joint's within CORNER_TURN x r (cap: CAP)."""
    if np.linalg.norm(up + down) < 1e-6:  # a limb folded back on itself at rest has no outside
        return M, None, None
    u = (up + down) / np.linalg.norm(up + down)
    out = up - _rot(axis, deg) @ down
    out = out - (out @ u) * u
    X = V - pivot
    t = X @ u
    ring = (np.abs(t) < 0.1 * radius) & (np.linalg.norm(X, axis=1) < radius)
    if np.linalg.norm(out) < 1e-6 or ring.sum() < 3 or np.ptp(X[ring] @ out) < 1e-6:
        return M, None, None
    o = X @ (out / np.linalg.norm(out))
    r, mid = 0.5 * np.ptp(o[ring]), 0.5 * (o[ring].max() + o[ring].min())
    side = np.clip((o - mid) / r, 0, 1)
    a = np.radians(min(deg, CORNER_DEG))
    s = CORNER * (2 * np.tan(a / 2) - a) / CORNER_LEN * side * (1 - rig_bend._sstep(np.abs(t) / (CORNER_LEN * r)))
    part = sum(rig_bend._sstep(((t + c * r) / (CORNER_TURN * r) + 1) / 2) for c in (cap, -cap)) / 2
    R = np.stack([_rot(axis, deg * x) for x in part])
    return M + np.sqrt(side)[:, None, None] * (R - M), s, u


def elevation(bones: list[dict], side: str) -> float:
    """The arm's rest elevation from hanging (deg)."""
    at = {b["name"]: np.asarray(b["head"], float) for b in bones}
    d = at[rig.PREFIX + side + "ForeArm"] - at[rig.PREFIX + side + "Arm"]
    return float(np.degrees(np.arctan2(abs(d[0]), -d[2])))


def collar_rise(elev: float) -> float:
    return float(np.interp(elev, [a for a, _ in COLLAR], [b for _, b in COLLAR]))


def raised(bones: list[dict], k: dict, V, F, J, W) -> tuple:
    """(target, region mask, none held, P0, turns) of a raised arm's key, in the pose with the collar bone up. Two fills:
    below the shoulder joint the one solved for the arm's own turn and carried here (a fill across the collar bone's
    rise as well pinches the armpit), above it the one solved here (the other leaves a slot between neck and
    shoulder), blended over RAISED_BLEND. The shoulder's forms are laid on that."""
    from .correctives import _rest_delta, _skin_mats
    h = np.c_[V, np.ones(len(V))]
    Ma, _ = _skin_mats(bones, J, W, rig_twist.drive_twist(bones, {k["joint"]: (k["axis"], k["deg"])}))
    Pa = np.einsum("nij,nj->ni", Ma, h)[:, :3]
    Ta, sel, held = target(bones, k, V, F, Pa, Ma)
    jt = key_turns(bones, k)
    Mv, Mb = _skin_mats(bones, J, W, jt)
    P0 = np.einsum("nij,nj->ni", Mv, h)[:, :3]
    P1 = P0 + np.einsum("nij,nj->ni", Mv[:, :3, :3], _rest_delta(Ma, Ta, Pa))
    at = np.asarray(next(b["head"] for b in bones if b["name"] == k["joint"]), float)
    seg = np.asarray(next(b["head"] for b in bones if b["name"] == k["joint"].replace("Arm", "ForeArm")), float) - at
    sh = rig.PREFIX + k["side"] + "Shoulder"
    Mt, tip = (Mv, Mb[[b["name"] for b in bones].index(sh)]) if not k.get("still") else \
        _as_if_risen(bones, k, J, W, jt, sh)
    T2, s2, _ = target(bones, {**k, "fill": RAISED_TOP * np.linalg.norm(seg)}, V, F,
                       np.einsum("nij,nj->ni", Mt, h)[:, :3], Mt)
    sel = sel | s2
    top = rig_bend._sstep((V[:, 2] - at[2]) / (RAISED_BLEND * np.linalg.norm(seg)) + 0.5)
    P1 = P1 + top[:, None] * (T2 - P1)
    T = shoulder_forms.shape(bones, k["side"], V, F, P1, Mv, elevation(bones, k["side"]) + k["deg"] + jt[sh][1], tip,
                             still=bool(k.get("still")))
    T = P1 + side_share(bones, k["joint"], V)[:, None] * (T - P1)
    return T, sel | (np.linalg.norm(T - P0, axis=1) > 1e-4), held, P0, Mv


def _as_if_risen(bones, k, J, W, jt, sh) -> tuple:
    """(each vertex's skinning matrix, the shoulder tip's) of a still collar bone's key with the collar bone's own skin
    turned up as it should have been, half of that at the arm's bend helper, the arm left where its joint has it."""
    from .correctives import _skin_mats
    names, up = [b["name"] for b in bones], STILL_RISE * collar_rise(elevation(bones, k["side"]) + k["deg"])
    M = _skin_mats(bones, J, W, jt)[1].copy()
    for nm, share in ((sh, 1.0), (rig.PREFIX + k["side"] + "ArmBend", 0.5)):
        if nm in names:
            i = names.index(nm)
            M[i] = _skin_mats(bones, J, W, {**jt, sh: (k["axis"], share * up)})[1][i]
    return np.einsum("nk,nkij->nij", W, M[J]), M[names.index(sh)]


def key_turns(bones: list[dict], k: dict) -> dict:
    """The joints' turns a key is solved at: its own, and for a raised arm the collar bone's rise with it."""
    t = {k["joint"]: (k["axis"], k["deg"])}
    if k["motion"] == "Arm_raise" and k.get("fill"):
        e = elevation(bones, k["side"]) + k["deg"]  # the joint's own share: find the whole
        whole = e
        for _ in range(30):
            whole = e + collar_rise(whole)
        t[rig.PREFIX + k["side"] + "Shoulder"] = (k["axis"], 0.0 if k.get("still") else collar_rise(whole))
    return rig_twist.drive_twist(bones, t)


def side_share(bones: list[dict], joint: str, V: np.ndarray) -> np.ndarray:
    """(n,) how much of a joint's move each vertex takes: all on the joint's own side of the body, none on the other's,
    the two sides' shares adding to 1 across the middle (both hips bent: the crotch would take both moves whole)."""
    at = {b["name"]: float(b["head"][0]) for b in bones}
    a, b = ("Left", "Right") if rig.PREFIX + "Left" in joint else ("Right", "Left")
    x0, x1 = at[joint], at.get(joint.replace(a, b, 1))
    if x1 is None or abs(x0 - x1) < 1e-6:
        return np.ones(len(V))
    return rig_bend._sstep(((V[:, 0] - (x0 + x1) / 2) * np.sign(x0 - x1) / MIDLINE + 1) / 2)


def contact(P: np.ndarray, V: np.ndarray, sel: np.ndarray, pivot: np.ndarray, up: np.ndarray, down: np.ndarray,
            down_posed: np.ndarray, soft: float) -> tuple[np.ndarray, np.ndarray]:
    """(P, mask of what lay past the plane): the two segments of a bent hinge pressed flat against each other. up,
    down: unit directions of the parent's and the joint's segment at rest, down_posed: the latter bent. On the inner
    side of the bend, skin that belongs to one segment (by the rest pose's bisecting plane) and has gone past the
    posed bisecting plane is laid on it, softly within `soft` (m)."""
    n, n0, inner = up + down_posed, up + down, down_posed - up
    held = np.zeros(len(P), bool)
    if np.linalg.norm(n) < 1e-6 or np.linalg.norm(inner) < 1e-6:
        return P, held
    n, inner = n / np.linalg.norm(n), inner / np.linalg.norm(inner)
    sg = np.where((V - pivot) @ n0 < 0, 1.0, -1.0)  # the parent's skin lives at h < 0, the joint's at h > 0
    h = sg * ((P - pivot) @ n)
    band = sel & ((P - pivot) @ inner > 0) & (h > -4 * soft)
    P = P.copy()
    P[band] += ((-soft * np.logaddexp(-h / soft, 0.0) - h) * sg)[band, None] * n
    return P, band & (h > 0)


def fill_keys(bones: list[dict]) -> list[dict]:
    """The FILL motions' keys (a person's): the same rows as correctives.keys', with "fill": the region's radius (m)."""
    at = {b["name"]: np.asarray(b["head"], float) for b in bones}
    out = []
    for mo, (jn, ax, sign, degs, k_r, spread) in FILL.items():
        for side, sg in (("Left", 1.0), ("Right", -1.0)):
            full, S = rig.PREFIX + side + jn, rig.PREFIX + side
            seg = [S + x for x in FILL_SEGMENT[jn]]
            if any(x not in at for x in (full, *seg)):
                continue
            if ax == "palm":
                kn = [S + "HandIndex1", S + "HandPinky1"]
                if any(x not in at for x in kn):
                    continue
                a, f = at[kn[1]] - at[kn[0]], at[seg[1]] - at[seg[0]]
                a = (a - (a @ f) / (f @ f) * f) * sg  # (mirrored knuckles turn the other way)
            elif ax == "hinge":  # the rest bend's own axis, flexing
                up = next(b["parent"] for b in bones if b["name"] == full)
                d0, d1 = at[full] - np.asarray(bones[up]["head"], float), at[seg[1]] - at[seg[0]]
                a = np.cross(d0, d1)
                if np.linalg.norm(a) < 1e-6 * np.linalg.norm(d0) * np.linalg.norm(d1):
                    continue  # a dead straight limb: no way to tell which way it bends
            else:
                a = np.asarray(ax, float) * (np.array([1.0, -1.0, -1.0]) if sg < 0 else 1.0)
            if np.linalg.norm(a) < 1e-9:
                continue
            a, prev = a / np.linalg.norm(a) * sign, None
            still = STILL - elevation(bones, side) if mo == "Arm_raise" else None
            for d in (*degs, still) if still and still > degs[-1] + 5 else degs:
                nm = f"corr_{side}{jn}_{mo.split('_')[1]}{int(round(d))}"
                out.append({"name": nm, "joint": full, "side": side, "axis": a, "deg": float(d), "prev": prev,
                            "frame": None, "motion": mo, "spread": spread, "hinge": ax == "hinge", "still": d == still,
                            "fill": k_r * float(np.linalg.norm(at[seg[1]] - at[seg[0]]))})
                prev = nm
    return out


def target(bones, k, V, F, P0, Mv):
    """(target, region mask, laid-on-the-contact-plane mask) of a FILL key on the welded skin."""
    from .correctives import CONTACT_SOFT, _child_dir
    i = [b["name"] for b in bones].index(k["joint"])
    piv = np.asarray(bones[i]["head"], float)
    turns, dist, stretch, along = Mv[:, :3, :3], np.linalg.norm(V - piv, axis=1), None, None
    if k["hinge"]:
        up, dn = piv - np.asarray(bones[bones[i]["parent"]]["head"], float), _child_dir(bones, i)
        up = up / np.linalg.norm(up)
        turns, stretch, along = corner(V, turns, piv, up, dn, k["axis"], k["deg"], k["fill"],
                                        CAP.get(k["motion"].split("_")[0], 0.0))
    T, sel = fill(V, F, P0, turns, dist, k["fill"], k["spread"], stretch, along)
    held = np.zeros(len(V), bool)
    if k["hinge"]:
        T, held = contact(T, V, sel, piv, up, dn, _rot(k["axis"], k["deg"]) @ dn, CONTACT_SOFT)
    T = P0 + side_share(bones, k["joint"], V)[:, None] * (T - P0)
    return T, sel, held


def with_forms(bones: list[dict], k: dict, V, F, J, W, T) -> np.ndarray:
    """A hinge's target with its forms (hinge_forms.py) on it, what they swell pressed flat in the fold again."""
    from .correctives import CONTACT_SOFT, _child_dir
    P = hinge_forms.shape(bones, k, V, F, J, W, T)
    if P is T or k["motion"].startswith("Hand"):
        return P
    i = [b["name"] for b in bones].index(k["joint"])
    at = np.asarray(bones[i]["head"], float)
    up, dn = at - np.asarray(bones[bones[i]["parent"]]["head"], float), _child_dir(bones, i)
    sel = np.linalg.norm(P - T, axis=1) > 1e-4
    return contact(P, V, sel, at, up / np.linalg.norm(up), dn, _rot(k["axis"], k["deg"]) @ dn, CONTACT_SOFT)[0]


def moves(bones: list[dict], V: np.ndarray, F: np.ndarray, J: np.ndarray, W: np.ndarray, ks: list[dict]) -> dict:
    """{"at": the welded skin at rest, name: its posed-frame move} of every key, for correctives.solve's skin."""
    from .correctives import _skin_mats, _weld, solve
    V = np.asarray(V, float)
    Vw, Fw, inv = _weld(V, np.asarray(F))
    first = np.zeros(len(Vw), int)
    first[inv] = np.arange(len(V))
    out: dict = {"at": Vw}
    for k in ks:
        Mv, _ = _skin_mats(bones, np.asarray(J)[first], np.asarray(W, float)[first],
                           key_turns(bones, k))
        if not k.get("fill"):  # a KEPT one
            out[k["name"]] = np.einsum("nij,nj->ni", Mv[:, :3, :3], solve(bones, V, F, J, W, [k])[k["name"]][first])
        else:
            P0 = np.einsum("nij,nj->ni", Mv, np.c_[Vw, np.ones(len(Vw))])[:, :3]
            if k["motion"] == "Arm_raise":
                T, _, _, P0, _ = raised(bones, k, Vw, Fw, np.asarray(J)[first], np.asarray(W, float)[first])
            else:
                T = target(bones, k, Vw, Fw, P0, Mv)[0]
                T = with_forms(bones, k, Vw, Fw, np.asarray(J)[first], np.asarray(W, float)[first], T)
            out[k["name"]] = T - P0
    return out


def skin_moves(bones: list[dict], pieces: list[tuple], ks: list[dict]) -> dict:
    """`moves` of a skin in pieces [(V, F, J, W)] (one split over several atlases): joined first, or each joint would
    be solved on whichever piece came first."""
    n = max(np.shape(p[2])[1] for p in pieces)
    pad = [[np.pad(np.asarray(x), ((0, 0), (0, n - np.shape(x)[1]))) for x in p[2:]] for p in pieces]
    at = np.cumsum([0] + [len(p[0]) for p in pieces])
    return moves(bones, np.concatenate([p[0] for p in pieces]),
                 np.concatenate([np.asarray(p[1]).reshape(-1, 3) + o for p, o in zip(pieces, at)]),
                 np.concatenate([p[0] for p in pad]), np.concatenate([p[1] for p in pad]), ks)


def worn_target(skin: dict, name: str, V, P0):
    """(target, moved mask, none held): the skin's move read at its nearest vertices, faded out over WORN_REACH."""
    from scipy.spatial import cKDTree
    d, i = cKDTree(skin["at"]).query(V, k=min(4, len(skin["at"])))
    w = 1.0 / np.maximum(d, 1e-6) ** 2
    mv = (w[:, :, None] * skin[name][i]).sum(1) / w.sum(1)[:, None]
    mv *= (1 - rig_bend._sstep((d[:, 0] - WORN_REACH[0]) / (WORN_REACH[1] - WORN_REACH[0])))[:, None]
    return P0 + mv, np.linalg.norm(mv, axis=1) > 1e-4, np.zeros(len(V), bool)
