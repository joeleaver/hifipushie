"""Artist retopo: one decision of which piece of the sculpt is the body (artretopo_body), used by the cut, the kept piece, the refusals and
the words. The trap: a small lamp meshed finer than its bearer has more triangles than the whole character."""
import json

import numpy as np
import pytest
from test_artretopo_leftout import HEAD, R0, _all, _box, _cuts, _dot, faked, head, horned  # noqa: F401 (fixtures)

from hifipushie import artretopo_body as B
from hifipushie import artretopo_leftout as LO
from hifipushie import artretopo_run as R
from hifipushie import tools_retopo as T
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_state import work

LAMP, HORN = np.array([0.35, 0, 0.6]), np.array([0, 0, 1.05])
BODY, LOOSE = [0, 0, 0.6], [0, 0, 1.08]        # a point on the body's skin (its neck, front), and on the horn's


def _fine(m, times):
    """the same surface in 4^times as many triangles"""
    for _ in range(times):
        a, b, c = m.tri.transpose(1, 0, 2); ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        t = np.concatenate([np.stack(x, 1) for x in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))]).reshape(-1, 3)
        V, at = np.unique(t.round(9), axis=0, return_inverse=True); m = Mesh(V, at.reshape(-1, 3))
    return m


def _begun(tmp_path, *ms, scale=1.0):
    m = _all(*ms); write_ply(tmp_path / "s.ply", scale * m.V, m.F); name = str(tmp_path / "ch"); return name, R.start(name, str(tmp_path / "s.ply"), align=False)


@pytest.fixture
def lamp(tmp_path, head):
    """a head on a post, a loose horn, and a lamp of far more triangles than both"""
    fine = _fine(_dot(LAMP, 0.05), 4); horn = _dot(HORN, 0.03); assert len(fine.F) > 2 * len(head.F)
    name, began = _begun(tmp_path, head, horn, fine); return name, began, len(head.F), len(horn.F), len(fine.F)


def _kept(name):
    return len(Mesh.load(work(name) / "high_body.ply").F)


def test_a_finely_meshed_prop_is_never_the_body(lamp):
    name, began, nb, nh, nl = lamp; rep = R.props(name); assert rep["kept_triangles"] == nb == _kept(name)
    text = LO.dropped_text(rep["dropped"]); told, = [f for f in began["faults"] if "separate parts" in f]; why = rep["dropped"]["body"]
    assert why in text and why in told and "most surface" in why and "NOT OBVIOUS" not in text + told
    got = R.props(name, parts=_cuts(text)); assert sorted(n for _, n in got["cut_parts"]) == sorted([nh, nl]) and _kept(name) == nb and got["dropped"]["pieces"] == []


@pytest.mark.parametrize("R_", [0.06, 0.04], ids=["cut away", "partly cut"])
def test_the_body_cannot_be_taken_for_a_loose_piece_whatever_else_is_cut(lamp, R_):
    """the lamp a primitive: `at` on the body's skin was taken for the horn's, and the horn became the body"""
    name, _, nb, nh, nl = lamp; c = (LAMP + ([0, 0, 0] if R_ > 0.05 else [0.03, 0, 0])).tolist(); item = {"type": "sphere", "c": c, "R": R_ - 0.006}
    skin = R.Mesh.load(work(name) / "high.ply"); at = skin.V[np.linalg.norm(skin.V - [0, -R0, HEAD[2]], axis=1).argmin()].tolist()
    with pytest.raises(ValueError, match="the body's own"):
        R.props(name, items=[item], parts=[{"name": "horn", "cut": [{"type": "shell", "at": at}]}])
    first = R.props(name, items=[item]); assert first["kept_triangles"] == nb
    got = R.props(name, items=[item], parts=_cuts(LO.dropped_text(first["dropped"])))                                        # its own advice is never refused
    assert [n for _, n in got["cut_parts"]] == ([nh] if R_ > 0.05 else [nl, nh] if got["cut_parts"][0][1] == nl else [nh, nl]) and _kept(name) == nb and not got["dropped"]["pieces"]


@pytest.fixture
def floor(tmp_path, head):
    """a character on a floor of its own with more surface than it has"""
    slab = _box([0, 0, -0.1], [1.2, 1.2, 0.02]); return *_begun(tmp_path, head, slab), len(head.F), len(slab.F)


def test_a_choice_that_is_not_obvious_is_said_and_the_artists_word_goes_over_it(tmp_path, head):
    slab = _box([0, 0, -0.1], [0.7, 0.7, 0.02]); name, began = _begun(tmp_path, head, slab); text = LO.dropped_text(R.props(name)["dropped"])
    assert _kept(name) == 12 and "NOT OBVIOUS" in text and any("NOT OBVIOUS" in f and "body=" in f for f in began["faults"])
    at = json.loads(text.split("If this one is: body=")[1].splitlines()[0]); rep = R.props(name, body=at); text = LO.dropped_text(rep["dropped"])
    assert _kept(name) == len(head.F) and "you named" in text and "NOT OBVIOUS" not in text and json.loads((work(name) / "props.json").read_text())["body"] == at
    got = R.props(name, body=at, parts=_cuts(text)); assert got["cut_parts"] == [("p0", 12)] and _kept(name) == len(head.F)


def test_cutting_all_that_is_taken_for_the_body_is_refused_with_the_way_on(floor):
    name, _, nb, _ = floor; cut = [{"type": "sphere", "c": [0, 0, -0.1], "R": 5, "bounds": {"z": [-1, -0.05]}}]
    with pytest.raises(ValueError, match="take all of it.*name the body: body=") as e:
        R.props(name, cut=cut)
    at = json.loads(str(e.value).split("body=")[1].split(" is on")[0]); assert R.props(name, cut=cut, body=at)["kept_triangles"] == nb


def test_a_body_that_cuts_split_is_told_from_a_scrap(tmp_path):
    post = _fine(_box([0, 0, 0.5], [0.1, 0.1, 1.0]), 4); name, _ = _begun(tmp_path, post, _fine(_dot(LAMP, 0.05), 3))
    band = lambda lo, hi: {"type": "cylinder", "axis": "z", "c": [0, 0, 0], "R": 1, "span": [lo, hi], "bounds": {"x": [-0.2, 0.2]}}
    text = LO.dropped_text(R.props(name, cut=[band(0.4, 0.5)])["dropped"]); z = Mesh.load(work(name) / "high_body.ply").V[:, 2]
    assert z.min() > 0.45 and "NOT a scrap" in text and "split the body" in text and "a scrap: grow" not in text
    rep = R.props(name, cut=[band(0.15, 0.25), band(0.78, 0.88)]); text = LO.dropped_text(rep["dropped"]); z = Mesh.load(work(name) / "high_body.ply").V[:, 2]
    assert 0.15 < z.min() < z.max() < 0.88 and text.count("a scrap: grow") == 2 and "NOT a scrap" not in text and rep["parts_after_cut"] == 4


def test_of_a_split_body_the_piece_with_most_surface_stays_not_the_finest(tmp_path):
    post = _fine(_box([0, 0, 0.5], [0.1, 0.1, 1.0]), 4); top = post.tri.mean(1)[:, 2] > 0.75; name, _ = _begun(tmp_path, post.submesh(~top), _fine(post.submesh(top), 3))
    rep = R.props(name, cut=[{"type": "cylinder", "axis": "z", "c": [0, 0, 0], "R": 1, "span": [0.6, 0.7]}]); p, = rep["dropped"]["pieces"]
    assert p["triangles"] > rep["kept_triangles"] and Mesh.load(work(name) / "high_body.ply").V[:, 2].max() < 0.7 and p["came"].startswith("cut off")


def test_a_point_far_from_every_skin_names_nothing(lamp):
    name = lamp[0]; part = lambda at: [{"name": "horn", "cut": [{"type": "shell", "at": at}]}]
    with pytest.raises(ValueError, match=r"is 1\.079e\+06 mm from the nearest skin.*in metres"):
        R.props(name, parts=part([0, 0, 1080]))                                                       # millimetres
    with pytest.raises(ValueError, match="30 mm from the nearest skin"):
        R.props(name, body=[0, 0, 1.11])
    assert R.props(name, parts=part([0, 0, 1.085]))["cut_parts"] == [("horn", lamp[3])]               # read off a sheet, 5 mm off


def test_the_skin_at_a_point_counts_not_the_nearest_vertex(tmp_path):
    """the middle of a big flat side is far from its corners; a bead's vertex near it is not what was named"""
    name, _ = _begun(tmp_path, _box([0, 0, 0.5], [1, 1, 1]), _box([0, 0, 1.2], [0.3, 0.3, 0.3]), _dot([0, -0.2, 1.2], 0.02))
    got = R.props(name, parts=[{"name": "lid", "cut": [{"type": "shell", "at": [0, -0.151, 1.2]}]}]); assert got["cut_parts"] == [("lid", 12)]


def test_distance_to_a_triangle_by_its_face_edges_and_corners():
    T_ = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], float)
    for p, d in (([0.2, 0.2, 0.3], 0.3), ([0.5, -0.4, 0], 0.4), ([1, 1, 0], 0.5 ** 0.5), ([-3, -4, 0], 5), ([0.2, 0.2, 0], 0)):
        assert abs(B.distance(np.array(p, float), T_)[0] - d) < 1e-12
    assert B.distance(np.array([0, 0, 1.0]), np.zeros((1, 3, 3)))[0] == 1                             # a triangle without a surface


@pytest.mark.parametrize("bad, why", [([{"cut": [{"type": "shell", "at": LOOSE}]}], r"parts\[0\] needs a name"), ([{"name": "a/b", "cut": [1]}], "needs a name"),
                                      ([{"name": "horn", "cut": [{"type": "shell", "at": LOOSE}]}] * 2, "two parts are called 'horn'"), ([{"name": "horn"}], "needs its cut")])
def test_a_part_no_file_can_be_made_for_changes_nothing(lamp, bad, why):
    name = lamp[0]; R.props(name); d = work(name); was = {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()}
    with pytest.raises(ValueError, match=why):
        R.props(name, parts=bad)
    assert {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()} == was and R.made.props(d)


def test_the_point_that_names_a_piece_is_its_furthest_from_the_body(lamp):
    """where they touch, both have the skin"""
    horn, = [p for p in R.props(lamp[0])["dropped"]["pieces"] if abs(p["centre"][2] - HORN[2]) < 0.01]; assert horn["shells"][0][2] > HORN[2] + 0.028


def test_a_centimetre_high_sculpt_is_told_as_finely(tmp_path, head):
    name, _ = _begun(tmp_path, head, _box([0.1234, 0, 1.1], [0.1, 0.06, 0.05]), scale=0.01); p, = R.props(name)["dropped"]["pieces"]
    assert np.allclose(p["centre"], [0.001234, 0, 0.011], atol=6e-6) and np.allclose(p["size_mm"], [1, 0.6, 0.5], atol=0.006)


def test_bounds_limit_a_shell(lamp):
    name = lamp[0]; cut = {"type": "shell", "at": LOOSE, "bounds": {"z": [HORN[2], 2]}}; rep = R.props(name, parts=[{"name": "tip", "cut": [cut]}])
    tip = Mesh.load(work(name) / "part_tip.ply"); assert 0 < rep["cut_parts"][0][1] < lamp[3] and tip.tri.mean(1)[:, 2].min() >= HORN[2] and rep["kept_triangles"] == lamp[2]
    assert any(p["centre"][2] < HORN[2] and p["came"].startswith("a separate") for p in rep["dropped"]["pieces"])


def test_a_shell_cut_in_two_is_named_once_and_its_cut_takes_both(tmp_path, head):
    bar = _fine(_box([0, 0, 1.1], [0.4, 0.04, 0.04]), 4); name, _ = _begun(tmp_path, head, bar)
    knot = [{"type": "sphere", "c": [0.05, 0, 1.1], "R": 0.05}]; rep = R.props(name, cut=knot); text = LO.dropped_text(rep["dropped"])
    assert len(rep["dropped"]["pieces"]) == 2 and text.count("keep it:") == 1 and text.count("more of a shell named above") == 1
    got = R.props(name, cut=knot, parts=_cuts(text)); assert got["cut_parts"] == [("p0", len(bar.F))] and got["dropped"]["pieces"] == []


def test_every_piece_past_the_listed_ones_has_its_point(tmp_path, head):
    beads = [_dot([0.3, 0, 0.1 * k + 0.05], 0.03 - 0.001 * k) for k in range(9)]; name, _ = _begun(tmp_path, head, *beads); text = LO.dropped_text(R.props(name)["dropped"])
    line, = [l for l in text.splitlines() if "3 smaller ones" in l]; at = json.loads("[" + line.split("same cut: ")[1] + "]"); assert "call again" not in text
    assert [n for _, n in R.props(name, parts=[{"name": f"b{k}", "cut": [{"type": "shell", "at": q}]} for k, q in enumerate(at)])["cut_parts"]] == [len(b.F) for b in beads[6:]]


def test_a_parts_press_names_its_own_file(horned, monkeypatch):  # noqa: F811
    place = {"where": "in the middle", "pair": False, "centre": [0, 0, 0.5], "size_mm": [9, 9, 9], "kind": "flat", "is": "pit", "mm": 7}; from hifipushie import artretopo_steps as S
    monkeypatch.setattr(S, "press", lambda *a: {"sheet": "x", "left_out": {"places": [place] * 9, "reach_mm": [12, 18]}}); monkeypatch.setattr(T, "_img", lambda p: p)
    assert "(part_comb_low_press.json," in T.retopo_press(horned[0], part="comb")[1] and "(press.json," in T.retopo_press(horned[0])[1]
