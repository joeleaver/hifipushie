"""lidfold: the fold's profile on a flat skin and its config."""
import numpy as np
from scipy.spatial import cKDTree

from hifipushie import lidfold
from hifipushie import sdf_shapes

MM = 0.001


def _params(n=101, G=1.0, w=0.8, O=0.6, so=1.6, Pl=0.15, h=4.0):
    x = np.linspace(-0.015, 0.015, n)
    P = np.c_[x, np.zeros(n), np.zeros(n)]
    sp = float(x[1] - x[0])
    sa = 1.5 * sp
    s = np.linspace(0, 1, n)
    e = np.clip(np.minimum(s, 1 - s) / 0.12, 0, 1)
    return {"pts": P, "nrm": np.tile([0, 0, 1.0], (n, 1)), "up": np.tile([0, 1.0, 0], (n, 1)),
            "along": np.tile([1.0, 0, 0], (n, 1)), "taper": e * e * (3 - 2 * e), "sa": sa,
            "wfull": float(np.sqrt(2 * np.pi) * sa / sp) * 0.98, "reach": 3 * MM, "G": np.full(n, G * MM),
            "sg": np.full(n, w * MM / 2.355), "O": np.full(n, O * MM), "so": np.full(n, so * MM),
            "Pl": np.full(n, Pl * MM), "ph": np.full(n, (h - 0.8) * MM), "radius": 0.02, "k": 30,
            "tree": cKDTree(P)}


def _surface(pr, t):
    """The modified plane's height (m) over (0, t): the zero of z - disp along z."""
    zs = np.linspace(-0.003, 0.003, 6001)
    P = np.c_[np.zeros(len(zs)), np.full(len(zs), t), zs]
    f = sdf_shapes.mod_fold(zs.copy(), P, pr)
    return float(zs[np.argmin(np.abs(f))])


def test_fold_profile_on_a_plane():
    pr = _params()
    groove = _surface(pr, 0.0)
    assert -1.05 * MM < groove < -0.9 * MM, groove  # the crease: ~crease_depth in
    roll = max(_surface(pr, t * MM) for t in (1.0, 1.4, 1.8))
    assert 0.45 * MM < roll < 0.65 * MM, roll  # the fold's roll out over it
    assert _surface(pr, -2.0 * MM) < 0  # the platform a little in
    assert abs(_surface(pr, -6.0 * MM)) < 1e-5 and abs(_surface(pr, 9.0 * MM)) < 0.05 * MM
    # narrow: half the depth within ~half the width either side
    half = _surface(pr, 0.4 * MM)
    assert half > 0.6 * groove  # (shallower at 0.4 mm than at the line)
    # smooth along the line (no ripple between samples) and faded at the ends
    along = [sdf_shapes.mod_fold(np.array([0.0]), np.array([[x, 0.0, 0.0]]), pr)[0] for x in np.linspace(-0.005, 0.005, 41)]
    assert np.ptp(along) < 0.01 * MM
    end = sdf_shapes.mod_fold(np.array([0.0]), np.array([[0.0149, 0.0, 0.0]]), pr)[0]
    assert abs(end) < 0.1 * MM


def test_config():
    assert lidfold.config({"base": {"head": {}}}) is None
    c = lidfold.config({"base": {"body": {"sex": 0.0}, "head": {"fold": True}}})
    assert c["crease_height"] == 4.0 and c["crease_depth"] == lidfold.DEFAULTS["crease_depth"]
    assert lidfold.config({"base": {"body": {"sex": 1.0}, "head": {"fold": {"crease_depth": 0.5}}}})["crease_height"] == 3.0
    try:
        lidfold.config({"base": {"head": {"fold": {"bogus": 1}}}})
        raise AssertionError("unknown key accepted")
    except ValueError:
        pass


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
