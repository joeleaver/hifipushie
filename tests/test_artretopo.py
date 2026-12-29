"""Artist retopo (artretopo_*): the cage kit on a synthetic sculpt, the checks that refuse a broken cage, the bake
repair; Blender steps in the slow test (a tiny character pressed, baked, rigged, with its low detail), plus one quick press of an all-pinned part."""
import json

import numpy as np
import pytest

from hifipushie import artretopo_check as check
from hifipushie import artretopo_fill as fill
from hifipushie import artretopo_run as R
from hifipushie.artretopo_state import work
from hifipushie.artretopo_cage import Cage, az
from hifipushie.artretopo_mesh import Mesh, read_ply, write_ply
from hifipushie.artretopo_sculpt import Sculpt


def _blob(path, R_=0.3, h=0.5, n=64):
    """a capsule along z (radius R_, half length h) as a watertight PLY with colours: a stand-in sculpt"""
    from skimage.measure import marching_cubes
    L = h + R_ + 0.05; g = np.linspace(-L, L, n); x, y, z = np.meshgrid(g, g, g, indexing="ij")
    sdf = np.sqrt(x ** 2 + y ** 2 + np.maximum(np.abs(z) - h, 0) ** 2) - R_
    V, F, _, _ = marching_cubes(sdf, 0.0, spacing=(g[1] - g[0],) * 3)
    V = V - L
    if Mesh(V, F, weld=False).signed_volume() < 0:
        F = F[:, ::-1]                              # outward
    C = np.full((len(V), 4), 200, np.uint8)
    write_ply(path, V, F, C)
    return path


@pytest.fixture(scope="module")
def blob(tmp_path_factory):
    return _blob(tmp_path_factory.mktemp("blob") / "high.ply")


def test_ply_roundtrip_and_mesh(blob, tmp_path):
    V, faces, C = read_ply(blob)
    m = Mesh.load(blob)
    assert m.edges_open() == 0 and m.signed_volume() > 0 and C is not None
    write_ply(tmp_path / "q.ply", [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], [[0, 1, 2, 3]])
    V2, F2, _ = read_ply(tmp_path / "q.ply")
    assert len(V2) == 4 and list(F2[0]) == [0, 1, 2, 3]


def _capsule_cage(c):
    """a closed cage round the capsule: 8 rings of 16, a 6 x 2 cap each end"""
    A = [az(360 / 16 * k) for k in range(16)]
    T = [c.hring(z, A, centre=(0.0, 0.0)) for z in (-0.6, -0.4, -0.2, 0.0, 0.2, 0.4, 0.6)]
    for a, b in zip(T, T[1:]):
        c.bridge(a, b)
    top = c.cap_grid(T[-1], 6, 2, lambda i, j, p: c.top(p[0], p[1])); c.fill(top, 6, 2)
    bot = c.cap_grid(T[0], 6, 2, lambda i, j, p: c.bottom(p[0], p[1])); c.fill(bot, 6, 2)
    c.seam([t[8] for t in T], closed=False)
    return T


def test_cage_closed_and_saved(blob, tmp_path):
    c = Cage(Sculpt(blob)); T = _capsule_cage(c)
    c.pin(T[3][0]); c.groups["g"] = {T[3][1]: 0.5}
    V, F = c.save(str(tmp_path / "cage.ply"))
    rep = check.check_cage(V, F)
    assert rep["faults"] == [] and rep["genus"] == 0.0
    assert json.load(open(tmp_path / "cage_pinned.json")) and json.load(open(tmp_path / "cage_groups.json"))["g"]
    assert len(json.load(open(tmp_path / "cage_seams.json"))) == 6


def test_cage_open_is_refused(blob):
    c = Cage(Sculpt(blob)); T = _capsule_cage(c)
    c.F.pop()                                           # a missing quad: an open hole
    V = np.array(c.V); rep = check.check_cage(V, c.F)
    assert any("open edges" in f for f in rep["faults"])
    rep = check.check_cage(V, c.F + [[0, 1, 2]])
    assert any("not 4 distinct" in f for f in rep["faults"])


def test_input_check_flags_inside_out(blob, tmp_path):
    m = Mesh.load(blob)
    assert check.check_input(m)["faults"] == []
    inv = Mesh(m.V, m.F[:, ::-1], m.C, weld=False)
    assert any("INWARD" in f for f in check.check_input(inv)["faults"])


def test_props_cut_keeps_biggest_part(blob, tmp_path, monkeypatch):
    d = tmp_path / "ch"; R.start(str(d), str(blob))
    rep = R.props(str(d), eyes=[{"c": [0, -0.3, 0.3], "R": 0.05}])
    assert rep["removed_triangles"] > 0
    body = Mesh.load(work(str(d)) / "high_body.ply"); assert body.edges_open() > 0
    assert json.loads((work(str(d)) / "props.json").read_text())["cut"][0]["R"] == pytest.approx(0.056)
    rep = R.props(str(d), parts=[{"name": "crest", "cut": [{"type": "sphere", "c": [0, 0, 0.8], "R": 0.1}], "bone": "Head"}])
    J = json.loads((work(str(d)) / "props.json").read_text())
    assert J["cut_parts"][0]["file"] == "part_crest.ply" and Mesh.load(work(str(d)) / "part_crest.ply").F.shape[0] > 10


def test_cage_tool_runs_code_and_keeps_versions(blob, tmp_path):
    d = tmp_path / "ch"; R.start(str(d), str(blob))
    code = ("A = [az(360 / 16 * k) for k in range(16)]\n"
            "T = [c.hring(z, A, centre=(0.0, 0.0)) for z in (-0.4, 0.0, 0.4)]\n"
            "c.bridge(T[0], T[1]); c.bridge(T[1], T[2])\n"
            "g = c.cap_grid(T[2], 6, 2, lambda i, j, p: c.top(p[0], p[1])); c.fill(g, 6, 2)\n"
            "b = c.cap_grid(T[0], 6, 2, lambda i, j, p: c.bottom(p[0], p[1])); c.fill(b, 6, 2)\n")
    rep = R.cage(str(d), code)
    assert rep["faults"] == [] and rep["version"] == 1
    rep = R.cage(str(d), code.replace("c.bridge(T[0], T[1]); ", ""))
    assert rep["version"] == 2 and rep["faults"]
    assert (work(str(d)) / "cage_v1.py").exists() and (work(str(d)) / "cage_v2.py").exists()


def test_fill_repairs_misses_and_mouth(tmp_path):
    from PIL import Image
    n = 32; d = tmp_path
    col = np.full((n, n, 3), 100, np.uint8); col[10:14, 10:14] = 0
    nor = np.full((n, n, 3), 128, np.uint8)
    cov = np.full((n, n), 255, np.uint8); cov[10:14, 10:14] = 0
    isl = np.full((n, n), 255, np.uint8); isl[:, -12:] = 0; col[:, -12:] = 0
    mouth = np.zeros((n, n), np.uint8); mouth[0:4, 0:4] = 255
    for f, a in (("color.png", col), ("normal.png", nor), ("low_cover.png", cov), ("low_island.png", isl), ("low_mouth.png", mouth)):
        Image.fromarray(a).save(d / f)
    (d / "out").mkdir(); rep = fill.repair(str(d), "low", str(d / "out"))
    out = np.asarray(Image.open(d / "out" / "color.png"))
    assert (np.asarray(Image.open(d / "color.png")) == col).all()             # the raw map stays
    assert rep["misses"] == 16 and abs(int(out[12, 12, 0]) - 100) <= 2      # the hole filled from round it
    assert tuple(out[1, 1]) == (70, 22, 38)                                  # the mouth inside is dark
    assert (out[5, -12:, 0] == 100).all()                                   # the whole gutter got the island's colour
    pp = fill.pull_push(np.full((8, 8, 3), 50, np.float32), np.ones((8, 8), bool))
    assert np.allclose(pp, 50)


@pytest.mark.slow
def test_press_and_bake_tiny(blob, tmp_path):
    """Blender end to end on the capsule: press (no folds), bake, repair, assemble -> final.glb"""
    from hifipushie import artretopo_steps as S
    d = tmp_path / "ch"; R.start(str(d), str(blob))
    R.cage(str(d), "A = [az(360 / 16 * k) for k in range(16)]\n"
                   "T = [c.hring(z, A, centre=(0.0, 0.0)) for z in (-0.6, -0.3, 0.0, 0.3, 0.6)]\n"
                   "for a, b in zip(T, T[1:]): c.bridge(a, b)\n"
                   "g = c.cap_grid(T[-1], 6, 2, lambda i, j, p: c.top(p[0], p[1])); c.fill(g, 6, 2)\n"
                   "b = c.cap_grid(T[0], 6, 2, lambda i, j, p: c.bottom(p[0], p[1])); c.fill(b, 6, 2)\n"
                   "c.seam([t[8] for t in T], closed=False); c.seam(T[0]); c.seam(T[-1])\n"
                   "c.follow('waist', T[2], [c.hit((0, 0, 0), (*az(360 / 96 * k)[:2], 0)) for k in range(96)], closed=True)\n")
    p = S.press(str(d)); assert p["lines"]["waist"]["ok"] and p["lines"]["waist"]["strays_mm"] < 1.5, p["lines"]      # on the sculpt between its points too
    assert p["folded"] == 0 and p["low_faces"] > 1000
    # this coarse cage's flat caps lie up to 13 cm from the sculpt's round ends, out of the press's 3 cm reach: said, and only there
    assert 0 < p["unreached"] < 0.3 * p["lod1_faces"] and all(abs(q[2]) > 0.5 for q in p["unreached_at"])
    b = S.bake(str(d), res=256); assert b["seams"] > 0 and (work(str(d)) / "low_uv.glb").exists()
    S.fill(str(d)); S.assemble(str(d)); S.compare(str(d))
    assert (work(str(d)) / "final.glb").exists() and (work(str(d)) / "final_cmp.jpg").exists()
    joints = {"hips": [0, 0, -0.3], "spine": [0, 0, -0.15], "spine1": [0, 0, 0.0], "spine2": [0, 0, 0.15],
              "neck": [0, 0, 0.4], "head": [0, 0, 0.5], "head_top": [0, 0, 0.75], "clavicle": [0.02, 0, 0.35],
              "shoulder": [0.2, 0, 0.35], "elbow": [0.25, 0, 0.1], "wrist": [0.27, 0, -0.1], "hand_end": [0.28, 0, -0.15],
              "hip": [0.1, 0, -0.35], "knee": [0.1, 0, -0.55], "ankle": [0.1, 0, -0.7], "toe": [0.1, -0.05, -0.75],
              "toe_end": [0.1, -0.1, -0.78]}
    info = S.rig(str(d), joints); assert info["bones"] >= 25
    rom = S.rom(str(d), poses=["spine_side_30", {"lean": [["Spine", [0, 1, 0], 20]]}], close_ups=False,
                close={"lean": {"view": [0, -1, 0], "target": [0, 0, 0], "scale": 1.5}})
    assert set(rom["poses"]) == {"rest", "spine_side_30", "lean"} and (work(str(d)) / "close_custom.jpg").exists()
    assert S.lod(str(d))["lod1_faces"] > 100 and (work(str(d)) / "lod1_rigged.glb").exists()


def test_symmetry_yaw_turns_a_yawed_sculpt_back():
    """oxidegen turns the sculpt by the concept camera's yaw: find the turn that puts its mirror plane on x = 0"""
    rng = np.random.default_rng(1)
    P = rng.normal(size=(3000, 3)) * [0.1, 0.2, 0.4]; P[:, 1] += 0.3 * (P[:, 2] > 0.3)   # face forward-ish
    P = np.vstack([P, P * [-1, 1, 1]])                                                  # mirror-symmetric in x
    r = np.radians(-30); Rz = np.array([[np.cos(r), -np.sin(r), 0], [np.sin(r), np.cos(r), 0], [0, 0, 1]])
    yaw, _, err = check.symmetry_yaw(P @ Rz.T + [0.05, 0, 0])
    assert abs(yaw - 30) < 1.0 and err < 0.02


def test_retopo_tools_are_registered_and_documented():
    from hifipushie import mcp_app, server, tools_find  # noqa: F401 (server registers every tool)
    names = mcp_app.TOOL_GROUPS["retopo"]["tools"]
    assert {"retopo_measure", "retopo_fill", "retopo_assemble", "retopo_compare", "retopo_rom", "retopo_lod"} <= set(names)
    for n in names:
        assert n in mcp_app._TOOLS and tools_find._tool_section(n)
    assert "def build" in tools_find.guide("retopo_scraps") or "c.mouth" in tools_find.guide("retopo_scraps")


def test_all_pinned_part_keeps_its_designed_shape(blob, tmp_path):
    """a designed part (every cage vertex pinned: a flat ribbon) is not relaxed, which would round its outline away"""
    from hifipushie import artretopo_steps as S
    d = tmp_path / "ch"; R.start(str(d), str(blob))
    code = ("rings = []\n"
            "for z in (0.2, 0.0, -0.2):\n"
            "    pts = [(0.32, -0.1, z), (0.32, 0.0, z + (0.05 if z < 0 else 0)), (0.32, 0.1, z),\n"
            "           (0.31, 0.1, z), (0.31, 0.0, z + (0.05 if z < 0 else 0)), (0.31, -0.1, z)]\n"
            "    r = [c.add(p) for p in pts]; c.pin(r); rings.append(r)\n"
            "for a, b in zip(rings, rings[1:]): c.bridge(a, b)\n"
            "for r in (rings[0], rings[-1]):\n"
            "    c.quad(r[0], r[1], r[4], r[5]); c.quad(r[1], r[2], r[3], r[4])\n"
            "c.seam(rings[0]); c.seam(rings[-1]); c.seam([r[0] for r in rings], closed=False)\n")
    R.props(str(d), parts=[{"name": "strip", "cut": [{"type": "sphere", "c": [0, 0, 0.8], "R": 0.1}], "bone": "Head"}])
    R.cage(str(d), code, part="strip")
    p = S.press(str(d), part="strip", after=0)
    assert "relax_skipped" in p
    V = Mesh.load(work(str(d)) / "part_strip_low.ply").V
    assert V[:, 1].max() - V[:, 1].min() > 0.19            # kept its 0.2 width (relaxed, it shrank to ~0.15)
