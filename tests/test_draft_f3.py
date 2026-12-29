"""F3 (trial s4-27): step 4's rows caught, panels, turned_width; the seams row's run hint; design paths; vents as marks."""
import numpy as np
import pytest

from hifipushie import draft_caught, draft_panels, draft_turned, pattern_parts


def _piece(name, pts):
    P = np.array([p for _, p in pts], float)
    return {"name": name, "P": P, "names": {n: i for i, (n, _) in enumerate(pts)}}


# a forepart 300 x 500 mm: front edge on x = 0 (hem h0 .. f1 .. notch n), neck n .. k, shoulder k .. s, side s .. h1
HOST = [("h0", (0, 0)), ("f1", (0, .25)), ("n", (0, .5)), ("k", (.1, .5)), ("s", (.3, .5)), ("h1", (.3, 0))]


def _canvas(front_x):
    """A canvas on the forepart's top half, in its own frame (moved and turned); its front edge at x = front_x."""
    pts = [("b", (front_x, .25)), ("n2", (front_x, .5)), ("k", (.1, .5)), ("s", (.3, .5)), ("i", (.3, .25))]
    R = np.array([[0, -1], [1, 0]])
    return _piece("canvas.L", [(n, tuple(np.array(p) @ R.T + [2, 3])) for n, p in pts])


def _B(front_x):
    return {"pieces": {"front.L": _piece("front.L", HOST), "canvas.L": _canvas(front_x)},
            "edge_arcs": {"front.L": {"front": "h0>f1>n", "neck": "n>k", "shoulder": "k>s"},
                          "canvas.L": {"front": "b>n2", "neck": "n2>k", "shoulder": "k>s"}}}


STEP1 = {"seams": [{"a": "facing.L:front", "b": "front.L:front", "caught": ["canvas.L:front"]},
                   {"a": "collar:neck", "b": "front.L:neck", "caught": ["canvas.L:neck"]},
                   {"a": "front.L:shoulder", "b": "back.L:shoulder", "caught": ["canvas.L:shoulder"]}]}


def test_caught_canvas_short_of_the_front_edge_fails():
    r = draft_caught.row(_B(0.065), STEP1)
    assert r["status"] == "FAIL" and "canvas.L:front lies up to 65 mm off front.L:front" in r["why"]


def test_caught_canvas_to_the_front_edge_passes():
    assert draft_caught.row(_B(0.0), STEP1)["status"] == "PASS"


def test_panels_sliver_side_body_fails_with_mm(monkeypatch):
    ring = {"front.L", "front.R", "side.L", "side.R", "back.L", "back.R"}
    w = {"front.L": .277, "front.R": .277, "side.L": .046, "side.R": .046, "back.L": .248, "back.R": .248}
    monkeypatch.setattr(draft_panels, "_widths", lambda B, d, T, g: [(ring, w, {"front": .029}, {})])
    monkeypatch.setattr("hifipushie.tape_geom.tapes", lambda s3: {"chest": {"kind": "loop"}})
    monkeypatch.setattr(draft_panels, "_neighbours", lambda B, p, r: {"front.L", "back.L"} if "side" in p else {"side.L"})
    plan = {"panels": [{"girth": "chest", "shares": {k: {"source": "convention", "share": v} for k, v in
                                                     {"front": .40, "side": .22, "back": .38}.items()}}]}
    r = draft_panels.rows({"pieces": {p: {} for p in ring}}, plan, {}, {})[0]
    assert r["status"] == "FAIL" and "side is 76 mm a piece too narrow" in r["why"] and "move its seams out" in r["why"]
    w.update({"front.L": .2365, "front.R": .2365, "side.L": .1223, "side.R": .1223, "back.L": .2113, "back.R": .2113})
    assert draft_panels.rows({"pieces": {p: {} for p in ring}}, plan, {}, {})[0]["status"] == "PASS"


def test_turned_width_flat_and_row(monkeypatch):
    # a forepart with a lapel 80 mm wide beside a fold line from (0.1, 0) to (0.1, 0.4)
    pc = _piece("front.R", [("a", (0, 0)), ("b", (.02, .4)), ("c", (.3, .4)), ("d", (.3, 0))])
    pc["P"] = np.array([[.1, 0], [.02, .3], [.02, .4], [.3, .4], [.3, 0]], float)
    pc["names"] = {}
    B = {"pieces": {"front.R": pc}, "folds": [{"piece": "front.R", "name": "lapel_roll", "line": [[.1, 0], [.1, .4]]}]}
    assert draft_turned.flat(B, B["folds"][0]) == pytest.approx(80, abs=1)
    step2 = {"bends": [{"on": "front.R", "fold": "lapel_roll", "trace": "roll.R"}]}
    monkeypatch.setattr(draft_turned, "seen", lambda *a: {"mm": 62.0, "edge": "front_edge.R", "tol": 8.0, "how": "x"})
    r = draft_turned.row(B, {}, step2, {"plan": {"style": step2}, "at": {}})
    assert r["status"] == "FAIL" and "narrow it by 18 mm" in r["why"]


def test_design_path_read(tmp_path):
    f = tmp_path / "design.mjs"
    f.write_text("export default new Design({})\n")
    assert pattern_parts.read_path(str(f)).startswith("export default") and pattern_parts.read_path("@" + str(f))
    with pytest.raises(pattern_parts.InspectRefused):
        pattern_parts.read_path(str(tmp_path / "missing.mjs"))
