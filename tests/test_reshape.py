"""fuse and grab (reshape.py): two masses worked into one, and clay moved where it stands."""
import copy

import numpy as np
import pytest

from hifipushie import reshape, store
from hifipushie.sdf import field_at
from hifipushie.spec import SpecError, compile_prims, empty_spec


def _figure():
    """A ball of a head on a ball of a body, an ear each side, an arm that is a bone (so bone + blob orders mix)."""
    s = empty_spec()
    s["joints"] = {"pelvis": {"pos": [0, 0, 0.25]}, "head": {"pos": [0, 0, 0.6]}, "ear.L": {"pos": [0.13, 0, 0.74]},
                   "shoulder.L": {"pos": [0.17, 0, 0.42]}, "wrist.L": {"pos": [0.3, 0, 0.3]}}
    s["bones"] = {"arm.L": {"a": "shoulder.L", "b": "wrist.L", "r_a": 0.04, "r_b": 0.035}}
    s["blobs"] = {"torso": {"at": "pelvis", "size": [0.2, 0.18, 0.2]},
                  "head": {"at": "head", "size": [0.2, 0.17, 0.16]},
                  "ear.L": {"at": "ear.L", "size": [0.045, 0.025, 0.06], "blend": 0.02}}
    return s


def _top(prims, x, y=0.0, z0=0.4, z1=1.0):
    """The highest z at (x, y) where there is clay."""
    z = np.linspace(z0, z1, 1201)
    f = field_at(prims, np.stack([np.full_like(z, x), np.full_like(z, y), z], 1), clip=False)
    return float(z[np.nonzero(f < 0)[0].max()])


def _edge(prims, z, y=0.0):
    """The furthest x at height z where there is clay."""
    x = np.linspace(0.0, 0.6, 1201)
    f = field_at(prims, np.stack([x, np.full_like(x, y), np.full_like(x, z)], 1), clip=False)
    return float(x[np.nonzero(f < 0)[0].max()])


def test_a_fuse_fills_the_waist_and_more_fill_fills_more():
    prims = compile_prims(_figure())
    w = [reshape.waist(prims, "head", "torso", k)["width"] for k in (0.0, 0.05, 0.1, 0.2)]
    assert w == sorted(w) and w[-1] - w[0] > 0.05


def test_a_grab_moves_the_clay_it_holds_to_where_it_is_put():
    s = _figure()
    before = _top(compile_prims(copy.deepcopy(s)), 0.13)
    s["grabs"] = {"tip": {"of": ["ear.L"], "view": "front", "at": [0.13, before], "to": [0.13, before + 0.03],
                          "radius": 0.07}}
    prims = compile_prims(s)
    assert abs(_top(prims, 0.13) - (before + 0.03)) < 0.003
    assert abs(_top(prims, -0.13) - (before + 0.03)) < 0.003  # the right ear too
    assert abs(_top(prims, 0.0) - _top(compile_prims(_figure()), 0.0)) < 1e-3  # the head, not named, has not moved


def test_a_grab_off_the_centre_line_of_a_centre_mass_is_made_on_both_sides():
    s = _figure()
    z = 0.6
    e0 = _edge(compile_prims(copy.deepcopy(s)), z)
    s["grabs"] = {"cheek": {"of": ["head"], "view": "front", "at": [e0, z], "to": [e0 + 0.02, z], "radius": 0.08}}
    prims = compile_prims(s)
    x = np.linspace(-0.6, 0.6, 2401)
    inside = field_at(prims, np.stack([x, np.zeros_like(x), np.full_like(x, z)], 1), clip=False) < 0
    assert abs(x[inside].max() - (e0 + 0.02)) < 0.003 and abs(x[inside].min() + (e0 + 0.02)) < 0.003


def test_a_grab_that_would_fold_the_clay_is_refused_with_the_radius_it_needs():
    s = _figure()
    s["grabs"] = {"far": {"of": ["head"], "view": "front", "at": [0, 0.76], "to": [0, 0.86], "radius": 0.08}}
    with pytest.raises(SpecError, match="radius of 20.0 cm"):
        compile_prims(s)


def test_the_tools_save_a_version_and_say_what_they_did(tmp_path, monkeypatch):
    from hifipushie import server
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setattr(server.tools_reshape if hasattr(server, "tools_reshape") else __import__(
        "hifipushie.tools_reshape", fromlist=["x"]), "_with_look", lambda name, views, text: text)
    store.save("fig", _figure(), "start")
    out = server.fuse("fig", "head", "torso", width=0.30)
    import re
    assert "worked into one mass" in out and "before:" in out
    assert abs(float(re.search(r"them: (\d+\.\d) cm across", out).group(1)) - 30.0) < 0.4
    assert store.load("fig")["blobs"]["head"]["fuse"] == "head+torso"
    out = server.grab("fig", ["ear.L"], "front", [0.13, 0.8], [0.135, 0.81], 0.06, label="tip")
    assert "grab 'tip'" in out and store.load("fig")["grabs"]["tip"]["radius"] == 0.06
    out = server.grab("fig", [], "front", [0, 0], [0, 0], 0.1, label="tip", remove=True)
    assert "taken off" in out and "grabs" not in store.load("fig")
    out = server.fuse("fig", "head", "torso", fill=0)
    assert "parted" in out and "fuse" not in store.load("fig")["blobs"]["head"]
    with pytest.raises(ValueError, match="no mass called 'neck'"):
        server.fuse("fig", "head", "neck", fill=0.1)


def test_each_mass_in_a_fuse_keeps_its_own_fill():
    s = _figure()
    s["joints"]["jaw"] = {"pos": [0, -0.12, 0.5]}
    for n in ("head", "torso"):
        s["blobs"][n].update(fuse="h", fill=0.2)
    two = compile_prims(copy.deepcopy(s))
    s["blobs"]["jaw"] = {"at": "jaw", "size": [0.08, 0.05, 0.04], "fuse": "h", "fill": 0.03}
    three = {p.name: p for p in compile_prims(s)}
    assert (three["head"].join, three["jaw"].join) == (0.2, 0.03)
    names = list(three)
    assert names.index("jaw") > max(names.index("head"), names.index("torso"))  # the widest joins first
    z = reshape.waist(compile_prims(_figure()), "head", "torso", 0.2)["z"]
    x = np.linspace(0.0, 0.5, 1001)
    back = lambda prims: float(x[np.nonzero(field_at(prims, np.stack([np.zeros_like(x), x, np.full_like(x, z)], 1),
                                                     clip=False) < 0)[0].max()])  # noqa: E731
    assert abs(back(list(three.values())) - back(two)) < 0.002  # the jaw's small fill left the neck as it was


def test_a_grab_on_a_fused_mass_moves_nothing_far_from_it():
    s = _figure()
    for n in ("head", "torso"):
        s["blobs"][n].update(fuse="h", fill=0.25)
    before = compile_prims(copy.deepcopy(s))
    s["grabs"] = {"chin": {"of": ["head"], "view": "side", "at": [-0.15, 0.45], "to": [-0.18, 0.44], "radius": 0.07}}
    after = compile_prims(s)
    y = np.linspace(0.0, 0.5, 2001)
    for z in (0.3, 0.37, 0.45, 0.6):  # the back of the figure, 30 cm from the grab (it swelled 4 cm before)
        f0, f1 = (field_at(p, np.stack([np.zeros_like(y), y, np.full_like(y, z)], 1), clip=False) for p in (before, after))
        assert abs(y[np.nonzero(f0 < 0)[0].max()] - y[np.nonzero(f1 < 0)[0].max()]) < 0.002


def _fused_with(grab):
    s = _figure()
    for n in ("head", "torso"):
        s["blobs"][n].update(fuse="h", fill=0.25)
    before = compile_prims(copy.deepcopy(s))
    s["grabs"] = {"g": grab}
    return before, compile_prims(s)


def test_a_grabbed_model_is_meshed_whole():
    # the grabbed field is steeper than a distance: the mesher's band has to allow for it, or blocks go missing
    from hifipushie import sdf
    _, prims = _fused_with({"of": ["head"], "view": "side", "at": [-0.15, 0.6], "to": [-0.2, 0.6], "radius": 0.105})
    g = sdf.evaluate(prims, resolution=72)
    lo, voxel, shape = sdf.frame(prims, 72)
    pts = lo + voxel * np.stack(np.meshgrid(*[np.arange(n) for n in shape], indexing="ij"), -1).reshape(-1, 3)
    exact = field_at(prims, pts, clip=False).reshape(shape)
    sure = np.abs(exact) > 1e-6  # (a voxel exactly on the surface rounds either way)
    assert np.array_equal((g.field < 0)[sure], (exact < 0)[sure])


def _low(prims, x, y=0.0):
    """The lowest z at (x, y) where there is clay."""
    z = np.linspace(-0.1, 0.4, 2001)
    f = field_at(prims, np.stack([np.full_like(z, x), np.full_like(z, y), z], 1), clip=False)
    return float(z[np.nonzero(f < 0)[0].min()])


@pytest.fixture()
def fig(tmp_path, monkeypatch):
    from hifipushie import tools_reshape
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setattr(tools_reshape, "_with_look", lambda name, views, text: text)
    s = _figure()
    del s["blobs"]["ear.L"]
    store.save("fig", s, "start")
    from hifipushie import study
    study.save_reading("fig", "the ears", [0.11, 0.0, 0.8], 0.15, READING)
    return "fig"


READING = "\n".join(f"{k}. " + "what this step of the reading says, in enough words to count as a step." for k in range(1, 6))


def test_trim_and_carve_tools_cut_and_put_back(fig):
    from hifipushie import server
    out = server.trim(fig, of="all", view="side", a=[-0.14, 0.4], b=[-0.14, 0.8], off="front", label="face")
    assert "trim 'face'" in out and "next:" in out
    y = np.linspace(-0.4, 0.0, 801)
    front = lambda: y[np.nonzero(field_at(compile_prims(store.load(fig)),  # noqa: E731
                                          np.stack([np.zeros_like(y), y, np.full_like(y, 0.6)], 1), clip=False) < 0)[0].min()]
    assert abs(front() + 0.14) < 0.003
    server.trim(fig, of="all", view="side", a=[0, 0], b=[0, 1], off="front", label="face", remove=True)
    assert front() < -0.165 and "trims" not in store.load(fig)
    s = store.load(fig)
    s["joints"]["mouth"] = {"pos": [0, -0.16, 0.56]}
    s["blobs"]["mouth"] = {"at": "mouth", "size": [0.06, 0.05, 0.03]}
    store.save(fig, s, "a mouth-shaped mass")
    at = np.array([[0.0, -0.15, 0.56]])
    assert field_at(compile_prims(store.load(fig)), at, clip=False)[0] < 0
    out = server.carve(fig, "mouth", of=["head"])
    assert "taken out of head" in out and field_at(compile_prims(store.load(fig)), at, clip=False)[0] > 0
    server.carve(fig, "mouth", of=[], back=True)
    assert field_at(compile_prims(store.load(fig)), at, clip=False)[0] < 0
    with pytest.raises(ValueError, match="not a cutter"):
        server.carve(fig, "mouth", of=[], back=True)


def test_a_fuse_does_not_make_its_neighbours_reach_far():
    # (the fill counted for every neighbour: an ear beside a fused head and body was evaluated over the whole figure)
    s = _figure()
    for n in ("head", "torso"):
        s["blobs"][n].update(fuse="h", fill=0.25)
    prims = {p.name: p for p in compile_prims(s)}
    assert float(np.max(prims["ear.L"].reach)) < 0.12 and float(np.max(prims["head"].reach)) > 0.25


def _inside(prims, pts):
    return field_at(prims, np.asarray(pts, float), clip=False) < 0


def test_a_flap_never_replaces_a_mass_that_is_there(fig):
    from hifipushie import server
    with pytest.raises(ValueError, match="name of the NEW flap"):
        server.flap(fig, "head", base=[0.11, 0.0, 0.73], length=0.1, width=0.08)
    assert store.load(fig)["blobs"]["head"].get("shape") is None
    server.flap(fig, "ear.L", base=[0.11, 0.0, 0.73], length=0.1, width=0.08)
    server.flap(fig, "ear.L", base=[0.11, 0.0, 0.73], length=0.12, width=0.08)  # (its own name again: replaced)


def test_bend_carries_a_mass_along_a_path_keeping_its_thickness_and_comes_off(fig):
    from hifipushie import server
    s = store.load(fig)
    s["joints"].update({"t0": {"pos": [0.0, 0.2, 0.3]}, "t1": {"pos": [0.0, 0.5, 0.3]}})
    s["bones"]["tail"] = {"a": "t0", "b": "t1", "r_a": 0.03, "r_b": 0.03}
    store.save(fig, s, "a straight tail")
    with pytest.raises(ValueError, match="no mass called"):
        server.bend(fig, ["nose"], [[0, 0.3, 0.3], [0, 0.4, 0.3]])
    path = [[0.0, 0.3, 0.3], [0.0, 0.38, 0.32], [0.0, 0.42, 0.4]]
    out = server.bend(fig, ["tail"], path, label="curl")
    assert "bend 'curl' carries tail" in out
    prims = compile_prims(store.load(fig))
    assert _inside(prims, [[0.0, 0.25, 0.3]])[0]  # before the start: where it was
    assert not _inside(prims, [[0.0, 0.48, 0.3]])[0]  # the straight end has gone up
    assert _inside(prims, [[0.0, 0.42, 0.4]])[0]  # along the path
    for d in (0.025, -0.025):  # its thickness is kept across the path
        assert _inside(prims, [[d, 0.42, 0.4]])[0]
    server.bend(fig, [], [], label="curl", remove=True)
    assert "bends" not in store.load(fig)


def test_a_lobe_bent_past_square_is_whole_below_where_the_bend_starts(fig):
    """e18: clay before the bend's start plane was left unbent, so a lobe bent 140 degrees, hanging back below that
    plane, was sliced flat there."""
    from hifipushie import server
    out = server.flap(fig, "ear.L", base=[0.11, 0.0, 0.73], length=0.2, width=0.12, thickness=0.05, fold=150,
                      fold_at=0.25, round=0.03)
    end = np.array(out.split("its end is at ")[1].split("]")[0].strip("[").split(","), float)
    s = store.load(fig)
    start = np.array(s["bends"]["flap:ear.L"]["path"][0])
    assert end[2] < start[2]  # the end hangs below where the bend starts
    toward = np.array(s["bends"]["flap:ear.L"]["path"][-1]) - end
    assert _inside(compile_prims(s), [end + 0.01 * toward / np.linalg.norm(toward)])[0]


def test_flap_builds_only_where_the_part_has_been_read(fig, tmp_path):
    from hifipushie import server, study
    (tmp_path / "fig" / "studies.json").unlink()
    with pytest.raises(ValueError, match="read the part before you build it"):
        server.flap(fig, "ear.L", base=[0.11, 0.0, 0.73], length=0.12, width=0.1)
    with pytest.raises(ValueError, match="write the 5 steps out"):
        study.save_reading(fig, "the left ear", [0.11, 0.0, 0.76], 0.08, "it is an ear, folded over")
    with pytest.raises(ValueError, match="step 3 says almost nothing"):
        study.save_reading(fig, "the left ear", [0.11, 0.0, 0.76], 0.08, READING.replace(READING.split("\n")[2], "3. ok"))
    study.save_reading(fig, "the left ear", [-0.11, 0.0, 0.76], 0.08, READING)  # read on the right: the left counts too
    server.flap(fig, "ear.L", base=[0.11, 0.0, 0.73], length=0.12, width=0.1)
