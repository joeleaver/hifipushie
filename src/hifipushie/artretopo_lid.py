"""Artist retopo: a drawn eyelid's edge put on a line (`Cage.lid`): the brow's own lower edge, so that the lid comes out from under it,
or any line across the eye.

The lid is a sheet the cage already has, its vertices in the group `lid` (an upper one) or `lid_low`: a shell over the ball from its
root forward to its edge, and a lining from the edge back in, in rows from corner to corner. The edge is found, not named: of the rows
through the vertex that stands furthest shut, the one that lies furthest shut as a whole. Three rows move:
  the edge: on the line as seen along `facing`, slid in along it to `off` (of R) outside the ball, `lift` past the line (under the brow);
  the shell's next row: `hold` further round the ball. A shell whose next row is far off draws the edge up and away from where it is
    put (11 mm, on the lid this was made for);
  the lining's first row: straight back into the ball, where it can't be seen.
Where the cage goes on past a row's ends inside the ball (a lid drawn as closed rings), it goes in straight beneath them: from
anywhere else it draws the lid's corners down over the eye."""
from __future__ import annotations

import numpy as np

LINING = 0.96               # of R: how far out the lining's first row lies
UNDER = 0.85                # of R: how deep what goes on past the lid's ends lies beneath them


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
                         "at least one row of lining behind the edge")
    return edge, *sides


def put(cage, line, centre, R, group="lid", off=0.04, lift=0.002, hold=0.012, facing=(0, -1, 0)) -> list:
    if group not in ("lid", "lid_low") or not cage.groups.get(group):
        raise ValueError(f"lid: group {group!r}: 'lid' (an upper lid) or 'lid_low', with the lid's vertices in it")
    if off <= 0 or hold <= 0:
        raise ValueError(f"lid: off {off} (of R, outside the ball), hold {hold} (metres): both more than 0")
    c, d, line = np.asarray(centre, float), np.asarray(facing, float), np.asarray(line, float); d = d / np.linalg.norm(d); r = (1 + off) * R
    up = np.array([0, 0, 1.0 if group == "lid" else -1.0]); at = lambda i: np.asarray(cage.V[i], float) - c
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
    cage.pin(edge, shell, lining); cage.land(edge)
    return edge
