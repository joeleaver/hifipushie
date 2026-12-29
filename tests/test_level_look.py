"""The ground's character is pointwise (tiles agree at their seams) and the turf swatch tiles."""
import pytest
from pathlib import Path

import numpy as np

from hifipushie import terrain_swatch
from hifipushie import terrain_ground_grass
from hifipushie import terrain_swatch_make
from hifipushie import terrain_model
from hifipushie import terrain_materials, terrain_tile_jobs

ROOT = Path(__file__).resolve().parents[1]


def _pebble():
    import tempfile
    d = Path(tempfile.mkdtemp())
    (d / "spec.json").write_text((ROOT / "examples" / "pebble_disc.json").read_text())
    return terrain_model.load(d / "spec.json")


def test_ground_pointwise(T):
    field, *_ = terrain_tile_jobs.build_field(T)
    M = terrain_materials.Materials(T, field)
    rng = np.random.default_rng(1)
    xy = np.c_[rng.uniform(150, 300, 3000), rng.uniform(60, 260, 3000)]
    h, _ = field.column(xy[:, 0], xy[:, 1])
    P = np.c_[xy, h]
    _, g = field.value_gradient(P, 0.125)
    N = g / np.linalg.norm(g, axis=1, keepdims=True)
    W1, C1 = M.weights(P, N)
    W2, C2 = np.concatenate([M.weights(P[:1000], N[:1000])[0], M.weights(P[1000:], N[1000:])[0]]), \
        np.concatenate([M.weights(P[:1000], N[:1000])[1], M.weights(P[1000:], N[1000:])[1]])
    assert np.array_equal(W1, W2) and np.array_equal(C1, C2)  # (a point's colour is its own: tiles agree)
    # varied ground: the grass's colour spreads (the old flat cover colour had none)
    gl = [M.layers.index(nm) for nm in ("grass", "turf") if nm in M.layers]
    grass = W1[:, gl].sum(1) > 0.75
    L = C1[grass] @ np.array([0.3, 0.59, 0.11])
    assert L.std() / L.mean() > 0.04, L.std() / L.mean()
    # no grass in the splash zone
    low = (P[:, 2] < 0.6) & (P[:, 2] > 0.1)
    if low.any():
        assert W1[low, M.layers.index("grass")].max() < 0.5


def test_grass_swatch_tiles():
    S = terrain_ground_grass.grass_swatch()
    for k in ("albedo", "height"):
        a = S[k] if S[k].ndim == 2 else S[k][..., 1]
        assert max(terrain_swatch_make.tileability(a)) <= terrain_swatch.TILE_LIMIT, k
    assert abs(S["albedo"].reshape(-1, 3).mean(0) - 1).max() < 1e-6


@pytest.fixture(scope="module")
def T():
    return _pebble()
