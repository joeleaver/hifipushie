"""Caves made walkable by the build (pushieworld notes 94-95, 117): a karst mouth whose floor stood over the open ground at a cliff's foot (a 0.7 m step the passage's width and
height couldn't change), a deep passage under a steep face, the mesh's floor as a character stands on it."""
import pytest
import json
import tempfile
from pathlib import Path

import numpy as np

from hifipushie import terrain_caves, terrain_mesh as tm
from hifipushie import terrain_caves_early, terrain_caves_walk
from hifipushie import terrain_model
from hifipushie import terrain_field, terrain_relief, terrain_volumes

KARST = {"world": {"kind": "coast", "base": 10}, "extent": [[0, 0], [160, 160]], "cell": 2,
         "tilt": {"down": "south", "grade": 0.4},
         "sea": {"level": 0, "shore": "cliffs", "cliffs": {"height": [10, 14]}},
         "cover": [{"type": "meadow", "in": "everywhere"}],
         "caves": {"grotto": {"kind": "karst", "width": 4, "height": 4,
                              "entrances": {"mouth": {"at": [80, 70]}},
                              "chambers": {"low": {"at": [80, 120], "depth": 14, "size": [8, 5]}},
                              "passages": [["mouth", "low"]]}}}

def _terrain(spec):
    d = Path(tempfile.mkdtemp())
    (d / "spec.json").write_text(json.dumps(spec))
    return terrain_model.load(d / "spec.json")


def test_mouth_meets_the_ground(T):
    """A hillside mouth's floor is no higher than the ground where the door ended up, and the floor leaves it on the
    passage's plain grade (the beds' wander eased in): no step where the passage leaves the open ground."""
    caves, field = terrain_caves_early.light_field(T)
    cv = caves[0]
    m = cv.nodes["mouth"]
    assert m["z"] <= float(T.height(m["xy"])) + 1e-6, (m["z"], float(T.height(m["xy"])))
    e = cv.edges[0]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(e["_xy"], axis=0), axis=1))]
    near = s < 10.0
    rise = np.abs(np.diff(e["_floor"][near])) / np.maximum(np.diff(s[near]), 1e-6)
    assert rise.max() < terrain_caves.GRADE_WALK, rise
    line = terrain_caves_walk.check(caves, field, sea=terrain_volumes._sea(T))[0]
    assert "PASSES" in line, line


def test_collision_floor():
    """The floor a character stands on, read off a mesh: the highest surface under the walk's floor + a knee, so a
    riser the mesh has (and the field doesn't) shows as a step."""
    P = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0],
                  [5, 0, 0.6], [10, 0, 0.6], [5, 10, 0.6], [10, 10, 0.6],
                  [0, 0, 3], [10, 0, 3], [0, 10, 3]], float)
    F = np.array([[0, 1, 3], [0, 3, 2], [4, 5, 7], [4, 7, 6], [8, 9, 10]])
    xy = np.array([[2.0, 5.0], [7.0, 5.0], [7.0, 5.0]])
    z = np.array([0.0, 0.1, -4.0])
    cz = terrain_caves_early.collision_floor(xy, z, P, F)
    assert np.allclose(cz[:2], [0.0, 0.6]) and np.isnan(cz[2]), cz  # (the roof at 3 m is over the knee: not a floor)


STEEP = {"world": {"kind": "coast", "base": 10}, "extent": [[0, 0], [160, 160]], "cell": 2,
         "tilt": {"down": "south", "grade": 1.3}, "cover": [{"type": "meadow", "in": "everywhere"}]}


def test_deep_cave_under_a_steep_face():
    """A passage 20 m+ under a steep hillside keeps its clearance in the export's field (pushieworld note 117: the
    face's rock relief, a column grid, was taken at full size round crown_tube 12 m under a 56 deg valley side, built
    a sheet of rock across it (width 0, a 1.3 m step) and failed the tile walk where set_terrain's walk passed).
    Deeper than the relief's reach under the ground a cave's walls take only their own passage-scaled relief: the
    rock field's walk is within 0.5 m of the plain one's (before: headroom 0.8 m and width 1.6 m less)."""
    T = _terrain(STEEP)
    xy = np.c_[np.linspace(30, 130, 67), np.full(67, 80.0)]
    g = T.sample(xy)
    w, h = 5.0, 4.0
    fl = np.full(len(xy), g.min() - 22.0 - h)
    tube = terrain_volumes.Tube("t", np.c_[xy, fl], 0.5 * w, h, fl, seed=3, rough=0.4, rough_scale=3.0, blend=0.8)
    cv = terrain_caves.Cave("t", "lava", {"a": {}, "b": {}},
                            [{"from": "a", "to": "b", "_xy": xy, "_floor": fl, "_w": w, "_h": h}], [tube], [])
    rock = terrain_relief.rock_config(T, dict(tm.DEFAULTS))
    full = terrain_field.Field(T, [tube], rock)
    assert full.relief_at(xy[:20, 0], xy[:20, 1]).mean() > 0.5  # (the face over it takes the rock's relief)
    got = {}
    for nm, F in (("plain", terrain_field.Field(T, [tube], None)), ("rock", full)):
        paths = []
        line = terrain_caves_walk.check([cv], F, paths=paths)[0]
        assert "PASSES" in line, (nm, line)
        got[nm] = (np.nanmin(np.array(paths[0]["headroom_m"], float)), np.nanmin(np.array(paths[0]["width_m"], float)))
    (h0, w0), (h1, w1) = got["plain"], got["rock"]
    assert h0 - h1 < 0.5 and w0 - w1 < 0.5, got


@pytest.fixture(scope="module")
def T0():
    return _terrain(KARST)


@pytest.fixture(scope="module")
def T(T0):
    return T0
