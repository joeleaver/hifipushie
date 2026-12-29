"""Canvas / interfacing bending stiffness (bending.py), two quick checks: the hinge stencil reads a fold's angle, and a
drafted canvas area stiffens its own cloth only."""
import numpy as np

from hifipushie import bending as bd


def _strip(L=0.12, W=0.04, nx=49, ny=9):
    uv = np.array([(x, y) for x in np.linspace(0, L, nx) for y in np.linspace(0, W, ny)])
    ix = lambda i, j: i * ny + j  # noqa: E731
    F = [f for i in range(nx - 1) for j in range(ny - 1)
         for f in ((ix(i, j), ix(i + 1, j), ix(i + 1, j + 1)), (ix(i, j), ix(i + 1, j + 1), ix(i, j + 1)))]
    return {"F": np.array(F), "uv": uv, "piece": np.zeros(len(uv), int), "names": ["strip"], "sew": [], "points": {}}


def test_hinge_stencil_reads_the_fold_angle():
    """bending.hinges: the stencil vanishes on any planar placement (rotated, moved) and reads the fold angle of one
    hinge folded by 30 deg within 5 % (|alpha . x| = |e| sin-ish theta)."""
    M = _strip(L=0.02, W=0.02, nx=2, ny=2)  # (two triangles, one interior edge)
    H, al, el, ar = bd.hinges(M["F"], M["uv"])
    assert len(H) == 1
    th = 0.7
    R = np.array([[np.cos(th), -np.sin(th), 0], [np.sin(th), np.cos(th), 0], [0, 0, 1]])
    X = np.c_[M["uv"], np.zeros(4)] @ R.T + [0.3, -0.1, 0.2]
    assert np.abs(al @ X[H[0]]).max() < 1e-12
    B = bd.Bending(M["F"], M["uv"], 4, np.ones(4), 1.0)
    # fold the far triangle about the shared edge (the diagonal) by 30 deg
    P = np.c_[M["uv"], np.zeros(4)]
    a, b, d = P[H[0, 0]], P[H[0, 1]], H[0, 3]
    ax = (b - a) / np.linalg.norm(b - a)
    r = P[d] - a
    t = np.radians(30)
    P[d] = a + r * np.cos(t) + np.cross(ax, r) * np.sin(t) + ax * np.dot(ax, r) * (1 - np.cos(t))
    assert abs(B.fold_deg(P)[0] - 30) < 1.5, B.fold_deg(P)


def test_drafted_canvas_region_covers_its_area():
    """An interfacing AREA (cloth.interfacing "region": a jacket forepart's half canvas, canvas s2): share 1 inside the
    drafted polygon and on its outline (the piece's own edges stay fully interfaced), ramping to 0 over "feather" outside;
    the bending weight follows (canvas 20)."""
    from hifipushie import cloth
    M = _strip(L=0.12, W=0.04, nx=49, ny=9)
    pc = {"name": "strip", "P": [[0, 0], [0.12, 0], [0.12, 0.04], [0, 0.04]], "names": {"a": 0, "b": 1, "c": 2, "d": 3}, "marks": {"m": [0.06, 0.0]}}
    Bp = {"pieces": {"strip": pc}, "interfaced": [{"piece": "strip", "region": ["a", "m", [0.06, 0.04], "d"],
                                                   "feather": 0.02, "kind": "canvas"}]}
    s = cloth.interfacing(Bp, M)
    u = M["uv"][:, 0]
    assert np.all(s[u < 0.06 + 1e-9] == 1.0) and np.all(s[u > 0.08 + 1e-9] == 0.0)
    assert np.allclose(s[np.abs(u - 0.07) < 1e-9], 0.5)
    w = bd.weights(Bp, M)
    assert np.isclose(w[u < 0.04].min(), bd.BEND_KIND["canvas"]) and np.isclose(w[u > 0.08].max(), 1.0)
