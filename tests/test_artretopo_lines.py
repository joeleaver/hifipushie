"""Artist retopo: a loop drawn to follow a line (`c.follow`) and the report of how far it comes out from it, on a made-up box."""
import json

import numpy as np
import pytest

from hifipushie import artretopo_lines as lines
from hifipushie import artretopo_run as R
from hifipushie import artretopo_steps as S
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_mesh import read_ply, write_ply
from hifipushie.artretopo_state import work
from test_artretopo_sag import EVEN, _rings

H = 0.1                                          # half the box's side: its top edge is the square rim
SQUARE = [[-H, -H, H], [H, -H, H], [H, H, H], [-H, H, H]]
COARSE, HELD = (-H, 0, H), (-H, -H + 0.004, -0.05, 0, 0.05, H - 0.004, H)      # held: a supporting loop beside every edge


def _box(c, at):
    """a closed box of quads with grid lines at `at` along x, y and z; returns its top edge, in order"""
    n = len(at) - 1; ids = {}
    v = lambda k: ids[k] if k in ids else ids.setdefault(k, c.add([at[i] for i in k]))
    for ax in range(3):
        for end in (0, n):
            for i in range(n):
                for j in range(n):
                    q = [v(tuple(np.insert([a, b], ax, end).tolist())) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                    c.quad(*(q if (end > 0) != (ax == 1) else q[::-1]))
    r = range(n)
    return [ids[k] for k in [(i, 0, n) for i in r] + [(n, j, n) for j in r] + [(n - i, n, n) for i in r] + [(0, n - j, n) for j in r]]


def _saved(tmp_path, at, **k):
    c = Cage(None); c.add([9, 9, 9]); rim = _box(c, at)                         # the first vertex is on no face: numbers shift
    c.follow("rim", rim, SQUARE, closed=True, **k); V, F = c.save(tmp_path / "cage.ply")
    return V, F, json.loads((tmp_path / "cage_lines.json").read_text())


def test_a_rim_drawn_on_its_line_comes_out_inside_it_and_supporting_loops_hold_it(tmp_path):
    V, F, L = _saved(tmp_path, COARSE); r = lines.report(*lines.smoothed(V, F), L)["rim"]
    assert np.allclose(V[L["rim"]["loop"]][:, 2], H)                            # drawn exactly on it, and the numbers are the saved cage's
    assert not r["ok"] and r["strays_mm"] > 20 and len(r["each_point_mm"]) == 8
    note, = lines.notes({"rim": r}); assert "'rim'" in note and "allowed 4.0" in note
    V, F, L = _saved(tmp_path, HELD); r = lines.report(*lines.smoothed(V, F), L)["rim"]
    assert r["ok"] and r["strays_mm"] < 4 and lines.notes({"rim": r}) == []


def test_it_says_where_and_follows_the_rim_between_the_drawn_points(tmp_path):
    V, F, L = _saved(tmp_path, HELD); P, G = lines.smoothed(V, F)
    a, b = L["rim"]["loop"][2:4]; mid = lines._path(lines._beside(G), a, b); assert len(mid) == 5         # two levels: four edges
    P[mid[2]] += [0, 0, 0.03]                                                   # a bump no drawn point shows
    r = lines.report(P, G, L)["rim"]
    assert not r["ok"] and 25 < r["strays_mm"] < 31 and np.allclose(r["at"], P[mid[2]], atol=2e-3) and max(r["each_point_mm"]) < 4


def test_a_rim_that_covers_only_part_of_its_line_is_told(tmp_path):
    c = Cage(None); rim = _box(c, HELD); c.follow("front", rim[1:4], [SQUARE[0], SQUARE[1]]); V, F = c.save(tmp_path / "cage.ply")
    r = lines.report(*lines.smoothed(V, F), json.loads((tmp_path / "cage_lines.json").read_text()))["front"]
    assert r["strays_mm"] < 4 and r["line_without_rim_mm"] > 90 and not r["ok"] and r["line_at"][0] == pytest.approx(H, abs=1e-3)
    assert "where its line passes" in lines.notes({"front": r})[0]


def test_what_cannot_be_followed_is_refused_and_old_lines_go(tmp_path):
    c = Cage(None); rim = _box(c, HELD)
    for loop, line, k in ((rim, [[0, 0, 0]], {}), (rim, [[0, 0], [1, 1]], {}), (rim, [[0, 0, 0], [0, 0, np.nan]], {}), (rim[:1], SQUARE, {}), (rim, SQUARE, {"within": 0})):
        with pytest.raises(ValueError, match="follow 'x'"):
            c.follow("x", loop, line, **k)
    c.follow("x", rim, SQUARE, closed=True); c.save(tmp_path / "cage.ply"); assert (tmp_path / "cage_lines.json").exists()
    c.lines.clear(); c.save(tmp_path / "cage.ply"); assert not (tmp_path / "cage_lines.json").exists()
    c.follow("x", [rim[0], rim[2]], SQUARE)
    with pytest.raises(ValueError, match="no edge of the cage joins"):
        c.save(tmp_path / "cage.ply")


def test_the_cage_and_the_press_report_it(tmp_path, monkeypatch):
    """retopo_cage reports the subdivided cage; retopo_press the mesh the press left (Blender faked: subdivided, one side pushed in)"""
    c = Cage(None); _box(c, (-0.12, 0, 0.12)); write_ply(tmp_path / "s.ply", *lines.smoothed(c.V, c.F, 3)); d = str(tmp_path / "ch")
    R.start(d, str(tmp_path / "s.ply"), align=False)
    code = (f"import sys; sys.path.insert(0, {str(__file__.rsplit('/', 1)[0])!r}); import test_artretopo_lines as t\n"
            "c.follow('rim', t._box(c, t.HELD), t.SQUARE, closed=True)\n")
    rep = R.cage(d, code.replace("HELD", "COARSE")); assert any("rim" in n for n in rep["notes"]) and rep["faults"] == []
    rep = R.cage(d, code); assert rep["lines_unpressed"]["rim"]["ok"] and not any("rim" in n for n in rep["notes"])

    def fake(step, job, gb, **k):
        V, F = lines.smoothed(*read_ply(work(d) / "cage.ply")[:2]); V[V[:, 0] > 0.09, 0] -= 0.02
        write_ply(work(d) / "low.ply", V, F); (work(d) / "press.json").write_text("{}")
        for e, t in (("seams", "[]"), ("groups", "{}"), ("invented", "[]")):
            (work(d) / f"low_{e}.json").write_text(t)
    monkeypatch.setattr(S, "blender", fake); monkeypatch.setattr(S.sheets, "grid", lambda *a, **k: None)
    monkeypatch.setattr(S.leftout, "left_out", lambda *a, **k: {"places": [], "uncaged": [], "reach_mm": [12, 18]})      # test_artretopo_leftout's; seconds each
    out = S.press(d); r = out["lines"]["rim"]
    assert not r["ok"] and 17 < r["strays_mm"] < 24 and out["lines_notes"] and json.loads((work(d) / "press.json").read_text())["lines"]
    assert S.made.fault(work(d), "low") is None and "notes" not in out
    told = work(d) / "cage_check.json"; told.write_text(json.dumps({**json.loads(told.read_text()), "landed_mm": {"vertices": 4}, "press_levels": 1}))
    assert "c.levels = 0" in S.press(d, levels=0)["notes"][0] and "notes" not in S.press(d, levels=1)       # landed for other levels than it is pressed with
    b = _rings(np.r_[EVEN[:3], EVEN[-3:]]); b.levels = 0; b.save(tmp_path / "b.ply"); long = [n for n in b.notes if "long edges" in n]; assert long
    was = json.loads(told.read_text()); told.write_text(json.dumps({**was, "landed_mm": None, "press_levels": 0, "notes": long}))                   # so was the note on long edges
    out = S.press(d, levels=1)["notes"]; assert len(out) == 1 and "long edges" in out[0] and "c.levels = 1" in out[0] and "notes" not in S.press(d, levels=0)
    told.write_text(json.dumps({**was, "landed_mm": None, "press_levels": 0, "notes": []})); assert "notes" not in S.press(d, levels=1); told.write_text(json.dumps(was))
    assert "after=0" in S.press(d, after=0)["notes"][0] and "notes" not in S.press(d, after=2)
