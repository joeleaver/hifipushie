"""Artist retopo: which skin the press puts a vertex on when several lie along its normal (artretopo_onto): the brow, not the wall of
the eye's socket a few mm behind it; and skin met at a slant left to the nearest-hit rule. The slow test presses a cage in Blender."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from hifipushie import artretopo_run as R
from hifipushie.artretopo_land import _onto
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_onto import SKIN, SQUARE, THIN, choose, on_skin

WALL, BROW = 0.0, 0.006          # how far in front of the block's middle its socket's wall and its brow lie (metres, toward -y)


def test_the_nearest_skin_but_never_the_back_of_a_thin_wall():
    assert choose([]) is None
    assert choose([(0.004, 0.9), (-0.002, 0.8), (0.02, 1.0)]) == -0.002                 # the nearest, either way
    assert choose([(-0.001, -0.95), (0.006, 0.95)]) == 0.006                            # the wall's front
    assert choose([(0.001, -0.95), (-0.006, 0.95)]) == -0.006                           # drawn into the gap to another part: back to its own
    assert choose([(-0.001, -0.5), (0.006, 0.95)]) == -0.001                            # a slanted hit has no sides
    assert choose([(-0.001, -0.95), (0.006, 0.5)]) == -0.001
    assert choose([(-0.001, -0.95), (THIN + 0.001, 0.95)]) == -0.001                    # not a thin wall
    assert choose([(-0.008, -0.95), (0.012, 0.95)]) == -0.008                           # near the vertex, but the two far apart
    assert choose([(-0.001, -0.95), (0.003, -0.95), (0.006, 0.95)]) == 0.006 and SQUARE < 0.95


def _box(lo, hi):
    """a closed box, its sides wound outward, as triangles"""
    x, y, z = zip(lo, hi); V = np.array([[x[i], y[j], z[k]] for i in (0, 1) for j in (0, 1) for k in (0, 1)], float)
    Q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return V, np.array([t for a, b, c, d in Q for t in ((a, b, c), (a, c, d))])


def _hooded():
    """a head's front (a block facing -y) whose skin is a plate 6 mm thick, open behind: the plate's front is the brow, its back
    the wall of the socket under it"""
    A, F = _box([-0.2, -BROW, -0.2], [0.2, -WALL, 0.2]); B, G = _box([-0.2, 0.1, -0.2], [0.2, 0.3, 0.2]); m = Mesh(np.vstack([A, B]), np.vstack([F, G + len(A)]), weld=False)
    assert m.signed_volume() > 0 and (m.face_normals[2 * 2] @ [0, -1, 0]) > 0.99
    return m


@pytest.mark.parametrize("way", (1, -1))
def test_the_landing_expects_what_the_press_does(way):
    """a sculpt wound inside out is read the other way round"""
    m = _hooded(); m = m if way > 0 else Mesh(m.V, m.F[:, ::-1], weld=False); n = np.array([0, -1.0, 0])
    for y in (-0.001, -0.002, 0.001):
        assert abs(_onto(m, np.array([0.01, y, 0.02]), n, way)[1] + BROW) < 1e-9
    assert abs(_onto(m, np.array([0.01, 0.05, 0.02]), n, way)[1] - 0.05) < 1e-9          # nothing within reach: left there


@pytest.mark.slow
@pytest.mark.parametrize("way", (1, -1))
def test_a_brow_is_pressed_onto_its_front_not_the_socket_behind(tmp_path, way):
    """a closed cage whose front was drawn 1 mm in front of the wall and 5 mm behind the brow: every vertex of it that has them
    in front of it comes out on the brow. Without the rule they all lie on the wall, 6 mm behind"""
    m = _hooded(); write_ply(tmp_path / "high.ply", m.V, m.F[:, ::way], np.full((len(m.V), 4), 200, np.uint8))
    n = 5; g = np.linspace(-0.15, 0.15, n); V, F = [], []                                # a grid in front and one behind, joined round the edge
    for y in (-0.001, 0.299):
        V += [[x, y, z] for z in g for x in g]
    at = lambda s, i, j: s * n * n + j * n + i
    for i in range(n - 1):
        for j in range(n - 1):
            F += [[at(0, i, j), at(0, i + 1, j), at(0, i + 1, j + 1), at(0, i, j + 1)], [at(1, i, j), at(1, i, j + 1), at(1, i + 1, j + 1), at(1, i + 1, j)]]
    rim = [(i, 0) for i in range(n - 1)] + [(n - 1, j) for j in range(n - 1)] + [(i, n - 1) for i in range(n - 1, 0, -1)] + [(0, j) for j in range(n - 1, 0, -1)]
    F += [[at(0, *p), at(1, *p), at(1, *q), at(0, *q)] for p, q in zip(rim, rim[1:] + rim[:1])]
    write_ply(tmp_path / "cage.ply", np.array(V), F)
    (tmp_path / "job.json").write_text(json.dumps({"dir": str(tmp_path), "levels": 1, "relax": 1, "after": 1, "centre": [0, 0, 0], "scale": 0.6}))
    from hifipushie import render
    r = subprocess.run([render.BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(Path(R.__file__).parent / "blender_artretopo_press.py"),
                        "--", str(tmp_path / "job.json")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    P = Mesh.load(tmp_path / "lod1.ply").V; front = P[(P[:, 1] < 0.05) & (np.abs(P[:, [0, 2]]) < 0.1).all(1)]
    assert len(front) >= 9 and np.abs(front[:, 1] + BROW).max() < 5e-4, front[:, 1].round(4)
    assert json.loads((tmp_path / "press.json").read_text())["through_a_wall"] >= 9


def _ball(k=20, R=0.05):
    """a ball of quads, the poles left as rings of long thin ones closed by a cube's topology: a cube blown up"""
    V, F, at = [], [], {}
    def v(p):
        key = tuple(np.round(p, 6)); at.setdefault(key, len(V)); V.append(R * np.array(p) / np.linalg.norm(p)) if at[key] == len(V) else None; return at[key]
    g = np.linspace(-1, 1, k + 1)
    for a in range(3):
        for s in (-1, 1):
            for i in range(k):
                for j in range(k):
                    q = [np.insert([g[x], g[y]], a, s) for x, y in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                    F.append([v(p) for p in (q if (s > 0) ^ (a == 1) else q[::-1])])
    return np.array(V), F


def test_a_lid_that_is_the_skin_itself_is_no_drawn_skin():
    assert on_skin([(0.002, 0.95)]) and on_skin([(-0.003, 0.9), (0.001, -0.9)])
    assert not on_skin([]) and not on_skin([(0.001, -0.95)]) and not on_skin([(0.001, 0.3)])               # the brow's back; skin at a slant
    assert not on_skin([(SKIN + 0.003, 0.95)])                                                             # a lid under a brow


@pytest.mark.slow
def test_the_press_tells_a_brow_that_is_the_lid_and_puts_low_details_line_where_it_was_drawn(tmp_path):
    """a ball's own skin with lid shares (nothing pinned), a lid drawn 8 mm inside it, and a pinned ring moved out for the subdivision"""
    from hifipushie.artretopo_mesh import read_ply
    from hifipushie.artretopo_steps import blender
    S, G = _ball(40); write_ply(tmp_path / "high.ply", S, G); V, F = _ball(6); up = np.nonzero(V[:, 2] > 0.02)[0]; low = np.nonzero(V[:, 2] < -0.045)[0]
    ring = [i for i in range(len(V)) if abs(V[i, 0]) < 1e-9]; ring = sorted(ring, key=lambda i: np.arctan2(V[i, 2], V[i, 1])); ring = [i for i in ring if V[i, 1] < 0 and abs(V[i, 2]) < 0.02]
    V = V.copy(); V[low] *= 0.84; V[ring] *= 1.06; write_ply(tmp_path / "cage.ply", V, F); js = lambda n, x: (tmp_path / f"cage_{n}.json").write_text(json.dumps(x))
    js("groups", {"lid": {str(i): 1.0 for i in [*up, *low]}}); js("pinned", [int(i) for i in ring])
    js("lines", {"brow": {"loop": [int(i) for i in ring], "line": V[ring].tolist(), "closed": False, "within": 0.01}})
    blender("press", {"dir": str(tmp_path), "levels": 0, "relax": 0, "after": 1, "centre": [0, 0, 0], "scale": 0.15}, 2)
    P = read_ply(tmp_path / "low.ply")[0]; L = read_ply(tmp_path / "lod1.ply")[0]; inv = set(json.loads((tmp_path / "low_invented.json").read_text()))
    assert not inv & set(up.tolist()) and set(low.tolist()) <= inv and set(ring) <= inv
    assert np.allclose(L[ring], P[ring], atol=1e-6) and np.linalg.norm(V[ring] - P[ring], axis=1).max() > 1e-3
