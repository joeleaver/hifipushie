"""Artist retopo, the limb attachments (Max's lessons, codified for Puddles 2026-12-21): the repose's
turn as the cage and the rig read it, the clean. Blender: one slow
test rigs a pressed cage without a bake and runs the attachment poses. (Which skin a repose turns: test_artretopo_arm;
sculpts, passes and gates: test_artretopo_state.)"""
import json

import numpy as np
import pytest

from hifipushie import artretopo_made as made
from hifipushie import artretopo_repose as RP
from hifipushie import artretopo_run as R
from hifipushie import artretopo_steps as S
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_state import Run, work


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


def _figure(x, y, z, k=0.03):
    """a torso capsule with two arms hanging beside it, fused at the shoulder and free below (smooth union, k
    wide): the repose's stand-in"""
    d = _capsule(x, y, z, (0, 0, -0.25), (0, 0, 0.25), 0.25)
    for sd in (1, -1):
        a = _capsule(x, y, z, (sd * 0.27, 0, 0.30), (sd * 0.34, 0, -0.10), 0.06)
        h = np.clip(0.5 + 0.5 * (a - d) / k, 0, 1); d = a * (1 - h) + d * h - k * h * (1 - h)
    return d


@pytest.fixture(scope="module")
def blob(tmp_path_factory):
    return _sdf_ply(tmp_path_factory.mktemp("blob") / "high.ply",
                    lambda x, y, z: _capsule(x, y, z, (0, 0, -0.5), (0, 0, 0.5), 0.3), L=0.85, n=64)


def test_repose_scope_turns_and_unturns():
    assert RP.scope({"by": "clean", "how": {}, "report": {}}) is None
    sc = RP.scope({"by": "repose", "how": {"theta": 65, "pivot": [0.25, -0.03, 0.49]}, "report": {}})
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


_CAGE = ("A = [az(360 / 16 * k) for k in range(16)]\n"
         "T = [c.hring(z, A, centre=(0.0, 0.0)) for z in (-0.4, 0.0, 0.4)]\n"
         "c.bridge(T[0], T[1]); c.bridge(T[1], T[2])\n"
         "g = c.cap_grid(T[2], 6, 2, lambda i, j, p: c.top(p[0], p[1])); c.fill(g, 6, 2)\n"
         "b = c.cap_grid(T[0], 6, 2, lambda i, j, p: c.bottom(p[0], p[1])); c.fill(b, 6, 2)\n")


def test_clean_mirrors_colour_and_smooths(tmp_path):
    from hifipushie import artretopo_clean as K
    rng = np.random.default_rng(3)
    d = tmp_path / "ch"
    m = Mesh.load(_sdf_ply(tmp_path / "ball.ply", lambda x, y, z: np.sqrt(x ** 2 + y ** 2 + z ** 2) - 0.3, L=0.4, n=48))
    C = m.C.copy(); C[m.V[:, 0] > 0, :3] = (90, 90, 90)                                        # a grey +x side
    V = m.V + m.V / np.linalg.norm(m.V, axis=1, keepdims=True) * rng.normal(0, 0.002, (len(m.V), 1))   # pitting
    write_ply(tmp_path / "s.ply", V, m.F, C); R.start(str(d), str(tmp_path / "s.ply"), align=False)
    raw = Mesh.load(work(str(d)) / "high.ply"); keep = {"c": [0, -0.3, 0], "R": 0.05}
    rep = K.clean(str(d), colour_from="right", smooth=10, keep=[keep]); first = Run.open(str(d)).cur
    after = Mesh.load(work(str(d)) / "high.ply")
    assert rep["side_difference_rgb"][0] > 100 and rep["side_difference_rgb"][1] < 5
    assert np.abs(after.C[after.V[:, 0] > 0.02, :3].astype(int) - 200).max() <= 1      # the clean side's colour
    r0 = np.linalg.norm(V, axis=1); r1 = np.linalg.norm(after.V, axis=1)
    far = np.linalg.norm(after.V - keep["c"], axis=1) > 0.07
    assert r1[far].std() < 0.7 * r0.std() and abs(r1.mean() - r0.mean()) < 0.001        # smoother, no shrinking
    inside = np.linalg.norm(after.V - keep["c"], axis=1) < 0.05
    assert inside.any()
    from scipy.spatial import cKDTree
    assert cKDTree(raw.V).query(after.V[inside])[0].max() < 1e-6                        # keep: untouched
    K.clean(str(d), colour_from="right", smooth=10, keep=[keep])                        # from the sculpt as it came, not twice
    assert Run.open(str(d)).cur == first
    for kw, msg in (({"colour_from": "up"}, "colour_from"), ({"smooth": 5000}, "smooth"), ({"keep": [{"c": [0, 0]}]}, "keep")):
        with pytest.raises(ValueError, match=msg):
            K.clean(str(d), **kw)
    with pytest.raises(ValueError, match="nothing on that side"):
        K.mirror_colour(np.array([[1.0, 0, 0]]), np.zeros((1, 4), np.uint8), "right")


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
    rj = json.loads((work(str(d)) / "rig.json").read_text())
    assert rj["early"] is True and rj["bind"] is None and "LeftLeg" not in json.dumps(rj["helpers"])
    rom = S.rom(str(d), poses=["attach"], close_ups=False)
    assert set(rom["poses"]) == {"rest", "arms_up_150", "arms_forward_90", "knee_up_100", "crouch", "head_turn_60"}
    assert "early_rig" in rom and made.read(work(str(d)))["attached"] is True
    with pytest.raises(ValueError, match="again after"):
        S.lod(str(d))
