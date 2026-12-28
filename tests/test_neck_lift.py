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
    grown = (top(b) - b["pit"][2]) - (top(a) - a["pit"][2])
    assert 0.8 * LIFT < grown < 1.05 * LIFT  # (the body under it is a little smaller)
    L, S = b["L"], b["S"]
    i = np.r_[0, np.cumsum(S)[:-1]][S == 4]
    Q = L[i[:, None] + np.arange(4)]
    Q = Q[(Q < nb).any(1) & (b["P"][Q][:, :, 2] > b["pit"][2] - 0.1).all(1)]
    X = b["P"][Q]
    n1, n2 = (np.cross(X[:, j] - X[:, 0], X[:, j + 1] - X[:, 0]) for j in (1, 2))
    folds = lambda n1, n2: int(((n1 * n2).sum(1) <= 0).sum())  # noqa: E731
    X0 = a["P"][Q]
    assert folds(n1, n2) <= folds(*(np.cross(X0[:, j] - X0[:, 0], X0[:, j + 1] - X0[:, 0]) for j in (1, 2)))


def test_the_skin_at_the_pit_goes_down_with_the_shoulders():
    """The neck base is laid on a STRETCHED bib: without that the skin rode up with the head."""
    def front(t):  # the midline skin's height under the crown where the chest is 15 mm in front of the pit
        P = t["P"][:t["n_body"]]
        m = P[(np.abs(P[:, 0]) < 0.012) & (P[:, 1] < t["pit"][1] + 0.03) & (P[:, 2] > t["pit"][2] - 0.1)]
        o = np.argsort(m[:, 1])
        return float(t["P"][:, 2].max() - np.interp(t["pit"][1] - 0.015, m[o, 1], m[o, 2]))
    a, b = (onemesh_head.template(_b("man", x)) for x in (None, LIFT))
    assert front(b) - front(a) > 0.6 * LIFT


def test_the_report_reads_the_lift_and_no_key_is_no_change():
    a, b = (onemesh_report.attach_report(_b("man", x)) for x in (None, LIFT))
    assert 0.8 * LIFT < b["top_over_pit"] - a["top_over_pit"] < 1.05 * LIFT
    assert abs(a["head_height"] - b["head_height"]) < 1e-5
    assert np.array_equal(onemesh_head.template(_b("man"))["P"], onemesh_head.template(_b("man", 0.0))["P"])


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
