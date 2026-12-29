"""readmix: MediaPipe's mesh as absolute reads through the learned correspondence (mpread) and the known-lens distance
prior. The model test needs the workspace block-in tn_T00 (skipped without it)."""

import numpy as np
import pytest

from hifipushie import assets, face_ruler as fr, mpread, store
from hifipushie import face_ruler_blockin, face_ruler_camera

try:
    assets.pack("gnm")
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False
REF = "tn_T00"
need_ref = pytest.mark.skipif(not HAVE or not (store.HOME / REF / "human_refs.json").exists(), reason=f"GNM pack / workspace model {REF} not present")


def test_the_stored_correspondence():
    t = mpread.table()
    pts = t["points"]
    assert t["provenance"]["samples"] > 2000 and len(pts) >= 440                 # every point but the irises
    ids = {p["mp"] for p in pts}
    assert not ids & set(range(468, 478))
    for p in pts:
        assert len(p["tri"]) == 3 and abs(sum(p["w"]) - 1) < 1e-3 and min(p["w"]) >= -1e-6
    # the features the brief names are there, and a lip point sits on GNM's lips, an alar point on its nose
    by = {p["mp"]: p for p in pts}
    assert by[61]["feature"] == by[291]["feature"] == "commissures"
    assert by[0]["feature"] == "vermilion border" and by[13]["feature"] == "lip seam"
    assert by[129]["feature"] == "alar / nostril base" and by[129]["region"] == "nose"
    assert by[33]["feature"] == "eye contour" and by[152]["feature"] == "face oval"
    # left / right: MediaPipe's 291 is the subject's LEFT mouth corner (world +X), 61 the right
    assert by[291]["x"] > 0.015 and by[61]["x"] < -0.015 and abs(by[0]["x"]) < 0.003
    # near the front the learned points are tight where it matters (synthetic scatter, per axis mm)
    for m in (61, 291, 0, 17, 13, 14, 33, 263, 133, 362):
        assert max(by[m]["bins"]["-15:15"]["sd"]) < 1.9, (m, by[m]["bins"]["-15:15"])
    assert t["neff"]["inner"]["neff"] < 40                                        # its points err together


@pytest.fixture(scope="module")
def tess():
    from hifipushie import blockin_models
    spec = store.load(REF)
    return spec, face_ruler_blockin.model_head(spec), blockin_models._refs(REF)


@need_ref
def test_mp_obs_reads_a_known_change_and_nothing_on_the_head_itself(tess):
    spec, head, rj = tess
    cam = rj["cameras"][0]
    view = {"cam": cam, "kind": "front"}
    assert mpread.obs(head, view, None) == []
    obs0 = mpread.obs(head, view, np.zeros((478, 2)))
    assert len(obs0) > 100 and {ob["type"] for ob in obs0} == {"mp"}
    feats = {ob["feature"] for ob in obs0}
    assert "face oval" not in feats and "alar / nostril base" not in feats and {"vermilion border", "commissures", "eye contour"} <= feats
    # the detector's reading made up as the model's own surface points (+ each point's learned bias): nothing to read
    yaw = mpread.cam_yaw(cam)
    by = {p["mp"]: p for p in mpread.table()["points"]}

    def reading(h):
        P = np.zeros((478, 2))
        for ob in mpread.obs(h, view, np.zeros((478, 2))):
            if ob["name"].endswith(".x"):
                P[ob["mp"]] = np.asarray(ob["p"]) + (mpread.bias(by[ob["mp"]], yaw)[0] / ob["mm1"] if mpread.BIAS else 0.0)
        return P
    obs = mpread.obs(head, view, reading(head))
    assert max(abs(ob["o"]) for ob in obs) < 1e-6
    # a known identity change: the reading of the changed head against J dc
    r = np.random.default_rng(5).standard_normal(170)
    dc = 3.0 * r / np.linalg.norm(r)
    obs = mpread.obs(head, view, reading(head["rebuild"](head["c"] + dc)))
    o = np.array([ob["o"] for ob in obs])
    pr = np.array([ob["J"][:170] for ob in obs]) @ dc
    assert np.corrcoef(o, pr)[0, 1] > 0.9
    assert np.sqrt(np.mean((o - pr) ** 2)) < 0.45 * np.sqrt(np.mean(o ** 2))
    # the effective N: many correlated points count as NEFF reads
    s1 = min(ob["sig"] for ob in mpread.obs(head, view, reading(head), neff=0))
    s2 = min(ob["sig"] for ob in mpread.obs(head, view, reading(head), neff=10))
    assert s2 > 1.5 * s1
    # a profile is not read
    side = next((c for c in rj["cameras"] if c and abs(face_ruler_camera.view_yaw(c)) > 60), None)
    if side is not None:
        assert mpread.obs(head, {"cam": side, "kind": "profile"}, np.zeros((478, 2))) == []


def test_known_lens(tmp_path):
    from PIL import Image
    p = tmp_path / "a.png"
    Image.new("RGB", (40, 60)).save(p)
    assert face_ruler_camera.lens_known({"image": str(p)}) is None
    assert face_ruler_camera.lens_known({"image": str(p), "lens_mm": 24}) == 24.0
    ex = Image.Exif()
    ex.get_ifd(0x8769)[41989] = 26
    Image.new("RGB", (40, 60)).save(tmp_path / "b.jpg", exif=ex)
    assert face_ruler_camera.lens_known({"image": str(tmp_path / "b.jpg")}) == 26.0
    assert fr.PHOTO_CAM_DIST_LENS <= 10.0 < fr.PHOTO_CAM_DIST_DENSE


def test_one_lens_convention_and_a_crop_frame():
    from hifipushie import humanfit_map as hm
    # a 3:4 portrait whose focal length is that of a 50 mm lens on the DIAGONAL: the reply says 50, not 69
    w, h = 1200, 1600
    f = 50.0 / 43.27 * float(np.hypot(w, h))
    cam = {"f": f, "size": [w, h]}
    assert abs(face_ruler_camera.lens_mm(cam) - 50.0) < 1e-6
    assert abs(hm.lens_prior({"size": [w, h], "lens_mm": 50.0})[0] - f) < 1e-6          # stated and replied in one convention
    # a head cropped out of a 6000 x 4000 frame taken through an 85 mm lens: the same focal length in pixels as the frame's
    ff = 85.0 / 43.27 * float(np.hypot(6000, 4000))
    got = hm.lens_prior({"size": [w, h], "lens_mm": 85.0, "frame": [6000, 4000]})[0]
    assert abs(got - ff) < 1e-6 and got > 3 * hm.lens_prior({"size": [w, h], "lens_mm": 85.0})[0]
    assert abs(face_ruler_camera.lens_mm({"f": ff, "size": [w, h]}, frame=[6000, 4000]) - 85.0) < 1e-6
    assert fr.LM_NOSE_WIDE == 0.0                                            # off: failed on held-out subjects
