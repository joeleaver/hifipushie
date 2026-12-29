"""base.head.neck_lift: the head seated higher over the shoulders, the neck between longer, the head itself GNM's."""
import numpy as np
import pytest

from hifipushie import onemesh, onemesh_head, onemesh_native, onemesh_report, shoulderdrop

pytest.importorskip("scipy")
LIFT = 0.02
BODIES = {"man": dict(age=52, sex=1.0, height=1.7715), "woman": dict(age=22, sex=0.0, weight=0.15, height=1.636),
          "heavy": dict(age=40, sex=1.0, weight=0.9), "styled": dict(age=30, sex=0.0)}


def _b(kind, lift=None):
    b = {"body": {"source": "human", **BODIES[kind]}, "head": {"attach": "native"}}
    if kind == "styled":
        b["style"] = {"human": {"legs": 1.05, "shoulders": 1.05}}
    if lift is not None:
        b["head"]["neck_lift"] = lift
    return b


def _row(v):
    return int(np.searchsorted(np.flatnonzero(onemesh.asset()["m2f"] >= 0), v))


@pytest.fixture(scope="module", autouse=True)
def have():
    try:
        onemesh_head.template(_b("man"))
    except (FileNotFoundError, OSError, RuntimeError) as e:
        pytest.skip(f"no human assets: {e}")


@pytest.mark.parametrize("kind", list(BODIES))
def test_the_neck_grows_by_the_lift_and_the_head_stays(kind):
    a, b = (onemesh_head.template(_b(kind, x)) for x in (None, LIFT))
    nb = a["n_body"]
    top = lambda t: t["P"][:, 2].max()  # noqa: E731
    assert abs(np.ptp(a["P"][:, 2]) - np.ptp(b["P"][:, 2])) < 1e-3  # the stature stays: the body gives
    H0, H1 = (t["P"][nb:] - t["P"][nb:].mean(0) for t in (a, b))
    assert np.abs(H0 - H1).max() < 1e-6  # the head is the same head
    low = lambda t: top(t) - np.mean([t["J"]["shoulder.L"][2], t["P"][_row(onemesh.ACROMION)][2]])  # noqa: E731
    assert 0.8 * LIFT < low(b) - low(a) < 1.05 * LIFT  # the shoulders, joint and skin (the body is a little smaller)
    L, S = b["L"], b["S"]
    i = np.r_[0, np.cumsum(S)[:-1]][S == 4]
    Q = L[i[:, None] + np.arange(4)]
    Q = Q[(Q < nb).any(1) & (b["P"][Q][:, :, 2] > b["J"]["shoulder.L"][2] - 0.1).all(1)]
    X = b["P"][Q]
    n1, n2 = (np.cross(X[:, j] - X[:, 0], X[:, j + 1] - X[:, 0]) for j in (1, 2))
    folds = lambda n1, n2: int(((n1 * n2).sum(1) <= 0).sum())  # noqa: E731
    X0 = a["P"][Q]
    assert folds(n1, n2) <= folds(*(np.cross(X0[:, j] - X0[:, 0], X0[:, j + 1] - X0[:, 0]) for j in (1, 2)))


def _under_top(t, share):
    """How far under the top of the head the skin's top line lies, this share of the way out to the shoulder joint (m)."""
    P = t["P"]
    at = np.abs(np.abs(P[:t["n_body"], 0]) - share * t["J"]["shoulder.L"][0]) < 0.006
    return P[:, 2].max() - P[:t["n_body"]][at][:, 2].max()


def test_the_neck_base_goes_down_with_the_shoulders(monkeypatch):
    """It is laid on a STRETCHED bib: without that the slope from neck to shoulder rode up with the head."""
    a, b = (onemesh_head.template(_b("styled", x)) for x in (None, LIFT))
    keep = dict(onemesh._CACHE)
    monkeypatch.setattr(onemesh_head, "_stretched", lambda V, lift: V)
    onemesh._CACHE.clear()
    try:
        c = onemesh_head.template(_b("styled", LIFT))
    finally:
        onemesh._CACHE.clear()
        onemesh._CACHE.update(keep)
    good, rode = (_under_top(t, 0.6) - _under_top(a, 0.6) for t in (b, c))
    assert good > 0.5 * LIFT and good > rode + 0.004, (good, rode)


def test_the_lift_leaves_the_head_and_no_key_is_no_change():
    a, b = (onemesh_report.attach_report(_b("man", x)) for x in (None, LIFT))
    assert -0.002 < b["top_over_pit"] - a["top_over_pit"] < 1.05 * LIFT  # (the front hollow is the head's bib's)
    assert abs(a["head_height"] - b["head_height"]) < 1e-5
    assert np.array_equal(onemesh_head.template(_b("man"))["P"], onemesh_head.template(_b("man", 0.0))["P"])


@pytest.mark.parametrize("kind", list(BODIES))
def test_the_pit_is_read_on_the_finished_skin(kind):
    """In the corner where the neck meets the breastbone: the midline skin's deepest place under a chord across it."""
    r, t = onemesh_report.attach_report(_b(kind)), onemesh_head.template(_b(kind))
    P = t["P"]
    pit = P[:, 2].max() - r["top_over_pit"]
    X = P[(np.abs(P[:, 0]) < 0.004) & (np.abs(P[:, 2] - pit) < 0.06)]
    X = X[X[:, 1] < X[:, 1].min() + 0.075]  # the front of the neck, not the nape
    X = X[np.argsort(X[:, 2])]
    lo, hi = X[0], X[-1]
    deep = X[:, 1] - lo[1] - (X[:, 2] - lo[2]) / (hi[2] - lo[2]) * (hi[1] - lo[1])
    assert deep.max() > 0.008 and abs(X[np.argmax(deep), 2] - pit) < 0.012, (deep.max(), X[np.argmax(deep), 2] - pit)


@pytest.mark.parametrize("bad", [-0.01, onemesh.NECK_LIFT_MAX + 0.001, "auto", True, float("nan")])
def test_a_bad_lift_is_refused(bad):
    with pytest.raises(ValueError, match="neck_lift"):
        onemesh_native.neck_lift(_b("man", bad))


def test_a_stale_pinned_arm_is_put_back_on_its_body():
    base = _b("man")
    J = onemesh_head.template(base)["J"]
    up = np.array([0.0, 0.0, 0.013])
    pin = lambda n, d: {"pos": [float(x) for x in J[n] + d], "r": 0.01}  # noqa: E731
    spec = {"base": base, "joints": {"shoulder.L": pin("shoulder.L", up), "wrist.L": pin("wrist.L", up),
                                     "knee.L": pin("knee.L", 0 * up), "cuff.L": pin("wrist.L", up + [0.01, 0, 0])}}
    out = shoulderdrop.proportion(spec, neck_lift=LIFT)
    K = onemesh_head.template(out["base"])["J"]
    got = {n: np.asarray(j["pos"]) for n, j in out["joints"].items()}
    assert np.allclose(got["shoulder.L"], K["shoulder.L"], atol=1e-4) and np.allclose(got["knee.L"], K["knee.L"], atol=1e-4)
    assert np.allclose(got["cuff.L"] - got["wrist.L"], [0.01, 0, 0], atol=2e-4)


def test_a_sleeve_end_follows_an_arm_that_is_not_pinned():
    base = _b("man")
    J = onemesh_head.template(base)["J"]
    end = 0.55 * J["shoulder.L"] + 0.45 * J["elbow.L"]
    spec = {"base": base, "joints": {"tee_sleeve.L": {"pos": end.tolist()}, "ear.L": {"pos": (J["head"] + [0.07, 0, 0.05]).tolist()}}}
    out = shoulderdrop.proportion(spec, neck_lift=LIFT, shoulder_drop=12.0)
    K = onemesh_head.template(out["base"])["J"]
    for n, by in (("tee_sleeve.L", "shoulder.L"), ("ear.L", "head")):
        d = np.asarray(out["joints"][n]["pos"]) - spec["joints"][n]["pos"]
        assert np.allclose(d, K[by] - J[by], atol=2e-4), n


def test_a_head_that_is_not_native_refuses_the_lift():
    with pytest.raises(ValueError, match="native"):
        shoulderdrop.proportion({"base": {"body": {"source": "human", **BODIES["man"]}, "head": {}}}, neck_lift=LIFT)
