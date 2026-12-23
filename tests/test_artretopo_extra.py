"""Artist retopo: a tail, ears and eyelids as bones (artretopo_extra), what follows them, the poses that move them and the
closed-lid check. The sums run without Blender; the slow tests rig a small made-up figure: a body on two legs with a tail
hanging between them, a head with two eyeballs standing out of it and a half shell over each as its lid."""
import json

import numpy as np
import pytest
from skimage.measure import marching_cubes

from hifipushie import artretopo_extra as X
from hifipushie import artretopo_poses as PO
from hifipushie import artretopo_skin as SK
from hifipushie.artretopo_check import check_cage
from hifipushie.artretopo_mesh import Mesh
from hifipushie.artretopo_steps import blender

C, R = np.array([0.0785, -0.1395, 0.6]), 0.05              # half out of the head
OUT = [0.8715, 0.4904, 0]                                  # the hinge of an eye that looks straight out of it
EYES = [{"c": (C * [s, 1, 1]).tolist(), "R": R} for s in (1, -1)]
TAIL = [[0.02, 0.1, 0.12], [0.02, 0.17, 0.03], [0.02, 0.2, -0.1], [0.02, 0.2, -0.24]]
J0 = {"hips": [0, 0, 0.1], "spine": [0, 0, 0.17], "spine1": [0, 0, 0.24], "spine2": [0, 0, 0.32], "neck": [0, 0, 0.42], "head": [0, 0, 0.48],
      "head_top": [0, 0, 0.76], "clavicle": [0.03, 0, 0.36], "shoulder": [0.12, 0, 0.36], "elbow": [0.2, 0, 0.36], "wrist": [0.28, 0, 0.36],
      "hand_end": [0.34, 0, 0.36], "hip": [0.08, 0, 0.06], "knee": [0.08, 0, -0.12], "ankle": [0.08, 0, -0.28], "toe": [0.08, -0.05, -0.32],
      "toe_end": [0.08, -0.09, -0.32]}


def _turn(v, axis, deg):
    t = np.radians(deg); a, v = np.asarray(axis, float), np.asarray(v, float)
    return v * np.cos(t) + np.cross(a, v) * np.sin(t) + a * (a @ v) * (1 - np.cos(t))


# ---- the joints
def test_without_the_optional_joints_nothing_changes():
    assert X.resolve(J0, EYES) == J0 and X.poses(J0) == {} and PO.standard(J0).keys() == {k for k in PO.POSES if k != "mouth_open_20"}


@pytest.mark.parametrize("axis", [[1, 0, 0], [-0.946, -0.323, 0], [0, 1, 0]])          # ahead, partly outward, out to the side
def test_a_positive_turn_shuts_every_lid(axis):
    j = X.resolve({**J0, "lids": {"axis": axis, "upper": {}, "lower": {}}}, EYES); by = {e["bone"]: e for e in j["extra"]}
    assert set(by) == {"LeftEyeLid", "LeftEyeLidLow", "RightEyeLid", "RightEyeLidLow"}
    for n, e in by.items():
        d = np.subtract(e["tail"], e["head"]); assert abs(d @ e["x"]) < 1e-9 and d[0] * (1 if "Left" in n else -1) > -1e-9 and d[1] < 1e-9
        assert (_turn(d, e["x"], 30)[2] < 0) == (not n.endswith("Low")), n
        assert np.allclose(e["head"], C * [1 if "Left" in n else -1, 1, 1])                    # the hinge is the ball's centre


def test_joints_that_would_go_wrong_are_refused():
    bad = [({"lids": {"upper": {}, "c": (C + [0, -0.004, 0]).tolist()}}, EYES, "4.0 mm off the left"), ({"lids": {"upper": {}}}, [], "no left eyeball"),
           ({"lids": {"axis": [0, 0, 1], "upper": {}}}, EYES, "not a hinge"), ({"lids": {"axis": [1, 0, 0]}}, EYES, "one lid or both"),
           ({"lids": {"upper": {"shut": -40}}}, EYES, "both positive"), ({"tail": [[0, 0, 0]]}, [], "2 or more"),
           ({"ears": [[-0.1, 0, 1], [-0.2, 0, 1]]}, [], "LEFT ear")]
    for more, eyes, said in bad:
        with pytest.raises(ValueError, match=said):
            X.resolve({**J0, **more}, eyes)
    assert X.resolve({**J0, "lids": {"upper": {}, "c": [0.1, 0, 1], "R": 0.03}})["lids"]["eyes"]["Right"]["c"] == [-0.1, 0, 1]


def test_a_tail_of_any_length_off_the_centre_and_mirrored_ears():
    j = X.resolve({**J0, "tail": TAIL + [[0.1, 0.2, -0.3]], "ears": [[0.05, 0, 0.7], [0.09, 0, 0.8]]}); b = {e["bone"]: e for e in j["extra"]}
    assert [n for n in b if "Tail" in n] == ["Tail1", "Tail2", "Tail3", "Tail4"] and b["Tail1"]["parent"] == "Hips" and b["Tail4"]["parent"] == "Tail3"
    assert b["Tail4"]["tail"] == [0.1, 0.2, -0.3] and b["RightEar1"]["tail"] == [-0.09, 0, 0.8] and b["RightEar1"]["parent"] == "Head"


def test_the_poses_move_them_the_way_they_say():
    j = X.resolve({**J0, "tail": TAIL, "ears": [[0.05, 0, 0.7], [0.06, 0, 0.8]], "lids": {"upper": {"shut": 80}, "lower": {"shut": 20}}}, EYES)
    P = PO.standard(j); tip = np.subtract(TAIL[-1], TAIL[0]); assert {"sit_tail_up", "lids_half", "lids_shut", "lids_wide"} <= set(P)

    def end(name, bone, v):
        for b, a, deg in P[name]:
            if b.startswith(bone):
                v = _turn(v, a, deg)
        return v
    assert end("tail_up_90", "Tail", tip)[2] > 0.1 + tip[2] and end("tail_side_90", "Tail", tip)[0] > 0.1
    for s, g in (("Left", 1), ("Right", -1)):
        ear = np.array([0.01 * g, 0, 0.1]); assert end("ears_back_40", s, ear)[1] > 0.05
        low = end("ears_down_40", s, ear); assert low[2] < 0.09 and low[0] * g > 0.05
    assert {(b, d) for b, _, d in P["lids_shut"]} == {(s + n, d) for s in ("Left", "Right") for n, d in (("EyeLid", 80), ("EyeLidLow", 20))}


# ---- the shares
def test_a_chain_hands_over_from_bone_to_bone():
    S = X.along([[0, 0.01, 0.1], [0, 0, 1.0], [0, 0, 1.5], [0, 0, 9]], [[0, 0, 0], [0, 0, 1], [0, 0, 2]])
    assert np.allclose(S, [[1, 0], [0.5, 0.5], [0, 1], [0, 1]])


def test_the_tail_takes_its_skin_from_the_thighs():
    W = np.array([[0.2, 0.8, 0.0], [0.2, 0.8, 0.0], [0.2, 0.8, 0.0], [0.0, 1.0, 0.0]])            # hips, thigh, tail
    Y = X.give(W, [2], np.array([[0.0], [0.5], [1.0], [1.0]]), 0, leave=[1])
    assert np.allclose(Y, [[0.2, 0.8, 0], [0.5, 0, 0.5], [0, 0, 1], [0, 0, 1]])


def test_kept_bones_survive_the_four_bone_limit():
    rng = np.random.default_rng(1); W = rng.random((40, 8)); W[:, 6:] *= 0.15; W[20:, 6:] = 0; W /= W.sum(1, keepdims=True)
    P = rng.random((40, 3)); M = np.tile(np.eye(4), (2, 8, 1, 1)); M[1, :, :3, 3] = rng.random((8, 3)); E = np.c_[np.arange(39), np.arange(1, 40)]
    free, _ = SK.limit(W, P, E, M); assert not np.allclose(free[:20, 6:], W[:20, 6:])
    X4, _ = SK.limit(W, P, E, M, kept=[6, 7])
    assert np.allclose(X4[:, 6:], W[:, 6:]) and ((X4 > 0).sum(1) <= 4).all() and np.allclose(X4.sum(1), 1)


# ---- the ball and the lid over it
def _shell(r, n=400, seed=2):
    d = np.random.default_rng(seed).normal(size=(n, 3)); d /= np.linalg.norm(d, axis=1)[:, None]; return C + r * d, d


def test_a_lid_drawn_inside_the_ball_is_held_outside_it():
    P, d = _shell(0.99 * R); share = np.where(d[:, 0] > 0, 1.0, 0.0); rad = lambda Q: np.linalg.norm(Q - C, axis=1) / R
    Q = X.over_ball(P, d, share, EYES); on = share > 0
    assert np.allclose(rad(Q)[on], 1 + X.CLEAR) and np.allclose(Q[~on], P[~on])                  # the lid whole, the skin beside it not at all
    assert np.allclose((Q - C) / np.linalg.norm(Q - C, axis=1)[:, None], d)                     # straight out: concentric
    assert np.allclose(rad(X.over_ball(P, -d, share, EYES))[on], 1 - X.CLEAR)                   # the lining, flush with the ball: tucked into it
    deep = C + 0.7 * R * d; assert np.allclose(X.over_ball(deep, d, share, EYES), deep)
    far = C + 1.07 * R * d; assert np.allclose(X.over_ball(far, d, share, EYES), far) and np.allclose(X.over_ball(P, d, share, []), P)
    assert np.allclose(rad(X.over_ball(P * [-1, 1, 1], d * [-1, 1, 1], share, EYES) * [-1, 1, 1])[on], 1 + X.CLEAR)      # each its own ball


def test_the_hand_over_clears_the_ball_when_the_lid_has_turned():
    P, d = _shell(1.0 * R); axis = np.array([1.0, 0, 0]); d = d[(np.abs(d[:, 0]) < 0.2) & (d[:, 2] > 0.5)]; P = C + R * d
    for w in (0.3, 0.5, 0.8):
        turned = lambda Q: np.linalg.norm((1 - w) * (Q - C) + w * np.array([_turn(q, axis, X.SHUT) for q in Q - C]), axis=1).min() / R
        assert turned(P) < 0.97 and turned(X.over_ball(P, -d, np.full(len(P), w), EYES)) > 1.015, w
        low = X.over_ball(P * [1, 1, -1] + [0, 0, 1.2], d, np.full(len(P), w), EYES); assert np.allclose(low, P * [1, 1, -1] + [0, 0, 1.2])     # an upper lid's pocket below the eye is hidden
    edge = X.over_ball(P, d, np.zeros(len(P)), EYES, beside=np.ones(len(P), bool)); assert np.allclose(np.linalg.norm(edge - C, axis=1), R * (1 + X.CLEAR))


def test_the_hand_over_at_a_lids_corner_stays_under_the_skin_beside_the_eye():
    """the skin there lies some 6 % off the ball; held as far out as in the middle (11 %) the corner came through it, a flap, as the lid went down"""
    P, d = _shell(1.0 * R, 4000); d = d[(d[:, 2] > 0.5) & (d[:, 1] < 0.3)]; end = np.abs(d[:, 0]) > 0.7; share = np.where(end, 0.5, 1.0); assert end.sum() > 20
    Q = X.over_ball(C + R * d, d, share, EYES); r = np.linalg.norm(Q - C, axis=1)[end] / R
    turned = np.linalg.norm([0.5 * q + 0.5 * _turn(q, np.array([1.0, 0, 0]), X.SHUT) for q in Q[end] - C], axis=1) / R
    assert r.max() < 1.055 and turned.min() > 0.995, (r.max(), turned.min())


def test_a_reshaped_eyeball_is_no_ball():
    P, d = _shell(R); P[d[:, 2] > 0.4] -= 0.2 * R * d[d[:, 2] > 0.4]                             # drawn in under the brow: still a ball
    c, r = X.sphere_of(P); assert np.allclose(c, C, atol=1e-5) and abs(r - R) < 1e-5
    squashed = C + (P - C) * [1, 0.7, 1.1]; assert X.sphere_of(squashed) is None


# ---- Blender: the figure
def _cap(P, a, b, r):
    a, b = np.array(a, float), np.array(b, float); t = np.clip(((P - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return np.linalg.norm(P - a - t[..., None] * (b - a), axis=-1) - r


def _ball(r, half=False):
    """a sphere of quads (the top half of one: open below)"""
    a, b = np.meshgrid(np.linspace(0.01, np.pi / 2 if half else np.pi - 0.01, 13 if half else 25), np.arange(48) * np.pi / 24, indexing="ij")
    V = r * np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1).reshape(-1, 3); at = lambda i, j: i * 48 + j % 48
    return V, [[at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)] for i in range(len(V) // 48 - 1) for j in range(48)]


def _ply(path, V, F):
    head = f"ply\nformat ascii 1.0\nelement vertex {len(V)}\nproperty float x\nproperty float y\nproperty float z\nelement face {len(F)}\nproperty list uchar int vertex_indices\nend_header\n"
    path.write_text(head + "\n".join(" ".join(f"{x:.6f}" for x in v) for v in V) + "\n" + "\n".join(" ".join(map(str, [len(f), *f])) for f in F) + "\n")


def _figure(d, centre=C, lids=(1.05, 1.05)):
    """low.ply (body + tail in one skin), a lid shell and an eyeball a side"""
    lo, h = np.array([-0.45, -0.3, -0.42]), 0.028; n = np.ceil((np.array([0.45, 0.32, 0.85]) - lo) / h).astype(int)
    P = np.stack(np.meshgrid(*[lo[k] + h * np.arange(n[k]) for k in range(3)], indexing="ij"), -1)
    f = np.minimum(_cap(P, [0, 0, 0.12], [0, 0, 0.36], 0.12), _cap(P, [0, 0, 0.6], [0, 0, 0.62], 0.17))
    for s in (1, -1):
        f = np.minimum(f, np.minimum(_cap(P, [0.08 * s, 0, 0.06], [0.08 * s, 0, -0.32], 0.05), _cap(P, [0.1 * s, 0, 0.36], [0.34 * s, 0, 0.36], 0.04)))
    for a, b in zip(TAIL, TAIL[1:]):
        f = np.minimum(f, _cap(P, a, b, 0.032))
    V, t, _, _ = marching_cubes(f, 0); V = V * h + lo; _ply(d / "low.ply", V, t[:, ::-1])
    for k, (s, side) in enumerate(((1, "L"), (-1, "R"))):                           # the lid: a half shell over the ball's top, shut by a quarter turn
        for name, (v, q), c in ((f"part_lid_{side}_low", _ball(lids[k] * R, True), C), (f"eye_{k}", _ball(R), centre)):
            _ply(d / f"{name}.ply", v + c * [s, 1, 1], q)
    (d / "props.json").write_text(json.dumps({"eyes": EYES, "props": [], "cut_parts": [{"name": "lid_L", "bone": "LeftEyeLid"}, {"name": "lid_R", "bone": "RightEyeLid"}]}))
    return V


def _rig(d, more, groups=None, **fig):
    d.mkdir(); V = _figure(d, **fig)
    if groups:
        (d / "low_groups.json").write_text(json.dumps(groups(V)))
    j = X.resolve({**J0, **more}, EYES); parts = ["eye_0.ply", "eye_1.ply"] + (["part_lid_L_low.ply", "part_lid_R_low.ply"] if "lids" in more else [])
    blender("rig", {"dir": str(d), "joints": j, "source": "low.ply", "parts": parts}, 4)
    return V


def _rom(d, poses):
    blender("posecheck", {"dir": str(d), "poses": poses, "close_ups": False}, 4); return json.loads((d / "rom.json").read_text())


def _glb(d):
    """(bone names, skin points in Blender's axes, shares) of the body in rigged.glb"""
    b = (d / "rigged.glb").read_bytes(); n = int.from_bytes(b[12:16], "little"); g = json.loads(b[20:20 + n]); raw = b[28 + n:]

    def acc(i):
        a = g["accessors"][i]; v = g["bufferViews"][a["bufferView"]]; w = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
        return np.frombuffer(raw, {5121: np.uint8, 5123: np.uint16, 5126: np.float32}[a["componentType"]], a["count"] * w, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, w)
    p = max((q["attributes"] for m in g["meshes"] for q in m["primitives"] if "WEIGHTS_0" in q["attributes"]), key=lambda a: g["accessors"][a["POSITION"]]["count"])
    names = [g["nodes"][i]["name"].split(":")[-1] for i in g["skins"][0]["joints"]]; P, I, w = acc(p["POSITION"]), acc(p["JOINTS_0"]), acc(p["WEIGHTS_0"])
    W = np.zeros((len(P), len(names))); np.add.at(W, (np.arange(len(P))[:, None], I), w)
    return names, np.c_[P[:, 0], -P[:, 2], P[:, 1]], W


def _on_tail(P):
    return np.min([_cap(P, a, b, 0.032) for a, b in zip(TAIL[1:], TAIL[2:])], axis=0) < 0.01


def test_a_tail_or_ears_nothing_would_follow_are_refused():
    tail = X.resolve({**J0, "tail": TAIL}); ears = X.resolve({**J0, "ears": [[0.05, 0, 0.7], [0.09, 0, 0.8]]})
    for j, g, says in ((tail, {}, "`tail`"), (tail, {"tail": [0.0, 0.0], "ear": [1.0]}, "`tail`"), (ears, {"tail": [1.0]}, "`ear`")):
        with pytest.raises(ValueError, match=says):
            X.followed(j, g, [{"name": "comb", "bone": "Head"}])
    assert X.followed(tail, {"tail": [0.0, 1.0]}) == [] == X.followed(J0, {})
    assert "only the piece(s) brush follow" in X.followed(tail, {}, [{"name": "brush", "bone": "Tail2"}])[0]


@pytest.mark.slow
def test_a_tail_moves_by_itself_and_not_with_the_thighs(tmp_path):
    legs = lambda d: (lambda n, P, W: W[_on_tail(P)][:, [k for k, x in enumerate(n) if "Leg" in x or "Foot" in x or "Toe" in x]].sum(1))(*_glb(d))
    _rig(tmp_path / "none", {}); assert legs(tmp_path / "none").max() > 0.5, "the tail no longer follows the legs without bones: this test shows nothing"
    drawn = lambda V: {"tail": X.ramp(-np.min([_cap(V, a, b, 0) for a, b in zip(TAIL, TAIL[1:])], axis=0), -0.05, -0.036).tolist()}
    name = "group"
    d = tmp_path / name; _rig(d, {"tail": TAIL}, drawn); n, P, W = _glb(d); on = _on_tail(P); tail = [k for k, x in enumerate(n) if x.startswith("Tail")]
    assert len(tail) == 3 and legs(d).max() < 0.02 and W[on][:, tail].sum(1).min() > 0.95, name
    assert W[on][:, tail].max(0).min() > 0.5, name                                                                # every bone has skin of its own
    assert (W > 0).sum(1).max() <= 4 and W[(P[:, 2] < -0.25) & (np.abs(P[:, 0]) > 0.075) & (P[:, 1] < 0.03)][:, tail].max() < 0.02, name     # nor the legs the tail
    rom = _rom(d, ["sit", "tail_up_90", "tail_side_90", "sit_tail_up"]); assert set(rom["poses"]) >= {"sit", "tail_up_90", "sit_tail_up"} and "lids" not in rom


@pytest.mark.slow
def test_the_lid_check_says_shut_short_and_off_its_hinge(tmp_path):
    look = lambda d: _rom(d, ["lids_shut"])["lids"]
    _rig(tmp_path / "good", {"lids": {"axis": OUT, "upper": {"shut": 90, "wide": 30}}}); r = look(tmp_path / "good")
    for side in ("Left", "Right"):
        e = r[side]; s = e["seen"]; assert s["shut"] <= X.SEEN and s["wide"] > s["rest"] > s["half"] > 5 and e["lifts_mm"] < 0.1 and e["sinks_mm"] < 0.1 and not e["loose"], (side, e)
    assert len(X.lid_lines(r)) == 2, X.lid_lines(r)                                               # one line an eye: nothing to do
    _rig(tmp_path / "short", {"lids": {"axis": OUT, "upper": {"shut": 60}}}, lids=(1.05, 0.985)); r = look(tmp_path / "short"); said = "\n".join(X.lid_lines(r))
    assert r["Left"]["seen"]["shut"] > 5 and "below the middle" in said and 84 <= r["Left"]["best"]["turn"]["upper"] <= 96 and "Turned further it does" in said, said
    assert max(r["Left"]["through"].values()) == 0 and r["Right"]["through"]["shut"] > 5 and "THE BALL POKES THROUGH THE LID" in said, said      # the right one lies in the ball
    off = C + [0, -0.006, 0.006]                                                                  # the ball is not where the hinge is
    _rig(tmp_path / "off", {"lids": {"axis": OUT, "upper": {"shut": 90}}}, centre=off); r = look(tmp_path / "off"); said = "\n".join(X.lid_lines(r))
    assert r["Left"]["sinks_mm"] > 1 and "CUTS INTO THE BALL" in said and r["Left"]["lifts_mm"] > 1 and "GAPES" in said, said


@pytest.mark.slow
def test_a_lid_in_the_body_skin_follows_its_group_alone(tmp_path):
    """the group's shares arrive as drawn, the two eyes apart; without a group nothing follows, and the check says so"""
    near = lambda V, s: np.linalg.norm(V - C * [s, 1, 1], axis=1) < 1.3 * R
    d = tmp_path / "skin"; _rig(d, {"lids": {"upper": {}, "lower": {}}}, lambda V: {"lid": ((near(V, 1) | near(V, -1)) & (V[:, 2] > C[2])).astype(float).tolist()})
    n, P, W = _glb(d); up = P[:, 2] > C[2] + 1e-4
    for s, side in ((1, "Left"), (-1, "Right")):
        w = W[:, n.index(side + "EyeLid")]; on = near(P, s) & up; assert on.sum() > 10 and np.allclose(w[on], 1) and np.allclose(w[~near(P, s)], 0)
        assert np.allclose(W[:, n.index(side + "EyeLidLow")], 0)
    r = _rom(d, ["rest"])["lids"]; assert r["Left"]["loose"] == ["LeftEyeLidLow"] and "NOTHING FOLLOWS LeftEyeLidLow" in "\n".join(X.lid_lines(r))


def _band(out, inn, a, b):
    """a closed band of a ball about C, a to b degrees from the top, `out` to `inn` radii thick; its seams"""
    n = 48; t = np.radians(np.linspace(a, b, 12)); ring = [(out * R, x) for x in t] + [(inn * R, x) for x in t[::-1]]; m = len(ring)
    V = np.array([[r * np.sin(x) * np.cos(p), r * np.sin(x) * np.sin(p), r * np.cos(x)] for r, x in ring for p in np.arange(n) * 2 * np.pi / n]) + C
    at = lambda i, j: (i % m) * n + j % n; F = [[at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)] for i in range(m) for j in range(n)]
    return V, F, [[at(i, j), at(i, j + 1)] for i in (0, 11, 12, 23) for j in range(n)] + [[at(i, 0), at(i + 1, 0)] for i in range(m)]


@pytest.mark.slow
@pytest.mark.parametrize("lid", [(20, 85), (95, 160)], ids=["upper", "lower"])
def test_a_lid_that_is_its_own_piece_stays_on_its_ball(tmp_path, lid):
    """pressed, it would go out to the brow round it (here a ball 3 cm wider all round)"""
    v, q = _ball(R + 0.028); _ply(tmp_path / "high.ply", v + C, q); v, q, _ = _band(1.05, 0.97, *lid); _ply(tmp_path / "part_lid_L_cage.ply", v, q)
    assert not check_cage(v, q)["faults"]                                               # retopo_press would take it
    blender("press", {"dir": str(tmp_path), "cage": "part_lid_L_cage", "out": "part_lid_L_low", "eyes": EYES, "lid": True, "levels": 1, "after": 0,
                      "centre": C.tolist(), "scale": 0.2}, 4)
    r = np.linalg.norm(Mesh.load(tmp_path / "part_lid_L_low.ply").V - C, axis=1) / R; assert r.max() < 1.08 and (r > 1.02).sum() > 0.4 * len(r)


@pytest.mark.slow
def test_a_lid_that_is_its_own_piece_never_takes_the_eyes_colour(tmp_path):
    """a red lid that shows below a blue brow, a white eyeball going on under both, and past the sculpt's lid by the cage's last 10 degrees:
    the lid is red where it is hidden and where it shows"""
    from PIL import Image

    from hifipushie.artretopo_fill import repair
    from hifipushie.artretopo_mesh import write_ply
    paint = lambda V, c: np.tile((*c, 255), (len(V), 1))
    bv, bf = _ball(R); bv = bv + C; sv, sf, _ = _band(1.05, 1.04, 58, 75); wv, wf, seams = _band(1.6, 1.55, 5, 60); lv, lf, cut = _band(1.05, 0.97, 15, 85)
    V, F, K = [], [], []
    for v, f, c in ((bv, bf, (240, 240, 240)), (sv, sf, (200, 20, 20)), (wv, wf, (20, 20, 200))):
        F += [[i + sum(map(len, V)) for i in q] for q in f]; V.append(v); K.append(paint(v, c))
    write_ply(tmp_path / "high.ply", np.vstack(V), F, np.vstack(K)); write_ply(tmp_path / "high_body.ply", wv, wf, paint(wv, (20, 20, 200)))
    write_ply(tmp_path / "part_lid.ply", sv, sf, paint(sv, (200, 20, 20))); _ply(tmp_path / "low.ply", wv, wf); _ply(tmp_path / "part_lid_low.ply", lv, lf)
    for n, x in {"low_seams": seams, "part_lid_low_seams": cut, "props": {"eyes": EYES[:1], "props": [], "cut": [{"type": "sphere", "c": EYES[0]["c"], "R": R + 0.002}],
                 "cut_parts": [{"name": "lid", "file": "part_lid.ply", "bone": "LeftEyeLid"}]}}.items():
        (tmp_path / f"{n}.json").write_text(json.dumps(x))
    blender("bake", {"dir": str(tmp_path), "high": "high_body.ply", "parts": ["lid"], "res": 256, "extrusion": 0.006, "reach": 0.01, "thin_extrusion": 0.004,
                     "thin_reach": 0.01}, 4)
    (tmp_path / "out").mkdir(); repair(str(tmp_path), "lid", str(tmp_path / "out"), part=True)
    px = np.asarray(Image.open(tmp_path / "out" / "lid_color.png"))[..., :3].astype(int); on = np.asarray(Image.open(tmp_path / "lid_island.png").convert("L")) > 128
    p = px[on]; red = p[:, 0] > 2 * p[:, 1:].max(1); assert red.mean() > 0.99, (red.mean(), p[~red][:5])
