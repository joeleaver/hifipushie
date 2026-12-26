"""A piece of a few centimetres or millimetres is meshed like a big one: its voxel was rounded to whole (or tenths of) millimetres, so under
half a millimetre it became 0 and the export stopped with "negative dimensions are not allowed" (sculpt_export_asset, a 5 cm part)."""
import numpy as np
import pytest

from hifipushie import scene_objects, store


@pytest.mark.parametrize("v,places,was", [(0.0078, 3, 0.008), (0.0014, 3, 0.001), (0.001, 3, 0.001), (0.00123, 4, 0.0012)])
def test_a_voxel_that_was_right_stays_as_it_was(v, places, was):
    assert scene_objects.round_voxel(v, places) == pytest.approx(was, abs=1e-12)


@pytest.mark.parametrize("v,places", [(0.0006, 3), (0.00023, 3), (0.000049, 4), (3e-6, 4)])
def test_a_finer_one_keeps_two_figures(v, places):
    assert scene_objects.round_voxel(v, places) == pytest.approx(v, rel=0.05)


@pytest.mark.parametrize("size", [0.2, 0.05, 0.003])
def test_the_scene_meshes_a_small_piece_whole(size, monkeypatch, tmp_path):
    monkeypatch.setattr(store, "HOME", tmp_path); half = np.array([0.5, 0.3, 0.5]) * size
    knob = {"joints": {}, "bones": {}, "blobs": {"k": {"at": [0, 0, 0.6 * size], "size": [0.1 * size] * 3}}}
    store.save("piece", {"symmetry": False, "blend": 0.0, "joints": {}, "bones": {}, "prefabs": {"knob": knob}, "instances": {"n": {"use": "knob", "at": [0, 0, half[2] * 2]}},
                         "blobs": {"b": {"shape": "box", "at": [0, 0, half[2]], "size": half.tolist(), "round": 0.05 * size}}})
    objs, insts, *_ = scene_objects.objects("piece", 256); assert len(insts) == 1 and len(objs) == 2
    V = np.load(next(o for o in objs if o["prefab"] is None)["mesh"])["verts"]
    assert np.abs(np.ptp(V, 0) - 2 * half).max() < 0.05 * size
