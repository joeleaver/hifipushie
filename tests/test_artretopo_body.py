"""Artist retopo: one decision of which piece of the sculpt is the body (artretopo_body), used by the cut, the kept piece, the refusals and
the words. Most surface and most triangles must name the same piece, or the artist is asked. The traps: a small lamp meshed finer than its bearer has
more triangles than the whole character, a floor of two triangles more surface; and both measures may agree on a floor as finely meshed as the character."""
import json
import re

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
BODY, LOOSE = [0, -R0, HEAD[2]], [0, 0, 1.08]        # a point on the body's skin (its face), and on the horn's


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


def _asked(name, **k):
    """the question instead of a body, nothing written; {most surface: its point, most triangles: its point}, the text"""
    d = work(name); was = {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()}
    with pytest.raises(B.Unsettled, match="which piece is the body") as e:
        R.props(name, **k)
    assert {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()} == was
    text = str(e.value); a, n = (json.loads(q) for q in re.findall(r"body=(\[[^]]*\d\])", text)); assert text.index("Most surface:") < text.index("Most triangles:"); return a, n, text


def _sheet(half, z, n):
    """a flat floor, 2 n^2 triangles"""
    g = np.linspace(-half, half, n + 1); V = np.array([[x, y, z] for x in g for y in g]); q = np.add.outer(np.arange(n) * (n + 1), np.arange(n)).ravel()
    return Mesh(V, np.concatenate([np.c_[q, q + n + 1, q + n + 2], np.c_[q, q + n + 2, q + 1]]))


def test_a_finely_meshed_prop_beside_the_character_is_asked_about(lamp):
    name, began, nb, nh, nl = lamp; a, n, text = _asked(name); told, = [f for f in began["faults"] if "separate parts" in f]
    assert f"{nb} triangles" in text and f"{nl} triangles" in text and "400 x 400 x 1000 mm" in text and "m2 of surface" in text           # enough to tell them apart
    assert "NOT SETTLED which piece is the body" in told and str(a) in told and str(n) in told and "NOT OBVIOUS" not in told
    rep = R.props(name, body=a); text = LO.dropped_text(rep["dropped"]); assert rep["kept_triangles"] == nb == _kept(name) and "the piece you named" in text
    got = R.props(name, body=a, parts=_cuts(text)); assert sorted(n for _, n in got["cut_parts"]) == sorted([nh, nl]) and _kept(name) == nb and got["dropped"]["pieces"] == []
    assert R.props(name, body=n)["kept_triangles"] == nl                                                                                   # the word is the artist's


@pytest.mark.parametrize("asked", ["props", "part"])
def test_a_character_on_a_floor_of_two_triangles_is_asked_about(tmp_path, head, asked):
    name, began = _begun(tmp_path, head, _dot(HORN, 0.03), _sheet(1.5, -0.03, 1)); parts = [{"name": "horn", "cut": [{"type": "shell", "at": LOOSE}]}] if asked == "part" else None
    a, n, text = _asked(name, parts=parts); assert "3000 x 3000 x 0 mm" in text and " 2 triangles, 9 m2" in text and any("NOT SETTLED" in f for f in began["faults"])
    rep = R.props(name, body=n, parts=parts); assert rep["kept_triangles"] == len(head.F) == _kept(name) and json.loads((work(name) / "props.json").read_text())["body"] == n
    assert "3000 x 3000 x 0 mm" in LO.dropped_text(rep["dropped"])


def test_a_character_with_loose_horns_or_alone_is_never_asked_about(tmp_path, head):
    for k, ms in enumerate(([head], [head, _dot([0.1, 0, 1.02], 0.03), _dot([-0.1, 0, 1.02], 0.03)])):
        (tmp_path / str(k)).mkdir(); name, began = _begun(tmp_path / str(k), *ms); rep = R.props(name); text = LO.dropped_text(rep["dropped"])
        assert rep["kept_triangles"] == len(head.F) == _kept(name) and "body" not in json.loads((work(name) / "props.json").read_text())
        assert not any(w in text + str(began["faults"]) for w in ("NOT SETTLED", "NOT OBVIOUS")) and (text == "" if k == 0 else "a pair" in text and "most surface and most triangles" in text)


def test_a_floor_as_finely_meshed_as_the_character_names_the_character_dropped(tmp_path, head):
    """both measures say the floor: nobody asks, so the text has to say it"""
    floor = _sheet(1.5, -0.03, 200); assert len(floor.F) > 4 * len(head.F); name, began = _begun(tmp_path, head, floor); text = LO.dropped_text(R.props(name)["dropped"])
    assert _kept(name) == len(floor.F) and "3000 x 3000 x 0 mm" in text.splitlines()[0] and "400 x 400 x 1000 mm" in text and "NOT OBVIOUS" in text and "stands taller" in text
    assert any("NOT OBVIOUS" in f for f in began["faults"]); at = json.loads(text.split("If this one is: body=")[1].splitlines()[0]); assert R.props(name, body=at)["kept_triangles"] == len(head.F)


def test_a_character_tiny_beside_its_ground_is_no_nameless_crumb(tmp_path, head):
    """1 m on 200 m: under a hundredth of the sculpt"""
    ground = _sheet(100, -0.03, 170)
    for k, (who, word) in enumerate(((head, "crumbs too small to see"), (_fine(head, 1), "NOT OBVIOUS"))):
        (tmp_path / str(k)).mkdir(); name, _ = _begun(tmp_path / str(k), who, ground); text = LO.dropped_text(R.props(name)["dropped"]); assert word in text and _kept(name) == len(ground.F)
        at = json.loads(text.split("across, at " if k == 0 else "If this one is: body=")[1].split(")")[0].splitlines()[0]); assert R.props(name, body=at)["kept_triangles"] == len(who.F)


def test_a_dropped_piece_with_half_the_triangles_is_not_obvious(tmp_path, head):
    lamp_ = _fine(_dot(LAMP, 0.05), 3); assert len(head.F) / 2 < len(lamp_.F) < len(head.F); name, _ = _begun(tmp_path, head, lamp_)
    text = LO.dropped_text(R.props(name)["dropped"]); assert _kept(name) == len(head.F) and "NOT OBVIOUS which is the body: this one has 98% of the triangles of" in text


def test_near_ties():
    assert B.best([2.0, 1.999], [100, 99]) == (0, 0) and B.best([2.0, 1.999], [99, 100]) == (0, 1)              # as near as you like: agreed, or asked
    assert B.best([2.0, 2.0 + 1e-9], [100, 100]) == (1, 1) and B.best([2.0 + 1e-9, 2.0], [99, 100]) == (1, 1)     # equal in one: the other decides
    assert B.best([2.0, 1.0], [100, 100]) == (0, 0) and B.best([-1, 1.0], [500, 3]) == (1, 1)                   # -1: not a candidate


def test_twins_are_named_both(tmp_path):
    name, _ = _begun(tmp_path, _dot([0.5, 0, 0.3], 0.3), _dot([-0.5, 0, 0.3], 0.3)); text = LO.dropped_text(R.props(name)["dropped"]); assert "NOT OBVIOUS" in text and "100% of the surface" in text


def test_the_artists_word_goes_over_both_measures(tmp_path, head):
    bead = _dot([0.4, 0, 0.5], 0.05); name, _ = _begun(tmp_path, head, bead); assert R.props(name)["kept_triangles"] == len(head.F)
    rep = R.props(name, body=[0.4, 0, 0.55]); text = LO.dropped_text(rep["dropped"]); assert rep["kept_triangles"] == len(bead.F) == _kept(name)
    assert json.loads((work(name) / "props.json").read_text())["body"] == [0.4, 0, 0.55] and "the piece you named" in text and "400 x 400 x 1000 mm" in text and "% of the sculpt's surface" in text
    for bad in ([0.4, 0, 0.7], [0.4, 0], "bead", [float("nan"), 0, 0]):
        with pytest.raises(ValueError, match="body: "):
            R.props(name, body=bad)


def test_the_named_point_picks_the_piece_the_cuts_leave_too(tmp_path):
    """a figure fused to its floor and cut free of it: the shell is one, the word is about the piece"""
    floor = _box([0, 0, -0.05], [3, 3, 0.1]); post = _fine(_box([0, 0, 0.5], [0.1, 0.1, 1.0]), 4); m = _all(floor, post)
    link = [[int(np.linalg.norm(m.V - p, axis=1).argmin()) for p in ([-1.5, -1.5, 0], [-0.05, -0.05, 0], [-0.05, -0.05, 0.0625])]]        # one triangle, where the cut is
    m = Mesh(m.V, np.concatenate([m.F, link]), weld=False); assert len(np.unique(m.components())) == 1; write_ply(tmp_path / "s.ply", m.V, m.F)
    name = str(tmp_path / "ch"); R.start(name, str(tmp_path / "s.ply"), align=False); cut = [{"type": "cylinder", "axis": "z", "c": [0, 0, 0], "R": 9, "span": [-0.09, 0.1]}]
    a, t, text = _asked(name, cut=cut); assert "your cuts split the body into" in text
    assert R.props(name, cut=cut, body=t)["kept_triangles"] == _kept(name) and Mesh.load(work(name) / "high_body.ply").V[:, 2].min() > 0
    rep = R.props(name, cut=cut, body=a); assert Mesh.load(work(name) / "high_body.ply").V[:, 2].max() < 0.01; scrap = LO.dropped_text(rep["dropped"])
    assert "NOT a scrap" in scrap; at = json.loads(scrap.split("this one is the character: body=")[1].splitlines()[0])
    R.props(name, cut=cut, body=at); assert Mesh.load(work(name) / "high_body.ply").V[:, 2].min() > 0
    a, t, text = _asked(name, cut=cut, body=[0, -0.05, 0.05]); assert "The point you gave is in what your cuts take" in text


def test_cuts_that_leave_a_crumb_of_the_body_are_blamed_for_it(lamp):
    """the crumb was kept, and the lamp beside it called the body"""
    name, _, _, nh, nl = lamp; cut = [{"type": "sphere", "c": [0, 0, 0.5], "R": 2, "bounds": {"z": [0.012, 1.01], "x": [-0.25, 0.25]}}]
    with pytest.raises(ValueError, match="next to nothing of the body is left.*shrink the cuts") as e:
        R.props(name, cut=cut, body=BODY)
    other, crumb = (json.loads(q) for q in re.findall(r"body=(\[[^]]*\d\])", str(e.value))); assert R.props(name, cut=cut, body=other)["kept_triangles"] in (nh, nl)
    assert 0 < R.props(name, cut=cut, body=crumb)["kept_triangles"] < 200


def test_what_is_left_out_is_measured_with_the_record_as_it_stands(tmp_path, head, monkeypatch):
    """the press and the report ask nobody which piece is the body, and refuse no recorded cut: the lamp was cut as a prop when the bead was the body"""
    lamp_ = _fine(_dot(LAMP, 0.05), 4); name, _ = _begun(tmp_path, head, lamp_, _dot(HORN, 0.03)); d = work(name); seen = []; write_ply(d / "low.ply", head.V, head.F)
    monkeypatch.setattr(LO, "missing", lambda full, sources, *a: seen.append(sum(len(s.F) for s in sources)) or [])
    on = [0, -R0, HEAD[2]]; R.props(name, cut=[{"type": "shell", "at": [0.35, 0, 0.65]}], body=on); LO.left_out(d); assert seen.pop() == len(head.F) + len(_dot(HORN, 0.03).F)       # the horn was dropped
    J = json.loads((d / "props.json").read_text())
    for change in ({"body": [0.35, 0, 0.65]}, {"cut": [{"type": "shell", "at": [0.6, 0, 0.6]}]}, {"body": None}):       # the body itself; far from every skin; nobody's word
        (d / "props.json").write_text(json.dumps({**J, **change})); r = LO.left_out(d); assert r["failed"] == [] and seen.pop() == len(head.F) + len(_dot(HORN, 0.03).F)


@pytest.mark.parametrize("R_", [0.06, 0.04], ids=["cut away", "partly cut"])
def test_the_body_cannot_be_taken_for_a_loose_piece_whatever_else_is_cut(lamp, R_):
    """the lamp a primitive: `at` on the body's skin was taken for the horn's, and the horn became the body"""
    name, _, nb, nh, nl = lamp; c = (LAMP + ([0, 0, 0] if R_ > 0.05 else [0.03, 0, 0])).tolist(); item = {"type": "sphere", "c": c, "R": R_ - 0.006}
    skin = R.Mesh.load(work(name) / "high.ply"); at = skin.V[np.linalg.norm(skin.V - [0, -R0, HEAD[2]], axis=1).argmin()].tolist()
    with pytest.raises(ValueError, match="the body's own"):
        R.props(name, body=BODY, items=[item], parts=[{"name": "horn", "cut": [{"type": "shell", "at": at}]}])
    first = R.props(name, items=[item], body=BODY); assert first["kept_triangles"] == nb
    got = R.props(name, items=[item], body=BODY, parts=_cuts(LO.dropped_text(first["dropped"])))                                        # its own advice is never refused
    assert [n for _, n in got["cut_parts"]] == ([nh] if R_ > 0.05 else [nl, nh] if got["cut_parts"][0][1] == nl else [nh, nl]) and _kept(name) == nb and not got["dropped"]["pieces"]


@pytest.fixture
def floor(tmp_path, head):
    """a character on a floor of its own with more surface than it has"""
    slab = _box([0, 0, -0.1], [1.2, 1.2, 0.02]); return *_begun(tmp_path, head, slab), len(head.F), len(slab.F)


def test_cutting_all_of_the_body_is_refused_with_the_way_on(floor):
    name, _, nb, ns = floor; a, n, _ = _asked(name); cut = [{"type": "sphere", "c": [0, 0, -0.1], "R": 5, "bounds": {"z": [-1, -0.05]}}]
    with pytest.raises(ValueError, match="take all of it.*name the body: body=") as e:
        R.props(name, cut=cut, body=a)
    at = json.loads(str(e.value).split("name the body: body=")[1].split(" is on")[0]); assert R.props(name, cut=cut, body=at)["kept_triangles"] == nb
    with pytest.raises(ValueError, match="take the whole sculpt"):
        R.props(name, cut=[{"type": "sphere", "c": [0, 0, 0], "R": 9}], body=a)


def test_a_body_that_cuts_split_is_told_from_a_scrap(tmp_path):
    post = _fine(_box([0, 0, 0.5], [0.1, 0.1, 1.0]), 4); name, _ = _begun(tmp_path, post, _fine(_dot(LAMP, 0.05), 3))
    band = lambda lo, hi: {"type": "cylinder", "axis": "z", "c": [0, 0, 0], "R": 1, "span": [lo, hi], "bounds": {"x": [-0.2, 0.2]}}
    text = LO.dropped_text(R.props(name, cut=[band(0.4, 0.5)], body=[0, -0.05, 0.8])["dropped"]); z = Mesh.load(work(name) / "high_body.ply").V[:, 2]
    assert z.min() > 0.45 and "NOT a scrap" in text and "split the body" in text and "a scrap: grow" not in text
    rep = R.props(name, cut=[band(0.06, 0.16), band(0.84, 0.94)], body=[0, -0.05, 0.5]); text = LO.dropped_text(rep["dropped"]); z = Mesh.load(work(name) / "high_body.ply").V[:, 2]
    assert 0.06 < z.min() < z.max() < 0.94 and text.count("a scrap: grow") == 2 and "NOT a scrap" not in text and rep["parts_after_cut"] == 4


def test_of_a_split_body_the_piece_is_asked_for_when_the_measures_differ(tmp_path):
    post = _fine(_box([0, 0, 0.5], [0.1, 0.1, 1.0]), 4); top = post.tri.mean(1)[:, 2] > 0.75; name, _ = _begun(tmp_path, post.submesh(~top), _fine(post.submesh(top), 3))
    cut = [{"type": "cylinder", "axis": "z", "c": [0, 0, 0], "R": 1, "span": [0.6, 0.7]}]; a, n, text = _asked(name, cut=cut); assert "Of the pieces your cuts split" in text
    z = lambda: Mesh.load(work(name) / "high_body.ply").V[:, 2]
    p, = R.props(name, cut=cut, body=a)["dropped"]["pieces"]; assert z().max() < 0.7 and p["came"].startswith("cut off"); R.props(name, cut=cut, body=n); assert z().min() > 0.65


def test_a_point_far_from_every_skin_names_nothing(lamp):
    name = lamp[0]; part = lambda at: [{"name": "horn", "cut": [{"type": "shell", "at": at}]}]
    with pytest.raises(ValueError, match=r"is 1\.079e\+06 mm from the nearest skin.*in metres"):
        R.props(name, body=BODY, parts=part([0, 0, 1080]))                                                       # millimetres
    with pytest.raises(ValueError, match="30 mm from the nearest skin"):
        R.props(name, body=[0, 0, 1.11])
    assert R.props(name, body=BODY, parts=part([0, 0, 1.085]))["cut_parts"] == [("horn", lamp[3])]               # read off a sheet, 5 mm off


def test_the_skin_at_a_point_counts_not_the_nearest_vertex(tmp_path):
    """the middle of a big flat side is far from its corners; a bead's vertex near it is not what was named"""
    name, _ = _begun(tmp_path, _box([0, 0, 0.5], [1, 1, 1]), _box([0, 0, 1.2], [0.3, 0.3, 0.3]), _dot([0, -0.2, 1.2], 0.02))
    got = R.props(name, body=[0, 0, 0], parts=[{"name": "lid", "cut": [{"type": "shell", "at": [0, -0.151, 1.2]}]}]); assert got["cut_parts"] == [("lid", 12)]


def test_distance_to_a_triangle_by_its_face_edges_and_corners():
    T_ = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], float)
    for p, d in (([0.2, 0.2, 0.3], 0.3), ([0.5, -0.4, 0], 0.4), ([1, 1, 0], 0.5 ** 0.5), ([-3, -4, 0], 5), ([0.2, 0.2, 0], 0)):
        assert abs(B.distance(np.array(p, float), T_)[0] - d) < 1e-12
    assert B.distance(np.array([0, 0, 1.0]), np.zeros((1, 3, 3)))[0] == 1                             # a triangle without a surface


@pytest.mark.parametrize("bad, why", [([{"cut": [{"type": "shell", "at": LOOSE}]}], r"parts\[0\] needs a name"), ([{"name": "a/b", "cut": [1]}], "needs a name"),
                                      ([{"name": "horn", "cut": [{"type": "shell", "at": LOOSE}]}] * 2, "two parts are called 'horn'"), ([{"name": "horn"}], "needs its cut"),
                                      ([{"name": "h" * 300, "cut": [{"type": "shell", "at": LOOSE}]}], "has 300 bytes, at most 40"), ([{"name": "a\0b", "cut": [{"type": "shell", "at": LOOSE}]}], "nothing unprintable")])
def test_a_part_no_file_can_be_made_for_changes_nothing(lamp, bad, why):
    name = lamp[0]; R.props(name, body=BODY); d = work(name); was = {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()}
    with pytest.raises(ValueError, match=why):
        R.props(name, body=BODY, parts=bad)
    assert {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()} == was and R.made.props(d)


def test_the_point_that_names_a_piece_is_its_furthest_from_the_body(lamp):
    """where they touch, both have the skin"""
    horn, = [p for p in R.props(lamp[0], body=BODY)["dropped"]["pieces"] if abs(p["centre"][2] - HORN[2]) < 0.01]; assert horn["shells"][0][2] > HORN[2] + 0.028


def test_a_centimetre_high_sculpt_is_told_as_finely(tmp_path, head):
    name, _ = _begun(tmp_path, head, _box([0.1234, 0, 1.1], [0.1, 0.06, 0.05]), scale=0.01); p, = R.props(name)["dropped"]["pieces"]
    assert np.allclose(p["centre"], [0.001234, 0, 0.011], atol=6e-6) and np.allclose(p["size_mm"], [1, 0.6, 0.5], atol=0.006)


def test_bounds_limit_a_shell(lamp):
    name = lamp[0]; cut = {"type": "shell", "at": LOOSE, "bounds": {"z": [HORN[2], 2]}}; rep = R.props(name, body=BODY, parts=[{"name": "tip", "cut": [cut]}])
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


# ---- pieces that touch: a point where two skins meet names either, by the order of the triangles
MAN, HAT = _fine(_box([0.0013, 0.0017, 0.5], [0.4, 0.4, 1]), 2), _box([0, 0, 1.05], [0.6, 0.6, 0.1])
ORDERS = pytest.mark.parametrize("order", [1, -1], ids=["in order", "reversed"])


@ORDERS
@pytest.mark.parametrize("cells", [1, 200], ids=["asked", "agreed"])
def test_every_printed_body_point_keeps_the_piece_it_is_printed_for(tmp_path, cells, order):
    """a hat resting on a man on a floor: the man's point lay under the hat too, and kept the hat"""
    floor = _sheet(1.5, -0.001, cells); name, _ = _begun(tmp_path, *[HAT, MAN, floor][::order]); size = {"400 x 400 x 1000": len(MAN.F), "600 x 600 x 100": len(HAT.F), "3000 x 3000 x 0": len(floor.F)}
    text = _asked(name)[2] if cells == 1 else LO.dropped_text(R.props(name)["dropped"]).split("\n", 1)[1]
    told = re.findall(r"(\d+ x \d+ x \d+) mm.*?body=(\[[^]]*\d\])", text, re.S); assert len(told) == 2 and "400 x 400 x 1000" in dict(told)
    for mm, at in told:
        assert R.props(name, body=json.loads(at))["kept_triangles"] == size[mm]


@ORDERS
def test_the_cuts_of_two_loose_pieces_that_touch_take_one_each(tmp_path, order):
    pole, block = _fine(_box([0, 0, 1.35], [0.04, 0.04, 0.3]), 1), _box([0, 0, 1.55], [0.2, 0.2, 0.1]); name, _ = _begun(tmp_path, _fine(_box([0, 0, 0.5], [1, 1, 1]), 3), *[block, pole][::order])
    rep = R.props(name, parts=_cuts(LO.dropped_text(R.props(name)["dropped"]))); assert sorted(n for _, n in rep["cut_parts"]) == [len(block.F), len(pole.F)] and rep["dropped"]["pieces"] == []


@ORDERS
def test_a_point_where_two_pieces_touch_names_neither(tmp_path, order):
    name, _ = _begun(tmp_path, *[HAT, MAN][::order]); both = [0.05, 0.02, 1.0]
    for k in ({"body": both}, {"parts": [{"name": "hat", "cut": [{"type": "shell", "at": both}]}]}):
        with pytest.raises(ValueError, match="on the skin of two pieces that touch there"):
            R.props(name, **k)
    b = B.Body(Mesh.load(work(name) / "high.ply")); assert R.cut_mask(b, [{"type": "shell", "at": both}], recorded=True).any()                # a record is never refused


@pytest.mark.parametrize("side", [1, -1])
def test_the_point_of_a_side_the_cuts_leave_is_clear_of_what_touches_it(tmp_path, side):
    """only the top face of the post is left, and half of it lies under a lid that is kept as a part"""
    post = _fine(_box([0, 0, 0.5], [0.1, 0.1, 1.0]), 5); lid = _box([side * 0.1, 0, 1.05], [0.2, 0.3, 0.1]); cut = [{"type": "cylinder", "axis": "z", "c": [0, 0, 0], "R": 1, "span": [0.3, 0.995]}]
    name, _ = _begun(tmp_path, lid, post); k = {"cut": cut, "parts": [{"name": "lid", "cut": [{"type": "shell", "at": [side * 0.1, 0, 1.1]}]}]}
    top, = R.props(name, body=[0, -0.05, 0.1], **k)["dropped"]["pieces"]; assert top["came"].startswith("cut off") and top["keep"][0][0] * side < 0
    R.props(name, body=top["keep"][0], **k); assert Mesh.load(work(name) / "high_body.ply").V[:, 2].min() == 1


def test_a_piece_another_lies_on_all_over_has_no_point_and_says_so(tmp_path, head):
    """a label laid on a board: every point of it is the board's skin as well"""
    board = _box([0.6, 0, 0.5], [0.02, 0.5, 0.5]); label = Mesh(np.array([[0.61, y, z] for y in (-0.05, 0.05) for z in (0.45, 0.55)]), [[0, 2, 3], [0, 3, 1]]); T_ = label.tri
    assert B.spot(T_, board.tri, 1.0) is None and B.spot(T_, board.tri + [0.001, 0, 0], 1.0)[0] == 0.61
    name, _ = _begun(tmp_path, head, board, label); text = LO.dropped_text(R.props(name)["dropped"]); assert "no point names it alone" in text and "None" not in text and len(_cuts(text)) == 1


def test_a_spot_is_found_however_the_others_lie():
    """on a few big triangles the middle of each may be covered: another point of them is free"""
    side = _box([0, 0, 0], [1, 1, 1]); caps = [_box(c + 0.05 * n, [0.1, 0.1, 0.1]).tri for c, n in zip(side.tri.mean(1), side.face_normals)]; at = np.array(B.spot(side.tri, np.concatenate(caps), 1.0))
    assert B.distance(at, side.tri).min() < 1e-6 and min(B.distance(at, c).min() for c in caps) > 1e-3
    puck = _fine(_box([0, 0, 0], [0.4, 0.4, 0.1]), 2); plates = [Mesh(_sheet(2, z, 1).V, _sheet(2, z, 1).F).tri for z in (-0.05, 0.05)]           # big triangles: their corners are far from where they touch
    assert abs(B.spot(puck.tri, np.concatenate(plates), 4.0)[2]) < 0.049
    ball = _fine(_dot([0, 0, 0.1], 0.1), 2).tri
    for T_ in (ball, ball[::-1]):
        assert B.spot(T_, _sheet(1, 0, 50).tri, 2.0)[2] > 0.19                                              # the furthest: the top of a ball on a floor


def test_a_loose_horn_and_one_cut_off_are_no_pair():
    """called a pair, with a cut that took one"""
    got = LO._pairs([{"centre": np.array([x, 0, 0.5]), "box": np.array([[x - 0.02, 0, 0.4], [x + 0.02, 0.1, 0.6]]), "came": c} for x, c in ((0.2, "a"), (-0.2, "b"))], 1.0); assert [t["pair"] for t in got] == [False, False]


def test_a_pair_is_as_doubtful_as_its_likelier_one(tmp_path):
    ball = lambda s, n: _fine(_dot([s * 0.5, 0, 0.5], 0.1), n); back = _sheet(1.5, 0, 160); size = [len(ball(1, n).F) for n in (1, 4)]
    for n in ((1, 4), (4, 1)):
        d = tmp_path / str(n[0]); d.mkdir(); name, _ = _begun(d, back, ball(1, n[0]), ball(-1, n[1])); got = R.props(name)["dropped"]; p, = got["pieces"]; assert p["pair"] and p["may_be"] and p["share_triangles"] > B.DOUBT
        l, r = _sides(LO.dropped_text(got)); assert l[0] > 0 > r[0] and [R.props(name, body=q)["kept_triangles"] for q in (l, r)] == [size[k == 4] for k in n]


def _sides(text):
    """the points printed for a pair that may be the body"""
    assert "one of these" in text; return [json.loads(re.search(rf"If the {s} one is[^:]*: body=(\[[^]]*\])", text)[1]) for s in ("left", "right")]


def test_both_sides_of_a_split_body_that_mirror_each_other_have_their_point(tmp_path):
    bar = _fine(_box([0, 0, 0.5], [1, 0.1, 0.1]), 4); x = bar.tri.mean(1)[:, 0]; fine = _fine(bar.submesh(x < -0.25), 2); m = _all(bar.submesh(x >= -0.25), fine, _box([0, 0, 0], [0.1, 0.1, 0.1]))
    name, _ = _begun(tmp_path, m); cut = [{"type": "cylinder", "axis": "x", "c": [0, 0, 0.5], "R": 1, "span": list(s)} for s in ((-0.27, -0.2), (0.2, 0.27))]
    got = R.props(name, cut=cut, body=[0, -0.05, 0.5])["dropped"]; l, r = [q for p in got["pieces"] if p["pair"] and p["came"].startswith("cut") for q in p["keep"]] or (None, None)
    assert l and l[0] > 0.2 and r[0] < -0.2 and _sides(LO.dropped_text(got)) == [l, r]


def test_the_taller_of_a_pair_counts(tmp_path):
    post = lambda s, h: _box([s * 0.5, 0, h / 2], [0.05, 0.05, h]); name, _ = _begun(tmp_path, _box([0, 0, 0.5], [0.3, 0.3, 1]), post(1, 1), post(-1, 1.01))
    p, = R.props(name)["dropped"]["pieces"]; assert p["pair"] and p["taller"] and p["may_be"]


def test_a_pair_has_the_larger_surface_of_its_two():
    side = lambda x, share: {"centre": np.array([x, 0, 0.5]), "box": np.array([[x - 0.1, 0, 0.4], [x + 0.1, 0.1, 0.6]]),
            "share": share, "share_triangles": 0.1, "taller": False, "shells": [], "keep": []}
    for l, r in ((0.2, 0.6), (0.6, 0.2)):
        one, = LO._pairs([side(0.5, l), side(-0.5, r)], 1.0); assert one["pair"] and one["share"] == 0.6


def test_of_a_pair_the_one_that_has_a_point_keeps_its_cut(tmp_path, head):
    label = lambda s, x: Mesh(np.array([[s * x, y, z] for y in (-0.05, 0.05) for z in (0.45, 0.55)]), [[0, 2, 3], [0, 3, 1]]); boards = [_box([s * 0.6, 0, 0.5], [0.02, 0.5, 0.5]) for s in (1, -1)]
    name, _ = _begun(tmp_path, head, *boards, label(1, 0.61), label(-1, 0.612)); text = LO.dropped_text(R.props(name)["dropped"]); assert "no point names the left one alone" in text
    rep = R.props(name, parts=_cuts(text)); assert 2 in [n for _, n in rep["cut_parts"]] and len(rep["dropped"]["pieces"]) == 1


@ORDERS
def test_the_point_of_a_scrap_is_clear_of_the_side_that_is_kept(tmp_path, order):
    """a hat fused to the slab under it by one triangle only: the cut frees it, and they still touch"""
    slab, hat = _box([0.0013, 0.0017, 0.05], [0.4, 0.4, 0.1]), _fine(_box([0, 0, -0.05], [0.6, 0.6, 0.1]), 3); m = _all(*[slab, hat][::order]); near = lambda p: int(np.linalg.norm(m.V - p, axis=1).argmin())
    m = Mesh(m.V, np.concatenate([m.F, [[near([0.2, 0.2, 0.1]), near([0.3, 0.3, 0]), near([0.3, 0.3, -0.0125])]]]), weld=False); assert len(np.unique(m.components())) == 1
    write_ply(tmp_path / "s.ply", m.V, m.F); name = str(tmp_path / "ch"); R.start(name, str(tmp_path / "s.ply"), align=False); cut = [{"type": "sphere", "c": (np.array([0.8, 0.8, 0.0875]) / 3).tolist(), "R": 0.005}]
    p, = R.props(name, cut=cut)["dropped"]["pieces"]; assert p["came"].startswith("cut off") and R.props(name, cut=cut, body=p["keep"][0])["kept_triangles"] == 12


def test_the_tool_hands_on_the_artists_word(lamp, monkeypatch):
    seen = []; monkeypatch.setattr(R, "props", lambda *a: seen.append(a) or {"dropped": {"pieces": [], "crumbs": 0}}); from hifipushie import artretopo_study as St
    monkeypatch.setattr(St, "views", lambda *a, **k: ("p", "")); monkeypatch.setattr(T, "_img", lambda p: p); T.retopo_primitives(lamp[0], body=BODY); assert seen[0][6] == BODY


def test_the_way_on_after_a_crumb_is_never_the_body_itself(tmp_path):
    """most of what is left may be the crumb"""
    body = _fine(_box([0, 0, 0.5], [1, 1, 1]), 4); name, _ = _begun(tmp_path, body, _box([0.9, 0, 0.5], [0.02, 0.02, 0.02])); cut = [{"type": "sphere", "c": [-0.5, -0.5, 0], "R": 1.65, "bounds": {"x": [-1, 0.6]}}]
    with pytest.raises(ValueError, match="next to nothing") as e:
        R.props(name, cut=cut)
    at = json.loads(str(e.value).split("name the body: body=")[1].split(" is on")[0]); assert abs(at[0] - 0.9) < 0.011
