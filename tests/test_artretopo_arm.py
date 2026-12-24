"""Artist retopo, which skin a repose turns: the skin reached from the point on each hand, up to the loop round the
arm's root, and nothing else. Synthetic figures (torso, arms, and what has been taken for an arm before: voids, buttons,
ears, knees, wings, a belly), all without Blender."""
import numpy as np
import pytest
from scipy.spatial import cKDTree

from hifipushie import artretopo_arm as A
from hifipushie import artretopo_patch as PA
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


def test_the_flare_up_to_the_arm_goes_with_it(tmp_path):
    """a soft, wide join (2 cm of skin rising to the arm): what stayed on the body past the cut stood as a ledge"""
    m, now, rep = _run(tmp_path, lambda x, y, z: _figure(x, y, z, k=0.09), n=110, radius=0.13)
    lab = now.components(); V = now.submesh(lab == np.bincount(lab).argmax()).V
    side = V[(np.abs(V[:, 0]) > 0.15) & (V[:, 2] > -0.1) & (V[:, 2] < 0.45)]
    assert len(side) > 500 and np.abs(_torso(*side.T)).max() < 0.012


def test_a_long_void_inside_an_arm(tmp_path):
    """longer than the arm's root and right by the pivot and the hand: neither the arm nor left behind"""
    def f(x, y, z):
        d = _figure(x, y, z)
        return np.maximum(d, -_capsule(x, y, z, (0.24, 0, 0.30), (0.335, 0, -0.08), 0.025))
    m, now, rep = _run(tmp_path, f, n=110)
    assert len(np.unique(m.components())) == 2 and _out(m, now) and len(np.unique(now.components())) == 3
    assert (now.V[:, 0] > 0.55).any() and now.edges_open() == 0


def test_a_button_goes_with_the_arm_and_one_on_the_body_stays(tmp_path):
    on, body = (0.386, 0, -0.05), (0, -0.262, 0)

    def f(x, y, z):
        d = _figure(x, y, z)
        for c, r in ((on, 0.018), (body, 0.018)):                    # each parted from the skin by a hair
            d = np.minimum(np.maximum(d, -_ball(x, y, z, c, r + 0.013)), _ball(x, y, z, c, r))
        return d
    m, now, rep = _run(tmp_path, f, n=120)
    assert len(np.unique(m.components())) == 3 and _out(m, now)
    bit = lambda c: m.V[np.abs(_ball(*m.V.T, c, 0.018)) < 0.002]
    assert len(bit(on)) > 20 and _off(bit(on), now).min() > 0.05 and len(rep["left"]["carried"]) == 1
    went = RP._turn(bit(on), 1, NUM["pivot"], 65); assert _off(went, now).max() < 1e-6      # rigidly, where it sat
    assert _off(bit(body), now).max() < 1e-6 and rep["right"]["carried"] == []


def test_a_button_across_the_cut_stays_and_says_so(tmp_path):
    m = Mesh.load(_sdf_ply(tmp_path / "f.ply", _figure, L=0.6, n=90)); P = np.array(_crease(m.V))
    at = P[np.argmin(P[:, 1])] + [0.012, -0.012, 0]                                          # sitting on the front crease
    g = Mesh.load(_sdf_ply(tmp_path / "b.ply", lambda x, y, z: _ball(x, y, z, (0, 0, 0), 0.02), L=0.03, n=14))
    write_ply(tmp_path / "s.ply", np.concatenate([m.V, g.V + at]), np.concatenate([m.F, g.F + len(m.V)]), np.concatenate([m.C, g.C]))
    d = tmp_path / "x"; R.start(str(d), str(tmp_path / "s.ply"), align=False)
    rep = RP.repose(str(d), **NUM, hands=_hands(m.V), cut=P.tolist())
    assert "stayed with the body" in rep["warning"] and _off(g.V + at, Mesh.load(work(str(d)) / "high.ply")).max() < 1e-6


def _with(tmp_path, *bits):
    """the figure with loose balls (centre, radius) set beside its skin as parts of their own"""
    m = Mesh.load(_sdf_ply(tmp_path / "f.ply", _figure, L=0.6, n=90)); V, F, C = [m.V], [m.F], [m.C]; k = len(m.V)
    for c, r in bits:
        g = Mesh.load(_sdf_ply(tmp_path / "b.ply", lambda x, y, z: _ball(x, y, z, (0, 0, 0), r), L=r * 1.5, n=24))
        V.append(g.V + c); F.append(g.F + k); C.append(g.C); k += len(g.V)
    write_ply(tmp_path / "s.ply", np.concatenate(V), np.concatenate(F), np.concatenate(C))
    d = tmp_path / "x"; R.start(str(d), str(tmp_path / "s.ply"), align=False)
    rep = RP.repose(str(d), **{**NUM, "radius": 0.14}, hands=_hands(m.V), cut=_crease(m.V)); return V, Mesh.load(work(str(d)) / "high.ply"), rep


def test_loose_pieces_off_the_arm_or_past_the_radius_stay_and_say_so(tmp_path):
    V, now, rep = _with(tmp_path, ((0.44, 0, -0.05), 0.02), ((-0.44, 0, -0.02), 0.05))     # 3 cm off the skin; against it, 17 cm out
    assert rep["left"]["carried"] == rep["right"]["carried"] == []
    assert _off(np.concatenate(V[1:]), now).max() < 1e-6
    assert "off the arm's skin and stayed" in rep["warning"] and "right: a loose piece" in rep["warning"]
    assert "farther out than radius" in rep["right"]["left_behind"][0]["why"]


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


THIN = ((0.24, 0, 0.27), (0.33, 0, -0.02), 0.026)


def _winged(x, y, z):
    """thin arms in front of wings far bigger than they are, past the arms on every side"""
    d = _arms(x, y, z, _torso(x, y, z), THIN)
    for sd in (1, -1):
        d = np.minimum(d, np.maximum.reduce([np.abs(y - 0.12) - 0.025, np.abs(x * sd - 0.30) - 0.16, np.abs(z - 0.1) - 0.28]))
    return d


def test_thin_arms_beside_wings(tmp_path):
    m, now, rep = _run(tmp_path, _winged, n=130, arm=THIN, radius=0.08, reach=0.02, pivot=[0.25, 0, 0.26])
    wing = m.V[(m.V[:, 1] > 0.09) & (np.abs(m.V[:, 0]) > 0.24)]
    assert len(wing) > 500 and _off(wing, now).max() < 1e-6
    went = m.V[(np.abs(_capsule(*m.V.T, *THIN)) < 0.003) & (m.V[:, 2] < 0.1)]
    assert len(went) > 50 and _off(RP._turn(went, 1, [0.25, 0, 0.26], 65), now).max() < 1e-6
    for s in ("left", "right"):
        assert rep[s]["box"][1][1] < 0.06 and rep[s]["moved_vertices"] > 100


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


def test_a_wide_belly_a_hanging_ear_and_a_knee_stay(tmp_path):
    m, now, rep = _run(tmp_path, _belly_figure, n=110, arm=BELLY_ARM)
    belly = m.V[(np.abs(m.V[:, 0]) > 0.262) & (np.abs(m.V[:, 0]) < 0.29) & (m.V[:, 2] < -0.13) & (m.V[:, 2] > -0.2) & (np.abs(m.V[:, 1]) < 0.1)]
    still = m.V[(m.V[:, 1] > 0.14) | (m.V[:, 2] < -0.25)]
    assert len(belly) > 20 and len(still) > 200 and _off(np.concatenate([belly, still]), now).max() < 1e-6
    assert _out(m, now) and now.edges_open() == 0 and "warning" not in rep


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


def test_a_hand_marked_on_its_button_is_refused(tmp_path):
    """turning only the button and leaving the arm down would be a quiet miss"""
    c = (0.34, 0, -0.18)

    def f(x, y, z):
        return np.minimum(np.maximum(_figure(x, y, z), -_ball(x, y, z, c, 0.035)), _ball(x, y, z, c, 0.02))
    with pytest.raises(ValueError, match="short of the shoulder's pivot"):
        _run(tmp_path, f, n=120, hands={"left": [0.34, 0, -0.2], "right": [-0.34, 0, -0.16]})


def test_a_hand_fused_to_the_hip_needs_its_own_loop(tmp_path):
    def f(x, y, z):
        d = _figure(x, y, z)
        for sd in (1, -1):
            d = np.minimum(d, _capsule(x, y, z, (sd * 0.2, 0, -0.1), (sd * 0.33, 0, -0.1), 0.025))
        return d
    with pytest.raises(ValueError, match="second loop"):
        _run(tmp_path, f, n=120)
    m = Mesh.load(work(str(tmp_path)) / "high.ply")
    ring = [m.V[np.argmin(np.linalg.norm(m.V - [0.265, 0.025 * np.cos(t), -0.1 + 0.025 * np.sin(t)], axis=1))].tolist()
            for t in np.linspace(0, 2 * np.pi, 8, endpoint=False)]
    rep = RP.repose(str(tmp_path), **NUM, hands=_hands(m.V), cut=[_crease(m.V), ring], reach=0.015)
    now = Mesh.load(work(str(tmp_path)) / "high.ply")
    assert _out(m, now) and rep["holes_closed"] == 8 and now.edges_open() == 0


def test_a_sculpt_with_ragged_holes_by_the_cut(tmp_path):
    """the sculpt's own holes run into the cut: it ends, closes what it cut, and shares no edge between three faces"""
    m = Mesh.load(_sdf_ply(tmp_path / "f.ply", _figure, L=0.6, n=110)); c = m.tri.mean(1); cut = _crease(m.V)
    near = np.linalg.norm(np.abs(c) - [0.26, 0.05, 0.25], axis=1) < 0.06
    far = np.linalg.norm(c - [0, -0.25, -0.1], axis=1) < 0.03
    write_ply(tmp_path / "s.ply", m.V, m.F[~far & ~(near & (np.random.default_rng(2).random(len(c)) < 0.3))], m.C); d = tmp_path / "x"; R.start(str(d), str(tmp_path / "s.ply"), align=False)
    RP.repose(str(d), **NUM, hands=_hands(m.V), cut=cut); now = Mesh.load(work(str(d)) / "high.ply")
    E = np.sort(np.concatenate([now.F[:, [0, 1]], now.F[:, [1, 2]], now.F[:, [2, 0]]]), axis=1)
    u, k = np.unique(E, axis=0, return_counts=True); rim = now.V[u[k == 1]].mean(1)
    assert _out(m, now) and k.max() == 2
    assert len(rim) and (np.linalg.norm(rim - [0, -0.25, -0.1], axis=1) < 0.05).any()         # its own far hole is left alone


def test_an_arm_that_is_its_own_small_part_turns_whole(tmp_path):
    small = ((0.31, 0, 0.28), (0.33, 0, 0.0), 0.022)
    m, now, rep = _run(tmp_path, lambda x, y, z: _arms(x, y, z, _torso(x, y, z), small), n=110, arm=small, cut=None, radius=0.08)
    size = np.bincount(m.components()); assert size.min() < 0.05 * len(m.F)
    assert _out(m, now) and rep["left"]["own_part"] and rep["cut_faces"] == 0 and len(now.F) == len(m.F)
    assert _off(m.V[np.abs(m.V[:, 0]) < 0.26], now).max() < 1e-6 and "warning" not in rep
    cut = m.V[m.V[:, 0] > 0.28][:4].tolist()
    rep = RP.repose(str(tmp_path), **{**NUM, "radius": 0.08}, hands=_hands(m.V, small), cut=cut)
    assert "left: the arm is a part of its own" in rep["warning"] and "right: the arm" in rep["warning"]


def _grid(n=8):
    """a flat n x n grid of quads, two triangles each; vertex (i, j) = i * (n + 1) + j"""
    v = lambda i, j: i * (n + 1) + j
    return np.array([t for i in range(n) for j in range(n) for t in ((v(i, j), v(i + 1, j), v(i + 1, j + 1)), (v(i, j), v(i + 1, j + 1), v(i, j + 1)))])


def _hole(F, quads, n=8):
    gone = {2 * (i * n + j) + k for i, j, *t in quads for k in (t or (0, 1))}
    return F[[f for f in range(len(F)) if f not in gone]]


def test_rims_are_one_simple_loop_each():
    F = _grid(); n = 81; was = PA.boundary(F, n)
    cut = _hole(F, [(2, 3), (3, 2)])                                      # two holes that touch in one vertex
    keep, loops = PA.open_rims(cut, n, was)
    deg = np.bincount(PA.boundary(keep, n).ravel(), minlength=n); assert set(deg) <= {0, 2} and len(loops) == 1
    assert 30 not in keep and len(keep) == len(cut) - 4                   # the pinch, vertex (3, 3), went with its faces
    cut = _hole(F, [(3, 3), (4, 3), (4, 4)])   # in the corner of an L a face hangs by one edge
    keep, loops = PA.open_rims(cut, n, was)
    assert len(keep) == len(cut) - 1 and len(loops) == 1 and len(loops[0]) == 7
    keep, loops = PA.open_rims(F, n, was); assert len(keep) == len(F) and loops == []       # the sheet's own edge is let be


def _dense_and_sparse(bar=False):
    """a body, two arms and a bead on the left wrist, all parts of their own, the bead with far more vertices than the body; bar: one held in the left hand, across to the right"""
    from test_artretopo_mouth_lids import _ball as ball
    parts = [ball(0.2, n=12), ball(0.05, (0.3, 0, 0), n=12), ball(0.05, (-0.3, 0, 0), n=12), ball(0.012, (0.3, -0.064, 0), n=12 if bar else 60)] + ([ball(0.1, (0, -0.16, -0.3), n=12)] if bar else [])
    if bar:
        parts[-1].V[:, 0] *= 3.4; parts[-1].V[:, 1] = -0.055 + 0.2 * (parts[-1].V[:, 1] + 0.16); parts[-1].V[:, 2] = -0.02 + 0.1 * (parts[-1].V[:, 2] + 0.3)
    at = np.cumsum([0] + [len(p.V) for p in parts]); m = Mesh(np.vstack([p.V for p in parts]), np.vstack([p.F + k for p, k in zip(parts, at)]), weld=False)
    hands = {"left": m.V[at[1]:at[2]][0], "right": m.V[at[2]:at[3]][0]}; return m, at, A.mark(m, hands, None, [0.3, 0, 0], 0.08)


def test_a_dense_bead_on_an_arm_is_not_taken_for_the_body():
    """the piece with the most vertices was taken for the body: a dense bead stayed in the air where the arm had been, unsaid"""
    m, at, (arms, _, rep) = _dense_and_sparse(); assert at[4] - at[3] > 5 * at[1]
    assert arms["left"][at[3]:at[4]].all() and not arms["left"][:at[1]].any() and not arms["right"][:at[1]].any()
    assert len(rep["left"]["carried"]) == 1 and not rep["left"]["left_behind"] + rep["right"]["left_behind"]


def test_a_thing_held_across_the_body_stays_and_says_so():
    m, at, (arms, _, rep) = _dense_and_sparse(bar=True)
    assert not (arms["left"] | arms["right"])[at[4]:].any() and any("held in the hand" in x["why"] and x["vertices"] == at[5] - at[4] for x in rep["left"]["left_behind"])
