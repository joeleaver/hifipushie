"""Artist retopo: faults that used to pass in silence: a long edge whose skin sags."""
import numpy as np

from hifipushie import artretopo_sag as sag
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_mesh import read_ply
from hifipushie.artretopo_sculpt import Sculpt
from test_artretopo_mouth_lids import _ball


def _rings(at, r=lambda z: (0.25 - z * z) ** 0.5, n=16):
    """a cage of rings at the heights `at` on a round body of radius r(z), capped"""
    b = Sculpt(_ball(0.5, n=96)); c = Cage(b); a = np.arange(n) * 2 * np.pi / n; prev = None
    for z in at:
        ring = [c.add([r(z) * np.cos(t), r(z) * np.sin(t), z]) for t in a]
        if prev:
            c.bridge(prev, ring)
        prev, first = ring, (first if prev else ring)
    on = lambda p: 0.5 * p / np.linalg.norm(p)
    for r_ in (first, prev):
        c.fill(c.cap_grid(r_, 4, 4, lambda i, j, p: on(p)), 4, 4)
    return c


EVEN = 0.5 * np.sin(np.radians(np.arange(-60, 61, 15)))


def test_a_long_edge_whose_skin_sags_is_told_and_even_ones_are_not(tmp_path):
    c = _rings(EVEN); c.levels = 0; c.save(tmp_path / "cage.ply"); assert not [n for n in c.notes if "long edges" in n]
    c = _rings(np.r_[EVEN[:3], EVEN[-3:]]); c.levels = 0; V, F = c.save(tmp_path / "cage.ply"); told = [n for n in c.notes if "long edges" in n]
    assert len(told) == 1 and "16 edges" in told[0] and "into the sculpt" in told[0] and "another loop across" in told[0] and len(told[0]) < 900
    worst = sag.long_edges(V, F, (), {}, c.body.m, 0)[0]; assert abs(worst["long"] - 0.5) < 0.01 and -0.09 < worst["sag"] < -0.03 and abs(worst["at"][2]) < 0.01
    finer = sag.long_edges(V, F, (), {}, c.body.m, 1); assert not finer or abs(finer[0]["sag"]) < abs(worst["sag"]) / 2           # subdivided before the press, its middle is put on the sculpt
    assert not sag.long_edges(V, F, range(len(V)), {}, c.body.m, 0) and not sag.long_edges(V, F, (), {"lid": range(len(V))}, c.body.m, 0)
    c.notes, c.pressed = [], False; c.save(tmp_path / "cage.ply"); assert not c.notes                    # a lid of its own piece is not pressed


def test_looking_for_long_edges_moves_nothing(tmp_path):
    """with levels=0 the cage itself was put on the sculpt, by mm, before it was saved"""
    c = _rings(np.r_[EVEN[:3], EVEN[-3:]]); c.V = [np.array(p) * 1.01 for p in c.V]; drawn = np.array(c.V); c.levels = 0; V, _ = c.save(tmp_path / "cage.ply")
    assert [n for n in c.notes if "long edges" in n] and np.array_equal(V, drawn) and np.allclose(read_ply(tmp_path / "cage.ply")[0], drawn, atol=1e-6)


def test_a_long_edge_down_a_straight_body_is_no_fault():
    """length alone says nothing: a tube's skin lies on it however far apart its rings are"""
    from hifipushie.artretopo_mesh import Mesh
    P, F = [], []; a = np.arange(48) * np.pi / 24
    for z in np.linspace(-0.6, 0.6, 61):
        P += [[0.1 * np.cos(t), 0.1 * np.sin(t), z] for t in a]
    for k in range(60):
        F += [t for i in range(48) for t in ((48 * k + i, 48 * k + (i + 1) % 48, 48 * k + 48 + i), (48 * k + (i + 1) % 48, 48 * k + 48 + (i + 1) % 48, 48 * k + 48 + i))]
    m = Mesh(np.array(P), np.array(F)); zs = [-0.5, -0.45, -0.4, 0.1, 0.15, 0.2]; b = np.arange(16) * np.pi / 8
    V = np.array([[0.1 * np.cos(t), 0.1 * np.sin(t), z] for z in zs for t in b]); Q = [[16 * k + i, 16 * k + (i + 1) % 16, 16 * k + 16 + (i + 1) % 16, 16 * k + 16 + i] for k in range(5) for i in range(16)]
    assert not [e for e in sag.long_edges(V, Q, range(80, 96), {}, m, 0) if abs(e["at"][2] + 0.15) < 0.2]
