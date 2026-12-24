"""Artist retopo: a drawn eyelid's edge put on a line (`Cage.lid`): the brow's own lower edge, so that the lid comes out from under it,
or any line across the eye.

The lid is a sheet the cage already has, its vertices in the group `lid` (an upper one) or `lid_low`: a shell over the ball from its
root forward to its edge, and a lining from the edge back in, in rows from corner to corner. The edge is found, not named: of the rows
through the vertex that stands furthest shut, the one that lies furthest shut as a whole. Three rows move:
  the edge: on the line as seen along `facing`, slid in along it to `off` (of R) outside the ball, `lift` past the line (under the brow);
  the shell's next row: `hold` further round the ball. A shell whose next row is far off draws the edge up and away from where it is
    put (11 mm, on the lid this was made for);
  the lining's first row: straight back into the ball, where it can't be seen.
Between that row and the shell's root, rows are added, STEP or less apart round the ball: a lid that spans more in one face cuts straight
through the ball, and that part comes into view when the lid shuts, however well it hides at rest.
Where the cage goes on past a row's ends inside the ball (a lid drawn as closed rings), it goes in straight beneath them: from
anywhere else it draws the lid's corners down over the eye.
Up, shut and round the ball are all told square to the lid's hinge: the eye's own `axis` (`cage.eyes`, from retopo_primitives) where it is
set aslant, else a level one.
`cover`: the line ends where the brow does, which may be short of the eye's own corners, and past it a sliver of ball shows with the lid half shut. The line
then runs on past both ends, level with them round the hinge, until it is PAST beyond the edge of the opening `Cage.eye` drew there. Without it, a lid
that ends more than SHORT short of that edge is told of.
What moves with the lid by more than half is noted in `cage.drawn`: a drawn lid however near the brow it lies, never the sculpt's skin."""
from __future__ import annotations

import numpy as np

from .artretopo_extra import above, hinged
from .artretopo_eye import ends_short, hinge_of

LINING = 0.96               # of R: how far out the lining's first row lies
UNDER = 0.85                # of R: how deep what goes on past the lid's ends lies beneath them

ROOT = 0.05                 # of the lid's radius: skin this far out over a lid's root, and the root is inside the head
PAST = 0.08                 # of R: how far beyond the opening's edge, along the hinge, a lid that covers it ends
SHORT = 0.02                # of R: a lid ending this much short of that edge shows a sliver of ball half shut
STEP = 25.0                 # degrees round the ball from one row of the shell to the next, at most


def _across(F, a, b) -> list:
    """the edges side by side with (a, b) across the strip of quads it lies in, both ways: [[(a, b), (a', b'), ...], and whether it closes"""
    beside: dict = {}
    for q in F:
        for k in range(4):
            u, v, w, x = (q[(k + j) % 4] for j in range(4)); beside.setdefault((u, v), []).append((x, w)); beside.setdefault((v, u), []).append((w, x))
    out = [(a, b)]
    for turn in (0, 1):
        while True:
            on = [e for e in beside.get(out[-1], ()) if e not in out]
            if not on:
                break
            out.append(on[0])
        if out[0] in beside.get(out[-1], ()) and len(out) > 2:
            return out
        out = out[::-1] if not turn else out
    return out


def fill(cage, shell, edge, part, c, r) -> int:
    """rows added between the shell's front row and what lies behind it, on the ball r from c, until none spans more than STEP; how many"""
    from .artretopo_loops import _hand_on
    at = lambda i: np.asarray(cage.V[i], float) - c; mid = shell[len(shell) // 2]; ring = set(shell) | set(edge)
    behind = sorted({w for q in cage.F if mid in q for w in (q[q.index(mid) - 1], q[(q.index(mid) + 1) % 4])} & part - ring)
    if not behind:
        return 0
    strip = _across(cage.F, mid, behind[0]); unit = lambda w: w / max(np.linalg.norm(w), 1e-12); lid = [set(e) <= part for e in strip]
    turn = lambda a, b: np.arccos(np.clip(unit(at(a)) @ unit(at(b)), -1, 1)); n = int(np.ceil(np.degrees(max(turn(*e) for e, k in zip(strip, lid) if k)) / STEP - 1e-9))
    if n < 2:
        return 0
    for b in {b for (_, b), on in zip(strip, lid) if on}:           # a root inside the head turns with its lid: further out than the lid, it
        d = np.linalg.norm(at(b)); t = np.asarray(cage.s.m.rays(c, unit(at(b))))                           # comes out of the forehead
        if d > r and (t > d + ROOT * r).any():
            cage.V[b] = c + r * unit(at(b))
    chain = {}
    for (a, b), on in zip(strip, lid):
        chain[a, b] = [a]; w = turn(a, b); ua, ub = unit(at(a)), unit(at(b))
        for s in np.arange(1, n) / n:
            p = (1 - s) * at(a) + s * at(b)
            if on:                                          # round the ball, and out to the root only at the end of the way
                p = (np.sin((1 - s) * w) * ua + np.sin(s * w) * ub) / max(np.sin(w), 1e-6) * (r + s ** 4 * max(np.linalg.norm(at(b)) - r, 0))
            v = cage.add(c + p); cage.pin(v); _hand_on(cage, v, [(a, 1 - s), (b, s)], designed=True); chain[a, b].append(v)
        chain[a, b].append(b); e = (min(a, b), max(a, b))
        if e in cage.seams:
            cage.seams.remove(e); cage.seams |= {(min(x, y), max(x, y)) for x, y in zip(chain[a, b], chain[a, b][1:])}
    F = []
    for q in cage.F:
        two = [e for e in strip if set(e) <= set(q)]
        if len(two) != 2:
            F.append(q); continue
        to = {i: (chain[e], k) for e in two for k, i in enumerate(e)}
        F += [[to[i][0][j + to[i][1]] for i in q] for j in range(n)]
    cage.F = F; return n - 1


def _sheets(ids, F) -> list:
    """the group's vertices, a set per lid: those that faces of the cage hold together"""
    left = set(ids); out = []
    while left:
        part = {left.pop()}; todo = True
        while todo:
            todo = {i for q in F if part & set(q) for i in q if i in left}; left -= todo; part |= todo
        out.append(part)
    return out


def rows(F, V, part, shut) -> tuple:
    """(the edge's row, the shell's row beside it, the lining's) of one lid; shut: how far from shut each vertex stands"""
    faces = [set(q) for q in F if set(q) & part]; near: dict = {}
    for q in F:
        for a, b in zip(q, q[1:] + q[:1]):
            if a in part and b in part:
                near.setdefault(a, set()).add(b); near.setdefault(b, set()).add(a)
    beside = lambda a, b, v: any({a, b, v} <= q for q in faces)

    def walk(u, v):
        way = [v]
        while True:
            on = [w for w in near[v] if w != u and w not in way and not beside(u, w, v)]
            if len(on) != 1:
                return way
            u, v = v, on[0]; way.append(v)
    first = min(part, key=shut); found = []
    for v in near.get(first, ()):
        back = [w for w in near[first] if w != v and not beside(v, w, first)]
        found.append((walk(first, back[0])[::-1] if len(back) == 1 else []) + [first] + walk(first, v))
    edge = min((r for r in found if len(r) >= 3), key=lambda r: np.mean([shut(i) for i in r]), default=None)
    sides = []
    for s in (near[edge[0]] - set(edge) if edge else ()):
        side = [s]
        for u, v in zip(edge, edge[1:]):
            side += [w for w in near[v] - set(edge) if any({u, v, w, side[-1]} <= q for q in faces)][:1]
        sides.append(side)
    if edge is None or len(sides) != 2 or any(len(s) != len(edge) for s in sides):
        raise ValueError("lid: no edge found in the group: a lid is rows of vertices from corner to corner, all in the group: a shell over the ball, its edge, and "
                         "at least one row of lining behind the edge. Rows that lean belong to an eye set aslant: retopo_primitives eyes=[{c, R, \"axis\"}] says how far")
    return edge, *sides


def _opening(cage, c, R):
    """the edge of the eye `Cage.eye` drew round this ball, or None"""
    return next((edge for at, edge in cage.openings if np.linalg.norm(at - c) < 0.1 * R), None)


def run_on(line, edge, c, R, r, d, axis=None) -> np.ndarray:
    """the line with both ends run on round the ball r, each level with its end about the hinge, to PAST beyond the opening's edge"""
    h, f, up = hinge_of(edge, c, axis); x = (edge - c) @ h; out = [line]
    for k in (0, -1):
        w = line[k] - c; w = w - (w @ d) * d; n = np.linalg.norm(w); w = w + np.sqrt(max(r * r - n * n, 0)) * d; a = np.arctan2(w @ up, w @ f)      # as `put` lays it on the ball
        s = np.sign((line[k] - line[-1 - k]) @ h); x0, x1 = s * (w @ h), min((s * x).max() + PAST * R, 0.95 * r)
        X = np.arange(x0, x1, 0.02 * R)[1:].tolist() + [x1] if x1 > x0 else []
        more = [c + q for q in (s * t * h + np.sqrt(r * r - t * t) * (np.cos(a) * f + np.sin(a) * up) for t in X) if q @ d > 0.1 * r]      # past the outline it would come back
        if more:
            out = [np.array(more[::-1])] + out if k == 0 else out + [np.array(more)]
    return np.vstack(out)


def _laid(line, c, r, d) -> np.ndarray:
    """the line as it comes to lie on the ball r, seen along d; what is past the ball's outline, on the outline"""
    w = np.asarray(line, float) - c; w = w - (w @ d)[:, None] * d; n = np.linalg.norm(w, axis=1)[:, None]
    return c + np.where(n < r, w + np.sqrt(np.maximum(r * r - n * n, 0)) * d, w * r / np.maximum(n, 1e-12))


def put(cage, line, centre, R, group="lid", off=0.04, lift=0.002, hold=0.012, facing=(0, -1, 0), cover=False) -> list:
    if group not in ("lid", "lid_low") or not cage.groups.get(group):
        raise ValueError(f"lid: group {group!r}: 'lid' (an upper lid) or 'lid_low', with the lid's vertices in it")
    if off <= 0 or hold <= 0:
        raise ValueError(f"lid: off {off} (of R, outside the ball), hold {hold} (metres): both more than 0")
    c, d, line = np.asarray(centre, float), np.asarray(facing, float), np.asarray(line, float); d = d / np.linalg.norm(d); r = (1 + off) * R
    own = min((e for e in hinged(cage.eyes) if np.linalg.norm(c - e["c"]) < R), key=lambda e: np.linalg.norm(c - e["c"]), default={})
    edge = _opening(cage, c, R)
    axis = own.get("axis"); up = above(axis) * (1.0 if group == "lid" else -1.0)
    short = lambda w, d: [f"{1e3 * s:.0f} mm at the end {side}" for side, s, _ in ends_short(_laid(w + lift * up, c, r, d), edge, c, axis) if s > SHORT * R]
    if cover:
        if edge is None:
            raise ValueError("lid: cover=True runs the lid on past the corners of the eye that c.eye drew round this ball, and there is none: call c.eye first, with the same centre")
        drawn, out = line, hinge_of(edge, c, axis)[1]; line = run_on(drawn, edge, c, R, r, d, axis)
        if left := short(line, d):          # an eye that looks far aside goes on round the outline of the ball as seen along `facing`
            cage.notes.append(f"lid at {c.round(3).tolist()}: cover=True could not run it on to the eye's own edge: {', '.join(left)} short. " + (
                "The opening goes on past the ball's outline there: make the eye's edge narrower or the ball bigger" if short(run_on(drawn, edge, c, R, r, out, axis), out) else
                f"The eye looks aside: give the way it looks, c.lid(..., cover=True, facing={out.round(2).tolist()}). Seen that way the line comes to lie elsewhere on the ball, "
                "its edge some mm higher or lower: look at the lid at rest again after"))
    elif edge is not None:
        if far := short(line, d):
            cage.notes.append(f"lid at {c.round(3).tolist()}: it ends short of the eye's own edge, along the hinge: {', '.join(far)}. Half shut, a sliver of ball shows past it: "
                              "c.lid(..., cover=True) runs it on beneath the skin beyond both corners; then look at it at rest, half shut and shut")
    at = lambda i: np.asarray(cage.V[i], float) - c
    part = min(_sheets(cage.groups[group], cage.F), key=lambda s: np.linalg.norm(np.mean([at(i) for i in s], axis=0)))
    edge, a, b = rows(cage.F, cage.V, part, lambda i: np.arctan2(at(i) @ up, at(i) @ d)); far = lambda s: np.mean([np.linalg.norm(at(i)) for i in s])
    shell, lining = (a, b) if far(a) > far(b) else (b, a); run = line[-1] - line[0]
    if (at(edge[-1]) - at(edge[0])) @ run < 0:
        edge, shell, lining = edge[::-1], shell[::-1], lining[::-1]
    unit = lambda w: w / np.linalg.norm(w)
    for p, i, j, k in zip(cage.spread(line, len(edge)), edge, shell, lining):
        w = p + lift * up - c; w = w - (w @ d) * d; n = np.linalg.norm(w)
        w = w + np.sqrt(r * r - n * n) * d if n < r else w * r / n                  # past the ball's outline: on the outline
        cage.V[i], cage.V[j], cage.V[k] = c + w, c + r * unit(w + hold * up), c + LINING * R * unit(w) + hold / 2 * up
    for row in (shell, edge, lining):
        for i in (row[0], row[-1]):
            for k in {k for q in cage.F if i in q for k in (q[q.index(i) - 1], q[(q.index(i) + 1) % 4])} - part:
                if np.linalg.norm(at(k)) < R:
                    cage.V[k] = c + UNDER * R * unit(at(i)); cage.pin(k)
    share = cage.groups[group]; cage.drawn |= {i for i in part if not isinstance(share, dict) or share[i] > 0.5}      # less: the brow it hands over to
    cage.pin(edge, shell, lining); cage.land(edge); fill(cage, shell, edge, part, c, r)
    return edge
