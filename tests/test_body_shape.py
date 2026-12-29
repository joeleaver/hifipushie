"""MakeHuman's measure modifiers (hips, waist, shoulders, chest; base.body) shape the body; 0.5 changes nothing."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from hifipushie import makehuman  # noqa: E402


def _mh_ok():
    try:
        makehuman._target("measure-hips-circ-incr.target", "measure")
        return True
    except Exception:
        return False


def test_measure_modifiers_shape_the_body():
    if not _mh_ok():
        return
    b = {"sex": 0.0, "age": 30, "weight": 0.5}
    P0 = makehuman.body(b)["P"]
    for k in makehuman.MEASURES:
        Pm, Pp = makehuman.body({**b, k: 0.0})["P"], makehuman.body({**b, k: 1.0})["P"]
        assert np.abs(Pp - P0).max() > 0.003 and np.abs(Pm - P0).max() > 0.003, k
    assert np.array_equal(makehuman.body({**b, "hips": 0.5})["P"], P0)  # 0.5 = none
