"""Matched views (matched.py) and join reports (joins.py): the camera's frame, a fitted camera
recovering a known one and handed to look, a planted stalk found.

Run: uv run python tests/test_matched.py   (or pytest)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="hp-matched-")
os.environ["HIFIPUSHIE_HOME"] = _TMP  # before hifipushie.store reads it

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from hifipushie import joins, matched, store  # noqa: E402

store.HOME = Path(_TMP)


def _figure(name: str, arm: bool = True) -> None:
    """A little figure: body, head, a snout in front and (arm=True) one arm on its left only: not mirror-symmetric."""
    blobs = {"body": {"shape": "ellipsoid", "at": [0, 0, 0.25], "size": [0.12, 0.1, 0.18], "part": "body"},
             "head": {"shape": "ellipsoid", "at": [0, -0.02, 0.5], "size": [0.1, 0.09, 0.09], "part": "body"},
             "snout": {"shape": "ellipsoid", "at": [0, -0.11, 0.49], "size": [0.04, 0.04, 0.03], "part": "body"}}
    if arm:
        blobs["arm"] = {"shape": "ellipsoid", "at": [0.16, -0.03, 0.27], "size": [0.04, 0.04, 0.11], "part": "body"}
    store.save(name, {"symmetry": False, "blend": 0.01, "joints": {}, "bones": {}, "blobs": blobs}, "test")


def _cam(**kw) -> dict:
    return {"az": -25.0, "el": 8.0, "roll": 1.0, "f_px": 1400.0, "aim": [0.0, 0.0, 0.32], "dist": 2.0,
            "size": [400, 400], **kw}


def _concept(name: str, cam: dict) -> Path:
    """The figure's silhouette from `cam`, pink on a grey sweep with a soft floor shadow: a stand-in concept."""
    from scipy import ndimage
    meta = store.build(name, 96)
    m = matched._splat(matched.project(matched._samples(Path(meta["mesh"])), cam)[0], cam["size"])
    W, H = cam["size"]
    yy, xx = np.mgrid[:H, :W]
    img = np.dstack([215 + 15 * yy / H] * 3)  # a grey gradient sweep
    sh = ndimage.gaussian_filter((((xx - W / 2 + 40) / 120.0) ** 2 + ((yy - 0.93 * H) / 14.0) ** 2 < 1).astype(float), 6)
    img -= 45 * sh[..., None]  # a soft cast shadow, on the floor beside the figure
    img[m] = (230, 150, 130)
    p = Path(_TMP) / f"{name}_concept.png"
    Image.fromarray(img.clip(0, 255).astype(np.uint8)).save(p)
    return p


def test_frame_and_look_camera_agree():
    cam = _cam()
    xy, z = matched.project(np.array([cam["aim"]]), cam)
    assert np.allclose(xy[0], [200, 200]) and abs(z[0] - 2.0) < 1e-9  # the aim is the image centre, dist away
    D, Fw, R, U = matched.axes(-25, 8, 0)
    assert D[0] < 0 and D[1] < 0, "az < 0: the camera is round toward the creature's right (-X), in front"
    assert abs(R @ U) < 1e-9 and abs(R @ Fw) < 1e-9
    lc = matched.look_camera(cam)
    assert np.allclose(lc["eye"], np.array(cam["aim"]) + 2.0 * matched.axes(-25, 8, 1)[0])
    assert abs(lc["fov"] - np.degrees(2 * np.arctan(200 / 1400))) < 1e-9
    # +X (the creature's left) shows on the picture's right from the front
    front = _cam(az=0.0, el=0.0, roll=0.0)
    assert matched.project(np.array([[0.1, 0, 0.32]]), front)[0][0, 0] > 200


def test_fit_recovers_a_known_camera():
    _figure("fig")
    true = _cam()
    img = _concept("fig", true)
    cam = matched.fit_camera("fig", str(img), dist=2.0)  # (focal length trades with distance: fix one)
    assert cam["iou"] > 0.93, cam
    assert abs(cam["az"] - true["az"]) < 4 and abs(cam["el"] - true["el"]) < 4, cam
    assert abs(cam["f_px"] / true["f_px"] - 1) < 0.08, cam
    saved = json.loads(matched.cam_path("fig", "concept").read_text())
    assert saved["image"] == str(img.resolve()) and saved["size"] == [400, 400]
    assert matched.load_camera("fig")["az"] == cam["az"]


def _eared(name: str, stalk: bool) -> None:
    """A body with an ear: laid along the body (stalk=False) or held off it on a thin neck (stalk=True)."""
    blobs = {"body": {"shape": "ellipsoid", "at": [0, 0, 0], "size": [0.15, 0.15, 0.15], "part": "body"}}
    if stalk:
        blobs["ear"] = {"shape": "ellipsoid", "at": [0, 0, 0.18], "size": [0.07, 0.02, 0.012], "part": "body"}
        blobs["neck"] = {"shape": "ellipsoid", "at": [0, 0, 0.155], "size": [0.018, 0.012, 0.02], "part": "body"}
    else:
        blobs["ear"] = {"shape": "ellipsoid", "at": [0, 0, 0.155], "size": [0.07, 0.02, 0.02], "part": "body"}
    store.save(name, {"symmetry": False, "blend": 0.004, "joints": {}, "bones": {}, "blobs": blobs}, "test")


def test_join_finds_a_planted_stalk():
    _eared("based", stalk=False)
    _eared("stalked", stalk=True)
    good = joins.measure("based", "ear")
    bad = joins.measure("stalked", "ear,neck", sections=True)
    assert good["joined"] and good["ratio"] >= joins.WARN, good
    assert bad["joined"] and bad["ratio"] < 0.6, {k: v for k, v in bad.items() if k != "image"}
    assert bad["image"].size[0] > bad["image"].size[1]  # two sections side by side
    assert "WARNING" in joins.line(bad) and "WARNING" not in joins.line(good)
    assert "no element or part" in joins.report("based", ["tail"])


def test_look_resolves_a_fitted_camera():
    from hifipushie import tools_model
    _figure("fig")
    p = matched.cam_path("fig", "concept")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_cam()))
    c = tools_model._resolve_camera("fig", {"fitted": "concept"})
    assert len(c["eye"]) == 3 and 5 <= c["fov"] <= 150 and len(c["up"]) == 3
    try:
        tools_model._resolve_camera("fig", {"fitted": "nope"})
    except ValueError as e:
        assert "fit_concept_camera" in str(e)
    else:
        raise AssertionError("an unknown fitted camera is refused")


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
