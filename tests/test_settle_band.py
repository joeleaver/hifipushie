"""settle_band: two quick checks only. Cuffs aren't accepted yet: the picture is their test, detail comes after (C557)."""
import types

import numpy as np
from hifipushie import pattern_gate_start as pg, settle_band as sb

GAP = 0.0035
AXIS = np.array([0.6, 0.0, -0.8])     # the limb hangs out to the side, as an arm does; the band is sewn at its upper edge


def _grid(nu, nv):
    q = np.arange(nu * nv).reshape(nv, nu)
    a, b, c, d = q[:-1, :-1].ravel(), q[:-1, 1:].ravel(), q[1:, 1:].ravel(), q[1:, :-1].ravel()
    return np.r_[np.c_[a, b, c], np.c_[a, c, d]]


def _frame():
    x = np.array([0.0, 1.0, 0.0])
    return x, np.cross(AXIS, x)


def _limb(r0=0.025, taper=0.0, n=64):
    """An oval limb along AXIS, r0 its mean radius at the band's sewn edge, `taper` lost per metre."""
    x, y = _frame()
    h, f = np.linspace(-0.3, 0.3, 61), np.arange(n) * 2 * np.pi / n
    r = r0 - taper * h
    V = np.concatenate([k * a + r[i] * (1.12 * np.cos(f)[:, None] * x + 0.88 * np.sin(f)[:, None] * y)
                        for i, (k, a) in enumerate(zip(h, np.tile(AXIS, (61, 1))))])
    q = np.arange(61 * n).reshape(61, n)
    a, b, c, d = q[:-1].ravel(), np.roll(q, -1, 1)[:-1].ravel(), np.roll(q, -1, 1)[1:].ravel(), q[1:].ravel()
    T = np.r_[np.c_[a, b, c], np.c_[a, c, d]]
    if np.einsum("ij,ij->i", V[T[:, 0]], np.cross(V[T[:, 1]], V[T[:, 2]])).sum() < 0:
        T = T[:, ::-1]
    return types.SimpleNamespace(V=V, T=T)


def _case(long=0.21, lap=0.02, tall=0.05, radius=None, zipped=False):
    """A strip (straight, or cut on a curve of `radius`) and the sleeve sewn to its upper edge, both as a poor fit leaves
    them: the band rippled and stretched round the limb."""
    nu, nv, ns = 22, 6, 16
    s, t = np.meshgrid(np.linspace(-long / 2, long / 2, nu), np.linspace(0, tall, nv))
    s, t = s.ravel(), t.ravel()
    uv = np.c_[s, t] if radius is None else np.c_[(radius - t) * np.sin(s / radius), radius - (radius - t) * np.cos(s / radius)]
    u, w = np.meshgrid(np.linspace(0, long - lap, nu), np.linspace(0, 0.16, ns))
    uv2 = np.c_[u.ravel(), -w.ravel()]
    x, y = _frame()

    def wrap(f, h, r):
        return h[:, None] * AXIS + r[:, None] * (np.cos(f)[:, None] * x + np.sin(f)[:, None] * y)
    f = s / long * 1.96 * np.pi
    band = wrap(f, t, 0.036 + 0.004 * np.sin(9 * f) * np.cos(80 * t))
    f2 = (u.ravel() / (long - lap) - 0.5) * 1.96 * np.pi
    cloth = wrap(f2, -w.ravel(), 0.036 - 0.004 * f2 / (2 * np.pi))      # (its slit's edges one outside the other, as the band laps)
    n = nu * nv
    F = np.r_[_grid(nu, nv), _grid(nu, ns) + n]
    sew = np.c_[np.arange(nu), n + np.arange(nu)]
    if zipped:
        sew = np.r_[sew, np.c_[n + np.arange(ns) * nu, n + np.arange(ns) * nu + nu - 1]]
    step = long / (nu - 1)
    k = int(round(lap / 2 / step)) or 1
    row = 2 * nu
    M = {"F": F, "uv": np.r_[uv, uv2 + [0.5, 0]], "piece": np.r_[np.zeros(n, int), np.ones(len(uv2), int)], "names": ["cuff.L", "sleeve.L"],
         "sew": sew, "stitch": np.zeros((0, 2), int), "sew_seam": np.zeros(len(sew), int),
         "closures": [{"name": "cuff", "kind": "button", "over": "cuff.L", "under": "cuff.L", "v": [(row + k, row + nu - 1 - k)], "closed": [True]}]}
    X = np.r_[band, cloth]
    X[sew[:nu, 1]] = X[sew[:nu, 0]]
    return M, X


def test_a_crumpled_band_starts_smooth_at_its_patterns_lengths():
    M, X = _case(radius=0.5)
    b = sb.bands(M, ["cuff.L"])[0]
    assert not sb.smooth(sb.reads(M, X, b))     # (the case is a crumpled one)
    r = sb.ring(M, X, _limb(taper=0.06), GAP, b)[1]
    assert sb.smooth(r) and r["length_off_pct"] <= 5, r


def test_the_gate_refuses_a_band_left_crumpled():
    good = {"built": True, "fold_p95_deg": 19.0, "fold_max_deg": 31.0, "length_off_pct": 2.0, "button_gap_mm": 2.0}
    tight = dict(good, built=False, why="it is 177 mm round when fastened; to go round the limb there it needs 188 mm at least")
    for b, status in ((good, "PASS"), (dict(good, fold_p95_deg=48.0), "FAIL"), (tight, "FAIL")):
        assert pg.band_row("cuff.L", b)["status"] == status
