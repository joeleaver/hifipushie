"""Tied hair (hair_tied.py: groom.tie): the front curtain sweeps down and out before it turns back, and the parting's
spelling. No Blender. `uv run pytest tests/test_hair_tied.py`."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from test_hair_loose import _ball_head  # noqa: E402

from hifipushie import hair, hair_tied as ht  # noqa: E402
from hifipushie import hair_groom


def _tie(**extra):
    sc, _ = _ball_head()
    tie = {"at": [176, 25], "escape": 0, **extra}
    g = hair_groom._merge(hair.GROOM, {"tie": tie, "parting": {"side": "centre"}, "seed": 2})
    line = hair_groom.hairline(sc, g)
    return ht.grow(sc, g, line, np.random.default_rng(2))


def _el(lk):
    return np.array([p[1] for p in lk["pts"]], float)


def _az(lk):
    return np.array([((p[0] + 180) % 360) - 180 for p in lk["pts"]], float)


def test_curtain_sweeps_down_and_out_then_back():
    plain, cur = _tie(), _tie(curtain={"span": 60, "to": 88, "over": 10})
    front = [k for k in cur if k.startswith("tg0_") and abs(_az(cur[k])[0]) < 25]
    assert front, sorted(cur)[:10]
    for k in front:
        a, e = _az(cur[k]), _el(cur[k])
        assert e.min() < min(e[0], e[-1]) - 5 and e.min() < 20, (k, e)  # under its root and the tie: over the ear
        assert np.abs(a).max() > 70, (k, a)  # out to the side first, not over the crown
        assert e.min() < _el(plain[k]).min() - 5, k  # the plain groom runs straight back
    behind = [k for k in cur if k.startswith("tg0_") and abs(_az(cur[k])[0]) > 70]
    for k in behind:
        assert np.allclose(cur[k]["pts"], plain[k]["pts"]), k
    try:
        ht.params({"curtain": {"swing": 20}})
        raise AssertionError("unknown curtain key accepted")
    except ValueError as e:
        assert "curtain" in str(e)


def test_part_spelling():
    assert hair._part_side("center") == hair._part_side("centre") == 0.0
    try:
        hair._part_side("middle")
        raise AssertionError("bad side accepted")
    except ValueError as e:
        assert "centre" in str(e)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


