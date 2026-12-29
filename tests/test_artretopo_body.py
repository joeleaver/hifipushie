"""Artist retopo: one decision of which piece of the sculpt is the body (artretopo_body), used by the cut, the kept piece, the refusals and
the words. Most surface and most triangles must name the same piece, or the artist is asked. (A small lamp meshed finer than its bearer has
more triangles than the whole character.)"""
import json
import re

import numpy as np
import pytest
from test_artretopo_leftout import HEAD, R0, _all, _box, _cuts, _dot, faked, head, horned  # noqa: F401 (fixtures)

from hifipushie import artretopo_body as B
from hifipushie import artretopo_leftout as LO
from hifipushie import artretopo_run as R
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


def test_a_finely_meshed_prop_beside_the_character_is_asked_about(lamp):
    name, began, nb, nh, nl = lamp; a, n, text = _asked(name); told, = [f for f in began["faults"] if "separate parts" in f]
    assert f"{nb} triangles" in text and f"{nl} triangles" in text and "400 x 400 x 1000 mm" in text and "m2 of surface" in text           # enough to tell them apart
    assert "NOT SETTLED which piece is the body" in told and str(a) in told and str(n) in told and "NOT OBVIOUS" not in told
    rep = R.props(name, body=a); text = LO.dropped_text(rep["dropped"]); assert rep["kept_triangles"] == nb == _kept(name) and "the piece you named" in text
    got = R.props(name, body=a, parts=_cuts(text)); assert sorted(n for _, n in got["cut_parts"]) == sorted([nh, nl]) and _kept(name) == nb and got["dropped"]["pieces"] == []
    assert R.props(name, body=n)["kept_triangles"] == nl                                                                                   # the word is the artist's


def test_a_character_with_loose_horns_or_alone_is_never_asked_about(tmp_path, head):
    for k, ms in enumerate(([head], [head, _dot([0.1, 0, 1.02], 0.03), _dot([-0.1, 0, 1.02], 0.03)])):
        (tmp_path / str(k)).mkdir(); name, began = _begun(tmp_path / str(k), *ms); rep = R.props(name); text = LO.dropped_text(rep["dropped"])
        assert rep["kept_triangles"] == len(head.F) == _kept(name) and "body" not in json.loads((work(name) / "props.json").read_text())
        assert not any(w in text + str(began["faults"]) for w in ("NOT SETTLED", "NOT OBVIOUS")) and (text == "" if k == 0 else "a pair" in text and "most surface and most triangles" in text)


def test_the_artists_word_goes_over_both_measures(tmp_path, head):
    bead = _dot([0.4, 0, 0.5], 0.05); name, _ = _begun(tmp_path, head, bead); assert R.props(name)["kept_triangles"] == len(head.F)
    rep = R.props(name, body=[0.4, 0, 0.55]); text = LO.dropped_text(rep["dropped"]); assert rep["kept_triangles"] == len(bead.F) == _kept(name)
    assert json.loads((work(name) / "props.json").read_text())["body"] == [0.4, 0, 0.55] and "the piece you named" in text and "400 x 400 x 1000 mm" in text and "% of the sculpt's surface" in text
    for bad in ([0.4, 0, 0.7], [0.4, 0], "bead", [float("nan"), 0, 0]):
        with pytest.raises(ValueError, match="body: "):
            R.props(name, body=bad)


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


@pytest.mark.parametrize("bad, why", [([{"cut": [{"type": "shell", "at": LOOSE}]}], r"parts\[0\] needs a name"), ([{"name": "a/b", "cut": [1]}], "needs a name"),
                                      ([{"name": "horn", "cut": [{"type": "shell", "at": LOOSE}]}] * 2, "two parts are called 'horn'"), ([{"name": "horn"}], "needs its cut"),
                                      ([{"name": "h" * 300, "cut": [{"type": "shell", "at": LOOSE}]}], "has 300 bytes, at most 40"), ([{"name": "a\0b", "cut": [{"type": "shell", "at": LOOSE}]}], "nothing unprintable")])
def test_a_part_no_file_can_be_made_for_changes_nothing(lamp, bad, why):
    name = lamp[0]; R.props(name, body=BODY); d = work(name); was = {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()}
    with pytest.raises(ValueError, match=why):
        R.props(name, body=BODY, parts=bad)
    assert {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()} == was and R.made.props(d)


