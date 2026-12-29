"""Loose hair (hair_loose.py: groom.loose) falls outside the head, and a stored groom carried to another head keeps its
hairline, sizes and locks. No Blender. `uv run pytest tests/test_hair_loose.py`."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))

from hifipushie import hair, hair_loose as hl  # noqa: E402
from hifipushie import hair_loose_body, hair_loose_grow
from hifipushie import hair_groom, hair_head, hair_seat


def _ball_head(step=0.01):
    """A head without a body: a 9.5 cm ball as the scalp's rays see it, and its signed distance as the collider
    (plus a slab of shoulders 17 cm under the centre)."""
    C = np.array([0.0, 0.0, 1.6])
    sc = hair_head.Scalp(C, None, {})
    sc.R = np.full((len(sc.A), len(sc.E)), 0.095)
    lo = C + np.asarray(hl.BOX[0])
    n = np.ceil((np.asarray(hl.BOX[1]) - np.asarray(hl.BOX[0])) / step).astype(int) + 1
    X = np.stack(np.meshgrid(*[lo[i] + step * np.arange(n[i]) for i in range(3)], indexing="ij"), -1)
    phi = np.minimum(np.linalg.norm(X - C, axis=-1) - 0.095, X[..., 2] - (C[2] - 0.17))
    return sc, hair_loose_body.Collider(lo, step, phi)


def _grow(loose, parting="left"):
    sc, col = _ball_head()
    g = hair_groom._merge(hair.GROOM, {"loose": loose, "parting": {"side": parting}, "seed": 2})
    line = hair_groom.hairline(sc, g)
    return sc, col, hair_loose_grow.grow(sc, g, line, np.random.default_rng(2), col)


def test_loose_hair_falls_and_stays_out():
    sc, col, locks = _grow({"length": 0.3, "spacing": 0.03})
    assert len(locks) >= 25, len(locks)
    lowest, face = [], 0
    for n, lk in locks.items():
        assert lk["space"] == "xyz" and lk["free"] == 1.0 and lk["tier"] == "loose"
        P = np.asarray(lk["pts"]) + sc.C
        L = np.linalg.norm(np.diff(P, axis=0), axis=1).sum()
        assert 0.2 < L <= 0.31, (n, L)
        assert col.at(P[1:]).min() > -0.004, (n, col.at(P[1:]).min())  # (the grid is 1 cm here)
        lowest.append(P[:, 2].min() - sc.C[2])
        az, el = hair.az_el(P[3:] - sc.C)
        fa = np.abs(((az + 180) % 360) - 180)
        face += int(((fa < 35) & (el < 0) & (el > -60)).sum())
    assert np.median(lowest) < -0.1, np.median(lowest)  # it hangs below the ears
    assert min(lowest) > -0.18, min(lowest)  # and lies on the shoulders, not through them
    assert face == 0, face


def test_groom_fits_a_smaller_head():
    """groom.fit (the head a groom was made on): on a head 0.88 x the size, metre keys scale by 0.88 (loose lengths,
    volume, hairline offsets, the swoop's depth), traced hairline heights move with the head's centre and scale about
    it, unitless keys stay; the grown hair is shorter by the same share. Without fit nothing changes."""
    sc, col = _ball_head()
    ref = hair_groom.head_ref(sc)
    small = hair_head.Scalp(sc.C + [0, 0, -0.01], None, {})
    small.R = sc.R * 0.88
    g = hair_groom._merge(hair.GROOM, {"loose": {"length": 0.05, "spacing": 0.009, "swoop": {"depth": 0.04}},
                                 "volume": {"front": 0.01, "across": 0.1},
                                 "hairline": {"temples": 0.01, "front_points": [[0, 1.69], [20, 1.68]]}, "fit": ref})
    f = hair_seat.fit_to_head(g, small)
    assert abs(f["loose"]["length"] - 0.044) < 1e-9 and abs(f["loose"]["spacing"] - 0.00792) < 1e-9
    assert abs(f["loose"]["swoop"]["depth"] - 0.0352) < 1e-9 and abs(f["volume"]["front"] - 0.0088) < 1e-9
    assert f["volume"]["across"] == 0.1 and abs(f["hairline"]["temples"] - 0.0088) < 1e-9
    z0 = sc.C[2]
    assert abs(f["hairline"]["front_points"][0][1] - (z0 - 0.01 + (1.69 - z0) * 0.88)) < 1e-9
    assert "fit" not in f and hair_seat.fit_to_head({**g, "fit": None}, small)["loose"]["length"] == 0.05


def test_carried_groom_keeps_its_hairline_on_the_head():
    """hair.carry stamps groom.fit with the source head: worn on a head whose centre sits 4.4 mm lower (Tess's
    solved head under ts_t28's groom), the traced hairline keeps its elevation, so it stays with the stored locks
    ([az, el, h] about the centre) instead of standing up the brow over them (the bare V, 2026-10-10). A groom
    already fitted keeps its own fit; the source spec isn't changed."""
    sc, _ = _ball_head()
    low = hair_head.Scalp(sc.C + [0, 0, -0.0044], sc.R.copy(), {})
    groom = {"hairline": {"front_points": [[0, 1.66], [20, 1.659], [35, 1.655]]}}
    src = {"hair": {"groom": groom, "locks": {}}}
    h = hair_seat.carry("src", src, sc=sc)
    assert h["groom"]["fit"] == {**hair_groom.head_ref(sc), "abs_r": 0.095} and "fit" not in src["hair"]["groom"]
    as_written = hair_groom.hairline(low, hair_groom._merge(hair.GROOM, groom))
    carried = hair_groom.hairline(low, hair_groom._merge(hair.GROOM, h["groom"]))
    own = hair_groom.hairline(sc, hair_groom._merge(hair.GROOM, groom))
    for a in (0, 20, 35):
        assert abs(carried[a] - own[a]) < 0.3, (a, carried[a], own[a])
        assert as_written[a] - own[a] > 2.0, (a, as_written[a], own[a])  # (the bug: the line climbs ~2.6 deg)
    fitted = {"hair": {"groom": {**groom, "fit": {"r": 0.1, "c": [0, 0, 1.7]}}}}
    # (a groom already fitted keeps its fit, and gains abs_r: the head its tie metres were grown at, see below)
    assert hair_seat.carry("src", fitted, sc=sc)["groom"]["fit"] == {"r": 0.1, "c": [0, 0, 1.7], "abs_r": 0.095}
    twice = {"hair": {"groom": {**groom, "fit": {"r": 0.1, "c": [0, 0, 1.7], "abs_r": 0.09}}}}
    assert hair_seat.carry("src", twice, sc=sc)["groom"]["fit"]["abs_r"] == 0.09


def test_carried_tie_scales_its_absolute_metres():
    """A tied style writes the dome, wisp lengths and tail sways in absolute metres (hair_flow_style.style); fit_to_head
    scaled only the older metre keys, so th_W18 on a 15 % bigger head kept its dome and wisps at the old size while
    its tail grew. Now they scale by this head over fit.abs_r (the head they were grown at), shares stay, and a groom
    on its own head (abs_r = its radius) is unchanged."""
    sc, _ = _ball_head()
    big = hair_head.Scalp(sc.C, sc.R * 1.15, {})
    tie = {"gather": {"volume": {"crown": 0.012, "side": 0.008, "rise": 0.02, "arc": 0.5, "hold": 1.0, "locks": 0.4}},
           "wisps": {"length": [0.05, 0.14], "count": 9}, "tail": {"length": 0.2, "sway": 0.004, "locks": 39}}
    g = hair_groom._merge(hair.GROOM, {"tie": tie, "fit": {**hair_groom.head_ref(sc), "abs_r": 0.095}})
    f = hair_seat.fit_to_head(g, big)
    v = f["tie"]["gather"]["volume"]
    assert abs(v["crown"] - 0.0138) < 1e-9 and abs(v["rise"] - 0.023) < 1e-9
    assert v["arc"] == 0.5 and v["hold"] == 1.0 and v["locks"] == 0.4
    assert np.allclose(f["tie"]["wisps"]["length"], [0.0575, 0.161]) and f["tie"]["wisps"]["count"] == 9
    assert abs(f["tie"]["tail"]["length"] - 0.23) < 1e-9 and abs(f["tie"]["tail"]["sway"] - 0.0046) < 1e-9
    assert f["tie"]["tail"]["locks"] == 39
    assert hair_seat.fit_to_head(g, sc) is g  # (its own head: as written)
    old = hair_groom._merge(hair.GROOM, {"tie": tie, "fit": hair_groom.head_ref(sc)})  # (no abs_r: grown before; as it was)
    assert hair_seat.fit_to_head(old, big)["tie"]["wisps"]["length"] == [0.05, 0.14]


def test_reseat_keeps_every_lock_on_a_bigger_head():
    """hair.seat_locks wears the grown locks on another head lock for lock: near the scalp a point keeps its (az, el)
    and its height x k; far off it (a hanging tail) it moves with the head, scaled about its centre; widths scale; the
    lengths of every lock grow by k (the regrow re-rolled which wisp was long)."""
    sc, _ = _ball_head()
    big = hair_head.Scalp(sc.C + [0, 0.002, -0.015], sc.R * 1.15, {})
    near = {"tier": "tie", "width": 0.01, "thickness": 0.005, "pts": [[30.0, 40.0, 0.002], [60.0, 20.0, 0.004]],
            "strands": {"wave": 0.008, "density": 1.3}}
    tail = {"tier": "tie", "space": "xyz", "width": 0.012, "thickness": 0.006, "pts": [[0.0, 0.11, -0.05], [0.0, 0.13, -0.2]]}
    out = hair_seat.seat_locks({"hair": {"locks": {"a": near, "t": tail}}}, sc, big)
    a = np.asarray(out["a"]["pts"])
    assert np.allclose(a[:, :2], [[30, 40], [60, 20]], atol=0.02) and np.allclose(a[:, 2], [0.0023, 0.0046], atol=1e-4)
    assert abs(out["a"]["width"] - 0.0115) < 1e-9 and abs(out["a"]["strands"]["wave"] - 0.0092) < 1e-9
    assert out["a"]["strands"]["density"] == 1.3
    assert np.allclose(out["t"]["pts"], (np.asarray(tail["pts"]) * 1.15).round(4), atol=1e-4)
    assert near["pts"][0] == [30.0, 40.0, 0.002]  # (the source is not changed)
