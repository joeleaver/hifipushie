"""shoulderdrop.proportion: what a person wears moves piece by piece with the body it lies on (Tess's lanyard was bent)."""
import numpy as np
import pytest

from hifipushie import onemesh_head, shoulderdrop

pytest.importorskip("scipy")
BASE = {"body": {"source": "human", "age": 30, "sex": 1.0, "height": 1.77}, "head": {"attach": "native"}}


@pytest.fixture(scope="module")
def J():
    try:
        return onemesh_head.template(BASE)["J"]
    except (FileNotFoundError, OSError, RuntimeError) as e:
        pytest.skip(f"no human assets: {e}")


def _chain(points: dict, *hung) -> dict:
    names = list(points)
    ends = [*zip(names, names[1:]), *hung]
    return {"base": BASE, "joints": {n: {"pos": [float(x) for x in p]} for n, p in points.items()},
            "bones": {f"b{i}": {"a": a, "b": b} for i, (a, b) in enumerate(ends)}}


def _moves(spec, **kw):
    out = shoulderdrop.proportion(spec, **kw)
    return np.array([np.subtract(out["joints"][n]["pos"], j["pos"]) for n, j in spec["joints"].items()]), out


@pytest.mark.parametrize("kw", [{"shoulder_drop": 18.0}, {"neck_lift": 0.02}, {"shoulder_drop": 12.0, "neck_lift": 0.02}])
def test_a_chain_over_the_middle_goes_as_one(J, kw):
    """From the nape's middle, out past the shoulder joint, down to the breast's middle."""
    n, s = J["neck"], J["shoulder.L"]
    pts = {"cb": [0, n[1] + 0.05, n[2]], "c1.L": [0.5 * s[0], s[1], s[2] + 0.04], "c2.L": s + [0, -0.05, 0.02],
           "c3.L": [0.4 * s[0], s[1] - 0.12, s[2] - 0.1], "apex": [0, s[1] - 0.14, s[2] - 0.2]}
    d, _ = _moves(_chain(pts), **kw)
    assert np.ptp(d, axis=0).max() < 2e-4 and abs(d[0, 0]) < 1e-9
    if "neck_lift" in kw:
        assert d[0, 2] < -0.01


def test_a_piece_goes_with_the_joint_it_hangs_on(J):
    """An epaulette tied to the shoulder, its far end nearer the neck."""
    s, kw = J["shoulder.L"], {"shoulder_drop": 18.0}
    pts = {"e1.L": s + [0, 0, 0.05], "e2.L": 0.3 * s + 0.7 * J["neck"]}
    d, out = _moves(_chain(pts, ("shoulder.L", "e1.L")), **kw)
    want = onemesh_head.template(out["base"])["J"]["shoulder.L"] - s
    assert want[2] < -0.03 and np.allclose(d, want, atol=2e-4)


def test_a_strap_between_two_joints_that_part_runs_evenly(J):
    s, h, kw = J["shoulder.L"], J["hip.L"], {"shoulder_drop": 18.0}
    pts = {f"s{i}.L": s + (h - s) * i / 6 for i in range(1, 6)}
    d, out = _moves(_chain(pts, ("shoulder.L", "s1.L"), ("s5.L", "hip.L")), **kw)
    K = onemesh_head.template(out["base"])["J"]
    want = [(K["shoulder.L"] - s) * (1 - i / 6) + (K["hip.L"] - h) * i / 6 for i in range(1, 6)]
    assert np.allclose(d, want, atol=3e-4)


def test_two_pieces_are_two_and_a_pinned_middle_joint_goes_with_its_body(J):
    pts = {"chest": J["chest"], "a1.L": J["shoulder.L"] + [0, 0, 0.03], "z1.L": J["ankle.L"] + [0, -0.05, 0]}
    spec = {"base": BASE, "joints": {n: {"pos": [float(x) for x in p]} for n, p in pts.items()}}
    d, out = _moves(spec, neck_lift=0.02)
    K = onemesh_head.template(out["base"])["J"]
    for i, n in enumerate(("chest", "shoulder.L", "ankle.L")):
        assert np.allclose(d[i], K[n] - J[n], atol=2e-4), n
