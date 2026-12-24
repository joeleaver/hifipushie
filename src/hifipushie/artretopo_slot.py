"""Artist retopo: a cleft narrower than a quad (`Cage.slot`): a cloven hoof's, the slit between two fused fingers.

One column of vertices on its floor makes a wide V of it: the skin runs straight from the floor to the next column, 14 to 18 mm under the sculpt on a
racer 1 m tall, further than the bake's rays reach. So the edges down the floor open to three columns, lip | floor | lip, the lips close by the slit.

Where the lips lie is read off the sculpt: it is cut across the line at each vertex, and from the cleft's floor the outline is followed up both walls to
where it has turned over to the outer skin (LIP degrees from it). On soft lips that is far out, so `width` bounds it, but never inside the cleft: a lip
has the most of its wall (CLIMB) under it. A cleft that widens takes its lips out with it. The floor's vertices go to that
floor too: one left part way down is pressed onto whichever wall is nearer. An end stays one vertex, all quads: the slit closes there. Where two
fingers part the slit runs out into the gap between them, and its last vertex has six edges (the line, two round the root of each finger, the gap's own
floor): it opens as well, and the gap's floor widens to meet it.

Nothing of the cage is touched before all of it is known to work."""
from __future__ import annotations

import numpy as np

from .artretopo_land import _wound
from .artretopo_loops import _hand_on
from .artretopo_names import _number, weights

WIDE = 0.4                  # lip to lip at most, x the way across from the column on one side to the one on the other
WALL, LIP = 35.0, 30.0      # degrees off the outer skin: a wall is steeper than the one, a lip is where it has come down to the other
CLIMB = 0.95                 # x the wall's height: a lip lies no lower, however narrow the width asked for
OPEN = 0.25                 # x the width: a cleft less deep than this has closed


def _fan(v, faces, W):
    """the vertices round v in order, counter-clockwise as the faces are wound, and the face after each. None: v lies on a border"""
    nxt = {}
    for k in faces:
        q = W[k]; a = q.index(v)
        if q[(a + 1) % 4] in nxt:
            return None
        nxt[q[(a + 1) % 4]] = (q[a - 1], k)
    x = first = next(iter(nxt)); order, after = [], []
    while x in nxt:
        y, k = nxt.pop(x); order.append(x); after.append(k); x = y
    return (order, after) if x == first and not nxt else None


def _turned(fan, x):
    i = fan[0].index(x); return fan[0][i:] + fan[0][:i], fan[1][i:] + fan[1][:i]


def cross_cut(mesh, p, t, n, wide, reach):
    """the sculpt cut across a line at p (t along it, n out of the skin): (the cleft's floor, its lip on the n x t side, the other lip, the depth) or None
    where there is none: no walls steeper than WALL on both sides, `reach` or nearer. wide: lip to lip at most, but for a cleft that is wider itself"""
    u = np.cross(n, t); step = wide / 40; best = None
    for P, closed in mesh.outlines(p, t, u, n):
        P = np.vstack([P, P[:1]]) if closed else P; at = np.r_[0, np.linalg.norm(np.diff(P, axis=0), axis=1).cumsum()]
        if at[-1] < 8 * step:
            continue
        s = np.linspace(0, at[-1], int(at[-1] / step) + 1); Q = np.stack([np.interp(s, at, P[:, k]) for k in (0, 1)], 1); d = np.linalg.norm(Q, axis=1)
        if best is None or d.min() < best[0]:
            best = d.min(), Q[:-1] if closed else Q, closed
    if best is None:
        return None
    _, Q, closed = best; m = len(Q); i = int(np.linalg.norm(Q, axis=1).argmin())

    def way(i, d):
        """the outline from its i-th point on, one way"""
        k = i + d * np.arange(m); return Q[k % m] if closed else Q[k[(k >= 0) & (k < m)]]
    low, floor = Q[i], (i, 1)
    for d in (1, -1):                           # down to the floor, over bumps lower than two steps
        y = way(i, d)[:, 1]; up = np.flatnonzero(y > np.minimum.accumulate(y) + 2 * step); y = y[:up[0]] if len(up) else y
        if y.min() < low[1] - 1e-12:
            low, floor = way(i, d)[y.argmin()], (i + d * int(y.argmin()), d)
    ways = [way(floor[0] % m if closed else floor[0], d) for d in (1, -1)]; lips = []
    if min(map(len, ways)) < 9:
        return None
    for R in sorted(ways, key=lambda R: -R[8][0]):          # the n x t side first, also where the slit goes in at a slant
        side = -1 if lips else 1; k = np.arange(len(R)); g = R[np.minimum(k + 2, len(R) - 1)] - R[np.maximum(k - 2, 0)]; out = np.abs(R[:, 0] - low[0])
        steep = np.degrees(np.arctan2(g[:, 1], g[:, 0] * side)); wall = np.flatnonzero(steep > WALL)
        if not len(wall) or out[:wall[0] + 1].max() > max(reach, wide / 2):
            return None
        turned = np.flatnonzero((k > wall[0]) & (steep < LIP)); top = int(turned[0]) if len(turned) else int(R[:, 1].argmax())
        if R[top, 1] <= low[1] or top <= wall[0]:
            return None
        near = np.flatnonzero((k > wall[0]) & (k < top) & (out > wide / 2) & (R[:, 1] - low[1] > CLIMB * (R[top, 1] - low[1]))); lips.append(R[near[0] if len(near) else top])
    put = lambda q: np.asarray(p) + q[0] * u + q[1] * n
    return put(low), put(lips[0]), put(lips[1]), float(min(lips[0][1], lips[1][1]) - low[1])


class _Line:
    """the line in the cage: its faces, wound alike and outward, and what lies left and right of each vertex; refused where it can't be opened"""

    def __init__(self, cage, line):
        F, at = cage.F, lambda i: np.round(cage.V[i], 3).tolist(); used = {i for q in F for i in q}; self.line = line
        if len(line) < 2:
            raise ValueError("slot: give the vertices that run down the cleft's floor in order, 4 or more (one end, the floor, the other end)")
        if lost := [i for i in line if i not in used]:
            raise ValueError(f"slot: no face of the cage has vertex {lost[0]}: take the line from the cage as it is now")
        if len(set(line)) < len(line):
            twice = next(i for i in line if line.count(i) > 1)
            raise ValueError(f"slot: the line comes back to vertex {twice} at {at(twice)}: a slot runs from one end to another and never meets itself; give two lines")
        here = set(line); self.faces = [k for k, q in enumerate(F) if here & set(q)]
        if bad := [k for k in self.faces if len(set(F[k])) != 4 or len(F[k]) != 4]:
            raise ValueError(f"slot: the face at {np.mean([cage.V[i] for i in F[bad[0]]], 0).round(3).tolist()} beside the line is no quad: draw it in quads first")
        edges: dict = {}
        for k in self.faces:
            for e in zip(F[k], F[k][1:] + F[k][:1]):
                edges.setdefault(frozenset(e), []).append(k)
        for a, b in zip(line, line[1:]):
            n = len(edges.get(frozenset((a, b)), ()))
            if n != 2:
                raise ValueError(f"slot: no edge of the cage joins vertices {a} and {b}: give the line in order, every vertex of it" if not n else
                                 f"slot: the edge from {a} to {b} at {at(a)} has {n} face{'s' * (n > 1)}, not two: "
                                 + ("a slot can't run along the cage's border: close the hole beside it first" if n == 1 else "take the extra ones away first"))
        for k in self.faces:
            on = sorted(line.index(i) for i in F[k] if i in here)
            if on[-1] - on[0] != len(on) - 1 or len(on) > 2:
                raise ValueError(f"slot: the line turns back beside itself round the face at {np.mean([cage.V[i] for i in F[k]], 0).round(3).tolist()}: "
                                 "a line that runs straight on, from edge to edge, never two edges of one face")
        W = _wound([F[k] for k in self.faces]).tolist(); X = np.array([[cage.V[i] for i in q] for q in W]); g = np.cross(X[:, 2] - X[:, 0], X[:, 3] - X[:, 1])
        if sum(a @ cage.body.normal_at(b) for a, b in zip(g, X.mean(1))) * (1 if cage.body.m.signed_volume() >= 0 else -1) < 0:
            W, g = [q[::-1] for q in W], -g
        self.W, self.g = dict(zip(self.faces, W)), dict(zip(self.faces, g))
        self.fans = [_fan(i, [k for k in self.faces if i in F[k]], self.W) for i in line]; P = np.array([cage.V[i] for i in line]); self.t, self.n = [], []
        for j, i in enumerate(line):
            t = P[min(j + 1, len(P) - 1)] - P[max(j - 1, 0)]; t = t / max(np.linalg.norm(t), 1e-12); n = sum(self.g[k] for k in self.faces if i in F[k])
            n = n - (n @ t) * t; self.t.append(t); self.n.append(n / max(np.linalg.norm(n), 1e-12))
            if 0 < j < len(line) - 1 and not self.fans[j]:
                raise ValueError(f"slot: vertex {i} at {at(i)} lies on the cage's border: only the line's ends may; close the hole there first")

    def sides(self, j, ahead, back):
        """the vertices beside the line's j-th, left and right as one goes along it on the skin, and the faces: ahead and back are the vertices before
        and behind it there"""
        o, k = _turned(self.fans[j], ahead); b = o.index(back); return (o[1:b], k[:b]), (o[b + 1:], k[b:])


def slot(cage, line, width=None):
    """see Cage.slot"""
    line = [int(i) for i in line]; done = {e for s in cage.slots for e in s}
    if any(frozenset(e) in done for e in zip(line, line[1:])):
        raise ValueError("slot: this line is a slot already, three columns wide: call it once. Lips in the wrong place: move them with c.put, or take this call out and "
                         "put another width in the first")
    weights(cage.groups, {i for q in cage.F for i in q}); L = _Line(cage, line); V = [np.asarray(cage.V[i], float) for i in line]; last = len(line) - 1
    if width is not None and not (_number(width) and width > 0):
        raise ValueError(f"slot: width {width!r}: lip to lip at most, in metres (0.012 = 12 mm), or leave it out")
    mid = {j: L.sides(j, line[j + 1], line[j - 1]) for j in range(1, last)}; gap = {}
    for j, back in ((0, 1), (last, last - 1)):           # an end where two fingers part: six edges meet there, the gap's floor straight on from the line
        if L.fans[j] and len(L.fans[j][0]) >= 6 and len(L.fans[j][0]) % 2 == 0:
            o = _turned(L.fans[j], line[back])[0]; gap[j] = o[len(o) // 2]
    across = lambda j, s: max(mid[j][s][0], key=lambda x: (np.asarray(cage.V[x]) - V[j]) @ np.cross(L.n[j], L.t[j]) * (1 - 2 * s))
    if not mid and not gap:
        raise ValueError("slot: a line of 2 vertices has nothing between its ends: 4 or more, from where the cleft closes to where it closes")
    reach = [np.linalg.norm(np.asarray(cage.V[across(j, 0)]) - cage.V[across(j, 1)]) for j in mid]
    reach = reach or [2 * np.median([np.linalg.norm(np.asarray(cage.V[x]) - V[j]) for j in gap for x in L.fans[j][0]])]
    wide = float(width) if width else WIDE * float(np.median(reach)); cut = [cross_cut(cage.body.m, p, t, n, wide, np.median(reach) / 2) for p, t, n in zip(V, L.t, L.n)]
    shut = []
    for j, x in list(gap.items()):
        if cut[j] is None or cut[j][3] < OPEN * wide:
            del gap[j]; shut.append(j)                   # six edges, but the slit is closed: an end like any other
        else:
            ahead, back = (x, line[j - 1]) if j else (line[1], x); mid[j] = L.sides(j, ahead, back)
    if len(mid) < 2:
        raise ValueError(f"slot: the line has {len(mid)} of its vertices to open, too few: two quads there would share both their edges. 4 vertices or more, "
                         "from where the cleft closes to where it closes: put another ring across it")
    known = [j for j in mid if cut[j]]
    if not known:
        raise ValueError(f"slot: the sculpt has no cleft along this line (cut across at {np.round(V[min(mid)], 3).tolist()} and {len(mid) - 1} more places, up to {1e3 * max(wide, float(np.median(reach))):.0f} mm "
                         "wide, no two walls rise beside it): put its vertices on the cleft's floor, or say a larger width")
    # ---- where everything goes, before anything is changed
    put, u = {}, {j: np.cross(L.n[j], L.t[j]) for j in mid}; half = np.median([[(cut[j][1 + s] - cut[j][0]) @ u[j] * (1 - 2 * s) for s in (0, 1)] for j in known])
    for j in mid:
        floor, *lips = cut[j][:3] if cut[j] else (V[j], *(cage.closest(V[j] + s * half * u[j]) for s in (1, -1)))
        put[j] = (V[j] if line[j] in cage.pinned else floor, *lips)
    new = {(j, s): len(cage.V) + k for k, (j, s) in enumerate((j, s) for j in sorted(mid) for s in (0, 1))}; F = {}; pos = {new[j, s]: put[j][1 + s] for j, s in new}
    pos.update({line[j]: put[j][0] for j in mid}); web = {k: j for j, x in gap.items() for k in L.faces if line[j] in cage.F[k] and x in cage.F[k]}
    for (j, s), i in new.items():
        for k in mid[j][s][1]:
            if web.get(k) != j:
                F[k] = [i if x == line[j] else x for x in F.get(k, L.W[k])]
    X = lambda q: np.array([pos[i] if i in pos else cage.V[i] for i in q]); face = lambda q: np.cross(q[2] - q[0], q[3] - q[1])
    out = {k: np.mean([L.n[line.index(i)] for i in L.W[k] if i in line], 0) for k in F}          # turned from how it lay, or, if it faced out of the skin, from that
    gone = max(np.linalg.norm(put[j][1] - put[j][2]) for j in mid)
    if over := [k for k, q in F.items() if (g := face(X(q))) @ L.g[k] <= 0 or g @ out[k] <= 0 < L.g[k] @ out[k]]:
        raise ValueError(f"slot: the face at {X(L.W[over[0]]).mean(0).round(3).tolist()} would turn over: the lips come out up to {1e3 * gone:.0f} mm apart and pass the column beside them. "
                         + ("Say a smaller width, or move that column out first" if gone <= 1.01 * wide else "The cleft itself is that wide: move that column out over its lip first"))
    more, lip = [], lambda j, s: new.get((j, s), line[j])
    for j in range(last):                                # wound as the faces are: left of the line first
        a, b = line[j], line[j + 1]; l0, l1, r0, r1 = lip(j, 0), lip(j + 1, 0), lip(j, 1), lip(j + 1, 1)
        more += [[a, r1, b, l1]] if j not in mid else [[a, r0, b, l0]] if j + 1 not in mid else [[a, b, l1, l0], [b, a, r0, r1]]
    via = {(line[j], x): i for (j, s), i in new.items() for x in mid[j][s][0]}
    via.update({(line[j], line[k]): new[k, 0] for j, k in ((0, 1), (last, last - 1)) if j not in mid})     # an end's edge along the floor goes round by a lip
    for j, x in gap.items():                             # the gap's two faces take the lips; one more lies on its floor between them
        f = line[j]; far = {}
        for k in [k for k in web if web[k] == j]:
            q = L.W[k]; a = q.index(f); q = q[a:] + q[:a]; s = int(q[1] in mid[j][1][0] or q[3] in mid[j][1][0])
            fw = q[3] == x; F[k] = [f, new[j, s], q[1], q[2]] if fw else [f, q[2], q[3], new[j, s]]; far[fw] = q[2]
        more.append([f, far[True], x, far[False]]); via[f, x] = far[True]
    # ---- and now it is done
    fore = {k: any(W[a - 1] == q[b - 1] and W[a] == q[b] for a in range(4) for b in range(4)) for k in L.faces for W, q in ((L.W[k], cage.F[k]),)}
    beside = {(j, s): across(j, s) for j, s in new}; old = {k: cage.F[k] for k in F}
    for (j, s), i in new.items():
        cage.add(put[j][1 + s]); d = [np.linalg.norm(put[j][1 + s] - p) for p in (put[j][0], np.asarray(cage.V[beside[j, s]]))]; t = d[0] / max(sum(d), 1e-12)
        _hand_on(cage, i, [(line[j], 1 - t), (beside[j, s], t)])
        for held in (cage.pinned, cage.drawn):           # invented only between two that are
            if {line[j], beside[j, s]} <= held:
                held.add(i)
    for j in mid:
        cage.put(line[j], put[j][0])
    same = sum(fore.values()) * 2 >= len(fore)
    for k in old:
        cage.F[k][:] = F[k] if fore[k] else F[k][::-1]
    cage.F += more if same else [q[::-1] for q in more]
    step = lambda a, b: via.get((a, b), via.get((b, a))); ends = [i for e in cage.seams for i in e]
    for a, b in [e for e in cage.seams if step(*e) is not None]:
        cage.seams.discard((a, b)); m = step(a, b)
        if m in new.values() or ends.count(a) > 1 and ends.count(b) > 1:       # a seam that ended at the gap's floor ends one vertex sooner
            cage.seams |= {(min(a, m), max(a, m)), (min(b, m), max(b, m))}
    for it in cage.lines.values():
        p = it["loop"]; q = p + p[:1] * it["closed"]; q = [x for a, b in zip(q, q[1:]) for x in ([a] if step(a, b) is None else [a, step(a, b)])]; it["loop"] = q if it["closed"] else q + p[-1:]
    cage.slots.append([frozenset(e) for e in zip(line, line[1:])]); _tell(cage, line, cut, mid, gap, shut, known, half, wide, width)
    return [new[j, 0] for j in sorted(mid)], [new[j, 1] for j in sorted(mid)]


def _tell(cage, line, cut, mid, gap, shut, known, half, wide, width):
    at = lambda j: np.round(cage.V[line[j]], 3).tolist()
    for j in {0, len(line) - 1} - set(gap):
        if cut[j] and cut[j][3] >= OPEN * wide:
            cage.notes.append(f"slot: the cleft is still {1e3 * cut[j][3]:.0f} mm deep at the line's end at {at(j)}, where the slot closes: carry the line on to where the cleft does")
    for j in shut:
        cage.notes.append(f"slot: six edges meet at the line's end at {at(j)}, as where two fingers part, but the sculpt has no open cleft there, so the slot closes. If they do "
                          "part there, put that vertex up on the skin where they join, inside the cleft (c.put), and call slot after")
    if width and (over := [j for j in known if np.linalg.norm(cut[j][1] - cut[j][2]) > 1.1 * wide]):
        most = max(over, key=lambda j: np.linalg.norm(cut[j][1] - cut[j][2]))
        cage.notes.append(f"slot: the cleft itself is wider than the {1e3 * wide:.0f} mm asked for: its lips lie {1e3 * np.linalg.norm(cut[most][1] - cut[most][2]):.0f} mm apart at {at(most)}")
    if len(known) < len(mid):
        lost = [j for j in mid if j not in known]
        cage.notes.append(f"slot: at {len(lost)} of the {len(mid)} vertices between the line's ends (first at {at(lost[0])}) the sculpt shows no two walls: the lips lie "
                          f"{1e3 * half:.1f} mm either side there, as at the others. Look whether the line has left the cleft")
