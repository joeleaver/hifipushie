"""Artist retopo, which skin a repose turns: the skin reached from the point on each hand, up to the loop round the
arm's root, and nothing else. Refused: marks on the wrong skin, a cape, a cut through
a loose piece. Synthetic figures, all without Blender."""
import numpy as np
import pytest
from scipy.spatial import cKDTree

from hifipushie import artretopo_repose as RP
from hifipushie import artretopo_run as R
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_state import Run, work
from test_artretopo_attach import _capsule, _figure, _sdf_ply

ARM = ((0.27, 0, 0.30), (0.34, 0, -0.10), 0.06)            # _figure's left arm
NUM = dict(pivot=[0.28, 0.0, 0.28], radius=0.12)


def _torso(x, y, z):
    return _capsule(x, y, z, (0, 0, -0.25), (0, 0, 0.25), 0.25)


def _ball(x, y, z, c, r):
    return np.sqrt((x - c[0]) ** 2 + (y - c[1]) ** 2 + (z - c[2]) ** 2) - r


def _mir(p, sd):
    return (p[0] * sd, p[1], p[2])


def _arms(x, y, z, d, arm=ARM):
    for sd in (1, -1):
        d = np.minimum(d, _capsule(x, y, z, _mir(arm[0], sd), _mir(arm[1], sd), arm[2]))
    return d


def _crease(V, arm=ARM, torso=_torso, k=14):
    """the loop an artist would click: points of the skin where the left arm meets the torso, in order round it"""
    A, T = _capsule(*V.T, *arm), torso(*V.T)
    on = V[(V[:, 0] > 0) & (np.abs(A - T) < 0.012) & (np.abs(T) < 0.03) & (A > -0.006)]
    c = on.mean(0); a = np.arctan2(on[:, 2] - c[2], on[:, 1] - c[1])
    ask = np.linspace(-np.pi, np.pi, k, endpoint=False)
    return [on[np.argmin(np.abs(np.angle(np.exp(1j * (a - t)))))].tolist() for t in ask]


def _hands(V, arm=ARM):
    tip = np.array(arm[1]) + [0, 0, -arm[2]]
    return {s: V[np.argmin(np.linalg.norm(V - _mir(tip, sd), axis=1))].tolist() for s, sd in (("left", 1), ("right", -1))}


def _run(d, sdf, n=90, arm=ARM, **kw):
    """start and repose a figure; returns the sculpt before and after and the report"""
    R.start(str(d), str(_sdf_ply(d / "s.ply", sdf, L=0.6, n=n)), align=False)
    m = Mesh.load(work(str(d)) / "high.ply")
    rep = RP.repose(str(d), **{**NUM, "hands": _hands(m.V, arm), **({} if "cut" in kw else {"cut": _crease(m.V, arm)}), **kw})
    return m, Mesh.load(work(str(d)) / "high.ply"), rep


def _off(P, m):
    return cKDTree(m.V).query(P)[0]


def _out(m, now, by=0.1):
    """how far both hands came out"""
    return min(now.V[:, 0].max(), -now.V[:, 0].min()) > np.abs(m.V[:, 0]).max() + by


def _shared(m):
    E = np.sort(np.concatenate([m.F[:, [0, 1]], m.F[:, [1, 2]], m.F[:, [2, 0]]]), axis=1)
    return int((np.unique(E, axis=0, return_counts=True)[1] > 2).sum())


def test_both_arms_turn_and_the_flank_keeps_no_ledge(tmp_path):
    """a ragged, stained join, as on a fused sculpt: the hands come out, front and back keep their skin exactly, and the
    side is the torso's own round surface again: no rim left of the arm, no dent, no stain"""
    m = Mesh.load(_sdf_ply(tmp_path / "f.ply", _figure, L=0.6, n=130)); C = m.C.copy()
    C[(np.hypot(np.abs(m.V[:, 0]) - 0.25, m.V[:, 1]) < 0.075) & (m.V[:, 2] > 0.05), :3] = 40
    write_ply(tmp_path / "s.ply", m.V + np.random.default_rng(1).uniform(-0.3, 0.3, m.V.shape) * 1.2 / 130, m.F, C)
    d = tmp_path / "fig"; R.start(str(d), str(tmp_path / "s.ply"), align=False); m = Mesh.load(work(str(d)) / "high.ply")
    rep = RP.repose(str(d), **NUM, hands=_hands(m.V), cut=_crease(m.V), reach=0.05); now = Mesh.load(work(str(d)) / "high.ply")
    assert _out(m, now) and now.edges_open() == 0 and _shared(now) == 0 and len(np.unique(now.components())) == 3
    assert rep["holes_closed"] == 4 and "warning" not in rep
    face = m.V[(np.abs(m.V[:, 0]) < 0.12) & (np.abs(m.V[:, 2]) < 0.35)]; assert _off(face, now).max() < 1e-6
    lab = now.components(); torso = now.submesh(lab == np.bincount(lab).argmax())
    side = torso.V[(np.abs(torso.V[:, 0]) > 0.15) & (torso.V[:, 2] > -0.1) & (torso.V[:, 2] < 0.45)]
    assert np.abs(_torso(*side.T)).max() < 0.02            # (the arm stood out 0.08; the ragged skin itself is 0.005)
    n = torso.face_normals; c = torso.tri.mean(1); r = c - np.stack([0 * c[:, 0], 0 * c[:, 0], np.clip(c[:, 2], -0.25, 0.25)], 1)
    near = (np.abs(c[:, 0]) > 0.24) & (c[:, 2] > 0.1) & (c[:, 2] < 0.24)
    assert near.sum() > 100 and ((n * r).sum(1) / np.linalg.norm(r, axis=1))[near].min() > 0.75     # no step on the side
    assert np.median(torso.C[(np.abs(torso.V[:, 0]) > 0.235) & (torso.V[:, 2] > 0.1) & (torso.V[:, 2] < 0.22), 0]) > 180


def test_a_reach_that_cuts_something_loose_is_refused(tmp_path):
    """a horn on the chest by the crease: with a big reach its root is rebuilt away and the rest hung in the air"""
    def f(x, y, z):
        d = _figure(x, y, z)
        for sd in (1, -1):
            d = np.minimum(d, _capsule(x, y, z, (sd * 0.17, -0.17, 0.2), (sd * 0.24, -0.38, 0.2), 0.02))
        return d
    m, now, rep = _run(tmp_path, f, n=110, reach=0.03); cur = Run.open(str(tmp_path)).cur
    horn = m.V[m.V[:, 1] < -0.28]; assert len(horn) > 50 and _off(horn, now).max() < 1e-6
    with pytest.raises(ValueError, match="reach 20.0 cm past the cut parts a piece .*smaller reach"):
        RP.repose(str(tmp_path), **NUM, hands=_hands(m.V), cut=_crease(m.V), reach=0.2)
    assert Run.open(str(tmp_path)).cur == cur


def test_a_cape_fused_to_the_arm_is_refused_not_turned(tmp_path):
    """the cape hangs on the arm alone: only the radius can tell it from arm"""
    def f(x, y, z):
        d = _figure(x, y, z)
        for sd in (1, -1):
            d = np.minimum(d, np.maximum.reduce([np.abs(y - 0.16) - 0.12, np.abs(x * sd - 0.345) - 0.02, np.abs(z + 0.02) - 0.08]))
        return d
    with pytest.raises(ValueError, match=r"cm from the line shoulder - hand.*bigger radius"):
        _run(tmp_path, f)
    assert Run.open(str(tmp_path)).entry["by"] == "start"


def _belly_figure(x, y, z):
    """a round belly wider than the arms' roots under arms that hang clear of it, an ear hanging from the head and a
    knee, both out past the arms' roots"""
    d = np.minimum(_torso(x, y, z), _ball(x, y, z, (0, 0, -0.16), 0.28))
    d = _arms(x, y, z, d, BELLY_ARM)
    for sd in (1, -1):
        d = np.minimum(d, _capsule(x, y, z, (0, 0.18, 0.46), (sd * 0.31, 0.18, 0.42), 0.03))
        d = np.minimum(d, _capsule(x, y, z, (sd * 0.31, 0.18, 0.42), (sd * 0.31, 0.20, -0.20), 0.03))
        d = np.minimum(d, _capsule(x, y, z, (sd * 0.1, -0.05, -0.40), (sd * 0.32, -0.12, -0.29), 0.04))
    return d


BELLY_ARM = ((0.27, 0, 0.30), (0.40, 0, -0.10), 0.06)


def test_marks_on_the_wrong_skin_are_refused(tmp_path):
    d = tmp_path; m, now, rep = _run(d, _belly_figure, n=110, arm=BELLY_ARM); cur = Run.open(str(d)).cur
    H = _hands(m.V, BELLY_ARM); cut = _crease(m.V, BELLY_ARM)
    ear = m.V[np.argmin(np.linalg.norm(m.V - [0.31, 0.2, -0.23], axis=1))].tolist()
    for kw, msg in ((dict(hands={**H, "left": [0.6, 0, 0]}), "left point .* not on the sculpt"),
                    (dict(hands={**H, "left": ear}), "left arm is not parted from the body"),
                    (dict(cut=[[0.4, -0.3, 0.2]] + cut), "point 1 of the left loop"),
                    (dict(cut={"left": cut, "right": cut}), "right arm is not parted from the body"),
                    (dict(cut=[cut[0]] * 4), "fall on 1 spot"), (dict(cut=None), "fused to the body"), (dict(cut=cut[:2]), "closed loop"),
                    (dict(hands={"left": H["right"], "right": H["left"]}), r"left is \+x"),
                    (dict(pivot=[-0.2, 0, 0.3]), "LEFT"), (dict(theta=120), "theta"), (dict(reach=1.0), "reach"),
                    (dict(radius=0), "radius"), (dict(hands={"left": H["left"]}), "hands")):
        with pytest.raises(ValueError, match=msg):
            RP.repose(str(d), **{**NUM, "hands": H, "cut": cut, **kw})
        assert Run.open(str(d)).cur == cur                                                   # nothing written
