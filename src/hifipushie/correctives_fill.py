"""The FILL target of a pose corrective: the skin round a joint rebuilt from its own rest shape under a smoothed turn.

LBS turns each vertex by its blend of the bones' turns: right far from the joint, but in the blend zone the positions
no longer fit those turns (a raised shoulder gets a gash, a bent wrist a corner, a seated hip a cut). The fill keeps
the turns and throws the positions away: every edge of the skin should be its rest edge turned by the skin's own
turn there (LBS's rotation, spread over the surface so it changes evenly), and the positions that fit those edges
best are solved for (a Poisson solve: gradient-domain deformation, Yu et al. 2004), held to LBS more and more firmly
away from the joint. The turns are given, not solved, so a tube cannot find the straw's kink that as-rigid-as-possible
did (correctives.RELAX), and there is no edge to the region: the hold fades in."""
from __future__ import annotations

import numpy as np

from . import rig, rig_bend, rig_twist

# {motion: (joint, axis, sign, key angles, the region's radius x the length of FILL_SEGMENT's bone, the turns' smoothing
# length x that radius)}. "palm": the axis across the hand (index -> little finger knuckle); "hinge": the rest bend's
# own. A shorter smoothing keeps a bony point (elbow 0.2, knee 0.3); 0.45 rounds (shoulder, wrist, hip).
FILL = {
    "Arm_raise": ("Arm", (0.0, 1.0, 0.0), -1.0, (45.0, 90.0, 125.0), 0.75, 0.45),
    "Hand_flex": ("Hand", "palm", 1.0, (60.0,), 0.40, 0.45),
    "Hand_extend": ("Hand", "palm", -1.0, (60.0,), 0.40, 0.45),
    "UpLeg_flex": ("UpLeg", (1.0, 0.0, 0.0), -1.0, (90.0,), 0.55, 0.45),
    "Leg_flex": ("Leg", "hinge", 1.0, (90.0, 130.0), 0.40, 0.30),
    "ForeArm_flex": ("ForeArm", "hinge", 1.0, (60.0, 100.0, 135.0), 0.45, 0.20),
}
FILL_SEGMENT = {"Arm": ("Arm", "ForeArm"), "Hand": ("ForeArm", "Hand"), "UpLeg": ("UpLeg", "Leg"),
                "Leg": ("Leg", "Foot"), "ForeArm": ("ForeArm", "Hand")}
WORN_REACH = (0.06, 0.12)  # m off the skin: a worn part takes the skin's whole fill move under [0], none past [1]
HOLD = 40.0     # the hold at the region's rim, in units of 1 / radius^2 of vertex area
OPEN = 0.35     # inside this x the radius nothing holds the skin
HOLD_MIN = 1e-4  # but this share of HOLD: a scrap of skin with no way to the rim must still stand somewhere


def _polar(M):
    U, _, Vt = np.linalg.svd(M)
    d = np.sign(np.linalg.det(U @ Vt))
    U = U.copy()
    U[:, :, 2] *= d[:, None]
    return U @ Vt


def fill(V: np.ndarray, F: np.ndarray, P0: np.ndarray, M: np.ndarray, dist: np.ndarray, radius: float,
         spread: float) -> tuple[np.ndarray, np.ndarray]:
    """(target, region mask). V, F the welded rest skin; P0 its LBS pose; M (n, 3, 3) its blended skinning turns;
    dist (n,) each vertex's distance from the joint (rest); radius: the region ends there."""
    from scipy import sparse
    from scipy.sparse.linalg import splu

    from .correctives import _cot_laplacian
    sel = dist < radius
    used = np.zeros(len(V), bool)
    used[np.asarray(F).ravel()] = True
    sel &= used
    P = P0.copy()
    if sel.sum() < 4:
        return P, sel
    A = _cot_laplacian(V, F)
    L = (sparse.diags(np.asarray(A.sum(1)).ravel()) - A).tocsr()
    fa = 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
    area = np.bincount(np.asarray(F).ravel(), np.repeat(fa / 3, 3), len(V))
    fi, co = np.flatnonzero(sel), np.flatnonzero(~sel)
    Lff, Lfc = L[fi][:, fi], L[fi][:, co]
    R0 = _polar(M)
    sp = spread * radius
    lu = splu((sparse.diags(area[fi]) + sp * sp * Lff).tocsc())
    B = R0.reshape(-1, 9)
    R = R0.copy()
    R[fi] = _polar(lu.solve(area[fi, None] * B[fi] - sp * sp * (Lfc @ B[co])).reshape(-1, 3, 3))
    c = A.tocoo()
    E = V[c.row] - V[c.col]
    b = np.zeros((len(V), 3))
    np.add.at(b, c.row, 0.5 * c.data[:, None] * np.einsum("nij,nj->ni", R[c.row] + R[c.col], E))
    hold = HOLD / radius ** 2 * area * (HOLD_MIN + rig_bend._sstep((dist / radius - OPEN) / (1 - OPEN)) ** 2)
    lu = splu((Lff + sparse.diags(hold[fi])).tocsc())
    P[fi] = lu.solve(b[fi] - Lfc @ P0[co] + hold[fi, None] * P0[fi])
    return P, sel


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


def fill_keys(bones: list[dict], stubs: set) -> list[dict]:
    """The FILL motions' keys (a person's): the same rows as correctives.keys', with "fill": the region's radius (m)."""
    at = {b["name"]: np.asarray(b["head"], float) for b in bones}
    out = []
    for mo, (jn, ax, sign, degs, k_r, spread) in FILL.items():
        for side, sg in (("Left", 1.0), ("Right", -1.0)):
            full, S = rig.PREFIX + side + jn, rig.PREFIX + side
            seg = [S + x for x in FILL_SEGMENT[jn]]
            if any(x not in at for x in (full, *seg)) or (jn, sg) in stubs:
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
            for d in degs:
                nm = f"corr_{side}{jn}_{mo.split('_')[1]}{int(round(d))}"
                out.append({"name": nm, "joint": full, "side": side, "axis": a, "deg": float(d), "prev": prev,
                            "frame": None, "motion": mo, "spread": spread, "hinge": ax == "hinge",
                            "fill": k_r * float(np.linalg.norm(at[seg[1]] - at[seg[0]]))})
                prev = nm
    return out


def target(bones, k, V, F, P0, Mv):
    """(target, region mask, laid-on-the-contact-plane mask) of a FILL key on the welded skin."""
    from .correctives import CONTACT_SOFT, _child_dir, _rot
    i = [b["name"] for b in bones].index(k["joint"])
    piv = np.asarray(bones[i]["head"], float)
    T, sel = fill(V, F, P0, Mv[:, :3, :3], np.linalg.norm(V - piv, axis=1), k["fill"], k["spread"])
    held = np.zeros(len(V), bool)
    if k["hinge"]:
        up, dn = piv - np.asarray(bones[bones[i]["parent"]]["head"], float), _child_dir(bones, i)
        T, held = contact(T, V, sel, piv, up / np.linalg.norm(up), dn,
                          _rot(k["axis"], k["deg"]) @ dn, CONTACT_SOFT)
    return T, sel, held


def moves(bones: list[dict], V: np.ndarray, F: np.ndarray, J: np.ndarray, W: np.ndarray, ks: list[dict]) -> dict:
    """{"at": the welded skin at rest, name: its posed-frame move} of every FILL key, for correctives.solve's skin."""
    from .correctives import _skin_mats, _weld
    V = np.asarray(V, float)
    Vw, Fw, inv = _weld(V, np.asarray(F))
    first = np.zeros(len(Vw), int)
    first[inv] = np.arange(len(V))
    out: dict = {"at": Vw}
    for k in ks:
        if k.get("fill"):
            Mv, _ = _skin_mats(bones, np.asarray(J)[first], np.asarray(W, float)[first],
                               rig_twist.drive_twist(bones, {k["joint"]: (k["axis"], k["deg"])}))
            P0 = np.einsum("nij,nj->ni", Mv, np.c_[Vw, np.ones(len(Vw))])[:, :3]
            out[k["name"]] = target(bones, k, Vw, Fw, P0, Mv)[0] - P0
    return out


def worn_target(skin: dict, name: str, V, P0):
    """(target, moved mask, none held): the skin's move read at its nearest vertices, faded out over WORN_REACH."""
    from scipy.spatial import cKDTree
    d, i = cKDTree(skin["at"]).query(V, k=min(4, len(skin["at"])))
    w = 1.0 / np.maximum(d, 1e-6) ** 2
    mv = (w[:, :, None] * skin[name][i]).sum(1) / w.sum(1)[:, None]
    mv *= (1 - rig_bend._sstep((d[:, 0] - WORN_REACH[0]) / (WORN_REACH[1] - WORN_REACH[0])))[:, None]
    return P0 + mv, np.linalg.norm(mv, axis=1) > 1e-4, np.zeros(len(V), bool)
