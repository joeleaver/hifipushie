"""Artist retopo, the skin weights: four bones a vertex without a jump, one set of weights per place on a UV seam, the
range of motion naming a seam that opens, rigged.glb moving as rigged.blend does. The sums run without Blender; one slow
test rigs a small seamed character for real."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from hifipushie import artretopo_skin as SK
from hifipushie import artretopo_steps as S
from hifipushie import render
from hifipushie.artretopo_state import work
from test_artretopo import blob  # noqa: F401 (the capsule sculpt)

HERE = Path(__file__).resolve().parent


def _strip(n=61, wide=7):
    """a flat strip of quads along x, 1 m long"""
    x, y = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 0.1, wide), indexing="ij")
    P = np.c_[x.ravel(), y.ravel(), np.zeros(n * wide)]; at = lambda i, j: i * wide + j
    F = [[at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)] for i in range(n - 1) for j in range(wide - 1)]
    E = np.unique(np.sort([[f[k], f[(k + 1) % 4]] for f in F for k in range(4)], 1), axis=0)
    return P, F, E


def _moves(B, seed=0, poses=6):
    """each bone turned about its own point on the strip"""
    rng = np.random.default_rng(seed); M = np.zeros((poses, B, 4, 4))
    for k in range(poses):
        for b in range(B):
            t = rng.uniform(-0.6, 0.6); R = np.array([[np.cos(t), 0, np.sin(t)], [0, 1, 0], [-np.sin(t), 0, np.cos(t)]])
            c = np.array([b / (B - 1), 0, 0]); M[k, b, :3, :3] = R; M[k, b, :3, 3] = c - R @ c; M[k, b, 3, 3] = 1
    return M


def _pose(W, P, M):
    return np.einsum("vb,kbij,vj->kvi", W, M, np.c_[P, np.ones(len(P))])[..., :3]


def _soft(P, B, width):
    W = np.exp(-((P[:, :1] - np.linspace(0, 1, B)) / width) ** 2)
    return W / W.sum(1, keepdims=True)


# ---- one place, one vertex
def test_places_joins_a_seam_and_leaves_touching_skin_alone():
    P, F, _ = _strip(9, 5)
    cut = {v: len(P) + k for k, v in enumerate(range(2, len(P), 5))}                # the middle row, doubled for one side
    F2 = [[cut.get(v, v) for v in f] if min(f) % 5 >= 2 else f for f in F]; P2 = np.vstack([P, P[list(cut)] + 1e-7])
    rep = SK.places(P2, F2)
    assert {int(d): int(rep[d]) for d in cut.values()} == {d: v for v, d in cut.items()}
    assert (rep[:len(P)] == np.arange(len(P))).all()
    lips = np.vstack([P, P]); two = F + [[v + len(P) for v in f] for f in F]        # two sheets lying on each other: only their
    r = SK.places(lips, two); inner = [i for i in range(len(P)) if i not in set(SK.open_verts(F))]      # open rims are one place
    assert inner and all(r[i + len(P)] == i + len(P) for i in inner)


def test_places_across_a_grid_line_and_not_beyond_the_tolerance():
    rng = np.random.default_rng(2); a = rng.uniform(0, 1, (400, 3)); d = rng.normal(size=(400, 3))
    d *= 0.9e-5 / np.linalg.norm(d, axis=1, keepdims=True)
    tri = np.arange(1200).reshape(-1, 3); far = rng.uniform(5, 6, (400, 3))         # every vertex on an open edge
    P = np.vstack([a, a + d, far]) / 6; rep = SK.places(P, tri.tolist())
    assert (rep[400:800] == np.arange(400)).all() and (rep[800:] == np.arange(800, 1200)).all()
    P[400:800] = (a + d * 200) / 6; assert (SK.places(P, tri.tolist()) == np.arange(1200)).all()


def test_gap_is_the_widest_opening():
    co = np.zeros((4, 3)); rep = np.array([0, 1, 0, 1]); assert SK.gap(co, rep) == 0
    co[3] = [0, 0.003, 0.004]; assert SK.gap(co, rep) == pytest.approx(0.005)
    assert SK.gap(co, np.arange(4)) == 0


# ---- four bones
def test_limit_keeps_four_bones_and_the_motion():
    P, _, E = _strip(); W = _soft(P, 9, 0.22); M = _moves(9); assert ((W > 1e-4).sum(1) > 4).all()
    X, had = SK.limit(W, P, E, M); assert had == len(P)
    assert ((X > 0).sum(1) <= 4).all() and np.allclose(X.sum(1), 1) and (X >= 0).all()
    hard = np.where(np.argsort(np.argsort(-W, 1), 1) < 4, W, 0); hard /= hard.sum(1, keepdims=True)       # what an exporter does
    true, mine, theirs = _pose(W, P, M), _pose(X, P, M), _pose(hard, P, M)
    tear = lambda q: np.linalg.norm((q - true)[:, E[:, 0]] - (q - true)[:, E[:, 1]], axis=2).max()
    assert tear(mine) < 0.5 * tear(theirs), (tear(mine), tear(theirs))


def test_limit_gives_what_is_lost_to_the_bone_that_moves_alike():
    """bones 4 and 0 move as one, 1-3 stay still: what 4 loses belongs to 0, or the vertex falls short"""
    P = np.array([[0.0, 0, 0], [1.0, 0, 0]]); W = np.array([[0.3, 0.2, 0.19, 0.16, 0.15], [1.0, 0, 0, 0, 0]])
    M = np.tile(np.eye(4), (1, 5, 1, 1)); M[0, [0, 4], 2, 3] = 0.1
    X, _ = SK.limit(W, P, np.zeros((0, 2), int), M)
    assert (X[0] > 0).sum() == 4 and _pose(X, P, M)[0, 0, 2] == pytest.approx(0.045, abs=0.002)
    assert (X[1] == W[1]).all()


def test_limit_leaves_the_rest_of_the_skin_alone_and_survives_ties():
    P, _, E = _strip(); W = np.zeros((len(P), 6)); W[:, 0] = 1 - P[:, 0]; W[:, 1] = P[:, 0]
    W[P[:, 0] > 0.8] = 1 / 6                                                       # six equal weights: no fifth to take off
    X, had = SK.limit(W, P, E, _moves(6)); assert had == (P[:, 0] > 0.8).sum()
    assert ((X > 0).sum(1) <= 4).all() and np.allclose(X.sum(1), 1) and np.isfinite(X).all()
    far = P[:, 0] < 0.7; assert np.allclose(X[far], W[far])
    few = np.array([[0.5, 0.5], [1.0, 0.0]]); assert np.allclose(SK.limit(few, P[:2], [[0, 1]], _moves(2))[0], few)


def test_limit_folds_the_chains_first():
    P, _, E = _strip(); W = _soft(P, 9, 0.22); M = _moves(9)                       # four bones in a chain, five others
    X, _ = SK.limit(W, P, E, M, chains=[[0, 1, 2, 3]], rounds=0); Y, _ = SK.limit(SK.along_chain(W, [0, 1, 2, 3]), P, E, M, rounds=0)
    assert np.allclose(X, Y) and not np.allclose(X, SK.limit(W, P, E, M, rounds=0)[0])


def test_along_a_chain_two_bones_hold_its_share_at_the_same_mean():
    W = np.array([[0.1, 0.3, 0.3, 0.1, 0.2], [0, 0, 0, 0.6, 0.4], [0, 0, 0, 0, 1.0]]); X = SK.along_chain(W, [0, 1, 2, 3])
    assert np.allclose(X.sum(1), 1) and np.allclose(X[:, 4], W[:, 4]) and ((X[:, :4] > 1e-12).sum(1) <= 2).all()
    assert np.allclose(X[:, :4] @ np.arange(4), W[:, :4] @ np.arange(4))


# ---- Blender
LOOK = '''
import json, sys
import bpy, numpy as np
a = sys.argv[sys.argv.index("--") + 1:]; D, src = a[0], a[1]; sys.path.insert(0, src)
import artretopo_poses as PO, blender_artretopo_rom as ROM, blender_artretopo_skin as SKIN
RJ = json.load(open(D + "/rig.json")); bpy.ops.wm.open_mainfile(filepath=D + "/rigged.blend")
rig = bpy.data.objects[RJ["rig"]]; objs = [bpy.data.objects[n] for n in [RJ["body"], *RJ["lods"]]]; mine = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=D + "/rigged.glb"); new = [o for o in bpy.data.objects if o not in mine and o.type == "MESH"]
J = {"joints": RJ["joints"], "clavicle": 0.3}; B = [tuple(b) for b in RJ["bones"]]; out = {}
poses = {k: PO.standard(RJ["joints"], RJ["bind"])[k] for k in ("arms_up_150", "arms_forward_90", "knee_up_100", "crouch", "spine_twist_45")}
co = lambda o: np.array([v.co[:] for v in o.data.vertices])
for o in objs:
    g = min((n for n in new if n.vertex_groups), key=lambda n: abs(len(n.data.polygons) - sum(len(p.vertices) - 2 for p in o.data.polygons)))
    names = [x.name for x in o.vertex_groups]; T = SKIN.table(g); W2 = np.zeros((len(T), len(names)))
    for k, x in enumerate(g.vertex_groups):
        if T[:, k].any(): W2[:, names.index(x.name)] = T[:, k]
    P, P2 = co(o), co(g); near = np.array([np.linalg.norm(P - p, axis=1).argmin() for p in P2])
    off = np.linalg.norm(P[near] - P2, axis=1).max()
    R = ROM.Rest(o); doubles = int((R.place != np.arange(len(P))).sum())
    r = {"max_bones": ROM.skin_counts(o)["max_bones"], "rest_off": float(off), "doubles": doubles, "glb_off": {}, "gap": {}}
    for k, spec in poses.items():
        ROM.set_pose(rig, spec, J, B, RJ["helpers"], RJ["prefix"]); q = np.array([v[:] for v in ROM.posed(o)])
        M = np.array([rig.pose.bones[n].matrix @ rig.data.bones[n].matrix_local.inverted() for n in names])
        q2 = np.einsum("vb,bij,vj->vi", W2, M, np.c_[P2, np.ones(len(P2))])[:, :3]
        r["glb_off"][k] = float(np.linalg.norm(q[near] - q2, axis=1).max()); r["gap"][k] = SKIN.SK.gap(q, R.place)
    out[o.name] = r
def tear(b):                                                                  # one side of one seam place let go
    R = ROM.Rest(b); i = max((i for i in range(len(R.place)) if R.place[i] != i), key=lambda i: b.data.vertices[i].co.z)
    for g in list(b.data.vertices[i].groups): b.vertex_groups[g.group].remove([i])
    b.vertex_groups[RJ["prefix"] + "LeftFoot"].add([i], 1.0, "REPLACE")
keep = SKIN.table(objs[0]); nm = [g.name for g in objs[0].vertex_groups]
def look(): return ROM.run({"dir": D, "lod_renders": False, **J}, bpy.context.scene, rig, objs[0], objs[1:], [], B, RJ["helpers"], RJ["prefix"], {"knee_up_100": poses["knee_up_100"]})["poses"]["knee_up_100"]
tear(objs[1]); r = look(); lod = [r["seam_gap_mm"], r["lod1_seam_gap_mm"]]; tear(objs[0]); out["torn"] = [*lod, look()["seam_gap_mm"]]
W = keep.copy(); z = np.array([v.co.z for v in objs[0].data.vertices]); hi = (z > -0.45) & (z < -0.35); W[hi] = 0; W[hi, nm.index(RJ["prefix"] + "LeftFoot")] = 1   # a band on the wrong bone
SKIN.write(objs[0], nm, W); r = look(); out["over"] = [r["turned_over"], r["turned_over_seen"], r["lod1_turned_over"]]
json.dump(out, open(D + "/look.json", "w"))
'''


@pytest.mark.slow
def test_a_rigged_character_ships_as_it_was_checked(blob, tmp_path):  # noqa: F811
    from hifipushie import artretopo_run as R
    d = tmp_path / "ch"; R.start(str(d), str(blob))
    R.cage(str(d), "A = [az(360 / 16 * k) for k in range(16)]\n"
                   "T = [c.hring(z, A, centre=(0.0, 0.0)) for z in (-0.6, -0.3, 0.0, 0.3, 0.6)]\n"
                   "for a, b in zip(T, T[1:]): c.bridge(a, b)\n"
                   "g = c.cap_grid(T[-1], 6, 2, lambda i, j, p: c.top(p[0], p[1])); c.fill(g, 6, 2)\n"
                   "b = c.cap_grid(T[0], 6, 2, lambda i, j, p: c.bottom(p[0], p[1])); c.fill(b, 6, 2)\n"
                   "c.seam([t[8] for t in T], closed=False); c.seam(T[0]); c.seam(T[-1]); c.seam(T[2])\n")
    S.press(str(d)); S.bake(str(d), res=128); S.fill(str(d)); S.assemble(str(d))
    joints = {"hips": [0, 0, -0.3], "spine": [0, 0, -0.15], "spine1": [0, 0, 0.0], "spine2": [0, 0, 0.15],
              "neck": [0, 0, 0.4], "head": [0, 0, 0.5], "head_top": [0, 0, 0.75], "clavicle": [0.02, 0, 0.35],
              "shoulder": [0.2, 0, 0.35], "elbow": [0.25, 0, 0.1], "wrist": [0.27, 0, -0.1], "hand_end": [0.28, 0, -0.15],
              "hip": [0.1, 0, -0.35], "knee": [0.1, 0, -0.55], "ankle": [0.1, 0, -0.7], "toe": [0.1, -0.05, -0.75],
              "toe_end": [0.1, -0.1, -0.78]}
    info = S.rig(str(d), joints); w = work(str(d)); (tmp_path / "look.py").write_text(LOOK)
    assert info["skin"]["over_4_before"] > 0, "the character no longer needs the limit: this test shows nothing"
    r = subprocess.run([render.BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(tmp_path / "look.py"), "--",
                        str(w), str(HERE.parent / "src" / "hifipushie")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    got = json.loads((w / "look.json").read_text()); torn = got.pop("torn"); over = got.pop("over"); assert len(got) == 2      # the body, LOD1
    assert got["body"]["doubles"] > 0, "no seam left cut in the body: this test shows nothing"
    for name, g in got.items():
        assert g["max_bones"] <= 4, name
        assert g["rest_off"] < 1e-5 and max(g["glb_off"].values()) < 5e-6, (name, g["glb_off"])     # blend and glb alike
        assert max(g["gap"].values()) < 1e-6, (name, g["gap"])
    assert torn[0] == 0 and torn[1] > 5 and torn[2] > 5   # the check names a seam that opens
    assert over[0] > 0 and 0 < over[1] <= over[0] and over[2] == 0, over       # and skin turned inside out
    assert info["skin"]["turned_over"] < 0.1 * info["skin"]["turned_over_before"], info["skin"]
    rom = S.rom(str(d), poses=["arms_up_150", "crouch"], close_ups=False); said = (w / "rom_final.txt").read_text()
    assert all(p["seam_gap_mm"] == 0 and p["lod1_seam_gap_mm"] == 0 and p["turned_over_seen"] <= p["turned_over"] for p in rom["poses"].values())
    assert {k: v["over_4"] for k, v in rom["skin"].items()} == dict.fromkeys(got, 0)
    assert ("TURNED OVER" in said) == any(p["turned_over"] for p in rom["poses"].values())
    assert "seam_gap_mm" in said and "more than four" not in said


def test_a_low_detail_vertex_copies_the_sheet_that_looks_its_way():
    """a lid's shell 3 mm under the brow's underside, 1 mm from it in the coarser copy"""
    from hifipushie.artretopo_skin import facing
    lid, under, brow = (0.003, [0, -1, 0], 1.0), (0.001, [0, 1, 0], 0.0), (0.0015, [0, -1, 0.1], 0.0)
    assert facing([0, -1, 0], [brow, under, lid], 1.0) == 2 and facing([0, -1, 0], [brow, under, lid], 0.0) == 0
    assert facing([0, -1, 0], [brow, under, lid]) == 0 and facing([0, 1, 0], [brow, under, lid]) == 1      # an older press: no groups
    assert facing([1, 0, 0], [lid, under]) == 1 and facing([1, 0, 0], []) is None


def test_a_low_detail_lip_finds_itself_and_not_the_lip_it_touches():
    """an upper lip that sags onto a flat lower one: subdividing lifts it off, and the nearest fine vertex to its lowest is the other lip's"""
    from scipy.spatial import cKDTree

    from hifipushie.artretopo_land import smoothed
    x, y = (g.ravel() for g in np.meshgrid(np.arange(9.0), np.arange(9.0))); F = np.array([[k, k + 1, k + 10, k + 9] for k in range(72) if k % 9 < 8])
    V = np.vstack([np.c_[x, y, 0.02 + 0.15 * ((x - 4) ** 2 + (y - 4) ** 2)], np.c_[x, y, 0 * x]]); fine = smoothed(V, np.vstack([F, F + 81]), 2)[0]
    within = np.nonzero((np.minimum(x, y) > 1) & (np.maximum(x, y) < 7))[0]; twin = SK.twins(V, fine); wrong = cKDTree(fine).query(V)[1]
    assert (twin[within] == within).all() and np.allclose(fine[wrong[40]][2], 0, atol=1e-6) and fine[40][2] > 0.03       # vertex 40: the lowest
    assert (SK.twins(V, np.random.default_rng(0).permutation(fine)) == -1).all() and (SK.twins(V, fine[:20]) == -1).all()
