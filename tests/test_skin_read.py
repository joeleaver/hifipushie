"""skin_read / skin_folds on synthetic input (`uv run python tests/test_skin_read.py`; no Blender): the fold options, and
folds reshaping the field; the hand-made head of test_skin stands in for a base body."""
import copy
import pathlib
import tempfile

import numpy as np

from hifipushie import skin, skin_folds as sf, skin_marks as mk, store
from hifipushie import skin_folds_geometry, skin_folds_map, skin_folds_surface
from hifipushie import skin_params, skin_zones
from hifipushie import skin_read_params
from hifipushie.spec import SpecError
from test_skin import head_spec


def _tmp(fn):
    def run():
        with tempfile.TemporaryDirectory() as d:
            home, store.HOME = store.HOME, pathlib.Path(d)
            mk._MESH.clear()
            sf._SURF.clear()
            skin._LAYERS.clear()
            try:
                fn()
            finally:
                store.HOME = home
    run.__name__ = fn.__name__
    return run


def test_get_set_and_fold_options():
    sk = {"tone": {"fitzpatrick": 2}, "features": {"flush": {"amount": 0.3, "where": ["cheek"]}}}
    assert abs(skin_read_params._get(sk, "tone.melanin") - 0.14) < 1e-9 and skin_read_params._get(sk, "features.flush") == 0.3
    assert skin_read_params._get(sk, "zones.periorbital") == 0.0 and skin_read_params._get(sk, "zones.perioral_red") == 1.0 and skin_read_params._get(sk, "lips.lower.blood") == 1.0
    s2 = copy.deepcopy(sk)
    skin_read_params._set(s2, "features.flush", 0.6); skin_read_params._set(s2, "lips.lower.melanin", 1.4); skin_read_params._set(s2, "zones.nose_red", 2.0)
    assert s2["features"]["flush"] == {"amount": 0.6, "where": ["cheek"]} and s2["lips"]["lower"]["melanin"] == 1.4
    skin_read_params._unset(s2, sk, "lips.lower.melanin"); skin_read_params._unset(s2, sk, "zones.nose_red")
    assert "lips" not in s2 and "zones" not in s2
    skin_params.params({"skin": {"lips": {"lower": {"blood": 1.5}}, "zones": {"perioral_red": 0.5, "periorbital": 1.0}}})
    o = sf.options({"nasolabial": 0.8, "tear_trough": {"amount": 1.0, "L": {"shift": [1, 2, 1], "extent": [0.1, 0.8]}}, "lid_fold": 0})
    assert set(o) == {"nasolabial", "tear_trough"} and o["tear_trough"]["sides"][".L"]["extent"] == [0.1, 0.8]
    assert o["tear_trough"]["sides"][".R"]["shift"] == [] and o["nasolabial"]["width"] == sf.FOLDS["nasolabial"]["width"]
    for bad in ({"nose": 1}, {"nasolabial": {"deep": 1}}, {"nasolabial": {"roll": 5}}, {"nasolabial": {"L": {"extent": [0.8, 0.2]}}}, {"nasolabial": 3}):
        try:
            sf.options(bad)
            assert False, bad
        except SpecError:
            pass
    assert sf.sided("nasolabial") and not sf.sided("mentolabial")


@_tmp
def test_folds_are_geometry():
    """skin.folds reshape the FIELD (skinfolds): a groove and a roll where asked, nothing elsewhere, nothing at amount
    0, the build key untouched without folds, the displacement off the lid margins and clear of the eyeball."""
    from hifipushie import sdf
    from hifipushie import images_frame
    from hifipushie.spec import compile_prims, geometry
    plain = head_spec(age=30)
    assert "tissue" not in geometry(plain) and "tissue" not in geometry(head_spec(age=30, folds={"nasolabial": 0}))
    assert "tissue" not in geometry(head_spec(age=30, folds={"nasolabial": 1.0}, fold_relief="paint"))
    assert not [p for p in compile_prims(plain) if p.kind == "tissue"], "no folds: no primitive, no cost"
    spec = head_spec(age=30, folds={"nasolabial": {"amount": 1.0, "R": {"amount": 0.0}}, "tear_trough": 1.0, "lid_fold": 1.0})
    assert geometry(spec)["tissue"]["folds"].keys() == {"nasolabial", "tear_trough", "lid_fold"}
    prims = compile_prims(spec)
    tis = {p.name for p in prims if p.kind == "tissue"}
    assert tis == {"fold_nasolabial.L", "fold_tear_trough.L", "fold_tear_trough.R", "fold_lid_fold.L", "fold_lid_fold.R"}, tis
    J = skin_zones._joints(spec)
    S = skin_folds_surface.surface(spec, "body", J)
    body = [p for p in prims if p.part == "body"]
    ps = skin_folds_map.paths(spec, "body", J, sf.options(spec["skin"]["folds"]))
    def move(name, sd, u_mm):          # the skin's move along its normal (mm, + out) at u mm across the path's middle
        q = ps[(name, sd)]
        i = len(q["P"]) // 2
        X = S.seat(q["P"][i] + 0.001 * np.asarray(u_mm, float)[:, None] * q["across"][i])
        return -sdf.field_at(body, X) * 1000
    n = move("nasolabial", ".L", [-9, 0, 5, 14])
    assert abs(n[0]) < 0.05 and abs(n[3]) < 0.1, n                       # local
    assert -0.5 < n[1] < -0.25 and 0.9 < n[2] < 1.5, n                 # the groove, the cheek's pad beside it
    assert np.abs(move("nasolabial", ".R", [0, 5])).max() < 0.02        # the side that is off
    t = move("tear_trough", ".L", [0, 4.6])
    assert t[0] < -0.3 and t[1] > 0.9, t                               # the trough and the bag over it
    # the keep-out: nothing moves at the lid's margin or on the lips
    keep = skin_folds_geometry.keep_lines(J)
    assert len(keep) > 20
    assert np.abs(sdf.field_at(body, keep) - sdf.field_at(images_frame.prims_on(skin_folds_surface.without(spec), ["body"]), keep)).max() < 1e-5
    # profile: a fold with a roll is a step (steep under the roll, a long wall on the other side)
    pr = {"G": np.array([0.001]), "sg": np.array([0.001]), "O": np.array([0.001]), "Pl": np.array([0.0]), "lee": 2.2, "has_roll": True,
          "r0": 0.004, "so": 0.002, "sh": 0.002, "has_plat": False, "ph": 0.001}
    j = np.zeros(4, int)
    v = skin_folds_geometry.profile(np.array([-0.002, 0.0, 0.002, 0.004]), pr, j)
    assert v[1] == -0.001 and v[0] < skin_folds_geometry.profile(np.array([0.002]), {**pr, "has_roll": False}, j[:1])[0] and v[3] > 0.0009, v
    # the eyeball: a fold pushed in over it stops BALL outside
    c = np.array([0.0, 0.0, 0.0])
    q = np.array([[0.0, -0.0121, 0.0], [0.0, -0.014, 0.0]])
    tree = __import__("scipy.spatial", fromlist=["cKDTree"]).cKDTree(np.array([[0.0, -0.0125, 0.0], [0.001, -0.0125, 0.0]]))
    mp = {"pts": tree.data, "nrm": np.array([[0, -1.0, 0]] * 2), "up": np.array([[0, 0, 1.0]] * 2), "along": np.array([[1.0, 0, 0]] * 2),
          "taper": np.ones(2), "sa": 0.001, "wfull": 2.0, "reach": 0.004, "G": np.array([0.002] * 2), "sg": np.array([0.002] * 2), "O": np.zeros(2),
          "Pl": np.zeros(2), "lee": 1.0, "has_roll": False, "r0": 0.0, "so": 0.001, "sh": 0.001, "has_plat": False, "ph": 0.001,
          "keep": np.zeros((0, 3)), "keep_key": "none", "balls": np.array([[0, 0, 0, 0.012]]), "radius": 0.01, "k": 2, "tree": tree}
    cur = np.array([-0.0004, 0.0015])           # a lid 0.5 mm thick over a 12 mm ball: the skin at 12.5 mm
    new = skin_folds_geometry.mod_tissue(cur.copy(), q, mp)
    assert new[1] > cur[1] and new[0] <= 0.0, new       # pushed in outside, but the point 0.1 mm off the ball stays inside the skin


if __name__ == "__main__":
    for t in (test_get_set_and_fold_options, test_folds_are_geometry):
        t0 = __import__("time").time()
        t()
        print("ok", t.__name__, f"{__import__('time').time() - t0:.0f} s")
