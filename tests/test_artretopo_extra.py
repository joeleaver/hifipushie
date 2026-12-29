"""Artist retopo: a tail, ears and eyelids as bones (artretopo_extra), what is refused, and the closed-lid check. The sums run without Blender; the slow tests rig a small made-up figure: a body on two legs with a tail
hanging between them, a head with two eyeballs standing out of it and a half shell over each as its lid."""
import json

import numpy as np
import pytest
from skimage.measure import marching_cubes

from hifipushie import artretopo_extra as X
from hifipushie import artretopo_poses as PO
from hifipushie.artretopo_steps import blender

C, R = np.array([0.0785, -0.1395, 0.6]), 0.05              # half out of the head
OUT = [0.8715, 0.4904, 0]                                  # the hinge of an eye that looks straight out of it
EYES = [{"c": (C * [s, 1, 1]).tolist(), "R": R} for s in (1, -1)]
TAIL = [[0.02, 0.1, 0.12], [0.02, 0.17, 0.03], [0.02, 0.2, -0.1], [0.02, 0.2, -0.24]]
J0 = {"hips": [0, 0, 0.1], "spine": [0, 0, 0.17], "spine1": [0, 0, 0.24], "spine2": [0, 0, 0.32], "neck": [0, 0, 0.42], "head": [0, 0, 0.48],
      "head_top": [0, 0, 0.76], "clavicle": [0.03, 0, 0.36], "shoulder": [0.12, 0, 0.36], "elbow": [0.2, 0, 0.36], "wrist": [0.28, 0, 0.36],
      "hand_end": [0.34, 0, 0.36], "hip": [0.08, 0, 0.06], "knee": [0.08, 0, -0.12], "ankle": [0.08, 0, -0.28], "toe": [0.08, -0.05, -0.32],
      "toe_end": [0.08, -0.09, -0.32]}


def test_without_the_optional_joints_nothing_changes():
    assert X.resolve(J0, EYES) == J0 and X.poses(J0) == {} and PO.standard(J0).keys() == {k for k in PO.POSES if k != "mouth_open_20"}


def test_joints_that_would_go_wrong_are_refused():
    bad = [({"lids": {"upper": {}, "c": (C + [0, -0.004, 0]).tolist()}}, EYES, "4.0 mm off the left"), ({"lids": {"upper": {}}}, [], "no left eyeball"),
           ({"lids": {"axis": [0, 0, 1], "upper": {}}}, EYES, "not a hinge"), ({"lids": {"axis": [1, 0, 0]}}, EYES, "one lid or both"),
           ({"lids": {"upper": {"shut": -40}}}, EYES, "both positive"), ({"tail": [[0, 0, 0]]}, [], "2 or more"),
           ({"ears": [[-0.1, 0, 1], [-0.2, 0, 1]]}, [], "LEFT ear")]
    for more, eyes, said in bad:
        with pytest.raises(ValueError, match=said):
            X.resolve({**J0, **more}, eyes)
    assert X.resolve({**J0, "lids": {"upper": {}, "c": [0.1, 0, 1], "R": 0.03}})["lids"]["eyes"]["Right"]["c"] == [-0.1, 0, 1]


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
