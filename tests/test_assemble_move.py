"""assemble_move: an array's copies, an instance and weathering move a blob WHOLE, whatever its shape is placed by. A sheet lies by its spine and a
sweep by its path: an array of either used to put every copy on the first one, without a word."""
import numpy as np
import pytest

from hifipushie import assemble_expand, sdf, store
from hifipushie.spec import SpecError, compile_prims, euler_matrix

LOOP = [[-0.1, 0.0], [0.1, 0.0], [0.1, 0.2], [0.0, 0.15], [-0.1, 0.2]]
SHAPES = {
    "sheet": {"shape": "sheet", "spine": [[0, -0.165, 0.12], [0, -0.195, 0.215], [0, -0.255, 0.31], [0, -0.325, 0.385]], "width_axis": [0, 1, 0],
              "stations": [{"t": 0, "half_width": 0.1, "half_thickness": 0.02, "cup": 0.02}, {"t": 1, "half_width": 0.06, "half_thickness": 0.015}], "root": 0.03, "tip": 0.03},
    "sheet, axis read off its fold": {"shape": "sheet", "at": [0.1, 0, 0], "spine": [[0, 0, 0], [0, 0.1, 0.1], [0, 0.25, 0.12]], "stations": [{"half_width": 0.08, "half_thickness": 0.01, "cup": 0.03}]},
    "sweep": {"shape": "sweep", "path": [[0.1, 0, 0], [0.2, 0.05, 0.1], [0.3, 0, 0.2]], "N": [[0, -1, 0]] * 3, "U": [[-0.7, 0, 0.7]] * 3, "profile": "band",
              "values": {"n0": -0.01, "n1": 0.02, "u0": -0.03, "u1": 0.03}},
    "outline": {"shape": "outline", "at": [0.2, 0, 0], "loops": [LOOP], "depth": 0.05, "bevel": 0.01, "grow": 0.005, "rot": [0, 20, 0]},
    "loft": {"shape": "loft", "at": [0.2, 0, 0], "sections": [{"z": 0, "half_width": 0.08, "half_depth": 0.05}, {"z": 0.2, "half_width": 0.04, "half_depth": 0.06, "offset_y": 0.02}], "top": {"z": 0.25}},
    "lids": {"shape": "lids", "at": [0.2, 0, 0], "r": 0.1, "thickness": 0.02}, "blade": {"shape": "blade", "at": [0.2, 0, 0], "size": [0.05, 0.12, 0.01], "cup": 0.01, "bend": 0.02},
    "box": {"shape": "box", "at": [0.2, 0, 0], "size": [0.05, 0.1, 0.02], "rot": [10, 0, 30]},
    "aimed": {"at": [0.2, 0, 0], "size": [0.05, 0.12, 0.02], "aim": {"point": "up out"}}}
ROT, R = [20, 120, -35], euler_matrix([20, 120, -35])


def _spec(blob, **more):
    return {"symmetry": False, "blend": 0.0, "joints": {}, "bones": {}, "blobs": {"b": blob} if blob else {}, **more}


def _fields(spec, P):
    return {p.name: sdf.field_at([p], P, clip=False) for p in compile_prims(assemble_expand.expand(spec))}


def _near(spec):
    """points all round the first piece of a spec"""
    p = compile_prims(assemble_expand.expand(spec))[0]; return np.random.default_rng(0).uniform(p.lo, p.hi, (400, 3))


@pytest.mark.parametrize("shape", SHAPES)
def test_an_arrays_copy_is_the_element_turned_and_moved(shape):
    b = SHAPES[shape]; P = _near(_spec(b)); base = _fields(_spec(b), P)["b"]; pivot = np.array([0.05, 0.1, 0.0]); off = np.array([0.3, 0, 0.1])
    s = _spec({**b, "array": {"count": 3, "rot": ROT, "pivot": pivot.tolist(), "offset": off.tolist()}}); Q = P
    for k in (1, 2):
        Rk = euler_matrix(np.multiply(ROT, k)); Q = pivot + (P - pivot) @ Rk.T + off * k
        assert np.abs(_fields(s, Q)[f"b#{k}"] - base).max() < 2e-4, k
    assert np.abs(_fields(s, P)["b"] - base).max() < 1e-9


@pytest.mark.parametrize("shape", SHAPES)
def test_an_instance_is_the_prefab_turned_scaled_and_moved(shape):
    b = SHAPES[shape]; P = _near(_spec(b)); base = _fields(_spec(b), P)["b"]; at = np.array([1.0, 0.2, 0.3])
    s = _spec(None, prefabs={"p": {"joints": {}, "bones": {}, "blobs": {"b": b}}}, instances={"i": {"use": "p", "at": at.tolist(), "rot": ROT, "scale": 2.0}})
    assert np.abs(_fields(s, at + 2.0 * P @ R.T)["i/b"] - 2.0 * base).max() < 1e-3


@pytest.mark.parametrize("shape", ["sheet", "sweep", "aimed", "box"])
def test_weather_turns_and_shifts_an_element_whole(shape):
    b = {**SHAPES[shape], "tags": ["t"]}; still = compile_prims(assemble_expand.expand(_spec(b)))[0]
    moved = compile_prims(assemble_expand.expand(_spec(b, weather=[{"tags": ["t"], "jitter": {"offset": 0.05, "rot": 25}, "seed": 3}])))[0]
    P = np.random.default_rng(0).uniform(still.lo - 0.05, still.hi + 0.05, (20000, 3)); vol = lambda p: (sdf.field_at([p], P, clip=False) < 0)
    a, c = P[vol(still)], P[vol(moved)]; assert 0.002 < np.linalg.norm(a.mean(0) - c.mean(0)) < 0.12 and len(c) > 0.7 * len(a)        # it moved, and stayed about there
    u = lambda q: np.linalg.eigh(np.cov(q.T))[1][:, 0]; assert abs(u(a) @ u(c)) < 0.999                                                 # it turned


def test_no_pivot_turns_a_sheet_about_its_own_middle_and_jitter_sizes_it():
    b = SHAPES["sheet"]; mid = np.array([0, -0.245, 0.2525])
    s = assemble_expand.expand(_spec({**b, "array": {"count": 2, "rot": [0, 0, 180]}}))["blobs"]["b#1"]; at = np.array(s["at"]) + np.array(s["spine"])
    assert np.abs(at - (mid + (np.array(b["spine"]) - mid) * [-1, -1, 1])).max() < 1e-5
    s = assemble_expand.expand(_spec({**b, "array": {"count": 2, "offset": [1, 0, 0], "jitter": {"size": 0.3}, "seed": 1}}))["blobs"]["b#1"]
    f = s["stations"][0]["half_width"] / 0.1; assert 0.02 < abs(f - 1) < 0.3 and np.ptp(np.array(s["spine"])[:, 2]) == pytest.approx(0.265 * f, abs=1e-4)


def test_a_mirrored_sweep_cannot_be_moved_and_says_so():
    with pytest.raises(SpecError, match='"mirror"'):
        assemble_expand.expand(_spec({**SHAPES["sweep"], "mirror": True, "array": {"count": 2, "offset": [0, 0, 1]}}))


def test_what_hangs_on_a_weathered_sheet_stays_by_it():
    """a blob whose "at" is the sheet goes by the sheet's "at" and "offset": turning the sheet about its middle must leave both"""
    sheet = {"shape": "sheet", "spine": [[0, 0, 1.2], [0, 0.1, 1.3], [0, 0.25, 1.32]], "width_axis": [1, 0, 0], "stations": [{"half_width": 0.08, "half_thickness": 0.01}], "tags": ["t"]}
    for jitter in ({"rot": 1}, {"size": 0.02}):
        s = _spec(sheet, weather=[{"tags": ["t"], "jitter": jitter, "seed": 1}]); s["blobs"]["stud"] = {"at": next(iter(s["blobs"])), "offset": [0, 0.1, 1.3], "size": [0.02] * 3}
        stud = next(p for p in compile_prims(assemble_expand.expand(s)) if p.name == "stud"); assert np.allclose((np.asarray(stud.lo) + stud.hi) / 2, [0, 0.1, 1.3], atol=1e-6)


@pytest.mark.parametrize("blob", [{"shape": "text", "text": "A"}, {"shape": "outline", "loops": [[[0, 0], [0.1, 0], [0.05, 0.1]]]}, {"shape": "collar", "size": [0.07, 0.08, 0.02]}])
def test_a_length_left_out_grows_with_an_instance(blob):
    P = lambda f: compile_prims(assemble_expand.expand({**_spec(blob), "blobs": {}, "prefabs": {"p": {"blobs": {"b": blob}}}, "instances": {"i": {"use": "p", "scale": f}}}))
    one, three = P(1), P(3); X = np.random.default_rng(0).uniform(one[0].lo, one[0].hi, (400, 3))
    assert np.allclose(sdf.field_at(three, 3 * X, clip=False), 3 * sdf.field_at(one, X, clip=False), atol=2e-4)


def test_a_mirrored_sweep_left_where_it_is_still_builds():
    s = _spec({"shape": "sweep", "mirror": True, "path": [[0, 0, 0], [0.2, 0.05, 0.1], [0.3, 0, 0.2]], "N": [[0, -1, 0]] * 3, "U": [[-0.7, 0, 0.7]] * 3, "profile": "band",
               "values": {"n0": -0.01, "n1": 0.02, "u0": -0.03, "u1": 0.03}})
    b = next(iter(s["blobs"].values())); assert compile_prims(assemble_expand.expand({**s, "blobs": {}, "prefabs": {"p": {"blobs": {"b": b}}}, "instances": {"i": {"use": "p"}}}))


def test_every_shape_saves_with_the_keys_it_is_documented_with():
    """outline, text and sweep blobs were refused: their keys were not in spec_keys' list"""
    for b in [*SHAPES.values(), {"shape": "text", "text": "AB", "font": "lilita-one", "height": 0.1, "depth": 0.02, "bevel": 0.002, "tracking": 0.1, "align": "left", "italic": 0.1, "arc": 0.01}]:
        store.validate(_spec(b))
