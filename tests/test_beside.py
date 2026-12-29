"""look_beside (beside.py): the model beside its reference view, the worst places and the grab that fixes each."""

import numpy as np
import pytest
from PIL import Image

from hifipushie import beside, refread, store
from hifipushie.featurerays import depth_image
from hifipushie.spec import empty_spec

K = 0.002  # metres per pixel of the made-up reference


def _figure():
    s = empty_spec()
    # (the torso stands on z = 0: a reference view's lowest row is the ground)
    s["joints"] = {"pelvis": {"pos": [0, 0, 0.2]}, "head": {"pos": [0, 0, 0.53]}, "ear.L": {"pos": [0.13, 0, 0.69]}}
    s["blobs"] = {"torso": {"at": "pelvis", "size": [0.2, 0.18, 0.2]},
                  "head": {"at": "head", "size": [0.2, 0.17, 0.16]},
                  "ear.L": {"at": "ear.L", "size": [0.045, 0.025, 0.07], "blend": 0.02}}
    return s


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """A model `fig` whose reference is its own front view, as a cut-out picture read by read_reference."""
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.save("ref", _figure(), "the reference's own shape")
    _, whole = beside._model("ref", 144)
    W, H = 320, 460
    cam = refread.ortho_camera("front", (W, H), K, W / 2, H - 20)
    hit = np.isfinite(depth_image(whole, cam))
    rgba = np.zeros((H, W, 4), np.uint8)
    rgba[hit] = (200, 150, 140, 255)
    Image.fromarray(rgba, "RGBA").save(tmp_path / "sheet.png")
    top = np.nonzero(hit.any(1))[0]
    height = (top[-1] + 1 - top[0]) * K
    store.save("fig", _figure(), "start")
    from hifipushie import server
    server.read_reference("fig", image=str(tmp_path / "sheet.png"), views=["front"], height=float(height))
    return tmp_path


def test_a_short_ear_is_the_first_place_said_once_and_the_mass_s_own_size_mends_it(home):
    s = store.load("fig")
    tall = list(s["blobs"]["ear.L"]["size"])
    s["blobs"]["ear.L"]["size"] = [0.045, 0.025, 0.045]  # the ears end 2.5 cm lower than the reference's
    store.save("fig", s, "short ears")
    before = beside.compare("fig", resolution=144)["views"]["front"]
    p = before["places"][0]
    assert p["kind"] == "short" and p["mass"] == "ear.L" and p["at"][0] > 0  # said once, for the stored side
    assert not any(q["twin"] for q in before["places"])  # the right ear's same faults are not listed again
    assert 0.015 < p["off"] < 0.035 and "grab" not in p  # where and how far: no fix handed over
    s["blobs"]["ear.L"]["size"] = tall
    store.save("fig", s, "the ear its own size again")
    after = beside.compare("fig", resolution=144)["views"]["front"]
    assert after["iou"] > before["iou"] + 0.005 and not [q for q in after["places"] if q["mass"] == "ear.L"]


def test_the_tool_gives_a_picture_a_view_and_the_text(home):
    from hifipushie import server
    out = server.look_beside("fig", save=str(home / "pics"))
    assert len(out) == 3 and "front: outline overlap" in out[-1] and "next:" in out[-1]  # (the sheet, then the strip)
    assert (home / "pics" / "beside_all.png").exists()
    im = Image.open(home / "pics" / "beside_front.png")
    assert im.width > 1.4 * im.height  # three panels of an upright figure, side by side


@pytest.fixture()
def painted(home):
    """`fig` with a concept picture of its own shape from the front right, and that picture's camera."""
    import json

    from hifipushie import matched
    _, whole = beside._model("ref", 144)
    cam = {"az": -30.0, "el": 7.0, "roll": 0.0, "f_px": 900.0, "aim": [0.0, 0.0, 0.4], "dist": 3.0, "size": [400, 480],
           "iou": 0.99, "label": "concept"}
    hit = np.isfinite(depth_image(whole, cam))
    rgba = np.zeros((480, 400, 4), np.uint8)
    rgba[hit] = (220, 150, 140, 255)
    Image.fromarray(rgba, "RGBA").save(home / "painting.png")
    cam["image"] = str(home / "painting.png")
    p = matched.cam_path("fig", "concept")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cam))
    return home


def test_studying_a_part_cuts_it_from_each_picture_large_and_gives_the_reading_order(home):
    from hifipushie import server
    out = server.study_part("fig", "the left ear", [0.13, 0, 0.69], 0.08)
    import io
    pic = Image.open(io.BytesIO(out[0].data))
    assert len(out) == 2 and max(pic.size) >= 560  # one picture (the one view), drawn large
    assert "hidden in" in out[-1] and "the front view" in out[-1]
    with pytest.raises(ValueError, match="outside every reference picture"):
        server.study_part("fig", "the ear", [5, 5, 5], 0.05)


def test_a_part_review_needs_the_painting_s_camera(home):
    from hifipushie import server
    with pytest.raises(ValueError, match="fit_concept_camera"):
        server.review_part("fig", ["ear.L"], "the ear")
