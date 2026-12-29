"""A long mass from its marks (masslines.py): the mark's own middle line and its width across it, on shapes whose
answer is known. Drawn here as point clouds, the way masses._flat hands a mark over."""
from __future__ import annotations

import numpy as np
import pytest

from hifipushie import featuremap, masslines

K = 0.00167  # metres per pixel


def _cloud(fn, w=200, h=200):
    ys, xs = np.mgrid[0:h, 0:w]
    m = fn(xs * K, ys * K)
    return np.stack([xs[m] * K, ys[m] * K], 1)


A = np.array([0.08, 0.05])
T = np.array([np.sin(np.radians(35)), np.cos(np.radians(35))])  # 35 degrees off upright
N = np.array([T[1], -T[0]])


def _capsule(x, y, r=0.025, length=0.11):
    p = np.stack([x, y], -1) - A
    t = np.clip(p @ T, 0, length)
    return np.hypot(*np.moveaxis(p - t[..., None] * T, -1, 0)) < r


def _box(x, y, half=0.025, length=0.14):
    p = np.stack([x, y], -1) - A
    return (np.abs(p @ N) < half) & (p @ T > 0) & (p @ T < length)


def test_a_tube_is_as_thick_as_its_mark_and_runs_on_under_its_neighbour():
    pts = _cloud(_box)
    along = (pts - A) @ T
    streak = _cloud(lambda x, y: (np.abs(x - 0.02) < 1.6 * K) & (y > 0.05) & (y < 0.165))  # a line mark in the other view
    notes: list = []
    f = {"xz": pts, "touch_xz": pts[along > 0.14 - 3 * K], "yz": streak, "line_yz": True, "px": K}
    out = masslines.tube("arm.L", f, {"joints": 4}, notes)
    j = [out["joints"][f"arm_j{i}.L"] for i in range(4)]
    assert all(abs(q["r"] - 0.025) < 0.003 for q in j), [q["r"] for q in j]
    assert all(abs(q["pos"][1] - 0.02) < 0.003 for q in j)                    # it runs where the line does
    top, tip = A + 0.14 * T, A
    root, far = np.array(j[0]["pos"])[[0, 2]], np.array(j[-1]["pos"])[[0, 2]]
    assert 0.3 * 0.025 < np.hypot(*(root - top)) < 0.8 * 0.025                # set in: its cap pokes into the neighbour
    assert abs(np.hypot(*(far - tip)) - 0.025) < 0.006                        # the free end's cap stops at the mark's end
    b = out["bones"]["arm_b0.L"]
    assert b["up"] == [0.0, -1.0, 0.0] and all(0.85 < v <= 1.0 for v in b["flat"]), b
    assert any("runs on under" in n and "capped where its mark stops" in n for n in notes), notes
    with pytest.raises(ValueError, match="no mark in a flat view"):
        masslines.tube("arm.L", {"px": K}, {}, [])


def test_a_cut_that_parts_nothing_is_refused():
    fig = np.zeros((220, 200), bool)
    fig[10:210, 20:180] = True
    ok = featuremap._piece(fig, {"piece": [100, 40], "cuts": [[[10, 100], [190, 100]]]}, "front", {}, "x")
    assert ok[20:95].sum() > 0 and not ok[110:].any()
    with pytest.raises(ValueError, match="cut 2 .* changes nothing"):
        featuremap._piece(fig, {"piece": [100, 40], "cuts": [[[10, 100], [190, 100]], [[80, 60], [120, 60]]]}, "front", {}, "x")
