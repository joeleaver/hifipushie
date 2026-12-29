"""Hard surface from the point cloud: the fitters recover known shapes from synthetic closed sculpts."""
import math

import numpy as np
import pytest

from hifipushie.artretopo_mesh import Mesh
from hifipushie.hardsurf_solid import Solid
from hifipushie import hardsurf_fit as F
from hifipushie import hardsurf_parts as P


def lathe_mesh(profile, origin=(0, 0, 0), axis=(0, 0, 1), seg=64):
    """a closed surface of revolution: profile [(t, r)] from the axis (r=0) round to the axis"""
    from hifipushie.hardsurf_solid import basis
    n, u, v = basis(axis); o = np.asarray(origin, float); V, F_ = [], []
    rows = []
    for t, r in profile:
        if r < 1e-9:
            V.append(o + n * t); rows.append([len(V) - 1])
        else:
            rows.append([len(V) + k for k in range(seg)])
            V += [o + n * t + r * (math.cos(2 * math.pi * k / seg) * u + math.sin(2 * math.pi * k / seg) * v) for k in range(seg)]
    for A, B in zip(rows[:-1], rows[1:]):
        if len(A) == 1:
            F_ += [[A[0], B[(k + 1) % seg], B[k]] for k in range(seg)]
        elif len(B) == 1:
            F_ += [[A[k], A[(k + 1) % seg], B[0]] for k in range(seg)]
        else:
            for k in range(seg):
                F_ += [[A[k], A[(k + 1) % seg], B[(k + 1) % seg]], [A[k], B[(k + 1) % seg], B[k]]]
    m = Mesh(np.array(V), np.array(F_), weld=False)
    if m.signed_volume() < 0: m = Mesh(m.V, m.F[:, ::-1], weld=False)
    return m


def merge(*ms):
    V, F_, off = [], [], 0
    for m in ms:
        V.append(m.V); F_.append(m.F + off); off += len(m.V)
    return Mesh(np.vstack(V), np.vstack(F_), weld=False)


STEP = [(0.0, 0), (0.0, 0.10), (0.20, 0.10), (0.20, 0.06), (0.35, 0.06), (0.35, 0)]      # a stepped post


def test_turned_recovers_a_stepped_profile_and_ignores_a_touching_bar():
    post = lathe_mesh(STEP)
    bar = lathe_mesh([(0, 0), (0, 0.015), (0.5, 0.015), (0.5, 0)], origin=(-0.25, 0.09, 0.28), axis=(1, 0, 0))   # touches at one side
    S = Solid(merge(post, bar), step=0.002)
    prof, V = F.turned_profile(S, (0, 0, 0), (0, 0, 1), -0.02, 0.37, 0.15, step=0.002, angles=48, tol=0.002)
    pr = np.array(prof)

    def r_at(t):      # the outermost radius of the profile polyline at t
        out = 0.0
        for (t0, r0), (t1, r1) in zip(pr[:-1], pr[1:]):
            if min(t0, t1) <= t <= max(t0, t1) and abs(t1 - t0) > 1e-9:
                out = max(out, r0 + (r1 - r0) * (t - t0) / (t1 - t0))
        return out
    assert all(abs(r_at(t) - 0.10) < 0.004 for t in (0.03, 0.1, 0.17))
    assert all(abs(r_at(t) - 0.06) < 0.004 for t in (0.23, 0.28, 0.32))
    assert abs(pr[:, 0].max() - 0.35) < 0.005
    d = F.turned(S, "post", (0, 0, 0), (0, 0, 1), -0.02, 0.37, 0.15, step=0.002, angles=48)
    assert "warning" not in d and P.validate(d)


def test_the_tools_frame_and_look_at_an_object(tmp_path, monkeypatch):
    """hardsurf_frame and hardsurf_look draw with the retopo's viewer, on a folder that has no record of sculpts"""
    from PIL import Image

    from hifipushie import artretopo_steps as S
    from hifipushie import tools_hardsurf as T
    from hifipushie.artretopo_mesh import write_ply
    feet = merge(*[lathe_mesh([(0, 0), (0, 0.03), (0.3, 0.03), (0.3, 0)], origin=(x, y, 0)) for x in (-0.2, 0.2) for y in (-0.3, 0.3)])
    write_ply(tmp_path / "s.ply", feet.V, feet.F, np.full((len(feet.V), 4), 200, np.uint8)); d = str(tmp_path / "obj"); jobs = []

    def fake(op, job, gb):
        jobs.append(job)
        for v in job["views"]:
            Image.new("RGB", (job["res"], job["res"]), "white").save(f"{job['out']}_{v}.png")
    monkeypatch.setattr(S, "blender", fake)
    T.hardsurf_start(d, str(tmp_path / "s.ply")); img, txt = T.hardsurf_frame(d, up="z")
    assert "high (high.ply)" in txt and jobs[-1]["mesh"] == str(tmp_path / "obj" / "high.ply")
    img, txt = T.hardsurf_look(d, views=["front"], centre=[0, 0, 0.1], scale=0.4); assert "view width 0.4" in txt
    with pytest.raises(ValueError, match="built.ply|missing"):
        T.hardsurf_look(d, mesh="built.ply")


def test_parts_are_validated():
    with pytest.raises(ValueError):
        P.validate({"name": "x", "type": "lathe", "origin": [0, 0, 0], "axis": [0, 0, 1]})
    with pytest.raises(ValueError):
        P.validate({"name": "x", "type": "blob"})
    P.validate({"name": "lugs", "type": "radial", "origin": [0, 0, 0], "axis": [1, 0, 0], "count": 12, "r": 0.2, "size": [0.05, 0.03, 0.02]})


@pytest.mark.slow
def test_build_and_check_find_a_floating_part(tmp_path):
    from hifipushie import hardsurf_run as R
    d = tmp_path / "toy"; d.mkdir()
    m = lathe_mesh(STEP)
    from hifipushie.artretopo_mesh import write_ply
    write_ply(d / "high.ply", m.V, m.F)
    R.put_parts(str(d), [dict(type="lathe", name="post", origin=[0, 0, 0], axis=[0, 0, 1], profile=STEP),
                         dict(type="rbox", name="cap", c=[0, 0, 0.36], size=[0.1, 0.1, 0.02]),
                         dict(type="torus", name="loose", c=[0.5, 0, 0.2], axis=[0, 0, 1], R=0.05, r=0.01)])
    rep = R.build(str(d))
    assert rep["faces"]["post"] > 100 and rep["distance_to_sculpt"]["post"]["p95_mm"] < 3
    chk = R.check(str(d))
    assert chk["floating"] == [["loose"]]
