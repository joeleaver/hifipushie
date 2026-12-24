"""Artist retopo: a made-up head drawn with the face tools alone: a ball sunk under a straight overhang (an eye under its brow), and a
round pit (a nostril: rings from the skin over its rim, down its wall, to its floor). Smoothed and pressed, both rims lie on their lines."""
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from test_artretopo_face import ball, block, solid

from hifipushie import artretopo_land as land
from hifipushie import artretopo_lines as lines
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_mesh import Mesh

EYE, R = np.array([0, 0.005, 0.025]), 0.035
PIT, WIDE, DEEP = np.array([0, 0, -0.06]), 0.014, 0.03       # its middle on the face, its radius, how far in its floor lies
XS, YS, ZS = (-0.12, -0.06, -0.02, 0.02, 0.06, 0.12), (0, 0.04, 0.08, 0.12), (-0.12, -0.095, -0.06, -0.032, -0.022, 0.025, 0.08, 0.12)


def _join(a, b, k):
    return np.minimum(a, b) - np.maximum(k - np.abs(a - b), 0) ** 2 / (4 * k)


def head(x, y, z):
    skin = _join(block(x, y, z, (0, 0.06, 0), (0.12, 0.06, 0.12), 0.03), block(x, y, z, (0, 0, 0.07), (0.08, 0.025, 0.0125), 0.003), 0.006)
    pit = np.maximum(np.sqrt((x - PIT[0]) ** 2 + (z - PIT[2]) ** 2) - WIDE, y - DEEP)
    return np.minimum(-_join(-skin, pit, 0.006), ball(x, y, z, EYE, R))


def _body(c, G=(XS, YS, ZS), at=(0, 0, 0)):
    """the head as a closed box of quads on the skin (at: how far it was moved)"""
    ids = {}
    v = lambda k: ids[k] if k in ids else ids.setdefault(k, c.add(c.closest([G[a][k[a]] * (1 if a == 1 else 0.97) + at[a] for a in range(3)])))
    for ax, (p, q) in enumerate(((1, 2), (0, 2), (0, 1))):
        for end in (0, len(G[ax]) - 1):
            for i in range(len(G[p]) - 1):
                for j in range(len(G[q]) - 1):
                    f = [v(tuple(int(t) for t in np.insert([a, b], ax, end))) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                    c.quad(*(f if (end > 0) != (ax == 1) else f[::-1]))


def _front(z0, z1):
    return lambda p: p[1] < 0.02 and abs(p[0]) < 0.06 and z0 < p[2] < z1


def draw_eye(c):
    hole, = c.cut_out(_front(-0.022, 0.08)); brow = c.trace([c.front(x, 0.059) for x in (-0.034, 0, 0.034)], "ridge", name="brow")
    ring = c.meets(EYE, R); low = ring[ring[:, 2] < 0.045]; k = int(np.linalg.norm(np.diff(low, axis=0), axis=1).argmax()) + 1
    low = np.vstack([low[k:], low[:k]]); line = np.vstack([brow, low if low[0][0] > 0 else low[::-1]])       # along the brow, back under the ball
    rim = [c.add(p) for p in c.spread(line, 16, closed=True, at=brow[[0, -1]])]; c.pin(rim); c.land(rim); c.follow("eye", rim, line, closed=True)
    c.loops(hole, rim, at=(0.5,), hold=(0.006,)); prev = rim             # then a pocket, closed inside the ball
    for size, up in ((0.93, 0), (0.6, 0.02)):
        w = np.array([c.V[i] for i in rim]) - EYE - [0, up, 0]
        prev = c.bridge_new(prev, EYE + size * R * w / np.linalg.norm(w, axis=1)[:, None], pin=True)
    g = c.cap_grid(prev, 5, 3, lambda i, j, p: p); c.fill(g, 5, 3); c.pin(list(g.values()))


def draw_pit(c):
    hole, = c.cut_out(_front(-0.095, -0.032)); line = c.trace([c.front(PIT[0] + 0.018 * np.cos(a), PIT[2] + 0.018 * np.sin(a)) for a in (0, 1.6, 3.1, 4.7)], "ridge", closed=True, name="pit")
    rim = [c.add(p) for p in c.spread(line, 12, closed=True)]; c.follow("pit", rim, line, closed=True)
    c.loops(hole, rim, at=(0.5,), hold=(0.005,))
    floor = [c.add(c.front(*(PIT + 0.6 * (c.V[i] - PIT))[[0, 2]])) for i in rim]
    wall = c.loops(rim, floor, at=(0.3, 0.7)); g = c.cap_grid(floor, 3, 3, lambda i, j, p: c.front(p[0], p[2])); c.fill(g, 3, 3); return wall, floor


def came_out(c, s, d):
    """(the cage's faces, the mesh as retopo_press leaves it, the report on its lines)"""
    V, F = c.save(d / "cage.ply"); free = np.ones(len(V)); free[json.loads((d / "cage_pinned.json").read_text())] = 0
    P, G, _ = land.pressed(V, land._wound(F), free, s.m); P, G = lines.smoothed(P, G, 1)
    return F, P, G, lines.report(P, G, json.loads((d / "cage_lines.json").read_text()))


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    s = solid(head, np.array((-0.13, -0.04, -0.13)), (0.13, 0.13, 0.13), 0.003); c = Cage(s); _body(c); draw_eye(c); wall, floor = draw_pit(c)
    F, P, G, rep = came_out(c, s, tmp_path_factory.mktemp("head")); return {"c": c, "s": s, "F": F, "P": P, "G": G, "wall": wall, "floor": floor, "lines": rep}


def test_the_cage_is_closed_quads(drawn):
    E = Counter(frozenset(e) for q in drawn["F"] for e in zip(q, q[1:] + q[:1])); assert set(E.values()) == {2} and all(len(set(q)) == 4 for q in drawn["F"])


def test_both_rims_come_out_on_their_lines(drawn):
    eye, pit = drawn["lines"]["eye"], drawn["lines"]["pit"]
    assert eye["ok"] and eye["strays_mm"] < 3 and pit["ok"] and pit["strays_mm"] < 2 and pit["line_without_rim_mm"] < 2        # the pit's rim is free: it slides a little along the skin
    assert not [n for n in drawn["c"].notes if "trace" in n]
    c = drawn["c"]; top = [c.V[i] for i in c.lines["eye"]["loop"] if c.V[i][2] > 0.055]; assert len(top) >= 5 and np.ptp([p[2] for p in top]) < 0.001        # the brow stays straight


def test_the_pits_rings_go_down_its_wall_to_its_floor(drawn):
    c = drawn["c"]; Q = [np.array([c.V[i] for i in r]) for r in (*drawn["wall"], drawn["floor"])]; mid = [q[:, 1].mean() for q in Q]
    assert 0.005 < mid[0] < mid[1] - 0.005 and mid[1] < DEEP and np.allclose(Q[2][:, 1], DEEP, atol=1e-3)
    for q in Q[:2]:
        assert np.allclose(np.hypot(q[:, 0], q[:, 2] - PIT[2]), WIDE, atol=0.001)
    P, G, s = drawn["P"], drawn["G"], drawn["s"]; M = P[G].mean(1); inside = (np.hypot(M[:, 0], M[:, 2] - PIT[2]) < 0.02) & (M[:, 1] < 0.035)
    at, tri = s.m.closest(M[inside]); assert np.linalg.norm(M[inside] - at, axis=1).max() < 0.002 and M[inside][:, 1].max() > DEEP - 0.001
    n = np.cross(P[G[:, 2]] - P[G[:, 0]], P[G[:, 3]] - P[G[:, 1]])[inside]; n /= np.linalg.norm(n, axis=1)[:, None]; same = (n * s.m.face_normals[tri]).sum(1)
    assert np.abs(same).min() > 0.5 and len(np.unique(np.sign(same))) == 1                                      # nothing folded or turned over


def _guide(head):
    """the first piece of code under a heading of the guide"""
    return (Path(land.__file__).parent / "retopo_guide.md").read_text().split(head)[1].split("```python\n")[1].split("```")[0]


def test_the_guides_examples_draw_what_they_say(tmp_path):
    """its two pieces of code, run as they stand on a made-up face with that brow and that nostril"""
    at = np.array([0, -0.07, 0.54]); brow, pit = _guide("### A face: lines first"), _guide("### Nostrils and other pits")
    def face(x, y, z):
        x, y, z = x - at[0], y - at[1], z - at[2]
        skin = _join(block(x, y, z, (0, 0.06, 0), (0.12, 0.06, 0.12), 0.03), block(x, y, z, (0, 0, 0.07), (0.08, 0.025, 0.0125), 0.003), 0.006)
        return -_join(-skin, np.maximum(np.sqrt((x - 0.03) ** 2 + (z + 0.07) ** 2) - 0.0105, y - 0.02), 0.006)
    s = solid(face, np.array((-0.13, -0.04, -0.13)) + at, at + 0.13, 0.003); c = Cage(s)
    _body(c, ((-0.12, -0.06, 0, 0.03, 0.06, 0.12), YS, (-0.12, -0.1, -0.07, -0.04, -0.03, 0.025, 0.09, 0.12)), at); scope = {"c": c, "np": np}
    exec(brow, scope); rim = scope["rim"]; g = c.cap_grid(rim, 5, 3, lambda i, j, p: p); c.fill(g, 5, 3); c.pin(list(g.values())); exec(pit, scope)
    F, P, G, rep = came_out(c, s, tmp_path); E = Counter(frozenset(e) for q in F for e in zip(q, q[1:] + q[:1])); assert set(E.values()) == {2}
    assert not [n for n in c.notes if "trace" in n] and rep["brow"]["ok"] and rep["nostril"]["ok"] and rep["nostril"]["strays_mm"] < 2
    assert not c.pinned & {*scope["rim"], *scope["floor"]}                       # pinned, a rim's colour is spread in from the skin round it


EAR, SIZE = np.array([0.08, 0, 1.0]), np.array([0.052, 0.03, 0.12])        # an egg of an ear, a hollow with a lip in its front


def _egg(x, y, z, at, size):
    return (np.sqrt(sum(((p - a) / b) ** 2 for p, a, b in zip((x, y, z), at, size))) - 1) * min(size)


def _ear(s):
    """(a cage of it, open under the tip: rings of 8 with a vertex in front; its last ring)"""
    c = Cage(s); a = np.arange(8) * np.pi / 4 - np.pi / 2; prev = None
    for z in (-0.09, -0.05, -0.03, 0.02, 0.07, 0.085):
        ring = [c.add(c.closest(EAR + SIZE * [w * np.cos(t), w * np.sin(t), z / SIZE[2]])) for w in [np.sqrt(1 - (z / SIZE[2]) ** 2)] for t in a]
        c.bridge(prev, ring) if prev else c.cap8(ring[::-1], EAR - [0, 0, SIZE[2]]); prev = ring
    return c, prev


def test_the_guides_ear_keeps_its_lip_and_its_round_tip(tmp_path):
    """its code as it stands, against the same rings closed to the tip with no loop on the hollow: how far the sculpt's skin lies off what comes out"""
    s = solid(lambda x, y, z: -_join(-_egg(x, y, z, EAR, SIZE), _egg(x, y, z, EAR + [0, -0.034, 0.02], (0.03, 0.026, 0.05)), 0.004), EAR - SIZE - 0.01, EAR + SIZE + 0.01, 0.002)
    A = s.m.V[::5]; tip = A[:, 2] > 1.09; hollow = (A[:, 1] < 0) & (abs(A[:, 2] - 1.02) < 0.055); off = {}
    for name in ("plain", "guide"):
        c, r = _ear(s); (tmp_path / name).mkdir()
        if name == "guide":
            scope = {"c": c, "np": np, "r": r}; exec(_guide("### Ears"), scope); assert len(scope["hole"]) == 8 and not c.pinned
        else:
            c.cap8(r, c.extreme(EAR - 0.2, EAR + 0.2, (0, 0, 1)))
        V, F = c.save(tmp_path / name / "cage.ply"); P, G, w = land.pressed(V, land._wound(F), np.ones(len(V)), s.m); P, G = land.finished(P, G, w, s.m)
        assert set(Counter(frozenset(e) for q in F for e in zip(q, q[1:] + q[:1])).values()) == {2}
        m = Mesh(P, np.vstack([G[:, [0, 1, 2]], G[:, [0, 2, 3]]])); off[name] = [1e3 * np.linalg.norm(m.closest(A[k])[0] - A[k], axis=1).max() for k in (tip, hollow)]
    print(off); assert max(off["guide"]) < 2 and min(off["plain"]) > 3
