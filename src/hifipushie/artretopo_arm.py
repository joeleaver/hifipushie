"""Artist retopo: which skin of a fused sculpt is the arm. Told by the caller, never guessed (retopo_repose).

The caller marks a point on each hand and the CUT: a closed loop of points on the skin round the arm's root, along the
crease where it meets the torso (up the front crease, over the shoulder, down the back crease, under the armpit). The
tool joins the points over the mesh; the arm is the skin reached from the hand's point without crossing the loop. A
loop, not a plane: the crease runs at another depth in front than behind (Puddles: x 0.20 and 0.24 at the shoulder),
and every flat cut either left a ledge of arm on the flank or sliced the arm. Only what hangs together with the marked
hand can move: an ear, a knee, a wing, a cape or a belly beside the arm is not reached. An arm that is a part of its
own needs no cut and turns whole.
`mark` refuses, saying what to change, when
  - a point is not on the sculpt, or the hand's is on a loose piece (a button) that does not reach the shoulder;
  - the skin reached runs on to the middle of the body or the other hand (the hand is fused to the hip as well);
  - it lies farther than `radius` from the straight line pivot - hand: something else hangs on it (a cape, a belly).
Loose parts (joined to nothing): a closed void inside the arm is dropped (nobody sees it, and it may run past the cut);
a piece that sits wholly on the arm (a button, a fleck) goes with it; one that also sits on the body, floats off the arm's
skin or reaches out past `radius` stays, and says so. Where both arms are parts of their own, what reaches the middle of the body stays with
it, whichever piece has the most vertices: no arm reaches it. So what stays is not a choice of the body, as in retopo_primitives (artretopo_body): that keeps ONE
piece and must know which; here every piece stays but what hangs on an arm, and a floor, a cloak and the character all reach the middle.
One guess is left: which way round a skin is wound is read off the piece with most triangles (`_voids`), so an open, wavy floor meshed finer than the
character can make the character's pieces pass for voids, and `mark` then refuses the hand's point as not on the sculpt: take the floor off first."""
from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree


def edges(F) -> np.ndarray:
    return np.unique(np.sort(np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1), axis=0)


def graph(E, n, w=None):
    return coo_matrix((np.ones(len(E)) if w is None else w, (E[:, 0], E[:, 1])), shape=(n, n)).tocsr()


def off_line(P, a, b) -> np.ndarray:
    """distance of points to the segment a - b"""
    ab = b - a; t = np.clip((P - a) @ ab / max(ab @ ab, 1e-12), 0, 1)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1)


def _at(p) -> str:
    return "(" + ", ".join(f"{x:.3f}" for x in p) + ")"


def _volume(V, F) -> float:
    t = V[F] - V[F[0, 0]]
    return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum())


def _voids(m, part, count) -> np.ndarray:
    """parts that are closed and wound against the skin round them: the hollow of a void, not a surface"""
    f = part[m.F[:, 0]]; big = np.argmax(np.bincount(f, minlength=count)); sign = np.sign(_volume(m.V, m.F[f == big]))
    e = np.sort(np.concatenate([m.F[:, [0, 1]], m.F[:, [1, 2]], m.F[:, [2, 0]]]), axis=1)
    u, c = np.unique(e, axis=0, return_counts=True); opened = np.unique(part[u[c == 1][:, 0]])
    out = np.zeros(count, bool); order = np.argsort(f, kind="stable"); at = np.searchsorted(f[order], np.arange(count + 1))
    for i in range(count):
        fs = m.F[order[at[i]:at[i + 1]]]
        out[i] = i != big and len(fs) > 0 and i not in opened and np.sign(_volume(m.V, fs)) == -sign
    return out


def loops_of(cut) -> dict:
    """the caller's cut as {side: [loop (k, 3), ...]}: one loop, a list of loops, or {"left": ..., "right": ...}; the
    left ones mirrored when only they are given"""
    def many(c, what):
        try:
            L = [np.asarray(q, float) for q in (c if np.ndim(c[0][0]) else [c])]
        except (TypeError, ValueError, IndexError):
            L = []
        if not L or any(q.ndim != 2 or q.shape[1] != 3 or len(q) < 3 for q in L):
            raise ValueError(f"{what}: a closed loop of at least 3 points [x, y, z] on the skin round the arm's root (or a "
                             "list of such loops)")
        return L
    if cut is None:
        return {"left": [], "right": []}
    if isinstance(cut, dict):
        if set(cut) != {"left", "right"}:
            raise ValueError('cut: one loop for the left arm (mirrored for the right), or {"left": loop, "right": loop}')
        return {s: many(cut[s], f"cut {s}") for s in ("left", "right")}
    left = many(cut, "cut"); return {"left": left, "right": [q * [-1, 1, 1] for q in left]}


def _trace(V, G, ids, loop, side, near) -> np.ndarray:
    """the mesh vertices along a closed loop through the skin points nearest to `loop`"""
    d, j = cKDTree(V[ids]).query(loop)
    if d.max() > near:
        k = int(np.argmax(d))
        raise ValueError(f"cut: point {k + 1} of the {side} loop {_at(loop[k])} is {d[k] * 100:.1f} cm off the skin the hand is "
                         f"part of; the nearest is {_at(V[ids[j[k]]])}. Read it off retopo_slices"
                         + (' (the left loop is mirrored for the right arm: when the arms differ give cut={"left": loop, '
                            '"right": loop})' if side == "right" else ""))
    at = ids[j]; out = []
    if len(set(at.tolist())) < 3:
        raise ValueError(f"cut: the {side} loop's points all fall on {len(set(at.tolist()))} spot(s) of the skin, near "
                         f"{_at(V[at[0]])}: it has to go round the arm's root")
    for a, b in zip(at, np.roll(at, -1)):
        if a == b:
            continue
        _, pred = dijkstra(G, directed=False, indices=a, return_predecessors=True, limit=4 * np.linalg.norm(V[a] - V[b]) + near)
        if pred[b] < 0:
            raise ValueError(f"cut: no way over the skin between {_at(V[a])} and {_at(V[b])} on the {side}: give points between")
        while b != a:
            out.append(int(b)); b = pred[b]
    return np.unique(out)


def mark(m, hands: dict, cut, pivot, radius: float) -> tuple[dict, np.ndarray, dict]:
    """hands {"left": [x, y, z], "right": ...}; cut: loops_of's; pivot [x, y, z] of the LEFT shoulder. Returns
    ({side: vertex mask of what turns}, vertex mask of what goes away (the cut's own line, voids), {side: report})"""
    V, n = m.V, len(m.V); E = edges(m.F); ln = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1); step = float(np.median(ln))
    H = float(np.ptp(V[:, 2])); G = graph(E, n, np.maximum(ln, 1e-9)); cuts = loops_of(cut)
    count, part = connected_components(G, directed=False)
    void = _voids(m, part, count); skin = np.flatnonzero(~void[part]); kd = cKDTree(V[skin])
    seed = {}; arms = {}; rep = {}; pivots = {}; line = np.zeros(n, bool)
    for side in ("left", "right"):
        p = np.asarray(hands[side], float); d, j = kd.query(p)
        if d > max(0.01 * H, 2 * step):
            raise ValueError(f"hands: the {side} point {_at(p)} is not on the sculpt: the nearest skin is {d * 100:.1f} cm "
                             f"away at {_at(V[skin[j]])}. Read a point ON the hand off retopo_slices")
        seed[side] = int(skin[j])
    for side, sd in (("left", 1), ("right", -1)):
        piv = pivots[side] = np.asarray(pivot, float) * [sd, 1, 1]; hand = V[seed[side]]
        other = seed["right" if sd > 0 else "left"]
        got = part == part[seed[side]]; own = not (got & (V[:, 0] * sd <= 0)).any() and not got[other]
        if not own:
            if not cuts[side]:
                raise ValueError(f"cut: the {side} arm is fused to the body: give the loop of points round its root")
            on = np.zeros(n, bool)
            for loop in cuts[side]:
                on[_trace(V, G, np.flatnonzero(got), loop, side, max(0.02 * H, 2 * step))] = True
            if on[seed[side]]:
                raise ValueError(f"cut: the {side} loop runs through the hand's own point {_at(hand)}: it goes round the arm's root")
            line |= on; ok = ~on[E].any(1); g = graph(E[ok], n, np.maximum(ln[ok], 1e-9))
            _, lab = connected_components(g, directed=False); got = lab == lab[seed[side]]
        beyond = got & (V[:, 0] * sd <= 0); beyond[other] = got[other]
        if beyond.any():
            dist, pred = dijkstra(g, directed=False, indices=seed[side], return_predecessors=True)
            i = int(np.flatnonzero(beyond)[np.argmin(dist[beyond])]); path = [i]
            while pred[path[-1]] >= 0:
                path.append(int(pred[path[-1]]))
            path = np.array(path[::-1]); out = np.flatnonzero(off_line(V[path], piv, hand) > radius)
            raise ValueError(
                f"the {side} arm is not parted from the body: from the hand the skin runs on to the body past "
                f"{_at(V[path[out[0] if len(out) else -1]])}. Check that the hand's point is on the hand and that the cut goes "
                "all the way round the arm's root; where the hand or the forearm is fused to the body as well, give a second "
                "loop round that place (cut=[loop, loop])")
        short = np.linalg.norm(V[got] - piv, axis=1).min()
        if short > radius:
            raise ValueError(f"the skin marked by the {side} hand's point {_at(hand)} stops {short * 100:.1f} cm short of the "
                             "shoulder's pivot: it is a loose piece (a button, a glove) or the cut crosses the arm. Mark the "
                             "arm's own skin, or move the cut to the shoulder")
        off = np.where(got, off_line(V, piv, hand), -1); worst = int(np.argmax(off))
        if off[worst] > radius:
            raise ValueError(f"the skin marked by the {side} hand's point runs to {_at(V[worst])}, {off[worst] * 100:.1f} cm "
                             f"from the line shoulder - hand (radius {radius * 100:.1f} cm). If that is not arm (a cape, a wing, "
                             "a belly fused to it), move the cut so it stays with the body, or part them in the sculpt; if it "
                             "is arm, give a bigger radius")
        arms[side] = got
        rep[side] = {"own_part": bool(own), "cut_unused": bool(own and cuts[side]), "carried": [], "left_behind": []}
    drop = _loose(m, part, count, void, arms, rep, pivots, {s: V[seed[s]] for s in arms}, radius, 2 * step)
    for side, got in arms.items():
        rep[side]["moved_vertices"] = int(got.sum())
        rep[side]["box"] = [V[got].min(0).round(3).tolist(), V[got].max(0).round(3).tolist()]
    return arms, drop | line, rep


def _loose(m, part, count, void, arms, rep, piv, hand, radius, touch) -> np.ndarray:
    """add to `arms` the loose parts that sit wholly on one; returns the vertices of voids inside one"""
    V = m.V; drop = np.zeros(len(V), bool)
    held = np.unique(part[arms["left"] | arms["right"]]); rest = np.setdiff1d(np.arange(count), held)
    solid = rest[~void[rest]]
    order = np.argsort(part, kind="stable"); at = np.searchsorted(part[order], np.arange(count + 1)); middle = []
    if all(r["own_part"] for r in rep.values()):            # the body is none of `held`: it is among what reaches the middle, as no arm does
        middle = [int(i) for i in solid if V[ids := order[at[i]:at[i + 1]], 0].min() <= touch / 2 and V[ids, 0].max() >= -touch / 2]
    ref = np.flatnonzero(np.isin(part, np.concatenate([held, middle]).astype(int))); kd = cKDTree(V[ref])
    for i in middle if len(middle) > 1 else []:             # one alone is the body; of several, none is known to be it
        ids = order[at[i]:at[i + 1]]; more = ref[part[ref] != i]; d, j = cKDTree(V[more]).query(V[ids])
        for side in arms:
            on = arms[side][more[j]]
            if on.mean() > 0.05 and d[on].min() <= touch:
                rep[side]["left_behind"].append({"at": V[ids].mean(0).round(3).tolist(), "vertices": len(ids),
                                                 "why": "reaches the middle of the body (right for the body itself and what it wears; a thing held in the hand is a prop: cut it out first)"})
    for i in np.setdiff1d(rest, middle):
        ids = order[at[i]:at[i + 1]]; d, j = kd.query(V[ids])
        for side in arms:
            on = arms[side][ref[j]]
            if not on.any():
                continue
            if void[i]:
                drop[ids] = True
                continue
            note = {"at": V[ids].mean(0).round(3).tolist(), "vertices": len(ids)}; gap = float(d.min())
            wide = off_line(V[ids], piv[side], hand[side]).max() > radius
            if on.all() and gap <= touch and not wide:
                arms[side][ids] = True; rep[side]["carried"].append(note)
            elif on.mean() > 0.05:
                why = (f"hangs {gap * 100:.1f} cm off the arm's skin" if gap > touch else "sits on arm and body" if not on.all()
                       else "sits on the arm but reaches farther out than radius")
                rep[side]["left_behind"].append({**note, "why": why})
    return drop
