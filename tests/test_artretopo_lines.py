"""Artist retopo: a loop drawn to follow a line (`c.follow`) and the report of how far it comes out from it, on a made-up box."""
import json

import numpy as np

from hifipushie import artretopo_lines as lines
from hifipushie.artretopo_cage import Cage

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
