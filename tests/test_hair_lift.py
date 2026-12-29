"""hair.lift (a groom fuller or closer by region), on a synthetic sphere scalp:
uv run python tests/test_hair_lift.py (no Blender, no packs)."""
import numpy as np

from hifipushie import hair
from hifipushie import hair_head, hair_lockmesh


def _scalp():
    A = np.arange(0.0, 360.0, hair_head.Scalp.STEP)
    E = np.arange(hair_head.Scalp.EL[0], hair_head.Scalp.EL[1] + 1e-6, hair_head.Scalp.STEP)
    return hair_head.Scalp([0.0, 0.0, 1.7], np.full((len(A), len(E)), 0.09), {})


def _spec():
    side = {"pts": [[90.0, 40.0, 0.002], [95.0, 30.0, 0.004], [100.0, 20.0, 0.004]], "width": 0.04, "thickness": 0.006}
    top = {"pts": [[0.0, 70.0, 0.003], [90.0, 80.0, 0.006], [180.0, 70.0, 0.004]], "width": 0.05, "thickness": 0.006}
    return {"hair": {"locks": {"side": side, "top": top}, "groom": {"volume": {"sides": 0.006}}}}


def test_lift_by_region():
    sc = _scalp()
    spec = _spec()
    out, rep = hair_lockmesh.lift(spec, sc, {"sides": 0.01})
    s0 = np.asarray(spec["hair"]["locks"]["side"]["pts"])
    s1 = np.asarray(out["hair"]["locks"]["side"]["pts"])
    t0 = np.asarray(spec["hair"]["locks"]["top"]["pts"])
    t1 = np.asarray(out["hair"]["locks"]["top"]["pts"])
    assert np.allclose(s1[:, :2], s0[:, :2])  # only the height over the scalp moves
    assert (s1[:, 2] - s0[:, 2]).max() > 0.004 and (s1[:, 2] >= s0[:, 2]).all(), s1 - s0  # the side lock comes out
    assert np.abs(t1[:, 2] - t0[:, 2]).max() < 0.003  # the top lock hardly
    assert abs(out["hair"]["groom"]["volume"]["sides"] - 0.016) < 1e-9  # the underlayer with it
    assert rep["locks"] == 2 and spec["hair"]["locks"]["side"]["pts"][0][2] == 0.002  # the input is untouched
    try:
        hair_lockmesh.lift(spec, sc, {"temples": 0.01})
        raise AssertionError("an unknown region was accepted")
    except hair.HairError:
        pass


if __name__ == "__main__":
    test_lift_by_region()
    print("ok")
