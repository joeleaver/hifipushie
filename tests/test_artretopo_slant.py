"""Artist retopo: an eye set aslant. Its lids' bones turn about its own leaning hinge (artretopo_extra.hinged); two that disagree are refused."""

import numpy as np
import pytest

from hifipushie import artretopo_extra as X

C, R = np.array([0.1, -0.12, 0.6]), 0.05
MIRROR = np.array([-1.0, 1, 1])


def _axis(deg):
    """the left eye's hinge, its outer corner deg higher than the inner one"""
    a = np.radians(deg); return np.array([np.cos(a), 0, np.sin(a)])


def _eyes(deg, said=True):
    e = [{"c": C.tolist(), "R": R}, {"c": (C * MIRROR).tolist(), "R": R}]
    return [{**e[0], "axis": _axis(deg).tolist()}, e[1]] if said else e


def _lids(eyes, **more):
    return X.resolve({"lids": {"upper": {}, "lower": {}, **more}}, eyes)


def test_the_bones_turn_about_the_eyes_own_hinge():
    for eyes in (_eyes(30), _eyes(30)[::-1], [_eyes(30, False)[0], {**_eyes(30)[1], "axis": (_axis(30) * -MIRROR).tolist()}]):        # said by either eye, either way along it
        j = _lids(eyes); by = {e["bone"]: np.array(e["x"]) for e in j["extra"]}
        assert np.allclose(by["LeftEyeLid"], _axis(30)) and np.allclose(by["RightEyeLid"], _axis(30) * [1, -1, -1])
        assert np.allclose(by["LeftEyeLidLow"], -_axis(30)) and np.allclose(by["RightEyeLidLow"], -_axis(30) * [1, -1, -1])
        for e in X.hinged(eyes):
            assert np.allclose(e["axis"], j["lids"]["eyes"]["Left" if e["c"][0] > 0 else "Right"]["axis"])                             # the press's is the bones'
    level = _eyes(0, False); assert X.hinged(level) == level and X.hinged(X.hinged(_eyes(30))) == X.hinged(_eyes(30))


def test_two_hinges_that_disagree_are_refused():
    tilt = lambda d: _axis(d).tolist()
    for eyes, axis, says in ((_eyes(0, False), tilt(20), "leans 20 degrees .*a level one"), (_eyes(30), [1, 0, 0], "leans 30 degrees .*the eye's own"),
                             (_eyes(30), tilt(-30), "leans 60 degrees")):
        with pytest.raises(ValueError, match=says):
            _lids(eyes, axis=axis)
    both = _eyes(30); both[1]["axis"] = tilt(30)                                     # the left eye's, copied: the right one leans the other way
    with pytest.raises(ValueError, match="no mirror images"):
        X.hinged(both)
    with pytest.raises(ValueError, match="not a hinge"):
        X.hinged([{"c": C.tolist(), "R": R, "axis": [0, 0, 1]}])
    assert _lids(_eyes(30), axis=tilt(32)) and _lids(_eyes(0, False), axis=[0.88, 0.47, 0]) and _lids([], axis=tilt(20), c=C.tolist(), R=R)      # close enough; turned, not leaning; no eye known


