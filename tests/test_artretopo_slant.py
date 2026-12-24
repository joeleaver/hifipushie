"""Artist retopo: an eye set aslant. Its lids' hinge leans, and the cage's lid, the press, the rig and the lid check all turn about that one
hinge (artretopo_extra.hinged). Made-up balls; the lid is drawn in the eye's own frame: along its hinge, and round it from the front up."""
import json

import numpy as np
import pytest

from hifipushie import artretopo_extra as X
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_mesh import Mesh, read_ply
from hifipushie.artretopo_sculpt import Sculpt
from hifipushie.artretopo_steps import blender
from test_artretopo_extra import EYES, J0, OUT, _ball, _figure, _ply, _rom

C, R = np.array([0.1, -0.12, 0.6]), 0.05
MIRROR = np.array([-1.0, 1, 1])


def _axis(deg):
    """the left eye's hinge, its outer corner deg higher than the inner one"""
    a = np.radians(deg); return np.array([np.cos(a), 0, np.sin(a)])


def _up(h):
    """square to a hinge, as far up as may be"""
    u = np.array([0, 0, 1.0]) - h[2] * np.asarray(h); return u / np.linalg.norm(u)


def _eyes(deg, said=True):
    e = [{"c": C.tolist(), "R": R}, {"c": (C * MIRROR).tolist(), "R": R}]
    return [{**e[0], "axis": _axis(deg).tolist()}, e[1]] if said else e


def _ball_at(deg, el, across):
    """points of the unit ball: el degrees round the hinge from the front up, `across` along it (-1 .. 1)"""
    h = _axis(deg); up = np.array([-h[2], 0, h[0]]); e = np.radians(el); s = np.sqrt(1 - across ** 2)
    return across[:, None] * h + (s * np.sin(e))[:, None] * up - (s * np.cos(e))[:, None] * [0, 1.0, 0]


def _turned(w, axis, deg):
    """w, each turned deg (one, or one each) about the axis"""
    a = np.radians(np.broadcast_to(deg, len(w)))[:, None]; return w * np.cos(a) + np.cross(axis, w) * np.sin(a) + np.outer(w @ axis, axis) * (1 - np.cos(a))


def _brow(deg):
    """a brow that is the lid, drawn on the ball itself as subdividing leaves it: whole up to 95 degrees round, then handed over to the head by 130.
    (directions, shares, how far along the hinge)"""
    el, s = (g.ravel() for g in np.meshgrid(np.linspace(15, 130, 60), np.linspace(-0.95, 0.95, 60)))
    share = 1 - X.ramp(el, 95, 130); return _ball_at(deg, el, s), share, s


def _shut(Q, c, share, axis):
    """how far from the ball's centre (x R) the skin lies when the lid has turned shut: each point shared between the head and the lid"""
    w = Q - c; return np.linalg.norm((1 - share)[:, None] * w + share[:, None] * _turned(w, axis, X.SHUT), axis=1) / R


def measure(deg, said=True):
    """[(skin inside the ball when shut: %, deepest mm; how far the skin at the lid's corners stands off the ball at rest: mm)] left, right"""
    d, share, s = _brow(deg); out = []
    for m, turn in ((np.ones(3), _axis(deg)), (MIRROR, _axis(deg) * [1, -1, -1])):
        c = C * m; Q = X.over_ball(c + R * d * m, d * m, share, _eyes(deg, said)); r = _shut(Q, c, share, turn)
        out.append((100 * (r < 0.995).mean(), 1e3 * R * max(0, 1 - r.min()), 1e3 * R * (np.linalg.norm(Q - c, axis=1)[abs(s) > 0.7].max() / R - 1)))
    return np.array(out)


@pytest.mark.parametrize("deg", (0, 15, 30, -20))
def test_a_slanted_lids_skin_clears_the_ball_and_its_corners_stay_down(deg):
    """as a level eye's do: 1 % of the skin half a mm inside the ball, the corners 2 mm off it. Held as if the hinge were level: 7 % at 15 degrees
    and 11 % at 30, 2.3 mm deep, and the corners 5 to 6 mm off, a flap"""
    got = measure(deg); print("slant", deg, got.round(2).tolist()); assert np.allclose(got[0], got[1])            # the two eyes mirrored
    assert np.allclose(got[0], measure(0, False)[0], atol=1e-6) and got[0][0] < 1.1 and got[0][1] < 0.5 and got[0][2] < 2, got


# ---- Cage.lid
def _drawn(c, deg, m=np.ones(3), low=False):
    """a lid as rows round the leaning hinge: root, shell, edge, lining; returns the edge's row"""
    rows = []; s = np.sin(np.radians([-60, -30, 0, 30, 60])); f = -1 if low else 1
    for el, r in ((110, 1.05), (75, 1.05), (12, 1.05), (30, 0.95)):
        rows.append([c.add(C * m + R * r * p * m) for p in _ball_at(deg, np.full(5, f * el), s)])
    for a, b in zip(rows, rows[1:]):
        c.F += [[a[k], a[k + 1], b[k + 1], b[k]] for k in range(4)]
    c.pin(*rows); c.groups["lid_low" if low else "lid"] = {i: 1.0 for r in rows for i in r}; return rows


def lid_slip(deg, m=np.ones(3), low=False, said=True):
    """a lid's edge put on a line that leans as the eye does: how far (mm) the edge and the shell's row beside it slid along the hinge"""
    side = np.linspace(0, 2 * np.pi, 9)[:-1]; ball = [[0, 0, 1.0], [0, 0, -1.0]] + [[np.cos(a), np.sin(a), 0] for a in side]
    tri = [t for k in range(8) for t in ((0, 2 + k, 2 + (k + 1) % 8), (1, 2 + (k + 1) % 8, 2 + k))]
    c = Cage(Sculpt(Mesh(C * m + 0.5 * R * np.array(ball), np.array(tri)))); c.eyes = _eyes(deg, said); rows = _drawn(c, deg, m, low)
    s = np.linspace(-0.8, 0.8, 5); h = _axis(deg); up = np.array([-h[2], 0, h[0]]); f = -1 if low else 1; line = C * m + R * (s[:, None] * h + 0.2 * f * up - 2 * np.array([0, 1.0, 0])) * m
    edge = c.lid(line, C * m, R, "lid_low" if low else "lid"); w = lambda ids: (np.array([c.V[i] for i in ids]) - C * m) * m
    assert sorted(edge) == sorted(rows[2]); E, S = w(edge), w(rows[1] if edge == rows[2] else rows[1][::-1]); lift = E @ up * f - 0.2 * R
    return 1e3 * abs(E @ h - R * s).max(), 1e3 * abs(lift - 0.002).max(), 1e3 * abs(S[2] @ h), 1e3 * (S[2] - E[2]) @ up * f


@pytest.mark.parametrize("low", (False, True))
@pytest.mark.parametrize("deg", (15, 30))
def test_a_slanted_lids_edge_and_the_row_beside_it_go_round_its_own_hinge(deg, low):
    """moved straight up instead, the shell's row slid 3 mm toward a corner at 15 degrees; at 30 the edge was not found"""
    level = lid_slip(0, low=low)
    for m in (np.ones(3), MIRROR):
        got = lid_slip(deg, m, low); print("lid", deg, np.round(got, 3)); assert np.allclose(got, level, atol=1e-6)


# ---- one hinge for all
def _lids(eyes, **more):
    return X.resolve({"lids": {"upper": {}, "lower": {}, **more}}, eyes)


def test_the_bones_turn_about_the_eyes_own_hinge():
    for eyes in (_eyes(30), _eyes(30)[::-1], [_eyes(30, False)[0], {**_eyes(30)[1], "axis": (_axis(30) * -MIRROR).tolist()}]):        # said by either eye, either way along it
        j = _lids(eyes); by = {e["bone"]: np.array(e["x"]) for e in j["extra"]}
        assert np.allclose(by["LeftEyeLid"], _axis(30)) and np.allclose(by["RightEyeLid"], _axis(30) * [1, -1, -1])
        assert np.allclose(by["LeftEyeLidLow"], -_axis(30)) and np.allclose(by["RightEyeLidLow"], -_axis(30) * [1, -1, -1])
        for e in X.hinged(eyes):
            assert np.allclose(e["axis"], j["lids"]["eyes"]["Left" if e["c"][0] > 0 else "Right"]["axis"])                             # the press's is the bones'
    level = _eyes(0, False); assert X.hinged(level) == level and X.hinged(X.hinged(_eyes(30))) == X.hinged(_eyes(30))


def test_two_hinges_that_disagree_are_refused():
    tilt = lambda d: _axis(d).tolist()
    for eyes, axis, says in ((_eyes(0, False), tilt(20), "leans 20 degrees .*a level one"), (_eyes(30), [1, 0, 0], "leans 30 degrees .*the eye's own"),
                             (_eyes(30), tilt(-30), "leans 60 degrees")):
        with pytest.raises(ValueError, match=says):
            _lids(eyes, axis=axis)
    both = _eyes(30); both[1]["axis"] = tilt(30)                                     # the left eye's, copied: the right one leans the other way
    with pytest.raises(ValueError, match="no mirror images"):
        X.hinged(both)
    with pytest.raises(ValueError, match="not a hinge"):
        X.hinged([{"c": C.tolist(), "R": R, "axis": [0, 0, 1]}])
    assert _lids(_eyes(30), axis=tilt(32)) and _lids(_eyes(0, False), axis=[0.88, 0.47, 0]) and _lids([], axis=tilt(20), c=C.tolist(), R=R)      # close enough; turned, not leaning; no eye known


def test_the_line_between_one_hinge_and_two():
    for d in (4.5, -4.5):
        assert _lids(_eyes(20), axis=_axis(20 + d).tolist()) and _lids(_eyes(0, False), axis=_axis(d).tolist())
    for d in (5.5, -5.5):
        for eyes, at in ((_eyes(20), 20), (_eyes(0, False), 0)):
            with pytest.raises(ValueError, match="leans"):
                _lids(eyes, axis=_axis(at + d).tolist())


@pytest.mark.parametrize("axis", ([1, 0], 1, "x", [float("nan"), 0, 1], [0, 0, 0], [1, 0, 1]))
def test_an_axis_that_is_none_is_refused_in_words_as_it_was_given(axis):
    for i in (0, 1):
        eyes = _eyes(0, False); eyes[i]["axis"] = axis
        with pytest.raises(ValueError, match="not a hinge across an eye") as e:
            X.hinged(eyes)
        assert f"axis {axis} is" in str(e.value)


def test_what_was_accepted_once_is_accepted_again():
    """the hinges are worked out where the eyes are given and read again at every step: a third ball without one, or one at the limit, changes nothing"""
    k = np.radians(np.arange(0, 60, 3)); limit = [[{**_eyes(0, False)[0], "axis": (s * np.array([np.sqrt(0.51) * np.cos(a), np.sqrt(0.51) * np.sin(a), 0.7])).tolist()}, _eyes(0, False)[1]]
                                                 for a in k for s in (0.999, 0.05)]
    limit = [e for e in limit if abs(e[0]["axis"][2]) <= 0.7 * np.linalg.norm(e[0]["axis"])]; assert len(limit) > 5
    for eyes in (*limit, *([*_eyes(30), {"c": [x, 0, 0.2], "R": 0.03}] for x in (0.0, 0.3, -0.3))):
        told = X.hinged(eyes); assert np.allclose(X.hinged(told)[0]["axis"], told[0]["axis"]) and _lids(told, c=told[0]["c"])


def test_the_tools_hand_the_axis_on(tmp_path):
    """retopo_primitives writes both eyes' hinges, retopo_cage gives them to `c`"""
    from hifipushie import artretopo_run as run
    P, F = _ball(1.0); _ply(tmp_path / "s.ply", P * 0.3 + [0, 0, 0.5], F); d = str(tmp_path / "ch"); run.start(d, str(tmp_path / "s.ply"))
    run.props(d, eyes=_eyes(30)); had = json.loads((run.work(d) / "props.json").read_text())["eyes"]
    assert np.allclose(had[0]["axis"], _axis(30)) and np.allclose(had[1]["axis"], _axis(30) * [1, -1, -1])
    with pytest.raises(Exception, match="HANDED") as e:
        run.cage(d, "raise ValueError('HANDED ' + repr([e['axis'] for e in c.eyes]))")
    assert repr([e_["axis"] for e_ in had]) in str(e.value)


# ---- Blender
@pytest.mark.slow
def test_the_press_holds_a_slanted_brow_clear_of_the_ball(tmp_path):
    """a coarse brow that is the lid, subdivided into the ball; pressed, then shut"""
    el, s = (g.ravel() for g in np.meshgrid(np.linspace(15, 130, 10), np.linspace(-0.9, 0.9, 9), indexing="ij")); u = _ball_at(30, el, s); n = len(u)
    F = [[i * 9 + j, i * 9 + j + 1, (i + 1) * 9 + j + 1, (i + 1) * 9 + j] for i in range(9) for j in range(8)]; edge = {(a, b) for q in F for a, b in zip(q, q[1:] + q[:1])}
    F += [[i + n for i in q[::-1]] for q in F] + [[b, a, a + n, b + n] for a, b in edge if (b, a) not in edge]; V = np.vstack([C + R * u, C + 0.8 * R * u])
    share = 1 - X.ramp(el, 95, 130); _ply(tmp_path / "cage.ply", V, F); _ply(tmp_path / "high.ply", V, F)
    (tmp_path / "cage_groups.json").write_text(json.dumps({"lid": {str(i): float(w) for i, w in enumerate(share)}})); (tmp_path / "cage_pinned.json").write_text(json.dumps(list(range(2 * n))))
    (tmp_path / "cage_seams.json").write_text("[]")
    blender("press", {"dir": str(tmp_path), "eyes": _eyes(30)[:1], "levels": 1, "relax": 0, "after": 1, "centre": C.tolist(), "scale": 0.2}, 4)
    Q = read_ply(tmp_path / "low.ply")[0]; g = np.array(json.loads((tmp_path / "low_groups.json").read_text())["lid"]); r = np.linalg.norm(Q - C, axis=1) / R; w = (Q - C) / (r * R)[:, None]; h = _axis(30)
    el = np.degrees(np.arctan2(w @ _up(h), -w[:, 1])) % 360; on = (r > 0.95) & (abs(w @ h) < 0.85) & (g > 0.02) & (el > 22) & (el < 124)       # the outer face, off the slab's rim
    got = _shut(Q, C, g, h)[on]; print("pressed, shut", on.sum(), got.min().round(4)); assert on.sum() > 500 and got.min() > 0.99            # as if level: 0.936, 13 % of it inside



@pytest.mark.slow
def test_a_slanted_lid_shuts_in_the_rig(tmp_path):
    """half a shell over each ball, leaning with its eye, which looks partly outward; retopo_primitives alone was told the axis"""
    d = tmp_path; _figure(d); lean = np.cos(np.radians(30)) * np.array(OUT) + [0, 0, 0.5]; eyes = [{**EYES[0], "axis": lean.tolist()}, EYES[1]]
    v, q = _ball(1.05 * EYES[0]["R"], True)
    for e, side, m in zip(EYES, "LR", (np.ones(3), MIRROR)):
        x = lean * m / np.linalg.norm(lean); z = _up(x); _ply(d / f"part_lid_{side}_low.ply", v @ np.array([x, np.cross(z, x), z]) + e["c"], q)
    j = X.resolve({**J0, "lids": {"upper": {"shut": 90, "wide": 30}}}, eyes)
    blender("rig", {"dir": str(d), "joints": j, "source": "low.ply", "parts": ["eye_0.ply", "eye_1.ply", "part_lid_L_low.ply", "part_lid_R_low.ply"]}, 4)
    for side, r in _rom(d, ["lids_shut"])["lids"].items():
        s = r["seen"]; print(side, s, r["sinks_mm"], r["lifts_mm"]); assert s["shut"] <= X.SEEN and s["wide"] > s["rest"] > s["half"] > 5 and r["lifts_mm"] < 0.1, (side, r)


def test_two_balls_that_would_hand_the_eye_across_different_hinges_are_refused_in_words():
    """was KeyError: 'axis'"""
    a, b = {"c": [0.05, -0.1, 0.5], "R": 0.03, "axis": [1, 0, 0]}, {"c": [0.052, -0.1, 0.5], "R": 0.03, "axis": [1, 0, 0.4]}; e = {"c": [-0.05, -0.1, 0.5], "R": 0.03}
    with pytest.raises(ValueError, match="can mirror only one"):
        X.hinged([a, b, e])
    same = X.hinged([a, {**b, "axis": [-1, 0, 0]}, e]); assert np.allclose(np.abs(same[2]["axis"]), [1, 0, 0])
    assert "axis" in X.hinged([a, {"c": b["c"], "R": 0.03}, e])[2]


def _lid_centre(eyes, **lids):
    return X.resolve({"lids": {"upper": {}, **lids}}, eyes)["lids"]["eyes"]


def test_with_several_balls_on_a_side_the_joints_say_which_is_the_eye():
    """the lids hung on the first of the list: a bead listed before the eye got them, unsaid"""
    eye = [{"c": [s * 0.05, -0.1, 0.5], "R": 0.03} for s in (1, -1)]; bead = [{"c": [s * 0.09, 0.0, 0.4], "R": 0.01} for s in (1, -1)]
    for eyes in (bead + eye, eye + bead, eye + bead[:1]):
        with pytest.raises(ValueError, match=r'2 balls lie on the left side .*say which one the lids turn about: "c"'):
            _lid_centre(eyes)
        got = _lid_centre(eyes, c=[0.05, -0.1, 0.5]); assert got["Left"]["c"] == eye[0]["c"] and got["Right"]["c"] == eye[1]["c"] and got["Left"]["R"] == 0.03
    assert _lid_centre(eye)["Left"]["c"] == eye[0]["c"]                 # one on each side: nothing to ask
    iris = [{"c": e["c"], "R": 0.02} for e in eye]
    with pytest.raises(ValueError, match='"R" in "lids" as well'):
        _lid_centre(iris + eye, c=[0.05, -0.1, 0.5])
    assert _lid_centre(iris + eye, c=[0.05, -0.1, 0.5], R=0.03)["Left"]["R"] == 0.03


def test_a_ball_in_the_middle_is_on_neither_side():
    """a nose given as a ball, its centre off the middle by a rounding: the left side had two balls, and a call as plain as this was refused"""
    eye = [{"c": [s * 0.05, -0.1, 0.5], "R": 0.03} for s in (1, -1)]
    for x in (0.0, 1e-9, -1e-9, 0.001, -0.001):
        nose = {"c": [x, -0.2, 0.45], "R": 0.02}; got = _lid_centre([nose, *eye]); assert got["Left"]["c"] == eye[0]["c"] and got["Right"]["c"] == eye[1]["c"]
        with pytest.raises(ValueError, match="no left eyeball is known"):
            _lid_centre([nose])
    with pytest.raises(ValueError, match="2 balls lie on the left side"):
        _lid_centre([{"c": [0.01, -0.2, 0.45], "R": 0.02}, *eye])                 # beside the middle: a bead, or an eye; not guessed


def test_two_eyes_that_are_no_exact_mirror_images_can_be_told_from_beads():
    """c is the left eye's: its mirror image was held to 2 % of R of the right one, so with a bead there was no call that rigged such eyes"""
    eye = [{"c": [0.05, -0.1, 0.5], "R": 0.03}, {"c": [-0.0512, -0.1, 0.5], "R": 0.0304}]; bead = [{"c": [s * 0.09, 0, 0.4], "R": 0.01} for s in (1, -1)]
    for eyes in (eye, eye + bead, bead + eye, eye + bead[:1], eye + bead[1:]):
        got = _lid_centre(eyes, c=eye[0]["c"]); assert [got[s]["c"] for s in ("Left", "Right")] == [e["c"] for e in eye] and got["Right"]["R"] == 0.0304
    with pytest.raises(ValueError, match="5.0 mm off the left eyeball.* Leave c out"):
        _lid_centre(eye, c=[0.055, -0.1, 0.5])
    for eyes, said in ((eye + bead, r"5.0 mm off.* The balls there: .*0.05, .*0.09, "), (eye + bead[1:], "Give that centre")):       # with beads c can't be left out
        with pytest.raises(ValueError, match=said):
            _lid_centre(eyes, c=[0.055, -0.1, 0.5])
    for off in (0, 0.01):                                                           # the right eye alone is known: c is held to its mirror image
        ask = lambda: _lid_centre(eye[1:], c=[0.0512 + off, -0.1, 0.5], R=0.0304)
        if off:
            with pytest.raises(ValueError, match="no left eyeball is known, and c .* is not across from"):
                ask()
        else:
            assert ask()["Left"]["c"] == [0.0512, -0.1, 0.5]
    iris = [{"c": e["c"], "R": 0.02} for e in eye]; assert _lid_centre(iris + eye, c=eye[0]["c"], R=0.03)["Right"]["R"] == 0.0304


def test_a_right_ball_that_is_not_the_left_eyes_fellow_gets_no_lids():
    eye = {"c": [0.05, -0.1, 0.5], "R": 0.03}; bead = {"c": [-0.09, 0, 0.4], "R": 0.01}
    twin = [{"c": [-0.05, -0.1, 0.5 + z], "R": 0.03} for z in (0.004, -0.005)]           # two about as near
    for others in ([bead], twin):
        with pytest.raises(ValueError, match="which ball on the right side .* can't be told"):
            _lid_centre([eye, *others], c=eye["c"])
    for others, why in (([{"c": [-0.05, -0.1, 0.54], "R": 0.03}], "40.0 mm from there, its own radius or more"), (twin, "two fit about as well")):     # what to give, and where
        with pytest.raises(ValueError, match=why) as e:
            _lid_centre([eye, *others], c=eye["c"])
        said = str(e.value); assert "retopo_primitives" in said and "eyes=[...]" in said and "retopo_cage" in said
        assert "keep the left eyeball" in said and "mirror image of the left one" in said
        new = json.loads(said.split("the mirror image itself: ")[1].split(")")[0]); assert _lid_centre([eye, new], c=eye["c"])["Right"]["c"] == [-0.05, -0.1, 0.5]
    with pytest.raises(ValueError, match=r"mirror image of c, .* give the left eyeball \(none is known\)") as e:                                          # no left eye to keep
        _lid_centre([{"c": [-0.05, -0.1, 0.5], "R": 0.03}, {"c": [-0.05, -0.1, 0.5], "R": 0.01}], c=eye["c"], R=0.02)
    assert "keep the left" not in str(e.value) and "the left one" not in str(e.value)


@pytest.mark.parametrize("r", (0.03, 0.001))
def test_a_centre_typed_back_from_a_message_is_taken(r):
    """rounded to 0.1 mm it lay more than 2 % of R off the centre of a small eye, and was refused again"""
    c = [0.0512345678, -0.1023456789, 0.5034567891]; eye = [{"c": [s * c[0], *c[1:]], "R": r} for s in (1, -1)]; bead = {"c": [0.09, 0, 0.4], "R": r / 2}
    iris = {"c": c, "R": r * 0.93}; typed = lambda text, key: json.loads(text.split(key)[1].split("]")[0] + "]")
    for eyes, ask, key in ((eye + [bead], {}, "(c "), (eye + [bead], {"c": [0.06, -0.1, 0.5]}, "balls there: c "), (eye, {"c": [0.06, -0.1, 0.5]}, "eyeball's centre ")):
        with pytest.raises(ValueError) as e:
            _lid_centre(eyes, **ask)
        assert _lid_centre(eyes, c=typed(str(e.value), key))["Left"]["c"] == c
    with pytest.raises(ValueError) as e:                                            # the right eye alone is known: the reader turns x round
        _lid_centre(eye[1:], c=[0.06, -0.1, 0.5], R=r)
    back = typed(str(e.value), "right side (c "); assert _lid_centre(eye[1:], c=[-back[0], *back[1:]], R=r)["Right"]["c"] == eye[1]["c"]
    with pytest.raises(ValueError, match='"R" in "lids" as well') as e:
        _lid_centre([eye[0], iris, eye[1]], c=c)
    big = float(str(e.value).split(" R ")[1].split(";")[0]); assert _lid_centre([eye[0], iris, eye[1]], c=c, R=big)["Left"]["R"] == r
