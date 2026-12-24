"""Artist retopo: whose colour a lid's skin has. A brow that is the lid itself keeps the sculpt's (the press doesn't call it invented,
the bake reads it there); a lid drawn under a brow is a drawn lid, however near the brow it lies."""
import json

import numpy as np
import pytest
from PIL import Image

from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_fill import repair
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_onto import SKIN, on_skin, other_nearer
from hifipushie.artretopo_sculpt import Sculpt
from hifipushie.artretopo_steps import blender

EYE, R = np.array([0.0, 0.0, 0.0]), 0.05


def _sheet(r, el, az):
    """rows of vertices on the ball r (one for each row, or one for all), el degrees up from the front, az across; its quads, facing out"""
    e, a = np.radians(el)[:, None], np.radians(az)[None]; r = np.broadcast_to(np.asarray(r, float), len(el))[:, None]
    V = np.stack([r * np.sin(a) * np.ones_like(e), -r * np.cos(a) * np.cos(e), r * np.cos(a) * np.sin(e)], -1).reshape(-1, 3); n = len(az)
    return V, [[i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j] for i in range(len(el) - 1) for j in range(n - 1)]


def _solid(V, F, back=0.8):
    """a sheet as a closed slab, its back at `back` of the way out: (vertices, quads), the sheet's own first"""
    n = len(V); edge = {(a, b) for q in F for a, b in zip(q, q[1:] + q[:1])}; rim = [(a, b) for a, b in edge if (b, a) not in edge]
    return np.vstack([V, back * V]), F + [[i + n for i in q[::-1]] for q in F] + [[b, a, a + n, b + n] for a, b in rim]


BROW = _solid(*_sheet(1.1 * R, np.linspace(20, 130, 12), np.linspace(-60, 60, 11)))


def _cage(d, brow):
    """a lid's shell 1.05 R from the ball's middle, 2.5 mm under the sculpt's brow, its edge put on the brow's by `Cage.lid`; the brow, if it is
    in the cage, with a share in the lid too. Returns the lid's vertices that `lid` left unpinned, and the brow's face less its rim (it looks aside)"""
    V, F = BROW; tri = [t for q in F for t in (q[:3], [q[0], q[2], q[3]])]; write_ply(d / "high.ply", V, tri); c = Cage(Sculpt(Mesh(V, np.array(tri))))
    el = [115, 95, 75, 55, 35, 45]; P, Q = _sheet(np.array([1.05] * 5 + [0.9]) * R, np.array(el), np.linspace(-45, 45, 5)); drawn = [c.add(p) for p in P]; c.F += Q
    c.groups["lid"] = dict.fromkeys(drawn, 1.0); x = np.linspace(-0.035, 0.035, 20)
    c.lid(np.stack([x, np.full(20, -0.05), np.full(20, 0.019)], 1), EYE, R); face = []
    if brow:
        n = len(c.V); [c.add(p) for p in V]; c.F += [[i + n for i in q] for q in F]; face = [n + 11 * i + j for i in range(1, 11) for j in range(1, 10)]; c.pin(range(n + len(V) // 2, n + len(V)))
        c.groups["lid"].update(dict.fromkeys(range(n, n + len(V) // 2), 1.0)); c.groups["drawn"] = c.groups["line"] = {n: 1.0}
    c.save(d / "cage.ply"); return [i for i in drawn if i not in c.pinned], face


def _press(d):
    blender("press", {"dir": str(d), "levels": 0, "relax": 0, "after": 1, "centre": [0, 0, 0], "scale": 0.2}, 2)
    return set(json.loads((d / "low_invented.json").read_text()))


def test_skin_that_another_part_lies_on_is_not_the_vertexs_own():
    brow, wall = (0.0025, 0.98), (-0.002, -0.95); near = lambda *at: lambda t: t in at
    assert on_skin([brow, wall], near()) and not on_skin([brow, wall], near(0.0025))
    assert on_skin([(0, 1.0), brow], near()) and not on_skin([(0, 1.0), (SKIN + 0.005, 0.5)], near(SKIN + 0.005))       # on a sculpted lid, but a brow over it: the bake meets that first
    assert on_skin([(0.001, 0.98), (-0.01, 0.9), (0.002, -0.9)], near(-0.01, 0.002))                                     # what lies deep behind, or faces the other way, covers nothing
    assert other_nearer(0.0025, 0.0003) and other_nearer(-0.0025, 0.0003) and not other_nearer(0.0025, 0.002) and not other_nearer(0.0, 0.0)


def test_the_cage_says_which_lid_it_drew(tmp_path):
    free, face = _cage(tmp_path, True); f = tmp_path / "cage_drawn.json"; got = set(json.loads(f.read_text()))
    assert free and set(free) <= got and not got & set(face)
    c = Cage(None); c.F = [[c.add(p) for p in np.eye(4)[:, :3]]]; c.save(tmp_path / "cage.ply"); assert not f.exists()       # not the last cage's


@pytest.mark.slow
@pytest.mark.parametrize("said", (True, False), ids=["the cage says so", "drawn by hand"])
def test_a_lid_under_a_brow_is_drawn_though_the_brow_is_near(tmp_path, said):
    """by the cage's own word, where nothing else tells it from the brow's skin; without it (a shell drawn by hand, an older cage) by the
    brow over it, whose own skin with a share in the lid stays the sculpt's"""
    free, face = _cage(tmp_path, brow=not said); assert len(free) >= 10
    if not said:
        (tmp_path / "cage_drawn.json").unlink(missing_ok=True)
    inv = _press(tmp_path); assert set(free) <= inv, sorted(set(free) - inv)
    assert not inv & set(face), sorted(inv & set(face))
    got = json.loads((tmp_path / "low_groups.json").read_text())
    assert said or got["drawn"][min(face) - 12] == got["line"][min(face) - 12] == 1             # a cage's own groups, not the press's of the same name


def _uv(d, mesh="low"):
    """the points of the skin (or of its low detail), their places on the texture and its triangles, from low_uv.glb"""
    b = (d / "low_uv.glb").read_bytes(); k = int.from_bytes(b[12:16], "little"); g = json.loads(b[20:20 + k]); raw = b[28 + k:]

    def acc(i):
        a = g["accessors"][i]; v = g["bufferViews"][a["bufferView"]]; w = {"SCALAR": 3, "VEC2": 2, "VEC3": 3}[a["type"]]          # the indices by threes
        n = a["count"] * (1 if a["type"] == "SCALAR" else w); t = {5123: np.uint16, 5125: np.uint32, 5126: np.float32}[a["componentType"]]
        return np.frombuffer(raw, t, n, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, w)
    p = next(m for m in g["meshes"] if m["name"] == mesh)["primitives"][0]; P = acc(p["attributes"]["POSITION"])
    return np.c_[P[:, 0], -P[:, 2], P[:, 1]], acc(p["attributes"]["TEXCOORD_0"]), acc(p["indices"])


def _middles(d, px, mesh="low"):
    """(its place on the ball R = 1, its colour) of each quad's middle, twice: half way along its triangles' longest side"""
    P, U, T = _uv(d, mesh)
    for t in T:
        a, b = max(((t[i], t[i - 1]) for i in range(3)), key=lambda e: np.linalg.norm(P[e[0]] - P[e[1]])); u, v = (U[a] + U[b]) / 2 * len(px)
        yield (P[a] + P[b]) / 2 / R, px[int(v), int(u)]


@pytest.mark.slow
@pytest.mark.parametrize("up", (1, -1), ids=["upper", "lower"])
def test_the_bake_gives_a_hidden_lid_the_brows_colour_at_its_edge(tmp_path, up):
    """a brow from 20 degrees up the ball on, red as far as 35 and white from there: the lid under it, whose skin lies under the white, is red, at low detail too"""
    d = tmp_path; turn = np.array([1, 1, up]); wind = lambda F: [q[::up] for q in F]
    S, G = _sheet(1.15 * R, np.linspace(20, 130, 111), np.linspace(-60, 60, 61)); white = np.degrees(np.arctan2(S[:, 2], -S[:, 1])) > 35

    def skin(n, m):
        """a lid of n x m vertices and the brow over it"""
        V, F = _sheet(1.05 * R, np.linspace(25, 115, n), np.linspace(-40, 40, m)); B, Q = _sheet(1.15 * R, np.linspace(20, 130, 12), np.linspace(-60, 60, 13))
        return len(V), np.vstack([V, B]) * turn, wind(F + [[i + len(V) for i in q] for q in Q])
    n, V, F = skin(10, 9); _, *low = skin(6, 5); write_ply(d / "low.ply", V, F); write_ply(d / "lod1.ply", *low)
    write_ply(d / "high.ply", S * turn, wind(G), np.where(white[:, None], (230, 230, 230, 255), (200, 20, 20, 255)))
    for f, x in {"low_seams": [], "lod1_seams": [], "low_groups": {"lid" if up > 0 else "lid_low": [1.0] * n + [0.0] * (len(V) - n)}, "low_invented": list(range(n)),
                 "props": {"eyes": [{"c": EYE.tolist(), "R": R}], "props": []}}.items():
        (d / f"{f}.json").write_text(json.dumps(x))
    blender("bake", {"dir": str(d), "high": "high.ply", "res": 256, "extrusion": 0.01, "reach": 0.012}, 3)
    (d / "out").mkdir()
    for mesh, f, n in (("low", "color", 100), ("lod1", "lod1_color", 30)):
        repair(str(d), mesh, str(d / "out")); px = np.asarray(Image.open(d / "out" / f"{f}.png"))[..., :3].astype(int)
        got = np.array([q for m, q in _middles(d, px, mesh) if np.linalg.norm(m) < 1.08]); assert len(got) >= n and (got[:, 0] > 2 * got[:, 1]).all(), (mesh, got[got[:, 0] <= 2 * got[:, 1]][:6])


@pytest.mark.slow
def test_the_bake_reads_a_brow_that_is_the_lid_off_the_sculpt(tmp_path):
    """a brow all of whose vertices follow the lid, over a sculpt striped red and blue, every vertex of the brow on a red stripe. Its left half is
    the sculpt's skin: striped. Its right half is listed as invented: the lid's one colour, red, between the vertices too"""
    d = tmp_path; k = 5; el, az = np.linspace(10, 80, 9), np.linspace(-40, 40, 9); fine = lambda a: np.interp(np.arange((len(a) - 1) * k + 1) / k, range(len(a)), a)
    V, F = _sheet(1.15 * R, el, az); S, G = _sheet(1.15 * R, fine(el), fine(az)); blue = np.isin(np.arange(len(S)) % len(fine(az)) % k, (2, 3))
    write_ply(d / "high.ply", S, G, np.where(blue[:, None], (20, 20, 200, 255), (200, 20, 20, 255))); write_ply(d / "low.ply", V, F)
    inv = [i for i in range(len(V)) if i % len(az) > 4]
    for name, x in {"low_seams": [], "low_groups": {"lid": [1.0] * len(V)}, "low_invented": inv, "props": {"eyes": [{"c": EYE.tolist(), "R": R}], "props": []}}.items():
        (d / f"{name}.json").write_text(json.dumps(x))
    blender("bake", {"dir": str(d), "high": "high.ply", "res": 256, "extrusion": 0.006, "reach": 0.012}, 3)
    (d / "out").mkdir(); repair(str(d), "low", str(d / "out")); px = np.asarray(Image.open(d / "out" / "color.png"))[..., :3].astype(int)
    got = {}
    for m, q in _middles(d, px):
        x = np.degrees(np.arcsin(m[0] / np.linalg.norm(m))); got.setdefault("skin" if x < -10 else "lid" if x > 10 else "between", []).append(q)
    skin, lid = np.array(got["skin"]), np.array(got["lid"]); assert len(skin) >= 40 and len(lid) >= 40
    assert (skin[:, 2] > 2 * skin[:, 0]).all(), skin[:6]
    assert (lid[:, 0] > 2 * lid[:, 2]).all(), lid[:6]
