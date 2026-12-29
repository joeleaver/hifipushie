"""Dense landmarks (denselm): the landmark sets keep their old rows and stay symmetric; the face ruler's "dense"
observation reads a known identity change (needs the workspace block-in tn_T00; skipped without it)."""
import numpy as np
import pytest

from hifipushie import assets, denselm, store
from hifipushie import face_ruler_blockin, face_ruler_camera
from hifipushie import face_ruler

try:
    assets.pack("gnm")
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False
pytestmark = pytest.mark.skipif(not HAVE, reason="GNM asset pack not installed")
REF = "tn_T00"
need_ref = pytest.mark.skipif(not (store.HOME / REF / "human_refs.json").exists(), reason=f"workspace model {REF} not present")


@pytest.fixture(scope="module")
def tess():
    from hifipushie import blockin_models
    spec = store.load(REF)
    head = face_ruler_blockin.model_head(spec)
    rj = blockin_models._refs(REF)
    return spec, head, rj


@need_ref
def test_dense_obs_reads_a_known_change_and_nothing_on_the_head_itself(tess):
    spec, head, rj = tess
    cam = rj["cameras"][0]
    view = {"cam": cam, "kind": "front"}
    L = denselm.landmarks()
    assert face_ruler_camera._dense_obs(head, view, None) == []
    # the detector's reading, made up: the model's own vertices through the camera, sure everywhere
    pred0 = {"xy": np.zeros((L["n"], 2)), "sigma": np.full(L["n"], 0.5)}
    obs0 = face_ruler_camera._dense_obs(head, view, pred0)
    assert len(obs0) > 800 and {ob["type"] for ob in obs0} == {"dense"}
    Q = np.zeros((L["n"], 2))
    for ob in obs0:
        j = L["names"].index(ob["name"][:-2])
        Q[j] = ob["p"]
    obs = face_ruler_camera._dense_obs(head, view, {"xy": Q, "sigma": np.full(L["n"], 0.5)})
    assert max(abs(ob["o"]) for ob in obs) < 1e-6                                  # the head itself: nothing to read
    assert min(ob["sig"] for ob in obs) >= face_ruler.DENSE_SIG_FLOOR
    # a known identity change: the reading of the changed head, against J dc
    r = np.random.default_rng(5).standard_normal(170)
    dc = 3.0 * r / np.linalg.norm(r)
    h2 = head["rebuild"](head["c"] + dc)
    Q2 = np.zeros((L["n"], 2))
    for ob in face_ruler_camera._dense_obs(h2, view, pred0):
        Q2[L["names"].index(ob["name"][:-2])] = ob["p"]
    obs = face_ruler_camera._dense_obs(head, view, {"xy": Q2, "sigma": np.full(L["n"], 0.5)})
    o = np.array([ob["o"] for ob in obs])
    pr = np.array([ob["J"][:170] for ob in obs]) @ dc
    assert np.corrcoef(o, pr)[0, 1] > 0.9
    assert np.sqrt(np.mean((o - pr) ** 2)) < 0.45 * np.sqrt(np.mean(o ** 2))
    # an unsure landmark is left out, a less sure one counts less
    sg = np.full(L["n"], 0.5)
    sg[:50] = 1e3
    assert len(face_ruler_camera._dense_obs(head, view, {"xy": Q, "sigma": sg})) < len(obs)
    regs = {ob["region"] for ob in face_ruler_camera._dense_obs(head, {**view, "chin": {"dense_regions": ("chin", "cheeks")}}, {"xy": Q, "sigma": np.full(L["n"], 0.5)})}
    assert regs == {"chin", "cheeks"}


def test_landmark_set_v2_keeps_the_skin_and_adds_gnms_own_pieces():
    L1, L2 = denselm.landmarks(), denselm.landmarks_v2()
    ns = L1["n_skin"]
    assert L2["n_skin"] == ns and (L2["gnm_all"][:ns] == L1["gnm"]).all()          # the pilot's skin rows, unchanged and first
    assert (L2["region"][:ns] == L1["region"][:ns]).all() and (L2["lm68"] == L1["lm68"]).all()
    n = L2["n"]
    assert len(set(L2["gnm_all"].tolist())) == n and (L2["mirror"][L2["mirror"]] == np.arange(n)).all()
    T, gr, present, _ = denselm._groups()
    P = T[L2["gnm_all"]]
    assert np.abs(P[L2["mirror"]] - P * [-1, 1, 1]).max() < 0.001
    reg = L2["region"]
    assert (reg == "eyeball").sum() == 2 * (1 + denselm.LIMBUS_N)
    assert (reg == "teeth_upper").sum() >= 10 and (reg == "teeth_lower").sum() >= 10 and (reg == "tongue").sum() >= 6
    assert gr["teeth"][L2["gnm_all"][np.char.startswith(reg, "teeth")]].all() and gr["tongue"][L2["gnm_all"][reg == "tongue"]].all()
    e = L2["left_eye"]                                                              # the pupil's centre, then the iris rim round it
    assert T[L2["gnm_all"][e], 0].mean() > 0 and gr["pupils"][L2["gnm_all"][e[0]]]
    r = np.linalg.norm(P[e[1:]] - P[e[0]], axis=1)
    assert 0.004 < r.min() and r.max() < 0.007 and r.max() - r.min() < 0.0005
    assert denselm.by_count(L1["n"]) is L1 and denselm.by_count(n) is L2


def test_landmark_set_v3_keeps_v2_and_adds_the_lip_borders_seam_and_nose_base():
    L2, L3 = denselm.landmarks_v2(), denselm.landmarks_v3()
    n2, n = L2["n"], L3["n"]
    assert L3["n_v2"] == n2 and (L3["gnm_all"][:n2] == L2["gnm_all"]).all() and (L3["region"][:n2] == L2["region"]).all()
    assert (L3["mirror"][:n2] == L2["mirror"]).all() and (L3["lm68"] == L2["lm68"]).all()       # old rows, old meaning
    assert len(set(L3["gnm_all"].tolist())) == n and (L3["mirror"][L3["mirror"]] == np.arange(n)).all()
    T, gr, present, _ = denselm._groups()
    P = T[L3["gnm_all"]]
    assert np.abs(P[L3["mirror"]] - P * [-1, 1, 1]).max() < 0.001
    reg = L3["region"][n2:]
    assert set(reg) == {"lip_border_upper", "lip_border_lower", "lip_seam", "nose_base", "philtrum"}
    for r, lo in (("lip_border_upper", 12), ("lip_border_lower", 12), ("lip_seam", 24), ("nose_base", 30), ("philtrum", 8)):
        assert (reg == r).sum() >= lo, r
    new = P[n2:]
    lips = P[:n2][np.isin(L2["region"], ("lips", "mouth"))]
    for r in ("lip_border_upper", "lip_border_lower", "lip_seam"):                  # on the mouth: within its box
        q = new[reg == r]
        assert (q.min(0) > lips.min(0) - 0.008).all() and (q.max(0) < lips.max(0) + 0.008).all(), r
    ub, lb = new[reg == "lip_border_upper"], new[reg == "lip_border_lower"]
    assert ub[:, 2].mean() > lb[:, 2].mean()                                          # the upper border above the lower
    assert new[reg == "nose_base"][:, 2].mean() > ub[:, 2].mean() and np.abs(new[reg == "philtrum"][:, 0]).max() < 0.015
    assert denselm.by_count(n) is L3 and denselm.current() is L3
