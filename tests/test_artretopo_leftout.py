"""Artist retopo: what of the sculpt the build lacks is said (artretopo_leftout): a head's loose horns that the cut drops, a pit and a
lump nobody drew; and a head that carries all it shows says nothing, though the skin behind its eyeball and in its mouth is far off."""
import json
import time

import numpy as np
import pytest
from test_artretopo_face import solid

from hifipushie import artretopo_leftout as LO
from hifipushie import artretopo_report as report
from hifipushie import artretopo_run as R
from hifipushie import artretopo_steps as S
from hifipushie import tools_retopo as T
from hifipushie.artretopo_check import check_input
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_state import work

HEAD, R0, HORN, EYE = np.array([0, 0, 0.8]), 0.2, np.array([0.1, 0, 1.02]), {"c": [0, -0.19, 0.85], "R": 0.05}       # a ball on a post, a metre high
LO3, HI3 = (-0.23, -0.23, -0.03), (0.23, 0.23, 1.03)


def _ball(x, y, z, c, r):
    return np.sqrt((x - c[0]) ** 2 + (y - c[1]) ** 2 + (z - c[2]) ** 2) - r


def _rod(x, y, z, at, r, y0, y1):
    return np.maximum(np.hypot(x - at[0], z - at[1]) - r, np.maximum(y0 - y, y - y1))


def _head(x, y, z):
    return np.minimum(_ball(x, y, z, HEAD, R0), np.maximum(np.hypot(x, y) - 0.03, np.maximum(-z, z - 0.7)))


def _made(f, step=0.012):
    return solid(f, LO3, HI3, step).m


def _all(*ms):
    n = np.cumsum([0] + [len(m.V) for m in ms])
    return Mesh(np.concatenate([m.V for m in ms]), np.concatenate([m.F + k for m, k in zip(ms, n)]))


def _dot(c, r):
    return LO._ball({"c": c, "R": r}, 8)


@pytest.fixture(scope="module")
def head():
    return _made(_head)


@pytest.fixture
def horned(tmp_path, head):
    """a head, two loose horns, seven crumbs: started, its eye cut out"""
    horns = [_dot(HORN * [s, 1, 1], 0.03) for s in (1, -1)]; crumbs = [_dot([0.3, 0.05 * k, 0.5], 0.002) for k in range(7)]
    m = _all(head, *horns, *crumbs); write_ply(tmp_path / "s.ply", m.V, m.F); name = str(tmp_path / "ch")
    return name, R.start(name, str(tmp_path / "s.ply"), align=False), R.props(name, eyes=[EYE])


def test_dropped_horns_are_named_and_crumbs_counted(horned):
    name, began, rep = horned; got = rep["dropped"]; horn, = got["pieces"]; text = LO.dropped_text(got)
    assert horn["pair"] and got["crumbs"] == 7 and np.allclose(horn["centre"], HORN, atol=0.002) and np.allclose(horn["size_mm"], 60, atol=3)
    assert horn["came"].startswith("a separate shell") and "left and right" in text and "7 crumbs" in text and len(text.splitlines()) == 5
    assert [f for f in began["faults"] if "a pair" in f and "7 crumbs" in f]                                 # and said at the start
    cut = json.loads(text.split('"cut": ')[1].split("}] (then")[0]); part = {"name": "horns", "cut": cut, "bone": "Head"}         # its own advice, taken
    assert R.props(name, eyes=[EYE], parts=[part])["dropped"] == {"pieces": [], "crumbs": 7}
    assert len(Mesh.load(work(name) / "part_horns.ply").F) >= 2 * len(_dot(HORN, 0.03).F)


def test_a_pair_is_told_by_its_left_one():
    thing = lambda x: {"centre": np.array([x, 0, 0.5]), "box": np.array([[x - 0.02, 0, 0.4], [x + 0.02, 0.1, 0.6]])}
    for order in ((0.2, -0.2), (-0.2, 0.2)):
        one, = LO._pairs([thing(x) for x in order], 1.0); assert one["pair"] and one["centre"][0] == 0.2
    assert [t["pair"] for t in LO._pairs([thing(0.2), thing(-0.3)], 1.0)] == [False, False]


def test_a_scrap_of_the_cut_is_not_called_a_shell(tmp_path, head):
    write_ply(tmp_path / "s.ply", head.V, head.F); name = str(tmp_path / "ch"); R.start(name, str(tmp_path / "s.ply"), align=False)
    ring = [{"type": "cylinder", "axis": "y", "c": [0, -0.2, 0.8], "R": 0.15, "span": [-0.18, -0.15]}]
    scrap, = R.props(name, cut=ring)["dropped"]["pieces"]; assert "cut off the body" in scrap["came"]
    assert "grow the cut" in LO.dropped_text({"pieces": [scrap], "crumbs": 0})


def _cuts(text) -> list:
    """the cuts its text says to paste, one part each"""
    return [{"name": f"p{k}", "cut": json.loads(l.split('"cut": ')[1].split("}] (then")[0])} for k, l in enumerate(l for l in text.splitlines() if '"cut": ' in l)]


def _box(c, size, tilt=0.0):
    a = np.array([[x, y, z] for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)]) * size; s, k = np.sin(tilt), np.cos(tilt)
    F = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
    return Mesh(a @ np.array([[k, 0, s], [0, 1, 0], [-s, 0, k]]) @ np.array([[1, 0, 0], [0, k, -s], [0, s, k]]) + c, F)


@pytest.mark.parametrize("loose, scale", [([_box([0.1, 0, 1.1], [0.1, 0.1, 0.05])], 1), ([_box([0.12, 0, 1.0], [0.02, 0.2, 0.15], 0.6)], 1),
                                          ([_dot([0.1, 0, 1.05], 0.03), _dot([-0.112, 0, 1.05], 0.03)], 1),            # a pair 12 mm off its mirror
                                          ([_box([0.05, 0, 0.99], [0.04, 0.04, 0.06])], 1),                            # half sunk into the head
                                          ([_dot(HORN * [s, 1, 1], 0.03) for s in (1, -1)], 0.01)],
                         ids=["box", "tilted", "uneven pair", "sunk", "1 cm high"])
def test_the_pasted_cut_keeps_every_triangle_and_none_of_the_body(tmp_path, head, loose, scale):
    m = _all(head, *loose); write_ply(tmp_path / "s.ply", scale * m.V, m.F); name = str(tmp_path / "ch"); R.start(name, str(tmp_path / "s.ply"), align=False)
    first = R.props(name); text = LO.dropped_text(first["dropped"]); got = R.props(name, parts=_cuts(text)); assert " 0.0 x" not in text and " 0 x" not in text
    assert [n for _, n in got["cut_parts"]] == [sum(len(p.F) for p in loose)] and got["kept_triangles"] == first["kept_triangles"] and got["dropped"]["pieces"] == []


def test_a_part_that_keeps_nothing_is_refused_and_so_is_the_body_as_a_loose_piece(horned):
    name = horned[0]; d = work(name); before = (d / "props.json").read_text()
    for cut, why in (({"type": "sphere", "c": [0.5, 0, 0.5], "R": 0.01}, "part 'horn' keeps nothing"), ({"type": "shell", "at": [0, -0.2, 0.8]}, "the body's own"),
                     ({"type": "shell"}, "named by a point")):
        with pytest.raises(ValueError, match=why):
            R.props(name, eyes=[EYE], parts=[{"name": "horn", "cut": [cut]}])
    assert (d / "props.json").read_text() == before and not (d / "part_horn.ply").exists() and R.made.props(d)


@pytest.fixture
def faked(horned, head, monkeypatch):
    """a cage made, Blender faked: the press leaves the head's own skin"""
    name = horned[0]; d = work(name); from hifipushie import artretopo_made as made
    write_ply(d / "cage.ply", head.V, head.F); made.done(d, "cage", made.begin(d, "cage", "props"))

    def run(step, job, gb, **k):
        if step == "bake":
            (d / "bake.json").write_text("{}"); [(d / f).write_text("x") for f in made.FILES["bake"]]; return
        write_ply(d / "low.ply", head.V, head.F); (d / "press.json").write_text("{}")
        for f in ("seams", "invented", "groups"):
            (d / f"low_{f}.json").write_text("{}" if f == "groups" else "[]")
    monkeypatch.setattr(S, "blender", run); monkeypatch.setattr(S.sheets, "grid", lambda *a, **k: None); monkeypatch.setattr(T, "_img", lambda p: p)
    return name


def test_the_press_and_the_report_say_the_dropped_horns(faked):
    name = faked; d = work(name); text = T.retopo_press(name)[1]; kept = json.loads((d / "press.json").read_text())["left_out"]
    assert text.startswith("LEFT OUT") and "lump: a pair" in text and '"left_out"' not in text
    horn, = kept["places"]; assert horn["kind"] == "missing" and np.allclose(np.abs(horn["centre"])[:2], HORN[:2], atol=0.01)
    assert S.left_out(d, reach=0.05)["reach_mm"] == [12, 38]


def test_the_report_says_what_is_left_out_by_the_reach_the_bake_had(faked, monkeypatch):
    name = faked; d = work(name); T.retopo_press(name); S.bake(name, extrusion=0.01, reach=0.04); told = json.loads((d / "bake.json").read_text())
    assert (told["extrusion"], told["reach"]) == (0.01, 0.04)
    monkeypatch.setattr(S, "shipped_rig", lambda d: None); monkeypatch.setattr(report.made, "require", lambda *a, **k: None)
    for f in report.NEED:
        (d / f).write_text("{}")

    def written():
        report.write(name, "why " * 60); return (d / "report" / "report.md").read_text()
    got = written(); assert "LEFT OUT" in got and "lump: a pair" in got and "reaches 10 mm out of the skin, 30 mm in)" in got
    (d / "bake.json").write_text("{}"); got = written(); assert "12 mm out of the skin, 18 mm in; ASSUMED" in got           # a bake of before it said
    monkeypatch.setattr(LO, "missing", lambda *a, **k: []); assert "assumed" in written()

    def broken(*a, **k):
        raise ValueError("a made-up fault")
    monkeypatch.setattr(LO, "missing", broken); got = written(); assert "NOT FULLY CHECKED: ValueError: a made-up fault" in got and "- cage:" in got


@pytest.mark.parametrize("how", ["raises", "killed", "empty part", "no part file"])
def test_a_warning_that_breaks_never_takes_the_press_with_it(faked, monkeypatch, how):
    name = faked; d = work(name); P = json.loads((d / "props.json").read_text())

    def broken(*a, **k):
        raise KeyboardInterrupt if how == "killed" else MemoryError("a made-up fault")
    if how in ("raises", "killed"):
        monkeypatch.setattr(LO, "missing", broken)
    else:                                                      # as a folder made before such a part was refused holds it
        P["cut_parts"] = [{"name": "comb", "file": "part_comb.ply", "bone": "Head", "triangles": 0}]; (d / "props.json").write_text(json.dumps(P))
        if how == "empty part":
            write_ply(d / "part_comb.ply", np.zeros((0, 3)), np.zeros((0, 3), int))
        R.made.done(d, "props", {}); R.made.done(d, "cage", R.made.begin(d, "cage", "props"))
    if how == "killed":
        with pytest.raises(KeyboardInterrupt):
            T.retopo_press(name)
    else:
        text = T.retopo_press(name)[1]; assert text.startswith("LEFT OUT NOT FULLY CHECKED")
        assert {"raises": "MemoryError: a made-up fault", "empty part": "part comb: its cut kept nothing", "no part file": "part_comb.ply can't be read"}[how] in text
        assert ("lump: a pair" in text) == (how == "empty part")          # the horns are still looked for where they can be
    assert R.made.fault(d, "low") is None and "levels" in json.loads((d / "press.json").read_text())


def test_dropped_pieces_that_cannot_be_listed_are_said_not_raised(horned, monkeypatch):
    def broken(*a, **k):
        raise ValueError("a made-up fault")
    monkeypatch.setattr(LO, "pieces", broken); got = R.props(horned[0], eyes=[EYE]); assert "a made-up fault" in LO.dropped_text(got["dropped"]) and R.made.props(work(horned[0]))


def test_press_json_holds_the_biggest_places_and_counts_the_rest(faked, monkeypatch):
    place = {"where": "in the middle", "pair": False, "centre": [0, 0, 0.5], "size_mm": [9, 9, 9], "kind": "flat", "is": "pit", "mm": 7}
    monkeypatch.setattr(LO, "missing", lambda *a, **k: [dict(place) for _ in range(30)]); text = T.retopo_press(faked)[1]
    kept = json.loads((work(faked) / "press.json").read_text())["left_out"]; assert (len(kept["places"]), kept["more"]) == (20, 10) and "and 24 smaller ones" in text


PIT = (0.0, 0.8); FRONT = -np.sqrt(R0 ** 2 - (PIT[1] - HEAD[2]) ** 2)              # where it is let in, and the head's skin there


@pytest.mark.parametrize("deep, kind", [(0.024, "missing"), (0.012, "flat"), (0.003, None)])
def test_an_undrawn_pit(head, deep, kind):
    """deeper than the bake reaches; within its reach, its walls not in the mesh; a dent the map carries"""
    got = LO.missing(*_pitted(head, deep), [(head, 0.012, 0.018)])
    if kind is None:
        assert got == []; return
    p, = got; assert (p["kind"], p["is"]) == (kind, "pit") and np.allclose([p["centre"][0], p["centre"][2]], PIT, atol=0.01) and abs(p["mm"] - 1000 * deep) < 5
    assert "in the middle, at 80% of the height" in LO.left_out_text({"places": got, "uncaged": [], "reach_mm": [12, 18]})


def _pitted(head, deep, out=-1, r=0.02):
    """the head with a round pit (out 1: a stub) let into its front: its skin there taken away, a wall and a floor put in"""
    a = np.linspace(0, 2 * np.pi, 73); y = FRONT
    near = (np.hypot(head.tri.mean(1)[:, 0] - PIT[0], head.tri.mean(1)[:, 2] - PIT[1]) < r) & (head.tri.mean(1)[:, 1] < 0)
    ring = lambda q, at: np.c_[PIT[0] + q * np.cos(a), np.full(len(a), at), PIT[1] + q * np.sin(a)]
    V = np.concatenate([ring(r, y), ring(r, y - out * deep), ring(0, y - out * deep)]); n = len(a); i = np.arange(n - 1)
    F = np.concatenate([np.concatenate([np.c_[i + k, i + n + k, i + n + 1 + k], np.c_[i + k, i + n + 1 + k, i + 1 + k]]) for k in (0, n)])
    m = Mesh(V, F); mid = m.tri.mean(1); wall = np.abs(m.face_normals[:, 1]) < 0.5
    want = np.where(wall[:, None], out * (mid - [PIT[0], 0, PIT[1]]) * [1, 0, 1], [0, -1, 0]); flip = np.einsum("ij,ij->i", m.face_normals, want) < 0
    m = Mesh(m.V, np.where(flip[:, None], m.F[:, ::-1], m.F)); full = _all(head.submesh(~near), m); return full, [full]


def test_a_slot_drawn_too_wide_and_too_shallow_is_a_lump_and_a_pit():
    """its sides stand 15 mm into the drawn slot, its floor lies 70 mm under the drawn one: two things to draw, each with its measure"""
    slot = lambda wide, deep: _made(lambda x, y, z: np.maximum(_head(x, y, z), -np.maximum(np.abs(x) - wide / 2, y + 0.2 - deep)), 0.004)
    full = slot(0.02, 0.12); got = LO.missing(full, [full], [(slot(0.05, 0.05), 0.012, 0.018)]); by = {k: [p["mm"] for p in got if p["is"] == k] for k in ("lump", "pit", "bare")}
    assert by["lump"] and max(by["lump"]) <= 17 and by["pit"] and abs(max(by["pit"]) - 70) < 5 and not by["bare"]


@pytest.mark.parametrize("shut", [True, False])
def test_a_cage_of_the_head_alone_has_no_mesh_below(head, shut):
    top = _made(lambda x, y, z: np.maximum(_head(x, y, z), 0.8 - z)) if shut else head.submesh(head.tri.mean(1)[:, 2] > 0.8)
    p, = got = LO.missing(head, [head], [(top, 0.012, 0.018)]); text = LO.left_out_text({"places": got, "uncaged": [], "reach_mm": [12, 18]})
    assert p["is"] == "bare" and "no mesh there: one, in the middle" in text and "pit" not in text


def test_an_undrawn_lump(head):
    for high, kind in ((0.015, "missing"), (0.008, "flat")):
        p, = LO.missing(*_pitted(head, high, out=1), [(head, 0.012, 0.018)])
        assert (p["kind"], p["is"]) == (kind, "lump") and abs(p["mm"] - 1000 * high) < 5


@pytest.fixture(scope="module")
def good(head):
    """an eyeball sunk in a socket that is far behind it, and an open mouth drawn shallower than it was sculpted"""
    eye = LO._ball(EYE); socket = lambda x, y, z: np.minimum(_ball(x, y, z, EYE["c"], 0.053), _rod(x, y, z, (0, 0.85), 0.035, -0.19, -0.09)); mouth = lambda deep: lambda x, y, z: _rod(x, y, z, (0, 0.7), 0.04, -1, -0.16 + deep)
    skin = lambda deep: lambda x, y, z: np.maximum(np.maximum(_head(x, y, z), -socket(x, y, z)), -mouth(deep)(x, y, z))
    body = _made(skin(0.07), 0.006); full = _all(body, eye); shut = _made(lambda x, y, z: np.maximum(_head(x, y, z), -mouth(0.02)(x, y, z)), 0.006)
    hole = lambda m: ((np.hypot(m.V[:, 0], m.V[:, 2] - 0.7) < 0.044) & (m.V[:, 1] < -0.1)).astype(float); ball = (eye, 0.015, 0.03)
    body = body.submesh(~R._shape_mask(body.tri.mean(1), {"type": "sphere", "c": EYE["c"], "R": EYE["R"] + 0.006}))       # as retopo_primitives cuts it
    return full, [body], [(shut, 0.012, 0.018), ball], hole(shut)


def test_a_good_build_says_nothing(good):
    assert LO.missing(*good[:3], hole=good[3]) == []             # no socket drawn: the ball hides it


def test_the_same_mouth_not_said_to_be_one_is_told(good):
    assert LO.missing(*good[:3])


def test_a_cage_that_misses_nearly_everything_is_told_quickly(head):
    """a first cage may: a post for the whole character. One place, not a minute of pairs"""
    post = _made(lambda x, y, z: np.maximum(np.hypot(x, y) - 0.03, np.maximum(-z, z - 0.7))); t = time.process_time()
    p, = LO.missing(head, [head], [(post, 0.012, 0.018)]); assert p["is"] == "bare" and p["size_mm"][0] > 380 and time.process_time() - t < 8


def test_primitives_stand_where_the_bake_puts_them():
    for axis, k in (("x", 0), ("y", 1), ("z", 2)):
        m = LO._rod({"axis": axis, "c": [0.1, 0.2, 0.3], "R": 0.05, "length": 0.4}); size = np.full(3, 0.1); size[k] = 0.4
        assert np.allclose(np.ptp(m.V, axis=0), size, atol=1e-3) and np.allclose((m.V.min(0) + m.V.max(0)) / 2, [0.1, 0.2, 0.3], atol=1e-3)
    assert check_input(Mesh(m.V, m.F))["signed_volume"] > 0 and Mesh(m.V, m.F).edges_open() == 0
    b = LO._ball(EYE); assert b.signed_volume() > 0.98 * 4 / 3 * np.pi * EYE["R"] ** 3 and b.edges_open() == 0
