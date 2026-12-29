"""The detector's chin points are left out of the joint solve's anchors when the set has a side view, kept when it has
none. Needs the GNM pack and the workspace block-in tn_T00 (skipped without them)."""
import copy

import pytest

from hifipushie import assets, face_ruler as fr, store
from hifipushie import face_ruler_camera, face_ruler_compare

try:
    assets.pack("gnm")
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False
pytestmark = pytest.mark.skipif(not HAVE, reason="GNM asset pack not installed")
REF = "tn_T00"
need_ref = pytest.mark.skipif(not (store.HOME / REF / "human_refs.json").exists(), reason=f"workspace model {REF} not present")


@need_ref
def test_chin_points_are_left_out_when_the_set_has_a_side_view():
    from hifipushie import blockin_models
    rj = blockin_models._refs(REF)
    assert any(abs(face_ruler_camera.view_yaw(c)) >= fr.SIDE_MIN for c in rj["cameras"])          # Tess's set has one (67 deg)
    head, views, notes = face_ruler_compare.reference_views(REF, lids=False, lips=False, parse=False)
    assert all(v["chin"]["chin_lm"] == "none" for v in views) and any(n.startswith("CHIN:") for n in notes)
    v = views[0]
    names = {ob["name"].split(".")[0] for ob in v["extra"](head, v) if ob["type"] == "landmark"}
    assert names and not names & {"lm7", "lm8", "lm9"}
    # asked for, they are back (a set without a side view keeps them: nothing else reads the chin there)
    head, views, notes = face_ruler_compare.reference_views(REF, lids=False, lips=False, parse=False, chin={"chin_lm": "xy"})
    v = views[0]
    names = {ob["name"] for ob in v["extra"](head, v) if ob["type"] == "landmark"}
    assert {"lm7.x", "lm8.y", "lm9.x"} <= names and not any(n.startswith("CHIN:") for n in notes)
    head, views, _ = face_ruler_compare.reference_views(REF, lids=False, lips=False, parse=False, chin={"chin_lm": "y"})
    names = {ob["name"] for ob in views[0]["extra"](head, views[0]) if ob["type"] == "landmark"}
    assert "lm8.y" in names and "lm8.x" not in names and "lm30.x" in names


@need_ref
def test_a_set_without_a_side_view_keeps_the_chin_points(monkeypatch):
    from hifipushie import blockin_models
    rj = copy.deepcopy(blockin_models._refs(REF))
    keep = [i for i, c in enumerate(rj["cameras"]) if abs(face_ruler_camera.view_yaw(c)) < fr.SIDE_MIN]
    rj["views"], rj["cameras"] = [rj["views"][i] for i in keep], [rj["cameras"][i] for i in keep]
    monkeypatch.setattr(blockin_models, "_refs", lambda name: rj)
    head, views, notes = face_ruler_compare.reference_views(REF, lids=False, lips=False, parse=False)
    assert all(v["chin"]["chin_lm"] == "xy" for v in views) and not any(n.startswith("CHIN:") for n in notes)
    names = {ob["name"] for ob in views[0]["extra"](head, views[0]) if ob["type"] == "landmark"}
    assert {"lm7.x", "lm8.y", "lm9.y"} <= names
