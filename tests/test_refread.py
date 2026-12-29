"""The joint solve: the camera prior on the whole move; the lids read a known change (needs the workspace block-in tn_T00,
skipped without it)."""

import numpy as np
import pytest

from hifipushie import assets, face_ruler as fr, store
from hifipushie import face_ruler_blockin, face_ruler_features, face_ruler_solve

try:
    assets.pack("gnm")
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False
pytestmark = pytest.mark.skipif(not HAVE, reason="GNM asset pack not installed")
REF = "tn_T00"
need_ref = pytest.mark.skipif(not (store.HOME / REF / "human_refs.json").exists(), reason=f"workspace model {REF} not present")


def _step(seed=5, size=3.0):
    r = np.random.default_rng(seed).standard_normal(170)
    return size * r / np.linalg.norm(r)


def _agree(obs, dc, corr=0.8, share=0.6):
    o = np.array([ob["o"] for ob in obs])
    pred = np.array([ob["J"] for ob in obs]) @ dc
    assert np.corrcoef(o, pred)[0, 1] > corr
    assert np.sqrt(np.mean((o - pred) ** 2)) < share * np.sqrt(np.mean(o ** 2))


# ---- the solve's guards (synthetic observations) ------------------------------------------------------------------------


def test_camera_prior_is_on_the_whole_move():
    head = fr.gnm_head(np.zeros(170))
    cam = fr.camera("front")
    view = {"cam": cam, "kind": "front"}
    X = head["L"][30]
    p = fr._cam_points(cam, X[None])[1][0]
    ob = {"type": "landmark", "view": "front", "name": "lm30.x", "o": 0.0, "J": np.zeros(170), "sig": 5.0, "p": p.tolist(),
          "q": p.tolist(), "X": X.tolist()}
    sd = (2.0, 2.0, 5.0, 1.2)
    first = face_ruler_solve.solve([ob], head, cam_sd=sd, views=[view])
    again = face_ruler_solve.solve([ob], head, cam_sd=sd, views=[view], cam_done=[[4.0, 0.0, 0.0, 0.0]])
    assert abs(first["cam"][0]) < 0.2               # a camera at its start with nothing to read stays
    assert again["cam"][0] < -2.0                   # one that already moved 4 mm (2 sd) is drawn back, not left to walk


# ---- on a block-in model with fitted references ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def tess():
    spec = store.load(REF)
    A = face_ruler_blockin.model_head(spec)
    dc = _step()
    return A, A["rebuild"](A["c"] + dc), dc


@need_ref
def test_lid_obs_reads_a_known_lid_change(tess):
    from hifipushie import blockin_eyes as be
    from hifipushie import blockin_eyes_reader
    from hifipushie import onemesh_head
    A, B, dc = tess
    ht = onemesh_head.head_template(B["spec"]["base"])
    mg = blockin_eyes_reader.Reader(ht).margins(ht)
    rv = {"up": mg["up"], "lo": mg["lo"] + be.LO_BIAS, "outer": [mg["ring_out"][0] - be.OUT_RING, 0.0], "inner": mg["inner"]}
    obs = face_ruler_features._lid_obs(A, {}, rv)
    assert len(obs) >= 12 and all(ob["type"] == "lid" and ob["view"] == "eye frame" for ob in obs)
    _agree(obs, dc)
    same = face_ruler_features._lid_obs(B, {}, rv)                   # the head the read came from: nothing left to read
    assert np.abs([ob["o"] for ob in same]).max() < 0.05
