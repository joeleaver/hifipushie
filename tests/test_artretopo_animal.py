"""Artist retopo: a skeleton given as named bones (artretopo_skeleton, _animal, _given, _unturned): what is read from the bones, what is
refused, the poses, and the file's joints left as they were given. The slow tests take a small made-up four-legged figure of boxes through
the real steps: cage, press, the early rig and its attachment poses, then a finished body with a loose piece, facing -z."""
import json

import numpy as np
import pytest
from skimage.measure import marching_cubes

from hifipushie import artretopo_animal as A
from hifipushie import artretopo_given as G
from hifipushie import artretopo_made as made
from hifipushie import artretopo_poses as PO
from hifipushie import artretopo_run as R
from hifipushie import artretopo_skeleton as K
from hifipushie import artretopo_steps as S
from hifipushie import artretopo_unturned as U
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_state import work

B = lambda name, parent, *head, **more: {"name": name, "parent": parent, "head": list(head), **more}
LEFT = [B("root", None, 0, 0, 0), B("body", "root", 0, 0.35, 0.85), B("chest", "body", 0, 0, 0.85), B("neck_01", "chest", 0, -0.45, 0.9),
        B("skull", "neck_01", 0, -0.7, 0.9), B("skull_end", "skull", 0, -0.88, 0.9),
        B("tail_01", "body", 0, 0.45, 0.95), B("tail_02", "tail_01", 0, 0.62, 0.95), B("tail_end", "tail_02", 0, 0.78, 0.95),
        B("fore.L_01", "chest", 0.15, -0.4, 0.68), B("fore.L_02", "fore.L_01", 0.15, -0.4, 0.45), B("fore.L_03", "fore.L_02", 0.15, -0.4, 0.2),
        B("fore.L_end", "fore.L_03", 0.15, -0.4, 0.02),
        B("rear.L_01", "body", 0.15, 0.4, 0.68), B("rear.L_02", "rear.L_01", 0.15, 0.4, 0.45), B("rear.L_03", "rear.L_02", 0.15, 0.4, 0.2),
        B("rear.L_end", "rear.L_03", 0.15, 0.4, 0.02)]
MARKERS = {"skull_end", "tail_end", "fore.L_end", "fore.R_end", "rear.L_end", "rear.R_end"}
BOXES = [((-2, 2), (-5, 5), (6, 10)), ((-1, 1), (-9, -5), (8, 10)), ((-1, 1), (5, 8), (9, 10)),         # tenths of a metre: trunk, neck and head, tail,
         *(((x, x + 1), y, (0, 6)) for x in (-2, 1) for y in ((-5, -3), (3, 5)))]                      # the four legs
_CAGE = ("BOXES = %r\n"
         "cells = {(x, y, z) for X_, Y_, Z_ in BOXES for x in range(*X_) for y in range(*Y_) for z in range(*Z_)}\n"
         "at = {}\n"
         "def v(p):\n"
         "    if p not in at: at[p] = c.add([q / 10 for q in p])\n"
         "    return at[p]\n"
         "for q in sorted(cells):\n"
         "    for k in range(3):\n"
         "        for s in (0, 1):\n"
         "            n = list(q); n[k] += 2 * s - 1\n"
         "            if tuple(n) in cells: continue\n"
         "            i, j = (k + 1) %% 3, (k + 2) %% 3; ring = []\n"
         "            for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):\n"
         "                p = list(q); p[k] += s; p[i] += a; p[j] += b; ring.append(v(tuple(p)))\n"
         "            c.quad(*(ring if s else ring[::-1]))\n") % (BOXES,)


def _joint(sk, what):
    return {n for n, w in sk["parts"]["joint"].items() if w == what}


def test_the_parts_are_read_from_where_the_bones_lie():
    sk = K.resolve(LEFT, lambda P: P[:, 2] > 0.01); by = {b["name"]: b for b in sk["bones"]}
    assert len(by) == 25 and by["rear.R_02"]["head"] == [-0.15, 0.4, 0.45] and by["rear.R_02"]["parent"] == "rear.R_01" and by["fore.L_01"]["pair"] == "fore.R_01"
    assert {n for n, b in by.items() if not b["skin"]} == MARKERS | {"root"}
    names = [b["name"] for b in sk["bones"]]; assert all(b["parent"] is None or names.index(b["parent"]) < names.index(b["name"]) for b in sk["bones"])
    assert _joint(sk, "knee") == {"fore.L_03", "fore.R_03"} and _joint(sk, "hock") == {"rear.L_03", "rear.R_03"} and _joint(sk, "stifle") == {"rear.L_02", "rear.R_02"}
    p = sk["parts"]; assert p["head"] == "skull" and p["tail"] == ["tail_01", "tail_02"] and p["spine"] == ["chest"] and "neck_01" in p["neck"]
    assert by["fore.L_01"]["tail"] == by["fore.L_02"]["head"]                                        # a bone ends where the next of its name starts
    whole = [{k: b[k] for k in ("name", "parent", "head")} for b in sk["bones"]]                     # both sides given, in any order: the same skeleton
    assert {b["name"]: b["head"] for b in K.resolve(whole[::-1])["bones"]} == {n: b["head"] for n, b in by.items()}


@pytest.mark.parametrize("change, says", [
    (lambda b: b + [b[0]], "twice"), (lambda b: b + [B("x", "nobody", 0, 0, 0.8)], "nobody"), (lambda b: b[1:], "'root' is not among"),
    (lambda b: b + [B("p", "q", 0, 0, 0.8), B("q", "p", 0, 0, 0.8)], r"in a circle: \['p', 'q'\]"), (lambda b: b + [B("two", None, 0, 0, 0.8)], r"here 2: \['root', 'two'\]"),
    (lambda b: [{**b[0], "parent": "body"}, *b[1:]], "here 0.*in a circle"), (lambda b: b + [B("x", ["body"], 0, 0, 0.8)], "name of one bone"), (lambda b: b + [B("x", "body", 0, 0)], "x, y, z"),
    (lambda b: b + [B("x", "body", 0, 0, 0.8, roll=3)], "roll"), (lambda b: b + [B("x", "body", 0, 0, float("nan"))], "metres"),
    (lambda b: b + [B("x" * 64, "body", 0, 0, 0.8)], "63 bytes"), (lambda b: [], "a list"), (lambda b: b + [B("x", "body", 0, 0, 0.8, skin=False, group="g")], "group"),
    (lambda b: [{**q, "head": [-q["head"][0], -q["head"][1], q["head"][2]]} for q in b], "half round"),
    (lambda b: [{**q, "head": [q["head"][0], q["head"][1], q["head"][2] + 5]} for q in b], "sculpt's frame")])
def test_a_skeleton_that_cannot_be_is_refused(change, says):
    with pytest.raises(ValueError, match=says):
        K.resolve(change([dict(b) for b in LEFT]), lambda P: (P[:, 2] > 0.01) & (P[:, 2] < 1))


def _both():
    return [{k: b[k] for k in ("name", "parent", "head")} for b in K.resolve(LEFT)["bones"]]


def _named(bones, swap):
    new = lambda n: n and next((n.replace(a, b) for a, b in swap if a in n), n)
    return [{**b, "name": new(b["name"]), "parent": new(b["parent"])} for b in bones]


@pytest.mark.parametrize("change, alone", [
    (lambda b: [{**q, **({"tail": [-0.15, -0.4, 0.02]} if q["name"] == "fore.R_02" else {})} for q in b if q["name"] not in ("fore.R_03", "fore.R_end")], "fore.L_03"),                    # one bone missing
    (lambda b: [q for q in b if not q["name"].startswith("fore.R")], "fore.L_01"),                             # a whole leg
    (lambda b: _named(b, [("fore.R", "foer.R")]), "foer.R_01"),                                                # misspelt
    (lambda b: [q for q in b if ".L" not in q["name"]], "rear.R_01"),                                          # right ones only
    (lambda b: _named(b, [("fore.L", "forea"), ("fore.R", "foreb")]), "foreb_01")])                            # names that say no side
def test_a_bone_without_its_fellow_is_said_and_no_gait_is_claimed(change, alone):
    sk = K.resolve(change(_both())); P, skipped = A.poses(sk)
    assert any(alone in n for n in sk["notes"]) and any("trot" in s and "leap" in s for s in skipped) and not {"trot", "leap_gather", "leap_reach"} & set(P)
    side = {b["name"]: b["head"][0] for b in sk["bones"]}
    for k in ("front_side_20", "hind_side_25"):                                                                # out from the body, whichever leg it is
        (n, _, deg), = P[k]; assert deg * side[n] < 0


def test_a_legs_two_letters_are_a_side():
    fl = _named(_both(), [("fore.L", "leg_FL"), ("fore.R", "leg_FR"), ("rear.L", "leg_RL"), ("rear.R", "leg_RR")]); sk = K.resolve(fl); P, skipped = A.poses(sk)
    assert K.resolve(_both())["notes"] == [] == sk["notes"] and {b for b, *_ in P["trot"]} >= {"leg_FL_01", "leg_FR_01", "leg_RL_01", "leg_RR_01"} and not any("trot" in s for s in skipped)
    assert sk["parts"]["front"] == [["leg_FL_01", "leg_FL_02", "leg_FL_03"]] and K.said(sk)["pairs"] == 8
    lr = {b["name"]: b["pair"] for b in K.resolve(_named(fl, [("leg_RL", "leg_LR")]))["bones"]}; assert lr["leg_RR_01"] == "leg_LR_01" and lr["leg_LR_01"] == "leg_RR_01"
    back = [{**b, "head": [-b["head"][0], -b["head"][1], b["head"][2]]} for b in fl]
    for bones in (back, [b for b in back if "FR" not in b["name"]]):                                           # turned backwards, with a fellow or without
        with pytest.raises(ValueError, match="half round"):
            K.resolve(bones)
    assert [K.other(n) for n in ("fl_01", "legL", "hipHL2", "frontLeftLeg", "skull", "Flank", "HLeg", "curl", "rb_hips")] == ["fr_01", "legR", "hipHR2", "frontRightLeg", None, None, None, None, None]


def test_the_view_is_wide_only_for_what_stands_on_four_feet(tmp_path):
    def body(boxes):
        P = [np.stack(np.meshgrid(*[np.linspace(a / 10, b / 10, 9) for a, b in box], indexing="ij"), -1).reshape(-1, 3) for box in boxes]; V = np.concatenate(P)
        Mesh(V, [[0, 1, 2]], weld=False); write_ply(tmp_path / "high.ply", V, np.array([[0, 1, 2]]), np.full((len(V), 4), 200, np.uint8)); return V
    V = body(BOXES); assert S.framing(tmp_path)["scale"] == pytest.approx(1.15 * np.ptp(V[:, 1]), abs=1e-3)
    tall = 1.15 * np.ptp(V[:, 2]); assert S.framing(tmp_path, figure=False)["scale"] == pytest.approx(tall, abs=1e-3)      # (a hard-surface object)
    tailed = [((-2, 2), (-2, 2), (4, 10)), ((-2, -1), (-2, 1), (0, 4)), ((1, 2), (-2, 1), (0, 4))]
    for tail in (((-0.3, 0.3), (2, 12), (5, 6)), ((-0.3, 0.3), (2, 12), (0, 1))):                                         # two legs and a tail, held up or dragged
        body([*tailed, tail]); assert S.framing(tmp_path)["scale"] == pytest.approx(1.15, abs=1e-3)


@pytest.mark.parametrize("boxes", [
    [((-3, 3), (-8, 8), (1, 4)), ((-1, 1), (8, 24), (0, 2)), *(((x, x + 1), y, (0, 2)) for x in (-4, 3) for y in ((-6, -5), (5, 6)))],       # its tail along the ground
    [b for b in BOXES if b[0] != (1, 2) or b[1] != (-5, -3)] + [((1, 2), (-5, -3), (3, 6))]])                                               # one forefoot held up
def test_the_view_is_wide_with_a_tail_on_the_ground_or_a_foot_up(tmp_path, boxes):
    V = np.concatenate([np.stack(np.meshgrid(*[np.linspace(a / 10, b / 10, 9) for a, b in box], indexing="ij"), -1).reshape(-1, 3) for box in boxes])
    write_ply(tmp_path / "high.ply", V, np.array([[0, 1, 2]]), np.full((len(V), 4), 200, np.uint8)); assert S.framing(tmp_path)["scale"] == pytest.approx(1.15 * np.ptp(V[:, 1]), abs=1e-3)


def test_only_a_bone_asked_for_by_name_is_taken_as_given():
    P = {"props": [{"type": "sphere"}, {"name": "bell", "bone": "neck_01"}], "cut_parts": [{"name": "a", "bone": "Head", "asked": False}, {"name": "b", "bone": "Head", "asked": True},
                                                                                         {"name": "old", "bone": "Head"}, {"name": "old_jaw", "bone": "Jaw"}]}
    assert K.asked(P) == {"bell": "neck_01", "b": "Head", "old_jaw": "Jaw"}


def test_shape_keys_turn_with_the_body(tmp_path):
    V = np.array([[0.1, 0.2, 0.3], [0.5, 0.2, 0.3], [0.1, 0.9, 0.4]], "<f4"); move = np.array([[0.01, 0.02, 0.03]] * 3, "<f4"); at = np.array([1], "<u2"); raw = b""; views = []
    J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}], "nodes": [{"name": "root", "translation": [0, 0, 0]}, {"name": "b", "mesh": 0, "skin": 0}]}
    for D in (V, move, at, move[:1], np.eye(4, dtype="<f4")):
        views.append({"buffer": 0, "byteOffset": len(raw), "byteLength": D.nbytes}); raw += D.tobytes() + b"\0" * (-D.nbytes % 4)
    acc = lambda n, kind="VEC3", **k: {"componentType": 5126, "count": n, "type": kind, **k}
    J.update(buffers=[{"byteLength": len(raw)}], bufferViews=views, skins=[{"joints": [0], "inverseBindMatrices": 3}], accessors=[
        acc(3, bufferView=0, min=V.min(0).tolist(), max=V.max(0).tolist()), acc(3, bufferView=1, min=move[0].tolist(), max=move[0].tolist()),
        acc(3, sparse={"count": 1, "indices": {"bufferView": 2, "componentType": 5123}, "values": {"bufferView": 3}}), acc(1, "MAT4", bufferView=4)],
        meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "targets": [{"POSITION": 1}, {"POSITION": 2}]}]}])
    U.write(tmp_path / "k.glb", J, raw); U.rewrite(tmp_path / "k.glb", [{"name": "root", "parent": None, "head": [0, 0, 0]}], True); J, B_ = U.read(tmp_path / "k.glb")
    turn = [-1, 1, -1]; assert np.allclose(U.table(J, B_, 0), V * turn) and np.allclose(U.table(J, B_, 1), move * turn)
    assert np.allclose(np.frombuffer(bytes(B_), "<f4", 3, views[3]["byteOffset"]), move[0] * turn)
    for k, D in ((0, V), (1, move)):
        assert np.allclose(J["accessors"][k]["min"], (D * turn).min(0)) and np.allclose(J["accessors"][k]["max"], (D * turn).max(0))


def test_the_poses_are_an_animals_and_what_is_for_people_is_said():
    sk = K.resolve(LEFT); P, skipped = A.poses(sk)
    assert {"front_fold", "knee_90", "hock_60", "stifle_60", "neck_down_50", "tail_up_60", "trot", "leap_reach"} <= set(P)
    assert any("ears" in s for s in skipped) and any("jaw" in s for s in skipped) and not any("legs" in s for s in skipped)
    assert P["knee_90"] == [("fore.L_03", (1, 0, 0), 90)] and P["hock_60"][0][2] < 0 < P["stifle_60"][0][2] and P["elbow_60"][0][2] < 0       # back; forward; back; forward
    assert {b for b, *_ in P["trot"]} >= {"fore.L_01", "fore.R_01", "rear.L_01", "rear.R_01"}
    J = {"skeleton": sk}; assert set(PO.standard(J)) == set(P) and PO.expand_names(["attach"], J)[:1] != [] and "arms_up_150" not in PO.standard(J)
    turn = PO.mirrored([("fore.L_01", (0, 1, 0), -20)], J); assert turn == [("fore.R_01", (0, -1, 0), -20)]
    assert PO.gate(J) == {"front_fold", "hind_fold"}


def test_a_sideways_sway_moves_and_turns_no_way_twice():
    """a middle bone's own turn and its mirror image, one after the other, stand still"""
    P, _ = A.poses(K.resolve(LEFT + [B("bag", "body", 0, 0.2, 0.65), B("bag_end", "bag", 0, 0.2, 0.5)]))
    assert [e[0] for e in P["bag_sway_25"]] == ["bag"] and [e[0] for e in P["bag_swing_25"]] == ["bag"]


def test_more_legs_or_none():
    mid = [B("mid.L_01", "body", 0.15, 0, 0.68), B("mid.L_02", "mid.L_01", 0.15, 0, 0.3), B("mid.L_end", "mid.L_02", 0.15, 0, 0.02)]
    P, _ = A.poses(K.resolve(LEFT + mid)); assert {b for b, *_ in P["mid1_forward_30"]} <= {"mid.L_01", "mid.R_01"} and "front_fold" in P
    snake = K.resolve([B(f"s_{k}", f"s_{k - 1}" if k else None, 0, 0.5 - 0.1 * k, 0.1) for k in range(8)] + [B("s_end", "s_7", 0, -0.3, 0.1)]); P, skipped = A.poses(snake)
    assert any("front legs" in s for s in skipped) and any("hind legs" in s for s in skipped) and A.gate(snake) and A.gate(snake) <= set(P)


def _glb(path, objects, extra=None):
    """a .glb of [(name, points in glTF's axes, triangles)]"""
    J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(objects)))}], "nodes": [], "meshes": [], "accessors": [], "bufferViews": []}; raw = b""
    for n, V, F in objects:
        V = np.asarray(V, "<f4"); a = len(J["accessors"])
        N = np.zeros_like(V); T = V[np.asarray(F)]; c = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        for k in range(3):
            np.add.at(N, np.asarray(F)[:, k], c)
        N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
        for D, kind, comp in ((V, "VEC3", 5126), (N, "VEC3", 5126), (V[:, :2], "VEC2", 5126), (np.asarray(F, "<u4").reshape(-1, 1), "SCALAR", 5125)):
            J["bufferViews"].append({"buffer": 0, "byteOffset": len(raw), "byteLength": D.nbytes}); raw += D.tobytes()
            J["accessors"].append({"bufferView": len(J["bufferViews"]) - 1, "componentType": comp, "count": len(D), "type": kind, **({"min": V.min(0).tolist(), "max": V.max(0).tolist()} if D is V else {})})
        J["nodes"].append({"name": n, "mesh": len(J["meshes"])}); J["meshes"].append({"primitives": [{"attributes": {"POSITION": a, "NORMAL": a + 1, "TEXCOORD_0": a + 2}, "indices": a + 3}]})
    J["buffers"] = [{"byteLength": len(raw)}]; J.update(extra or {}); U.write(path, J, raw); return path


def test_the_finished_body_must_be_the_pressed_one(tmp_path):
    V = np.random.default_rng(1).uniform(-1, 1, (300, 3)) * [0.2, 0.9, 0.5]; low = Mesh(V, [[0, 1, 2]], weld=False)
    G.same_skin(V, low, False, "b.glb"); G.same_skin(V * [-1, -1, 1], low, True, "b.glb")
    with pytest.raises(ValueError, match='facing="-z"'):
        G.same_skin(V * [-1, -1, 1], low, False, "b.glb")
    with pytest.raises(ValueError, match="not the body pressed here"):
        G.same_skin(V * [1, 1, 1.3], low, False, "b.glb")
    with pytest.raises(ValueError, match="skeleton or clips"):
        G.points(_glb(tmp_path / "c.glb", [("body", V, [[0, 1, 2]])], {"animations": [{}]}))


def test_two_legs_or_named_bones_not_both(tmp_path):
    with pytest.raises(ValueError, match="joints"):
        S.rig(str(tmp_path), {"hips": [0, 0, 1]}, bones=LEFT)
    with pytest.raises(ValueError, match="bones"):
        S.rig(str(tmp_path), {"hips": [0, 0, 1]}, facing="-z")


# ---- Blender
def _figure(path):
    lo = np.array([-0.32, -1.02, -0.12]); h = 0.02; n = np.ceil((np.array([0.32, 0.92, 1.12]) - lo) / h).astype(int)
    P = np.stack(np.meshgrid(*[lo[k] + h * np.arange(n[k]) for k in range(3)], indexing="ij"), -1); f = np.full(P.shape[:3], 9.0); r = 0.03
    for box in BOXES:
        a, b = np.array(box, float).T / 10; q = np.abs(P - (a + b) / 2) - (b - a) / 2 + r
        f = np.minimum(f, np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0) - r)
    V, F, _, _ = marching_cubes(f, 0); V = V * h + lo
    if Mesh(V, F, weld=False).signed_volume() < 0:
        F = F[:, ::-1]
    write_ply(path, V, F, np.full((len(V), 4), 200, np.uint8)); return path


def _skin(path):
    J, B_ = U.read(path); names = [J["nodes"][i]["name"] for i in J["skins"][0]["joints"]]
    p = max((q["attributes"] for m in J["meshes"] for q in m["primitives"] if "JOINTS_0" in q["attributes"]), key=lambda a: J["accessors"][a["POSITION"]]["count"])
    P, I, w = (U.table(J, B_, p[k]) for k in ("POSITION", "JOINTS_0", "WEIGHTS_0")); W = np.zeros((len(P), len(names))); np.add.at(W, (np.arange(len(P))[:, None], I), w)
    return J, B_, names, np.array(P, float), W


def _rests(J, B_, bones, sign):
    """the file's joints are the bones given: names, parents, places, no turn; and the skin stands still at rest"""
    N = J["nodes"]; at = {n["name"]: i for i, n in enumerate(N)}; up = {c: i for i, n in enumerate(N) for c in n.get("children", [])}; M = U.worlds(J)
    assert set(at) >= {b["name"] for b in bones} and {N[i]["name"] for i in J["skins"][0]["joints"]} == {b["name"] for b in bones}
    for b in bones:
        i = at[b["name"]]; x, y, z = b["head"]
        assert (N[up[i]]["name"] if i in up else None) == b["parent"] and not {"rotation", "matrix", "scale"} & set(N[i]), b["name"]
        assert np.abs(M[i][:3, 3] - [sign * x, z, -sign * y]).max() < 1e-6, b["name"]
    I = U.table(J, B_, J["skins"][0]["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    assert max(np.abs(M[i] @ m - np.eye(4)).max() for i, m in zip(J["skins"][0]["joints"], I)) < 1e-5


@pytest.mark.slow
def test_a_four_legged_cage_rigged_early(tmp_path):
    d = tmp_path / "beast"; R.start(str(d), str(_figure(tmp_path / "s.ply")), align=False); R.cage(str(d), _CAGE); S.press(str(d)); w = work(str(d))
    whole = [{k: b[k] for k in ("name", "parent", "head")} for b in K.resolve(LEFT)["bones"]]
    # the pressed cage itself: the attachment test, which opens the cage gate
    out = S.rig(str(d), bones=LEFT); assert out["bones"] == 25 and out["skeleton"]["head"] == "skull"
    J, B_, names, P, W = _skin(w / "rigged.glb"); _rests(J, B_, whole, 1)
    rom = S.rom(str(d), poses=["attach"], close_ups=False); assert set(rom["poses"]) == {"rest", *A.attach(K.resolve(LEFT))} and made.read(w)["attached"] is True
    assert "arms_*" in (w / "rom_final.txt").read_text() and "NOT RUN" in (w / "rom_final.txt").read_text()
    with pytest.raises(ValueError, match="again after"):
        S.lod(str(d))
    # each part follows its own bones, and nothing hangs on a marker
    share = lambda on, *b: W[on][:, [names.index(q) for q in b]].sum(1)
    x, z, y = P[:, 0], P[:, 1], -P[:, 2]
    assert share((x > 0) & (z < 0.08) & (y < 0), "fore.L_03").min() > 0.7 and share((x < 0) & (z < 0.08) & (y > 0), "rear.R_03").min() > 0.7
    assert share(y < -0.85, "skull").min() > 0.7 and share(y > 0.75, "tail_02").min() > 0.7 and W[:, [names.index(m) for m in MARKERS | {"root"}]].max() == 0
    assert (W > 0).sum(1).max() <= 4 and np.abs(W.sum(1) - 1).max() < 1e-3


@pytest.mark.slow
def test_a_finished_four_legged_body_to_its_lod_and_report(tmp_path):
    d = tmp_path / "beast"; R.start(str(d), str(_figure(tmp_path / "s.ply")), align=False); R.cage(str(d), _CAGE); S.press(str(d)); w = work(str(d))
    whole = [{k: b[k] for k in ("name", "parent", "head")} for b in K.resolve(LEFT)["bones"]]
    S.bake(str(d), 256); S.fill(str(d)); S.assemble(str(d)); S.compare(str(d))                          # (LOD and report take only the finished character)
    # a finished body: turned to face -z, a loose piece on it (a tag on the head's side) and a LOD1 of its own
    low = Mesh.load(w / "low.ply"); half = low.V[:, [0, 2, 1]] * [-1, 1, 1]; box = np.array([[a, b, c] for a in (0, 1) for b in (0, 1) for c in (0, 1)]) * 0.03 + [-0.13, 0.9, -0.75]
    hoof = (box - box.mean(0)) * 2 + [-0.15, 0.05, -0.52]                                            # a piece of its own, a node: on the front of the left forefoot
    tri = np.array([[f[0], f[k], f[k + 1]] for f in low.F for k in range(1, len(f) - 1)])
    q = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    f = _glb(tmp_path / "done.glb", [("skull", np.r_[half, box], np.r_[tri, q + len(half)]), ("lod1", half, tri), ("hoof", hoof, q)])
    with pytest.raises(ValueError, match='facing="-z"'):
        S.rig(str(d), bones=LEFT, mesh=str(f))
    out = S.rig(str(d), bones=LEFT, mesh=str(f), facing="-z"); piece = out["loose_pieces"]; assert [p["bone"] for p in piece] == ["skull"] and out["file"]["renamed"] == {"body": "body_mesh"}
    assert out["props"] == {"hoof": "fore.L_03"} and any("hoof" in t and "fore.L_03" in t for t in out["props_placed"])
    J, B_, names, P, W = _skin(w / "rigged.glb"); _rests(J, B_, whole, -1)
    tag = np.abs(P[:, None] - box[None]).max(2).min(1) < 1e-5; assert tag.sum() >= 8 and (W[tag][:, names.index("skull")] == 1).all()          # it did not move, and rides one bone whole
    out = S.rig(str(d), bones=LEFT, mesh=str(f), facing="-z", rides=[{"at": [0.115, -0.735, 0.915], "bone": "neck_01"}]); assert out["loose_pieces"][0]["asked"] and out["loose_pieces"][0]["bone"] == "neck_01"
    rom = S.rom(str(d), poses=["knee_90", "neck_down_50"]); assert set(rom["poses"]) == {"rest", "knee_90", "neck_down_50"} and (w / "close_rom.jpg").exists()
    assert all(v["turned_over_seen"] == 0 for v in rom["poses"].values())
    S.lod(str(d)); J, B_, names, P, W = _skin(w / "lod1_rigged.glb"); _rests(J, B_, whole, -1); assert (W > 0).sum(1).max() <= 4
    from hifipushie import artretopo_report
    said = artretopo_report.write(str(d), "what I saw and chose, " * 20, str(tmp_path / "out")); text = "".join(q.read_text() for q in (tmp_path / "out").rglob("*.md")); assert said and "25 bones" in text and "knee_90" in text and "range of motion not run" in text and "mixamo" not in text.lower()
