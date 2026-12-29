"""Artist retopo: what is drawn between a face's lines (`c.loops`) and vertices that come out where they are drawn
(`c.land`), on made-up skins."""
from collections import Counter

import numpy as np
import pytest
from test_artretopo_face import ball, block, solid

from hifipushie import artretopo_land as land
from hifipushie import artretopo_lines as lines
from hifipushie.artretopo_cage import Cage


def circle(c, n, r, y=0.0, start=0.0, way=1):
    a = start + way * np.arange(n) * 2 * np.pi / n; return [c.add(p) for p in np.c_[r * np.cos(a), np.full(n, y), r * np.sin(a)]]


def between(c, a, b):
    """the faces are sound quads that fill the band between loops a and b, all turned one way"""
    E = Counter(e for q in c.F for e in zip(q, q[1:] + q[:1])); assert max(E.values()) == 1 and all(len(set(q)) == 4 for q in c.F)
    rim = {frozenset(e) for e in E if e[::-1] not in E}
    assert rim == {frozenset(e) for loop in (a, b) for e in zip(loop, loop[1:] + loop[:1])}
    V = np.array(c.V); P = V[np.array(c.F)][:, :, [0, 2]]; d = np.roll(P, -1, 1) - P
    turn = d[:, :, 0] * np.roll(d, -1, 1)[:, :, 1] - d[:, :, 1] * np.roll(d, -1, 1)[:, :, 0]        # every corner, seen from the front
    assert (turn > 0).all() or (turn < 0).all()


def test_loops_lie_on_the_skin_at_their_share_of_the_way_along_it():
    """over a ball that stands out of a flat skin: 2 cm along the flat, then up over it, never through the air between"""
    R = 0.04; s = solid(lambda x, y, z: np.minimum(block(x, y, z, (0, 0.03, 0), (0.09, 0.03, 0.09), 0.01), ball(x, y, z, (0, 0, 0), R)),
                        np.array((-0.1, -0.05, -0.1)), (0.1, 0.07, 0.1), 0.0025)
    c = Cage(s); a = circle(c, 12, 0.06); b = circle(c, 16, R * np.sin(0.5), y=-R * np.cos(0.5), start=2.0, way=-1); rings = c.loops(a, b, at=(0.25, 0.75), hold=(0.004,))
    between(c, a, b); P = [np.array([c.V[i] for i in r]) for r in rings]; way = 0.02 + R * (np.pi / 2 - 0.5)
    assert [len(r) for r in rings] == [16] * 3 and np.linalg.norm(np.vstack(P) - s.closest(np.vstack(P)), axis=1).max() < 5e-4
    assert np.allclose(np.hypot(P[0][:, 0], P[0][:, 2]), 0.06 - 0.25 * way, atol=0.002) and np.allclose(P[0][:, 1], 0, atol=1e-3)
    t = 0.5 + 0.25 * way / R; assert np.allclose(P[1][:, 1], -R * np.cos(t), atol=0.002)           # up on the ball
    assert np.allclose(np.linalg.norm(P[2] - [c.V[i] for i in b], axis=1), 0.004, atol=3e-4)       # the supporting ring, in b's own order
    assert not c.pinned


def _cube(c, n=4, h=0.05):
    at = np.linspace(-h, h, n + 1); ids = {}; v = lambda k: ids[k] if k in ids else ids.setdefault(k, c.add(at[list(k)]))
    for ax in range(3):
        for end in (0, n):
            for i in range(n):
                for j in range(n):
                    q = [v(tuple(int(t) for t in np.insert([a, b], ax, end))) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                    c.quad(*(q if (end > 0) != (ax == 1) else q[::-1]))
    return ids


@pytest.mark.parametrize("some_backwards", [False, True])
def test_landed_vertices_come_out_where_they_were_drawn(tmp_path, some_backwards):
    """a bump of one vertex on a cube's side: smoothed, it comes out 3 mm lower; landed, where it was drawn"""
    c = Cage(None); ids = _cube(c); top = ids[2, 2, 4]; c.put(top, [0, 0, 0.055]); c.pin(list(ids.values())); goal = c.V[top].copy()
    if some_backwards:
        c.F[::3] = [q[::-1] for q in c.F[::3]]
    out = lambda V, F: lines.smoothed(V, land._wound(F))[0]
    V, F = c.save(tmp_path / "cage.ply"); k = np.linalg.norm(V - goal, axis=1).argmin(); assert goal[2] - out(V, F)[k][2] > 0.003
    c.land([top]); V, F = c.save(tmp_path / "cage.ply"); P = out(V, F)
    assert np.linalg.norm(P[k] - goal) < 5e-4 and max(c.landed.values()) < 0.5 and c.notes == [] and np.array_equal(c.V[top], goal)
    c.land(top); W, _ = c.save(tmp_path / "cage.ply"); assert np.array_equal(V, W)         # asked and saved again: moved out once, not twice
