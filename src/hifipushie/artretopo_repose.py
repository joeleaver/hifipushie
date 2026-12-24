"""Artist retopo: REPOSE the sculpt's arms into an A-pose before the cage (retopo_repose), and the turn helpers the
cage code gets in scope (`repose`).

Why: a concept sculpt is posed for a picture: its arms hang down, pressed or fused to the torso, with no armpit. A
character bound that way tears in the armpit the first time it lifts an arm past ~120 deg (Max, 2026-12-21: five
rounds of shoulder loops, pivots and weights on an arms-down bind all left arms_up crushed below and stretched above).
Rigged characters bind in an A-pose for this reason: from 65 deg out, arms-up is +85 deg and arms-down -65 deg, each
well inside what one joint's skin can take. So the sculpt is turned first, then the cage is designed on it:
  1. the caller marks each hand and the loop round the arm's root; that skin is the arm (artretopo_arm: refused, with
     what to change, when it can't be told from the body);
  2. arm and body come apart along the loop; the body's skin within `reach` of it goes too, because there it still flares
     out to the arm (left in, it stood as a ledge down Puddles' flank and a notch at the shoulder's top);
  3. each arm turns out `theta` about `pivot`, rigidly; both holes close as the skin round them bends (artretopo_patch).
Nothing else moves. The arm's inner side and the armhole are then DESIGNED in the cage (Cage.limb_root), never pressed
from the closed holes.
Makes a NEW sculpt (artretopo_state); a second repose starts from the sculpt this one turned, never from the turned one.
The rig's bind and the cage's `repose` read theta and pivot from the current sculpt's own record."""
from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.sparse.csgraph import connected_components, dijkstra

from . import artretopo_arm as arm
from . import artretopo_patch as patch
from .artretopo_mesh import Mesh, write_ply
from .artretopo_state import Run

THETA = 65.0


def _turn(p, sd, piv, theta_deg, inverse=False):
    """points on the sd arm: the rest sculpt's frame -> the reposed one (inverse: back)"""
    p = np.asarray(p, float); px, pz = piv[0] * sd, piv[2]; t = (-1 if inverse else 1) * sd * math.radians(theta_deg)
    co, si = math.cos(t), math.sin(t); rx, rz = p[..., 0] - px, p[..., 2] - pz
    return np.stack([px + rx * co - rz * si, p[..., 1], pz + rx * si + rz * co], -1)


def scope(entry: dict):
    """the cage code's `repose`, from the current sculpt's record: None unless a repose made it; else theta, pivot
    (left), turn(p, sd) / unturn(p, sd) (a rest-frame point on the sd arm to the reposed frame and back: design an arm
    where the concept drew it, then turn it) and arm_axes(sd) (the turned arm's out, forward and along-the-arm-up unit
    vectors)"""
    if entry["by"] != "repose":
        return None
    th, piv = entry["how"]["theta"], entry["how"]["pivot"]

    def arm_axes(sd):
        t = math.radians(th)                  # out: the shoulder's top / outer side; fwd: -y (the face); up the arm
        return (np.array([sd * math.cos(t), 0.0, math.sin(t)]), np.array([0.0, -1.0, 0.0]),
                np.array([-sd * math.sin(t), 0.0, math.cos(t)]))
    return SimpleNamespace(theta=th, pivot=tuple(piv), record={**entry["how"], **entry["report"]}, arm_axes=arm_axes,
                           turn=lambda p, sd: _turn(p, sd, piv, th), unturn=lambda p, sd: _turn(p, sd, piv, th, True))


def turned(m: Mesh, hands: dict, cut, pivot, radius: float, theta: float, reach: float) -> tuple[Mesh, dict]:
    """the sculpt with both arms turned out, and what was done"""
    V, F, n = m.V, m.F, len(m.V)
    arms, gone, rep = arm.mark(m, hands, cut, pivot, radius)
    who = np.zeros(n, int); who[arms["left"]] = 1; who[arms["right"]] = 2; who[gone] = 3
    w = who[F]; parted = (w != w[:, :1]).any(1) | (w[:, 0] == 3); body = ~parted & (w[:, 0] == 0)
    E = arm.edges(F); ln = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1); step = float(np.median(ln))
    line = np.unique(F[parted]); line = line[who[line] == 0]
    if len(line):
        e = arm.edges(F[body]); g = arm.graph(e, n, np.maximum(np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1), 1e-9))
        near = dijkstra(g, directed=False, indices=line, min_only=True, limit=reach) < reach
        body &= ~near[F].any(1)
    X = V.copy()
    for side, sd in (("left", 1), ("right", -1)):
        X[arms[side]] = _turn(V[arms[side]], sd, pivot, theta)
    keep, was = F[body | (~parted & (w[:, 0] != 0))], patch.boundary(F, n)
    while True:
        keep, loops = patch.open_rims(keep, n, was); crumbs = _severed(V, F, keep, who, 4 * step, reach)
        if not crumbs.any():
            break
        keep = keep[~crumbs]
    P, Q, C, made = patch.close(X, keep, m.C, loops, step)
    used = np.unique(Q); at = -np.ones(len(P), int); at[used] = np.arange(len(used))
    return Mesh(P[used], at[Q], None if C is None else C[used], weld=False), {
        **rep, "cut_faces": int(len(F) - len(keep)), "holes_closed": len(loops), "rebuilt_vertices": int(made[used].sum()),
        "vertices": len(used)}


def _severed(V, F, keep, who, crumb, reach) -> np.ndarray:
    """the faces of `keep` that hung together with more in the sculpt and now hang on nothing: a crumb of the skin rebuilt
    anyway goes with it, anything bigger is refused (cut loose it would float, and retopo_primitives keeps only the body)"""
    n = len(V); _, was = connected_components(arm.graph(arm.edges(F), n), directed=False)
    _, now = connected_components(arm.graph(arm.edges(keep), n), directed=False)
    lab = now[keep[:, 0]]; size = np.bincount(lab, minlength=n); lose = np.zeros(n, bool)
    key = was[keep[:, 0]] * 4 + who[keep[:, 0]]; order = np.lexsort((-size[lab], key)); first = np.ones(len(order), bool)
    first[1:] = np.diff(key[order]) != 0; main = np.zeros(n, bool); main[lab[order[first]]] = True
    for i in np.unique(lab[~main[lab]]):
        P = V[np.unique(keep[lab == i])]; across = float(np.linalg.norm(np.ptp(P, axis=0)))
        if across > crumb:
            raise ValueError(f"reach {reach * 100:.1f} cm past the cut parts a piece {across * 100:.1f} cm across from the sculpt, "
                             f"at {arm._at(P.mean(0))}: give a smaller reach, or move the cut away from it")
        lose[i] = True
    return lose[lab]


def repose(name: str, pivot, hands: dict, cut, radius: float, theta: float = THETA, reach: float = 0.03) -> dict:
    """pivot [x, y, z] the LEFT shoulder pivot (x > 0: on the arm's axis where it leaves the torso; mirrored for the
    right); hands {"left": [x, y, z], "right": [x, y, z]}: a point on the skin of each hand; cut: the closed loop of
    points on the skin round the LEFT arm's root, in order, along the crease between arm and torso (artretopo_arm:
    mirrored, or {"left", "right"}, or several loops; None when the arms are parts of their own); radius: how far the
    arm's skin lies at most from the straight line pivot - hand (its thickness, elbow and hand included): anything farther
    is refused as not arm; reach: how much of the body's skin past the cut is rebuilt (the flare up to the arm; too small
    leaves a rim, too big flattens the side)."""
    r = Run.open(name)
    pivot = [float(v) for v in pivot]
    if len(pivot) != 3 or pivot[0] <= 0:
        raise ValueError("pivot is the LEFT shoulder [x, y, z], x > 0")
    if not isinstance(hands, dict) or set(hands) != {"left", "right"} or any(len(p) != 3 for p in hands.values()):
        raise ValueError('hands: {"left": [x, y, z], "right": [x, y, z]}, a point on the skin of each hand')
    if hands["left"][0] <= 0 or hands["right"][0] >= 0:
        raise ValueError("hands: the character's left is +x, its right -x")
    if not 0 < theta <= 90:
        raise ValueError("theta: degrees out from hanging, 0 < theta <= 90 (65 is the A-pose bind)")
    if not radius > 0:
        raise ValueError("radius: metres, the farthest the arm's skin lies from the line shoulder - hand")
    if not 0 < reach <= 0.2:
        raise ValueError("reach: metres of body skin past the cut to rebuild, up to 0.2")
    old, base = r.cur, r.unturned()
    how = {"theta": float(theta), "pivot": pivot, "hands": {s: [float(x) for x in p] for s, p in hands.items()},
           "cut": {s: [q.tolist() for q in L] for s, L in arm.loops_of(cut).items()}, "radius": float(radius), "reach": float(reach)}
    m, rep = turned(Mesh.load(r.high(base)), hands, cut, pivot, float(radius), float(theta), float(reach))
    said = [f"{s}: the arm is a part of its own and turned whole; the cut given for it was not used"
            for s in ("left", "right") if rep[s]["cut_unused"]]
    for s in ("left", "right"):
        q = rep[s]["left_behind"]; said += [f"{s}: a loose piece at {x['at']} {x['why']} and stayed with the body" for x in q[:5]]
        if len(q) > 5:
            said.append(f"{s}: {len(q) - 5} more loose pieces stayed (left_behind)")
    if said:
        rep["warning"] = "; ".join(said)
    new = r.add(lambda f: write_ply(f, m.V, m.F, m.C))
    r.switch({new: {"by": "repose", "from": base, "how": how, "report": rep}}, new)
    return {**rep, "theta": how["theta"], "sculpt": str(Path(r.w) / "high.ply"), **r.left_behind(old)}
