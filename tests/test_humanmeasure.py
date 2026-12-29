"""Macros measured on a picture (humanmeasure.py). uv run python tests/test_humanmeasure.py"""
import sys

import numpy as np

from hifipushie import humanmeasure as hx


def test_features_do_not_see_the_camera():
    """The point features are the same whatever the picture's scale, place and roll."""
    rng = np.random.default_rng(2)
    P = rng.normal(0, 40, (478, 2)) + [300, 300]
    P[468], P[473], P[152] = [270, 280], [330, 282], [301, 400]
    f0 = hx.features(P)["pts"]
    a = np.radians(17.0)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    f1 = hx.features((P - 300) @ R.T * 2.3 + [800, 150])["pts"]
    assert np.abs(f0 - f1).max() < 1e-9


if __name__ == "__main__":
    for k in sys.argv[1:] or [k for k in dict(globals()) if k.startswith("test_")]:
        globals()[k]()
        print("ok", k)
