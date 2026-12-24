"""Artist retopo: closed lips along any line (`Cage.lips`) and a lid's edge put on a line (`Cage.lid`), on a made-up ball of a head."""
import json

import numpy as np
import pytest

from hifipushie import artretopo_mouth as mouth
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_land import _shared, _weights, _wound, pressed
from hifipushie.artretopo_lines import smoothed
from hifipushie.artretopo_mesh import Mesh
from hifipushie.artretopo_sculpt import Sculpt

HEAD = 0.15                                        # the head: a ball of this radius round the origin, facing -y


def _ball(r, c=(0, 0, 0), n=48, grow=None):
    """a ball of triangles; grow: how much further out it stands at each of its points (on the unit ball)"""
    t = np.linspace(0, np.pi, n // 2 + 1); a = np.arange(n) * 2 * np.pi / n; i, j = (x.ravel() for x in np.mgrid[:n // 2, :n])
    P = np.stack([np.outer(np.sin(t), np.cos(a)), np.outer(np.sin(t), np.sin(a)), np.outer(np.cos(t), np.ones(n))], 2).reshape(-1, 3); P = P * (r + (grow(P) if grow else np.zeros(len(P))))[:, None] + c
    v = lambda i, j: i * n + j % n
    T = np.vstack([np.stack([v(i, j), v(i + 1, j), v(i + 1, j + 1)], 1), np.stack([v(i, j), v(i + 1, j + 1), v(i, j + 1)], 1)])
    return Mesh(P, T[np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1) > 1e-12])


def _out(c, tmp_path):
    """the cage as it comes out pressed: (V, quads, where each of the cage's vertices went, how many of the skin's faces face into
    the head; the invented inside is left out)"""
    V, F = c.save(tmp_path / "cage.ply"); used = sorted({i for q in c.F for i in q}); at = {i: n for n, i in enumerate(used)}
    free = np.ones(len(V)); free[[at[i] for i in c.pinned if i in at]] = 0; F = _wound(F); P, G, w = pressed(np.array(V), F, free, c.body.m)
    Q, H = smoothed(P, G, 1); H = np.asarray(H); skin = (_weights(w, G)[H] >= 0.5).all(1); m = Q[H].mean(1)
    n = np.cross(Q[H[:, 2]] - Q[H[:, 0]], Q[H[:, 3]] - Q[H[:, 1]]); s = (n * m).sum(1)                       # the head is a star round its middle: no skin of it faces in
    s = s if np.median(s[skin]) > 0 else -s; bad = skin & (s < 0); return Q, H, at, m[bad]


LINES = {"flat": lambda x: 0 * x, "smile": lambda x: 0.03 * (x / 0.05) ** 2, "sulk": lambda x: -0.03 * (x / 0.05) ** 2,
         "cat": lambda x: 0.012 * np.cos(x / 0.05 * 1.4 * np.pi) + 0.012 * abs(x / 0.05), "aslant": lambda x: 0.4 * x}


def _head(shape):
    """a head with an upper lip that hangs 14 mm out over the lower one along the line, running out a little past its ends"""
    def grow(U):
        x, z = HEAD * U[:, 0], HEAD * U[:, 2]; h = z + 0.03 - LINES[shape](np.clip(x, -0.06, 0.06))
        return 0.014 * np.sqrt(np.clip(h / 0.02, 0, 1)) * np.clip((0.09 - h) / 0.05, 0, 1) * np.clip((0.06 - abs(x)) / 0.025, 0, 1) * (U[:, 1] < 0)
    return Sculpt(_ball(HEAD, n=120, grow=grow))


def _mouth(c, shape, way=1, **kw):
    x = np.linspace(-0.05, 0.05, 41); line = np.array([c.front(a, b - 0.031) for a, b in zip(x, LINES[shape](x))]); a = np.arange(16) * np.pi / 8
    up = lambda x: float(LINES[shape](np.clip(x, -0.05, 0.05)))
    hole = [c.add(c.front(0.095 * np.cos(t), up(0.095 * np.cos(t)) - 0.03 + 0.06 * np.sin(t))) for t in a]; lips = c.lips(line[::way], **kw)
    c.loops(hole, lips["support"], at=(0.5,)); _rest(c, hole); return line, lips["mouth"]


def _rest(c, hole):
    """the rest of the head behind the hole, closed: rings over the ball to its back, and a cap"""
    on = lambda p: HEAD * np.asarray(p) / np.linalg.norm(p); r = hole; H = np.array([on(c.V[i]) for i in hole])
    for t in (0.35, 0.65, 1.0):                                   # wider, and round to the back
        a = np.arctan2(H[:, 2], H[:, 0]); d = np.stack([np.cos(a), np.zeros(16), np.sin(a)], 1)
        up = np.arcsin(H[:, 1] / HEAD) * (1 - t) + 0.9 * t; r = c.bridge_new(r, list(HEAD * (d * np.cos(up)[:, None] + np.sin(up)[:, None] * [0, 1, 0])))
    c.fill(c.cap_grid(r, 4, 4, lambda i, j, p: on(p)), 4, 4)


def _inside_seen(Q, H, line, turn, rise):
    """of rays at the mouth's line and just beside it, the share that get more than 3 mm behind the head's skin"""
    T = np.vstack([H[:, [0, 1, 2]], H[:, [0, 2, 3]]]); m = Mesh(Q, T, weld=False); d = np.array([np.sin(turn), np.cos(turn) * np.cos(rise), -np.sin(rise)]); d /= np.linalg.norm(d); n = bad = 0
    for p in line[2:-2]:
        for up in np.linspace(-0.0015, 0.0015, 31):
            o = p + [0, 0, up] - 0.1 * d; t = m.rays(o, d); n += 1; bad += not len(t) or np.linalg.norm(o + t.min() * d) < HEAD - 0.003
    return bad / n


@pytest.mark.parametrize("shape", LINES)
def test_closed_lips_are_shut_and_end_where_the_line_does(shape, tmp_path):
    c = Cage(_head(shape)); line, lips = _mouth(c, shape); Q, H, at, folded = _out(c, tmp_path)
    corners = Q[[at[lips[0]], at[lips[8]]]]
    off = np.linalg.norm(corners - line[[0, -1]], axis=1).max()
    seen = {k: round(float(_inside_seen(Q, H, line, *np.radians(k))), 3) for k in ((0, 0), (25, 0), (-25, 0), (0, 20), (0, -20))}
    print(shape, round(1e3 * off, 1), max(seen.values()), len(folded), (1e3 * folded[:3]).round().tolist())
    up, low = (Q[[at[lips[k]] for k in r]] for r in (range(15, 8, -1), range(1, 8))); apart = np.linalg.norm(up - low, axis=1)
    assert 0.0003 < apart.min() and apart.max() < 0.0008                       # two lips: on one point the rig would join them
    assert max(seen.values()) == 0, seen
    assert off < 0.0015
    assert not len(folded)


def _opened(c, Q, H, at, hinge, deg=20.0):
    """the pressed head with its jaw dropped, weighted as the rig weights it: the cage's shares, smoothed four times along the edges"""
    jaw = c.groups["jaw"]; w = np.zeros(len(at)); w[[at[i] for i in jaw]] = list(jaw.values()); w = _shared(w, _wound([[at[i] for i in q] for q in c.F]), 2)
    E = np.unique(np.sort(np.vstack([H[:, [j, (j + 1) % 4]] for j in range(4)]), 1), axis=0); n = np.bincount(E.ravel(), minlength=len(w))
    for _ in range(4):
        w = (w + (np.bincount(E[:, 0], w[E[:, 1]], len(w)) + np.bincount(E[:, 1], w[E[:, 0]], len(w))) / n) / 2
    a = np.radians(deg); T = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]]); d = Q - hinge; X = Q + w[:, None] * (d @ T.T - d)
    size = lambda P: np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1); return X, size(X) / size(Q)


@pytest.mark.parametrize("way", (1, -1))
@pytest.mark.parametrize("shape", ("flat", "smile", "sulk"))
def test_lips_open_on_a_dark_hollow(shape, way, tmp_path):
    """no wall behind the lips, and no short edge that takes the opening: whichever side the line was drawn from"""
    c = Cage(_head(shape)); line, lips = _mouth(c, shape, way=way); Q, H, at, _ = _out(c, tmp_path); X, grown = _opened(c, Q, H, at, np.array([0, 0, 0.0]))
    T = np.vstack([H[:, [0, 1, 2]], H[:, [0, 2, 3]]])
    m = Mesh(X, T, weld=False); deep = []
    for k in (3, 4, 5):                                          # between the lips, over the middle half of the mouth
        up, low = X[at[lips[16 - k]]], X[at[lips[k]]]
        for t in (0.25, 0.5, 0.75):
            o = low + t * (up - low) - [0, 0.1, 0]; deep.append(m.rays(o, np.array([0, 1.0, 0])).min() - 0.1)
    gap = min(X[at[lips[16 - k]]][2] - X[at[lips[k]]][2] for k in (3, 4, 5)); print(shape, way, "worst", grown.max().round(2), "deep", np.round(1e3 * min(deep), 1), "gap", np.round(1e3 * gap, 1))
    assert gap > 0.03 and min(deep) > 0.015
    assert grown.max() < 5                                       # a mouth half as high as wide; 9 to 17 with a flat bag and the whole jaw at the corners


def test_a_bag_that_sticks_out_of_the_head_is_told():
    c = Cage(_head("flat")); _mouth(c, "flat", bag=((0.8, 0.02, 0.02), (0.6, 0.04, 0.4))); assert any("sticks" in note for note in mouth.notes(c))


def test_an_inside_that_reaches_the_lips_is_told():
    """the inside is painted dark and fades over the faces beside it: a group that ends on the lips' line paints them"""
    c = Cage(_head("flat")); _, lips = _mouth(c, "flat"); assert not mouth.notes(c)
    c.groups["mouth_inside"] = set(c.groups["mouth_inside"]) | set(range(lips[0], len(c.V))) & c.pinned; note, = mouth.notes(c); assert "16 of its outermost" in note


EYE, R = np.array([0.06, -0.12, 0.02]), 0.05


def _lid(c, up=1):
    """a lid drawn carelessly round the eye, as closed rings of eight capped at both ends: root, shell, edge, lining. Five of each ring
    (corner to corner) are the lid's skin, in its group; the other three go through the ball. Returns the edge's five"""
    rings = []
    for el, r in ((120, 1.4), (75, 1.35), (12, 1.1), (30, 0.95)):
        a = np.radians([-60, -30, 0, 30, 60]); e = np.radians(el); w = np.stack([np.sin(a), -np.cos(a) * np.cos(e), np.cos(a) * np.sin(e)], 1) * r
        w = np.vstack([w, [[0.5, -0.3, -0.3], [0, -0.2, -0.3], [-0.5, -0.3, -0.3]]]); rings.append([c.add(EYE + R * p * [1, 1, up]) for p in w])
    for a, b in zip(rings, rings[1:]):
        c.bridge(a, b)
    for r in (rings[0], rings[-1]):
        c.fill(c.cap_grid(r, 2, 2, lambda i, j, p: p), 2, 2)
    c.pin(*rings); c.groups["lid" if up > 0 else "lid_low"] = {i: 1.0 for r in rings for i in r[:5]}
    return rings[2][:5]


@pytest.mark.parametrize("up, way", ((1, 1), (1, -1), (-1, 1)))
def test_a_lids_edge_comes_out_on_the_line(up, way, tmp_path):
    c = Cage(Sculpt(_ball(R, EYE))); drawn = _lid(c, up); x = np.linspace(-0.04, 0.04, 30)[::way]
    line = EYE + np.stack([x, np.full(30, -0.07), up * 0.01 + 0.15 * x], 1); other = c.add(EYE * [-1, 1, 1])       # a brow's edge, aslant, in front of the ball
    edge = c.lid(line, EYE, R, "lid" if up > 0 else "lid_low", lift=0.001); assert edge == drawn[::way] and other not in edge
    Q, H, at, _ = _out(c, tmp_path); E = Q[[at[i] for i in edge]]; w = E - EYE
    off = E[:, 2] - np.interp(E[:, 0], *line[::way][:, [0, 2]].T) - up * 0.001
    print("lid", (1e3 * off).round(1), (np.linalg.norm(w, axis=1) / R).round(3))
    assert abs(off).max() < 0.0005 and abs(E[[0, -1], 0] - line[[0, -1], 0]).max() < 0.002                     # seen from the front, from end to end
    assert abs(np.linalg.norm(w, axis=1) / R - 1.04).max() < 0.02 and (w[:, 1] < 0).all()                    # just outside the ball, on its front


@pytest.mark.parametrize("up", (1, -1))
def test_a_lids_skin_goes_round_the_ball_all_the_way_back(up):
    """the edge and the row beside it come forward to the line and leave the root behind: one face from there to the root cuts through
    the ball, unseen until the lid shuts"""
    c = Cage(Sculpt(_ball(R, EYE))); _lid(c, up); n = len(c.F); x = np.linspace(-0.04, 0.04, 30); name = "lid" if up > 0 else "lid_low"
    c.lid(EYE + np.stack([x, np.full(30, -0.07), np.full(30, up * 0.01)], 1), EYE, R, name); g = c.groups[name]; far = lambda i: np.linalg.norm(c.V[i] - EYE)
    skin = [q for q in c.F if all(i in g for i in q) and min(map(far, q)) > R]; assert skin and set(g) <= c.pinned
    assert min(np.linalg.norm(np.mean([c.V[i] for i in q], axis=0) - EYE) for q in skin) > 0.97 * R             # the press puts the last 3 % right
    E: dict = {}
    for q in c.F:
        for a, b in zip(q, q[1:] + q[:1]):
            E[frozenset((a, b))] = E.get(frozenset((a, b)), 0) + 1
    assert set(E.values()) == {2} and (len(c.F) - n) % 8 == 0                  # still closed: the new rows run right round


@pytest.mark.parametrize("skin, root", ((2.0, 1.04), (1.0, 1.4)))
def test_a_lids_root_inside_the_head_lies_on_the_ball(skin, root):
    """it turns all the way with the lid: 1.2 x the ball's radius out, it came out of the forehead. A root on the skin or outside stays"""
    c = Cage(Sculpt(_ball(skin * R, EYE))); _lid(c); x = np.linspace(-0.04, 0.04, 30)
    c.lid(EYE + np.stack([x, np.full(30, -0.07), np.full(30, 0.01)], 1), EYE, R)
    back = [np.linalg.norm(c.V[i] - EYE) / R for i in range(5)]; assert np.allclose(back, root, atol=0.01), back


@pytest.mark.parametrize("kind", (dict, set, list))
def test_a_lids_new_rows_are_the_lids_whatever_kind_its_group_is(kind):
    """left out of the group they stay behind when the lid shuts. A group beside it that the lid's vertices are partly in: shares"""
    c = Cage(Sculpt(_ball(R, EYE))); _lid(c); root = range(5); n = len(c.V); lid = c.groups["lid"]; x = np.linspace(-0.04, 0.04, 30)
    c.groups = {"lid": kind(lid), "freeze": kind(lid), "tail": kind(dict.fromkeys(root, 1.0))}
    c.lid(EYE + np.stack([x, np.full(30, -0.07), np.full(30, 0.01)], 1), EYE, R)
    added = set(range(n, len(c.V))); assert added and isinstance(c.groups["lid"], kind) and len(c.groups["lid"]) == len(set(c.groups["lid"]))
    for name in ("lid", "freeze"):
        got = added & set(c.groups[name]); assert len(got) == len(added) * 5 // 8, (name, len(got), len(added))      # five of each ring's eight
    tail = c.groups["tail"]; near = next(iter(q for q in c.F if set(q) & set(root) and set(q) & added))
    assert isinstance(tail, dict) and all(0 < tail.get(i, 0) < 1 for i in set(near) & added & set(c.groups["lid"])) and all(tail[i] == 1 for i in root)


@pytest.mark.parametrize("up, way", ((1, 1), (1, -1), (-1, 1)))
def test_a_lid_runs_on_over_the_whole_opening(up, way):
    """the brow's line ends 20 mm from the middle, the eye's opening 40: with `cover` the lid ends beyond that, level with the line, and stays on its ball"""
    a = np.linspace(0, 2 * np.pi, 73)[:-1]; opening = EYE + np.stack([0.04 * np.cos(a), np.full(72, -0.03), 0.04 * np.sin(a)], 1); name = "lid" if up > 0 else "lid_low"
    line = EYE + np.stack([np.linspace(-0.02, 0.02, 30)[::way], np.full(30, -0.07), np.full(30, up * 0.01)], 1); got = {}
    for cover in (False, True):
        c = Cage(Sculpt(_ball(R, EYE))); _lid(c, up); c.openings.append((EYE, opening))
        got[cover] = np.array([c.V[i] for i in c.lid(line, EYE, R, name, lift=0, cover=cover)]) - EYE; told = [n for n in c.notes if "short of the eye's own edge" in n]
        assert len(told) == (not cover) and all("20 mm at the end outward" in n and "20 mm at the end toward the nose" in n and "cover=True" in n for n in told), told
    E = got[True]; level = np.degrees(np.arctan2(E[:, 2], -E[:, 1])); assert abs(np.abs(got[False][[0, -1], 0]) - 0.02).max() < 1e-6
    assert (np.abs(E[[0, -1], 0]) > 0.0435).all() and (np.sign(E[[0, -1], 0]) == [-way, way]).all() and np.allclose(np.linalg.norm(E, axis=1), 1.04 * R, atol=2e-4) and (E[:, 1] < 0).all()
    assert abs(level[[0, -1]] - up * np.degrees(np.arctan2(0.01, np.sqrt((1.04 * R) ** 2 - 0.02 ** 2 - 0.01 ** 2)))).max() < 0.5, level


def _aside(turn, reach=0.04, **kw):
    """a lid with `cover` over an eye that looks `turn` degrees outward, its opening `reach` to each side: (its edge's ends along the hinge, the notes)"""
    a = np.linspace(0, 2 * np.pi, 73)[:-1]; t = np.radians(turn); T = np.array([[np.cos(t), -np.sin(t), 0], [np.sin(t), np.cos(t), 0], [0, 0, 1]])
    c = Cage(Sculpt(_ball(R, EYE))); _lid(c, 1); c.V = [EYE + T @ (p - EYE) for p in c.V]; c.openings.append((EYE, EYE + np.stack([reach * np.cos(a), np.full(72, -0.03), 0.04 * np.sin(a)], 1) @ T.T))
    line = EYE + np.stack([np.linspace(-0.02, 0.02, 30), np.full(30, -0.07), np.full(30, 0.01)], 1) @ T.T
    E = np.array([c.V[i] for i in c.lid(line, EYE, R, "lid", lift=0, cover=True, **kw)]) - EYE; x = E @ T[:, 0]; return sorted((x[0], x[-1])), [n for n in c.notes if "could not run it on" in n]


def test_a_lid_that_can_not_cover_the_eye_says_so_and_what_does():
    """the line is laid on the ball as seen along `facing`: of an eye that looks far aside it stopped at the outline, unsaid"""
    for turn in (0, 30, -30):
        ends, told = _aside(turn); assert not told and ends[0] < -0.0435 and ends[1] > 0.0435, (turn, ends, told)
    ends, told = _aside(30, reach=0.046); assert ends[1] < 0.0455 and len(told) == 1 and "at the end outward short" in told[0] and "nose" not in told[0] and "at rest again" in told[0], (ends, told)
    ends, still = _aside(30, reach=0.046, facing=json.loads(told[0].split("facing=")[1].split(")")[0])); assert not still and ends[0] < -0.049 and ends[1] > 0.049, (ends, still)
    told = _aside(0, reach=1.3 * R)[1]; assert len(told) == 1 and "past the ball's outline" in told[0] and "facing" not in told[0], told


def test_a_lids_reach_is_measured_where_its_edge_is_put():
    """`lift` moves the edge on the ball, aside too where the line lies aslant to `facing`: measured without it, a lid that reached was told of. Every end told of
    is short, and none that is short goes untold"""
    a = np.linspace(0, 2 * np.pi, 73)[:-1]; seen = []
    for turn in (0, 30, -30):
        t = np.radians(turn); T = np.array([[np.cos(t), -np.sin(t), 0], [np.sin(t), np.cos(t), 0], [0, 0, 1]])
        for up in (1, -1):
            for lift in (0.0, 0.002, 0.006):
                for x in np.linspace(0.030, 0.046, 9):
                    c = Cage(Sculpt(_ball(R, EYE, n=12))); _lid(c, up); c.V = [EYE + T @ (p - EYE) for p in c.V]
                    c.openings.append((EYE, EYE + np.stack([0.04 * np.cos(a), np.full(72, -0.03), 0.04 * np.sin(a)], 1) @ T.T))
                    line = EYE + np.stack([np.linspace(-x, x, 30), np.full(30, -0.03), np.full(30, up * 0.025)], 1) @ T.T
                    E = (np.array([c.V[i] for i in c.lid(line, EYE, R, "lid" if up > 0 else "lid_low", lift=lift)]) - EYE) @ T[:, 0]
                    told = " ".join(n for n in c.notes if "ends short of the eye's own edge" in n)
                    for side, gap in (("outward", 0.04 - E.max()), ("toward the nose", 0.04 + E.min())):
                        if abs(gap - 0.02 * R) > 1e-5:
                            assert (f"at the end {side}" in told) == (gap > 0.02 * R), (turn, up, lift, x, side, gap, told)
                            seen.append(gap > 0.02 * R)
    assert True in seen and False in seen


def test_a_slanted_eyes_lid_covers_along_its_own_hinge():
    a = np.linspace(0, 2 * np.pi, 73)[:-1]; h = np.array([np.cos(0.2), 0, np.sin(0.2)]); u = np.array([-np.sin(0.2), 0, np.cos(0.2)]); got = []
    for axis in (h.tolist(), None):
        c = Cage(Sculpt(_ball(R, EYE))); _lid(c, 1); c.eyes = [{"c": EYE.tolist(), "R": R, **({"axis": axis} if axis else {})}]
        c.openings.append((EYE, EYE + 0.04 * np.cos(a)[:, None] * h + 0.02 * np.sin(a)[:, None] * u + [0, -0.03, 0])); line = EYE + np.linspace(-0.02, 0.02, 30)[:, None] * h + 0.01 * u + [0, -0.07, 0]
        E = np.array([c.V[i] for i in c.lid(line, EYE, R, "lid", lift=0, cover=True)]) - EYE; got.append(np.ptp(E[[0, -1]] @ u))
    assert got[0] < 0.003 < got[1], got            # level with the line about the eye's own hinge, not about a level one


def test_a_lid_covers_no_eye_that_was_not_drawn():
    c = Cage(Sculpt(_ball(R, EYE))); _lid(c); c.openings.append((EYE + [0.1, 0, 0], np.zeros((3, 3))))
    with pytest.raises(ValueError, match="call c.eye first"):
        c.lid(np.array([[0.03, -0.2, 0.03], [0.09, -0.2, 0.03]]), EYE, R, cover=True)


def test_a_lid_without_a_lining_is_refused():
    c = Cage(Sculpt(_ball(R, EYE))); edge = _lid(c); c.groups["lid"] = {i: 1.0 for i in c.groups["lid"] if i <= max(edge)}
    with pytest.raises(ValueError, match="lining"):
        c.lid(np.array([[0.03, -0.2, 0.03], [0.09, -0.2, 0.03]]), EYE, R)


def test_a_mouth_line_and_its_reverse_give_the_same_bag():
    """laid from -x whichever way the line ran, the bag of a line drawn from +x twisted: a wall right behind the open lips"""
    got = []
    for way in (1, -1):
        c = Cage(_head("smile")); x = np.linspace(-0.05, 0.05, 41)[::way]
        out = c.lips(np.array([c.front(a, b - 0.031) for a, b in zip(x, LINES["smile"](x))]), n=8); half = 4
        deep = [i for i, p in enumerate(c.V) if i not in out["mouth"] and i not in out["support"]]
        q = [np.array([c.V[i] for i in f]) for f in c.F if set(f) <= set(deep) | set(out["mouth"])]
        got.append(np.sort([np.linalg.norm(p - np.roll(p, 1, 0), axis=1).max() for p in q]))
    assert np.allclose(got[0], got[1], atol=1e-5), (got[0][-3:], got[1][-3:])


@pytest.mark.parametrize("kind", (dict, set, list))
def test_lips_add_to_the_groups_that_are_there(kind):
    """a frozen patch and another mouth's inside are still theirs"""
    c = Cage(_head("flat")); a, b = (c.add([0, 0.01 * k, 0]) for k in (1, 2)); c.groups = {"freeze": kind({a: 1.0, b: 1.0}), "mouth_inside": kind({a: 1.0}), "jaw": kind({b: 1.0})}
    _, lips = _mouth(c, "flat"); g = c.groups; assert {a, b} | set(lips) <= set(g["freeze"]) and a in g["mouth_inside"] and len(g["mouth_inside"]) > 5
    assert g["jaw"][b] == 1 and 0.5 < g["jaw"][lips[4]] <= 1


@pytest.mark.parametrize("call", (lambda c: c.lips([]), lambda c: c.spread([], 4), lambda c: c.slide([c.add([0, -HEAD, 0])] * 3, []), lambda c: c.lid([], EYE, R),
                                  lambda c: c.join([], []), lambda c: c.loops([], [])))
def test_an_empty_line_or_loop_is_refused_in_words(call):
    with pytest.raises(ValueError, match="2 or more points|3 or more"):
        call(Cage(Sculpt(_ball(HEAD))))
