"""base.style.human.shoulder_drop: the collar bones turned down on the finished one mesh (shoulderdrop.py)."""
import numpy as np
import pytest

from hifipushie import humanstyle, onemesh_head, shoulderdrop

BODY = {"source": "human", "age": 40.0, "height": 1.75, "muscle": 0.5, "weight": 0.5}


def _base(**style):
    return {"body": dict(BODY), "head": {"source": "gnm", "attach": "native"}, **({"style": {"human": style}} if style else {})}


@pytest.fixture(scope="module")
def pair():
    try:
        return onemesh_head.template(_base()), onemesh_head.template(_base(shoulder_drop=18.0))
    except FileNotFoundError as e:
        pytest.skip(f"assets: {e}")


def test_the_shoulders_come_down_and_the_arms_keep_their_angle(pair):
    a, b = pair
    for s in "LR":
        d = b["J"][f"shoulder.{s}"] - a["J"][f"shoulder.{s}"]
        assert -0.065 < d[2] < -0.035 and abs(d[1]) < 1e-6
        for j in ("elbow", "wrist", "finger1_3", "thumb_3"):
            assert np.allclose(b["J"][f"{j}.{s}"] - a["J"][f"{j}.{s}"], d)
        assert np.allclose(b["bones"][f"upperarm01.{s}"][0] - a["bones"][f"upperarm01.{s}"][0], d)
        assert np.allclose(b["bones"][f"clavicle.{s}"][0], a["bones"][f"clavicle.{s}"][0])
    hand = a["P"][:, 0] > a["J"]["wrist.L"][0]
    hand[a["n_body"]:] = False
    d = b["J"]["shoulder.L"] - a["J"]["shoulder.L"]
    assert np.allclose((b["P"] - a["P"])[hand], d, atol=1e-4)  # the skin goes with its bones


def test_the_head_and_the_legs_stay_and_the_two_sides_match(pair):
    a, b = pair
    n = a["n_body"]
    assert np.array_equal(a["P"][n:], b["P"][n:])
    low = a["P"][:, 2] < 0.45 * np.ptp(a["P"][:, 2])
    low &= np.abs(a["P"][:, 0]) < 0.3
    assert np.array_equal(a["P"][low], b["P"][low])
    for j in ("head", "neck", "chest", "pelvis", "hip.L"):
        assert np.allclose(a["J"][j], b["J"][j])
    assert np.allclose(b["J"]["shoulder.L"] * [-1, 1, 1], b["J"]["shoulder.R"])


def test_the_skin_does_not_tear(pair):
    a, b = pair
    o = np.r_[0, np.cumsum(a["S"])]
    e = np.array([(a["L"][o[i] + k], a["L"][o[i] + (k + 1) % s]) for i, s in enumerate(a["S"]) for k in range(s)])
    ln = lambda P: np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1)  # noqa: E731
    r = ln(b["P"]) / ln(a["P"])
    assert 0.9 < np.percentile(r, 1) and np.percentile(r, 99) < 1.12 and r.max() < 1.6


def test_a_model_without_the_key_keeps_its_cache_key():
    plain = _base(head_size=1.0)  # (a style section of its own changes the key, whatever it holds)
    assert onemesh_head._tkey(plain) == onemesh_head._tkey(_base(shoulder_drop=0.0))
    assert onemesh_head._tkey(plain) != onemesh_head._tkey(_base(shoulder_drop=10.0))
    assert humanstyle.sliders(_base(shoulder_drop=40.0))[1] == {"shoulder_drop": (40.0, 20.0)}


def test_pinned_arm_joints_come_down_with_the_shoulders(pair):
    a, b = pair
    pins = {n: {"pos": [float(x) + 0.01 * (n != "shoulder.L") for x in a["J"][n]], "r": 0.01} for n in ("shoulder.L", "elbow.L", "finger1_0.L", "knee.L")}
    spec = {"base": _base(), "joints": pins}
    out = shoulderdrop.lower(spec, 18.0)
    d = b["J"]["shoulder.L"] - a["J"]["shoulder.L"]
    for n in pins:
        want = np.asarray(pins[n]["pos"]) + (0 if n == "knee.L" else d)
        assert np.allclose(out["joints"][n]["pos"], want, atol=1e-4)
    assert "style" not in spec["base"]  # the spec given is left alone
    back = shoulderdrop.lower(out, 0.0)
    assert np.allclose(back["joints"]["elbow.L"]["pos"], pins["elbow.L"]["pos"], atol=2e-4)
    with pytest.raises(ValueError):
        shoulderdrop.lower({"base": {"body": {"source": "makehuman"}}}, 10.0)
