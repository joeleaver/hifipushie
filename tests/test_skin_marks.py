"""skin_marks: the unique stubble / freckle maps on a head (`uv run python tests/test_skin_marks.py`; no Blender). The
hand-made head of test_skin (an ellipsoid skull + landmarks) stands in for a base body."""
import pathlib
import tempfile

import numpy as np

from hifipushie import images, skin_marks as mk, store
from hifipushie import skin_marks_beard, skin_marks_freckles, skin_marks_map
from hifipushie import skin_zones
from hifipushie.skin_features_hair import stubble_options
from hifipushie.skin_features_marks import freckle_options
from test_skin import head_spec


def _tmp(fn):
    def run():
        with tempfile.TemporaryDirectory() as d:
            home, store.HOME = store.HOME, pathlib.Path(d)
            mk._MESH.clear()
            try:
                fn()
            finally:
                store.HOME = home
    run.__name__ = fn.__name__
    return run


def _near(V, p):
    return int(np.argmin(np.linalg.norm(V - np.asarray(p, float), axis=1)))


@_tmp
def test_beard_zones_from_landmarks():
    """Where the beard grows follows the landmarks: chin and jaw yes, forehead / nose / lips no, the cheeks thinner than
    the chin, and moving the chin landmark moves the beard."""
    spec = head_spec(hair={"stubble": {"style": "short"}})
    J = skin_zones._joints(spec)
    V, N, _ = skin_marks_map.head_mesh(spec, "body", J)
    V, N = V.astype(float), N.astype(float)
    d = skin_marks_beard.beard_density(J, stubble_options({"amount": 1.0, "style": "short"}))(V, N)
    io = skin_zones.interocular(J)
    at = lambda name, off=(0, 0, 0): d[_near(V, J[name] + io * np.asarray(off))]  # noqa: E731
    assert at("lm_chin", (0, 0, 0.15)) > 0.6
    assert at("lm_jaw_5.L") > 0.4
    assert at("lm_nose_bridge") == 0 and at("lm_brow_mid.L") == 0
    assert at("lm_lid_lower.L", (0.1, 0, -0.4)) < at("lm_chin", (0, 0, 0.15))   # upper cheek < chin
    assert at("lm_lip_upper", (0, 0, -0.03)) < 0.05                              # the vermilion
    # trimmed: the cheek line is sharper than grown-out
    o_t = stubble_options({"amount": 1.0, "style": "designer"})
    o_n = stubble_options({"amount": 1.0, "style": "heavy", "trim": 0.0})
    dt, dn = skin_marks_beard.beard_density(J, o_t)(V, N), skin_marks_beard.beard_density(J, o_n)(V, N)
    mid = lambda x: np.mean((x > 0.05) & (x < 0.5 * x.max()))  # noqa: E731  share of the half-tone edge
    assert mid(dt) < mid(dn)
    # untrimmed: no edge but a taper, and a few stragglers out past it (density < 0.1 where trimmed has none)
    strag = (dn > 0) & (dn < 0.1) & (dt == 0)
    assert strag.sum() > 0.02 * (dn > 0.5).sum()


@_tmp
def test_freckles_no_repeat_and_sun():
    """Freckles are unique: two windows of the map 6 cm apart (the old swatch's period) don't match; they gather on
    the nose and cheeks, not under the chin."""
    spec = head_spec(features={"freckles": 1.0})
    J = skin_zones._joints(spec)
    o = freckle_options({"amount": 1.0})
    path, place, st = skin_marks_freckles.freckle_map(spec, "body", J, o)
    a = images.pixels(pathlib.Path(path))[..., 0]
    assert st["freckles"] > 50
    H, W = a.shape
    px = 0.00012
    s = int(0.06 / px)
    w = a[H // 2 - 150:H // 2 + 150, W // 2 - s // 2 - 150:W // 2 - s // 2 + 150]
    v = a[H // 2 - 150:H // 2 + 150, W // 2 + s // 2 - 150:W // 2 + s // 2 + 150]
    if w.std() > 0 and v.std() > 0:
        assert abs(np.corrcoef(w.ravel(), v.ravel())[0, 1]) < 0.3
    V, N, _ = skin_marks_map.head_mesh(spec, "body", J)
    d = skin_marks_freckles.freckle_density(J, {**o, "clump": 0.0})(V.astype(float), N.astype(float))
    io = skin_zones.interocular(J)
    nose = d[_near(V, J["lm_nose_bridge"] + io * np.array([0, 0, -0.3]))]
    under = d[_near(V, J["lm_chin"] + io * np.array([0, 0.5, -0.2]))]
    assert nose > 0.3 and under < 0.05, (nose, under)


if __name__ == "__main__":
    for t in (test_beard_zones_from_landmarks, test_freckles_no_repeat_and_sun):
        t()
        print("ok", t.__name__)
