"""Artist retopo, the limb attachments (Max's lessons, codified for Puddles 2026-12-21): aimed ROM poses and the
attachment test, the A-pose repose and its cage scope, Cage.limb_root, the early rig's source, the gate on untested
cages, the checked mouth-bag rings. Blender: one slow test reposes a synthetic figure, one rigs a pressed cage
without a bake and runs the attachment poses."""
import json
import math
import os
import time

import numpy as np
import pytest

from hifipushie import artretopo_poses as PO
from hifipushie import artretopo_repose as RP
from hifipushie import artretopo_run as R
from hifipushie import artretopo_steps as S
from hifipushie.artretopo_cage import Cage, az
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_sculpt import Sculpt


def _sdf_ply(path, sdf_fn, L=0.75, n=72):
    from skimage.measure import marching_cubes
    g = np.linspace(-L, L, n); x, y, z = np.meshgrid(g, g, g, indexing="ij")
    V, F, _, _ = marching_cubes(sdf_fn(x, y, z), 0.0, spacing=(g[1] - g[0],) * 3)
    V = V - L
    if Mesh(V, F, weld=False).signed_volume() < 0:
        F = F[:, ::-1]
    write_ply(path, V, F, np.full((len(V), 4), 200, np.uint8))
    return path


def _capsule(x, y, z, a, b, r):
    """distance to a capsule from a to b (radius r)"""
    a, b = np.asarray(a, float), np.asarray(b, float); ab = b - a
    px, py, pz = x - a[0], y - a[1], z - a[2]
    t = np.clip((px * ab[0] + py * ab[1] + pz * ab[2]) / (ab @ ab), 0, 1)
    return np.sqrt((px - t * ab[0]) ** 2 + (py - t * ab[1]) ** 2 + (pz - t * ab[2]) ** 2) - r


def _figure(x, y, z):
    """a torso capsule with two arms hanging beside it, fused at the shoulder and free below (smooth union): the
    repose's stand-in"""
    d = _capsule(x, y, z, (0, 0, -0.25), (0, 0, 0.25), 0.25)
    k = 0.03
    for sd in (1, -1):
        a = _capsule(x, y, z, (sd * 0.27, 0, 0.30), (sd * 0.34, 0, -0.10), 0.06)
        h = np.clip(0.5 + 0.5 * (a - d) / k, 0, 1); d = a * (1 - h) + d * h - k * h * (1 - h)
    return d


@pytest.fixture(scope="module")
def blob(tmp_path_factory):
    return _sdf_ply(tmp_path_factory.mktemp("blob") / "high.ply",
                    lambda x, y, z: _capsule(x, y, z, (0, 0, -0.5), (0, 0, 0.5), 0.3), L=0.85, n=64)


# ---- the poses
def test_every_arm_pose_is_aimed_and_mirrored():
    for name, spec in PO.POSES.items():
        for bone, axis, val in spec:
            if "Arm" in bone and "Fore" not in bone:
                assert axis == "aim", f"{name}: {bone} must be aimed, not turned from the bind"
        left = {b[4:]: v for b, a, v in spec if b.startswith("Left") and a == "aim"}
        right = {b[5:]: v for b, a, v in spec if b.startswith("Right") and a == "aim"}
        for k, v in left.items():
            assert right[k] == pytest.approx((-v[0], v[1], v[2]))
    up = dict((b, v) for b, _, v in PO.POSES["arms_up_150"])["LeftArm"]
    assert math.degrees(math.acos(up[2] / np.linalg.norm(up))) == pytest.approx(30, abs=0.01) and up[0] > 0
    side = dict((b, v) for b, _, v in PO.POSES["arms_side_80"])["LeftArm"]
    assert math.degrees(math.acos(-side[2] / np.linalg.norm(side))) == pytest.approx(80, abs=0.01)


def test_arms_down_turns_the_arm_back_to_the_concept():
    t = math.radians(65); L = 0.2
    joints = {"shoulder": [0.25, 0, 0.5], "elbow": [0.25 + L * math.sin(t), 0, 0.5 - L * math.cos(t)]}
    spec = PO.arms_down(joints, {"theta": 65})
    left = dict((b, v) for b, _, v in spec)["LeftArm"]; right = dict((b, v) for b, _, v in spec)["RightArm"]
    assert left == pytest.approx((0, 0, -1), abs=1e-5) and right == pytest.approx((0, 0, -1), abs=1e-5)
    assert PO.arms_down(joints, None) == [] and PO.arms_down(joints, {"theta": 0}) == []


def test_standard_and_attach_follow_the_rig():
    j = {"shoulder": [0.2, 0, 0.5], "elbow": [0.3, 0, 0.3]}
    std = PO.standard(j)
    assert "mouth_open_20" not in std and "arms_down" not in std and "arms_up_150" in std
    assert "mouth_open_20" in PO.standard({**j, "jaw": [0, 0, 0.6]})
    names = PO.expand_names(["rest", "attach", "knee_up_100"], j)
    assert names == ["rest", "arms_up_150", "arms_forward_90", "knee_up_100", "crouch", "head_turn_60"]
    assert "arms_down" in PO.expand_names(["attach"], j, {"theta": 65})


# ---- the repose: its scope and its refusals (no Blender)
def test_repose_scope_turns_and_unturns(tmp_path):
    assert RP.scope(tmp_path) is None
    (tmp_path / "repose.json").write_text(json.dumps({"theta": 65, "pivot": [0.25, -0.03, 0.49]}))
    sc = RP.scope(tmp_path)
    for sd in (1, -1):
        p = np.array([0.3 * sd, 0.01, 0.2])
        assert sc.unturn(sc.turn(p, sd), sd) == pytest.approx(p)
        piv = np.array([0.25 * sd, -0.03, 0.49])
        hang = piv + np.array([0, 0, -0.2]); q = sc.turn(hang, sd)       # a hanging arm swings OUT and up
        assert q[0] * sd > piv[0] * sd + 0.15 and q[2] > hang[2]
        out, fwd, up = sc.arm_axes(sd)
        M = np.array([out, fwd, up]); assert M @ M.T == pytest.approx(np.eye(3))
        assert (q - piv) / np.linalg.norm(q - piv) == pytest.approx(-up)   # the arm points down its own axis
        assert out[0] * sd > 0 and out[2] > 0 and fwd[1] < 0               # out: the shoulder's top; forward: -y
    o1, f1, u1 = sc.arm_axes(1); o2, f2, u2 = sc.arm_axes(-1)
    assert o2 == pytest.approx(o1 * [-1, 1, 1]) and u2 == pytest.approx(u1 * [-1, 1, 1])  # mirrored


def test_repose_refuses_bad_numbers_and_props(blob, tmp_path):
    d = tmp_path / "ch"; R.start(str(d), str(blob), align=False)
    for kw, msg in (({"pivot": [-0.2, 0, 0.5]}, "LEFT"), ({"gap": [0.3, 0.2]}, "x_in"), ({"theta": 120}, "theta"),
                    ({"top": [0.5, 0.6]}, "z_still"), ({"armpit": 0.9}, "armpit"), ({"reach": 1.0}, "reach")):
        args = {"pivot": [0.25, 0, 0.5], "gap": [0.24, 0.27], "floor": 0.0, **kw}
        with pytest.raises(ValueError, match=msg):
            RP.repose(str(d), **args)
    (d / "props.json").write_text("{}")
    with pytest.raises(ValueError, match="before retopo_primitives"):
        RP.repose(str(d), [0.25, 0, 0.5], [0.24, 0.27], 0.0)
    assert not (d / "high_rest.ply").exists()


# ---- the cage
def test_limb_root_lofts_flush_from_the_socket(blob):
    c = Cage(Sculpt(blob)); n = 8
    hole = [c.add((0.3, 0.05 * math.cos(2 * math.pi * k / n), 0.4 + 0.05 * math.sin(2 * math.pi * k / n)))
            for k in range(n)]
    target = [(0.4, 0.03 * math.cos(2 * math.pi * k / n), 0.4 + 0.03 * math.sin(2 * math.pi * k / n)) for k in range(n)]
    rings = c.limb_root(hole, target, steps=3, push=(0.02, 0, 0), bulge=0.01, outer=(0, 0, 1))
    assert len(rings) == 3 and all(len(r) == n for r in rings) and len(c.F) == 3 * n
    assert np.array([c.V[i] for i in rings[-1]]) == pytest.approx(np.array(target))      # the last ring IS the target
    assert set(rings[0]) | set(rings[1]) | set(rings[2]) <= c.pinned
    t = 2 / 3                                                   # rings[1]
    mid = np.array([c.V[i] for i in rings[1]])
    plain = (1 - t) * (np.array([c.V[i] for i in hole]) + (0.02, 0, 0)) + t * np.array(target)
    lift = np.linalg.norm(mid - plain, axis=1)
    assert lift[2] == pytest.approx(0.01 * math.sin(math.pi * t))      # the top (outer) bulges ...
    assert lift[6] == pytest.approx(0, abs=1e-9)                        # ... the underside doesn't
    rings = c.limb_root(hole, target, steps=2, min_x=0.37)
    assert min(c.V[i][0] for r in rings for i in r) == pytest.approx(0.37)
    with pytest.raises(ValueError, match="hole of 8"):
        c.limb_root(hole, target[:6])


def test_bag_rings_are_checked(blob):
    c = Cage(Sculpt(blob))
    mouth = [c.add((0.03 * math.cos(math.pi * k / 4), -0.3, 0.3 + 0.01 * math.sin(math.pi * k / 4))) for k in range(8)]
    with pytest.raises(ValueError, match="height"):
        c.bag(mouth, rings=((0.75, 0.045, 0.016), (0.5, 0.03, 0.022)))      # the second ring is shallower
    with pytest.raises(ValueError, match="shrink, depth, height"):
        c.bag(mouth, rings=((0.75, 0.045),))


_CAGE = ("A = [az(360 / 16 * k) for k in range(16)]\n"
         "T = [c.hring(z, A, centre=(0.0, 0.0)) for z in (-0.4, 0.0, 0.4)]\n"
         "c.bridge(T[0], T[1]); c.bridge(T[1], T[2])\n"
         "g = c.cap_grid(T[2], 6, 2, lambda i, j, p: c.top(p[0], p[1])); c.fill(g, 6, 2)\n"
         "b = c.cap_grid(T[0], 6, 2, lambda i, j, p: c.bottom(p[0], p[1])); c.fill(b, 6, 2)\n")


def test_a_third_closed_cage_waits_for_the_attachment_test(blob, tmp_path):
    d = tmp_path / "ch"; R.start(str(d), str(blob), align=False)
    assert R.cage(str(d), _CAGE.replace("c.bridge(T[0], T[1]); ", ""))["faults"]     # broken cages don't count
    assert R.cage(str(d), _CAGE)["faults"] == [] and R.cage(str(d), _CAGE)["faults"] == []
    with pytest.raises(ValueError, match="attach"):
        R.cage(str(d), _CAGE)
    f = d / "attach_tested.json"; f.write_text("[]")
    stale = time.time() - 3600; os.utime(f, (stale, stale))
    with pytest.raises(ValueError, match="attach"):           # a rom from before these cages doesn't count
        R.cage(str(d), _CAGE)
    f.write_text("[]")
    assert R.cage(str(d), _CAGE)["version"] == 4                # refused calls keep no version
    assert R.cage(str(d), "repose_seen = repose\n" + _CAGE)["faults"] == []


def test_an_early_rig_never_ships(tmp_path):
    from hifipushie import artretopo_report as REP
    d = tmp_path / "ch"; d.mkdir()
    for f in REP.NEED + ("rigged.blend",):
        (d / f).write_text("x")
    (d / "rig.json").write_text(json.dumps({"early": True}))
    for call in (lambda: S.lod(str(d)), lambda: REP.write(str(d), "x" * 300)):
        with pytest.raises(ValueError, match="re|again"):
            call()
    (d / "rig.json").write_text(json.dumps({"early": False}))
    old = time.time() - 100; os.utime(d / "rigged.blend", (old, old))           # rigged before the last assemble
    with pytest.raises(ValueError, match="again after"):
        S.shipped_rig(d)
    os.utime(d / "rigged.blend", None); S.shipped_rig(d)


def test_a_new_sculpt_forgets_the_old_repose_and_clean(blob, tmp_path):
    d = tmp_path / "ch"; R.start(str(d), str(blob), align=False)
    old = ("high_rest.ply", "repose.json", "high_raw.ply", "clean.json", "props.json", "high_body.ply",
           "cage_passed.json", "rom.json", "attach_tested.json")
    for f in old:
        (d / f).write_text("{}")
    R.start(str(d), str(blob), align=False)
    assert not any((d / f).exists() for f in old)


def test_a_repose_that_dies_leaves_the_sculpt_unturned(blob, tmp_path, monkeypatch):
    """Blender writes the turned mesh and dies before the record: the next call must not take it for the sculpt"""
    d = tmp_path / "m"; d.mkdir(); (d / "high.ply").write_bytes(blob.read_bytes())
    sculpt = (d / "high.ply").read_bytes()

    def dies(step, job, gb):
        (d / job["dst"]).write_bytes(b"turned"); raise RuntimeError("killed")
    monkeypatch.setattr(S, "blender", dies)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="killed"):
            RP.repose(str(d), pivot=[0.25, 0, 0.3], gap=[0.2, 0.22], floor=0.0)
        assert (d / "high.ply").read_bytes() == sculpt == (d / "high_rest.ply").read_bytes()


def test_clean_mirrors_colour_and_smooths(tmp_path):
    from hifipushie import artretopo_clean as K
    rng = np.random.default_rng(3)
    d = tmp_path / "ch"; d.mkdir()
    src = _sdf_ply(tmp_path / "ball.ply", lambda x, y, z: np.sqrt(x ** 2 + y ** 2 + z ** 2) - 0.3, L=0.4, n=48)
    R.start(str(d), str(src), align=False)
    m = Mesh.load(d / "high.ply"); C = m.C.copy(); C[m.V[:, 0] > 0, :3] = (90, 90, 90)        # a grey +x side
    V = m.V + m.V / np.linalg.norm(m.V, axis=1, keepdims=True) * rng.normal(0, 0.002, (len(m.V), 1))   # pitting
    write_ply(d / "high.ply", V, m.F, C)
    keep = {"c": [0, -0.3, 0], "R": 0.05}
    rep = K.clean(str(d), colour_from="right", smooth=10, keep=[keep])
    after = Mesh.load(d / "high.ply")
    assert rep["side_difference_rgb"][0] > 100 and rep["side_difference_rgb"][1] < 5
    assert np.abs(after.C[after.V[:, 0] > 0.02, :3].astype(int) - 200).max() <= 1      # the clean side's colour
    r0 = np.linalg.norm(V, axis=1); r1 = np.linalg.norm(after.V, axis=1)
    far = np.linalg.norm(after.V - keep["c"], axis=1) > 0.07
    assert r1[far].std() < 0.7 * r0.std() and abs(r1.mean() - r0.mean()) < 0.001        # smoother, no shrinking
    inside = np.linalg.norm(after.V - keep["c"], axis=1) < 0.05
    assert inside.any()
    raw = Mesh.load(d / "high_raw.ply")
    from scipy.spatial import cKDTree
    assert cKDTree(raw.V).query(after.V[inside])[0].max() < 1e-6                        # keep: untouched
    again = K.clean(str(d), colour_from="right", smooth=10, keep=[keep])                # from high_raw, not twice
    assert again["moved_mm"] == rep["moved_mm"]
    # after a repose: starts from the sculpt as it came, never the reposed one, and undoes the repose
    (d / "high_raw.ply").unlink(); write_ply(d / "high_rest.ply", V, m.F, C)
    write_ply(d / "high.ply", V + [5, 0, 0], m.F, C); (d / "repose.json").write_text("{}")
    rep = K.clean(str(d), colour_from="right")
    assert "repose_undone" in rep and not (d / "repose.json").exists() and not (d / "high_rest.ply").exists()
    assert np.abs(Mesh.load(d / "high.ply").V).max() < 1
    for kw, msg in (({"colour_from": "up"}, "colour_from"), ({"smooth": 5000}, "smooth"), ({"keep": [{"c": [0, 0]}]}, "keep")):
        with pytest.raises(ValueError, match=msg):
            K.clean(str(d), **kw)
    with pytest.raises(ValueError, match="nothing on that side"):
        K.mirror_colour(np.array([[1.0, 0, 0]]), np.zeros((1, 4), np.uint8), "right")
    (d / "props.json").write_text("{}")
    with pytest.raises(ValueError, match="before retopo_primitives"):
        K.clean(str(d), smooth=1)


def test_rig_source_prefers_a_bake_only_when_newer(tmp_path):
    low = tmp_path / "low.ply"; low.write_text("x")
    assert S.rig_source(tmp_path) == "low.ply"
    uv = tmp_path / "low_uv.glb"; uv.write_text("x"); fin = tmp_path / "final.glb"; fin.write_text("x")
    old = time.time() - 100
    os.utime(uv, (old, old)); os.utime(fin, (old, old))
    assert S.rig_source(tmp_path) == "low.ply"                  # a bake of an older cage is never rigged
    os.utime(uv, None); assert S.rig_source(tmp_path) == "low_uv.glb"
    os.utime(fin, None); assert S.rig_source(tmp_path) == "final.glb"
    assert S.HELPERS == ("Arm", "ForeArm")


# ---- Blender
def _jittered_figure(path, n=160):
    """the figure with every vertex moved up to 0.35 of a grid cell: the cut's rim comes out ragged, as on a real
    fused sculpt (a smooth figure's never does); the skin round the join stained dark, as by its shade"""
    m = Mesh.load(_sdf_ply(path, _figure, L=0.6, n=n)); C = m.C.copy()
    C[(np.hypot(np.abs(m.V[:, 0]) - 0.25, m.V[:, 1]) < 0.08) & (m.V[:, 2] > 0.05), :3] = 40
    write_ply(path, m.V + np.random.default_rng(1).uniform(-0.35, 0.35, m.V.shape) * 1.2 / n, m.F, C)


def _open_or_shared_edges(path, shared=False):
    T = np.asarray(Mesh.load(path).F)[:, :3]
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
    n = np.unique(E, axis=0, return_counts=True)[1]
    return int((n > 2).sum() if shared else (n != 2).sum())


@pytest.mark.slow
def test_repose_turns_the_arms_out_and_rebuilds_the_side(tmp_path):
    d = tmp_path / "fig"; d.mkdir()
    _jittered_figure(d / "src.ply")
    R.start(str(d), str(d / "src.ply"), align=False)
    rest = Mesh.load(d / "high.ply").V
    write_ply(d / "high_rest.ply", rest[:3], np.array([[0, 1, 2]]), None)     # a failed call's leftover: not started from
    (d / "cage_passed.json").write_text("[1, 2]")
    rep = RP.repose(str(d), pivot=[0.28, 0.0, 0.28], gap=[0.255, 0.275], floor=-0.3, armpit=-0.06, top=[0.40, 0.33])
    assert rep["parts"] == 3 and rep["holes_filled"] >= 2 and rep["moved_vertices"] > 100
    assert (d / "high_rest.ply").exists() and json.loads((d / "repose.json").read_text())["theta"] == 65
    assert rep["rim_teeth"] > 0 and not (d / "cage_passed.json").exists()
    m = Mesh.load(d / "high.ply"); now = m.V
    assert now[:, 0].max() > rest[:, 0].max() + 0.15 and now[:, 0].min() < rest[:, 0].min() - 0.15   # the hands came out
    torso = now[(np.abs(now[:, 0]) < 0.3) & (np.abs(now[:, 2]) < 0.15)]
    assert np.abs(torso[:, 0]).max() < 0.27                     # the torso's side is the torso's again, no arm left on it
    assert _open_or_shared_edges(d / "high.ply") == 0           # each hole closed once, no fill folded over another
    from scipy.spatial import cKDTree
    face = rest[(np.abs(rest[:, 0]) < 0.12) & (np.abs(rest[:, 2]) < 0.35)]
    assert cKDTree(now).query(face)[0].max() < 1e-5             # front and back keep their skin exactly
    side = (np.abs(now[:, 0]) > 0.23) & (np.abs(now[:, 0]) < 0.262) & (now[:, 2] > 0.06) & (now[:, 2] < 0.2) & (np.abs(now[:, 1]) < 0.05)
    assert side.sum() > 100 and np.median(m.C[side, 0]) > 180   # the join's stain is off the rebuilt side
    again = RP.repose(str(d), pivot=[0.28, 0.0, 0.28], gap=[0.255, 0.275], floor=-0.3, armpit=-0.06, top=[0.40, 0.33])
    assert again["moved_vertices"] == rep["moved_vertices"]      # a rerun starts from the sculpt as it came


def _belly_figure(x, y, z):
    """a round belly wider than the cut under arms that hang clear of it"""
    d = np.minimum(_capsule(x, y, z, (0, 0, -0.25), (0, 0, 0.25), 0.25), np.sqrt(x ** 2 + y ** 2 + (z + 0.16) ** 2) - 0.28)
    for sd in (1, -1):
        d = np.minimum(d, _capsule(x, y, z, (sd * 0.27, 0, 0.30), (sd * 0.40, 0, -0.10), 0.06))
        # an ear hanging from the head past the cut, and a knee above the floor: neither is an arm
        d = np.minimum(d, _capsule(x, y, z, (0, 0.18, 0.46), (sd * 0.31, 0.18, 0.42), 0.03))
        d = np.minimum(d, _capsule(x, y, z, (sd * 0.31, 0.18, 0.42), (sd * 0.31, 0.20, -0.20), 0.03))
        d = np.minimum(d, _capsule(x, y, z, (sd * 0.1, -0.05, -0.40), (sd * 0.32, -0.12, -0.29), 0.04))
    return d


@pytest.mark.slow
def test_repose_keeps_a_belly_wider_than_the_cut_and_ends_on_an_open_sculpt(tmp_path):
    d = tmp_path / "fig"; d.mkdir(); num = dict(pivot=[0.28, 0.0, 0.28], gap=[0.255, 0.275], floor=-0.3, top=[0.40, 0.33])
    src = _sdf_ply(d / "src.ply", _belly_figure, L=0.6, n=110); R.start(str(d), str(src), align=False)
    rest = Mesh.load(d / "high.ply").V
    rep = RP.repose(str(d), armpit=0.05, **num)
    assert rep["parts"] == 3 and "warning" not in rep and _open_or_shared_edges(d / "high.ply") == 0
    from scipy.spatial import cKDTree
    belly = rest[(np.abs(rest[:, 0]) > 0.262) & (np.abs(rest[:, 0]) < 0.29) & (rest[:, 2] < -0.13) & (rest[:, 2] > -0.2)]
    assert len(belly) > 20 and cKDTree(Mesh.load(d / "high.ply").V).query(belly)[0].max() < 1e-5
    still = rest[(rest[:, 1] > 0.14) | (rest[:, 2] < -0.25)]                       # the ears, the knees
    assert len(still) > 200 and cKDTree(Mesh.load(d / "high.ply").V).query(still)[0].max() < 1e-5
    turned = (d / "high.ply").read_bytes()
    with pytest.raises(RuntimeError, match="still joined there"):                  # (the ears don't pass for the arms)
        RP.repose(str(d), armpit=0.25, **num)
    assert (d / "high.ply").read_bytes() == turned and Mesh.load(d / "high_rest.ply").V == pytest.approx(rest)
    # the sculpt's own ragged holes beside the cut: the fill still ends
    m = Mesh.load(src); c = m.V[m.F].mean(1); near = np.linalg.norm(np.abs(c) - [0.26, 0.05, 0.25], axis=1) < 0.06
    F = m.F[~(near & (np.random.default_rng(2).random(len(c)) < 0.3))]
    write_ply(d / "open.ply", m.V, F, m.C); R.start(str(d), str(d / "open.ply"), align=False)
    rep = RP.repose(str(d), armpit=0.05, **num)
    assert rep["holes_filled"] >= 2 and rep["rim_pinches"] > 0  # two rims met in a vertex: cleaned, or the walk is lost
    assert _open_or_shared_edges(d / "high.ply", shared=True) == 0


@pytest.mark.slow
def test_early_rig_and_the_attachment_poses(blob, tmp_path):
    d = tmp_path / "ch"; R.start(str(d), str(blob), align=False)
    R.cage(str(d), _CAGE)
    S.press(str(d))
    joints = {"hips": [0, 0, -0.3], "spine": [0, 0, -0.15], "spine1": [0, 0, 0.0], "spine2": [0, 0, 0.15],
              "neck": [0, 0, 0.4], "head": [0, 0, 0.5], "head_top": [0, 0, 0.75], "clavicle": [0.02, 0, 0.35],
              "shoulder": [0.2, 0, 0.35], "elbow": [0.25, 0, 0.1], "wrist": [0.27, 0, -0.1], "hand_end": [0.28, 0, -0.15],
              "hip": [0.1, 0, -0.35], "knee": [0.1, 0, -0.55], "ankle": [0.1, 0, -0.7], "toe": [0.1, -0.05, -0.75],
              "toe_end": [0.1, -0.1, -0.78]}
    S.rig(str(d), joints)                                       # no bake: the pressed cage itself
    rj = json.loads((d / "rig.json").read_text())
    assert rj["early"] is True and rj["bind"] is None and "LeftLeg" not in json.dumps(rj["helpers"])
    rom = S.rom(str(d), poses=["attach"], close_ups=False)
    assert set(rom["poses"]) == {"rest", "arms_up_150", "arms_forward_90", "knee_up_100", "crouch", "head_turn_60"}
    assert "early_rig" in rom and (d / "attach_tested.json").exists()
    with pytest.raises(ValueError, match="again after"):
        S.lod(str(d))
