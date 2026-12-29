"""The tiling rock detail (terrain_swatch): the swatch tiles, the projection is a function of position."""
import numpy as np

from hifipushie import terrain_swatch as ts
from hifipushie import terrain_swatch_detail, terrain_swatch_make


def test_swatch_tiles():
    S = terrain_swatch_make.swatch(None, size=1.0, res=128)
    for k in ("height", "normal", "albedo", "rough"):
        t = terrain_swatch_make.tileability(S[k])
        assert max(t) < ts.TILE_LIMIT, (k, t)
    assert abs(S["albedo"].reshape(-1, 3).mean(0) - 1).max() < 1e-6


class _Plane:
    """A vertical wall facing -y (x east), as a field: value = -y."""
    rock = None

    def value_gradient(self, p, h):
        return -p[:, 1], np.tile([0.0, -1.0, 0.0], (len(p), 1))


def test_projection():
    D = terrain_swatch_detail.DetailProjection(_Plane())
    P = np.array([[10.0, 0.0, 5.0], [11.0, 0.0, 7.0]])
    det = D.attrs(P)
    # facing -y: the strike (to the right as one faces the wall from the south) is +x, all side, v = z
    assert np.allclose(det[:, :2], [[1, 0], [1, 0]]) and np.allclose(det[:, 2], 1) and np.allclose(det[:, 3], P[:, 2])
    b = D.face_bins(P, np.array([[0, 1, 1]]))
    uv = D.uv(P, np.repeat(b, 2))
    assert b[0] == 0 and np.allclose(uv, [[10, -5], [11, -7]])
