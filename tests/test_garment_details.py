"""Step 7, details and trims (T10, C290): marks on a synthetic flat pattern anchored barycentrically and carried onto a
deformed copy; an edge-following trim; rows; refusals (positions at step 7, unknown names, outside the piece, unmarked,
cloth-made); the marks' validation at the flat step (6); the record write (7 + 7a) and chain_presim's step-7 hook. Cheap: no
builds, no renders."""
import json
import pickle

import numpy as np
import pytest
from PIL import Image

from hifipushie import garment_details as gd, garment_details_tool as gdt, garment_record as gr, store


def _grid(x0, w=0.2, h=0.4, s=0.01):
    nx, ny = int(round(w / s)) + 1, int(round(h / s)) + 1
    u, v = np.meshgrid(np.linspace(0, w, nx), np.linspace(0, h, ny))
    uv = np.c_[u.ravel() + x0, v.ravel()]
    F = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            F += [[a, a + 1, a + nx + 1], [a, a + nx + 1, a + nx]]
    return uv, np.asarray(F), nx


def flat_M():
    """Two 200 x 400 mm pieces, front.L and front.R, each with corner points a (top left), b (bottom left), c and
    marks button1..3 down the left side."""
    uvs, Fs, pc, pts = [], [], [], {}
    o = 0
    for k, (p, x0) in enumerate((("front.L", 0.0), ("front.R", 0.5))):
        uv, F, nx = _grid(x0)
        ny = len(uv) // nx
        idx = lambda i, j: o + j * nx + i
        pts.update({f"{p}:a": idx(0, ny - 1), f"{p}:b": idx(0, 0), f"{p}:c": idx(nx - 1, 0)})
        pts.update({f"{p}:button{n}": idx(5, 10 * n) for n in (1, 2, 3)})
        uvs.append(uv)
        Fs.append(F + o)
        pc += [k] * len(uv)
        o += len(uv)
    return {"uv": np.concatenate(uvs), "F": np.concatenate(Fs), "piece": np.asarray(pc), "names": ["front.L", "front.R"],
            "points": pts, "marks": {}, "closures": []}


def bent(X):
    """The flat layout rolled round a cylinder (R 0.15 m about the y axis): a stand-in for the build."""
    R = 0.15
    return np.c_[R * np.sin(X[:, 0] / R), X[:, 1], R * np.cos(X[:, 0] / R)]


# ---------------------------------------------------------------- the record + the tool body
@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setenv("HIFIPUSHIE_APPROVED", str(tmp_path / "approved.json"))
    monkeypatch.delenv("HIFIPUSHIE_PRESIM_APPROVAL", raising=False)
    Image.new("RGB", (40, 60), (200, 40, 40)).save(tmp_path / "ref.png")
    monkeypatch.setattr(gdt, "render_look", lambda r, m, out, size=800: [str(tmp_path / "ref.png")])
    return tmp_path


def _record(home, marks):
    ddir = home / "decl"
    ddir.mkdir(exist_ok=True)
    (ddir / "declarations.json").write_text(json.dumps({"edges": {"front.L": {"cf": "a>b"}}, "marks": marks}))
    gr.write("m", "g", "0", "done", output={"kind": "jacket", "views": [{"image": str(home / "ref.png")}],
                                            "cloth": {"braid": {"colour": [210, 170, 60], "thickness_mm": 1.5}}})
    gr.write("m", "g", "1", "done", output={"details": {
        "buttons": {"what": "buttons", "on": ["front.L"], "count": 3, "build": "full"},
        "binding": {"what": "edge binding", "on": ["front.L"], "cloth": "braid", "count": 1, "build": "full"},
        "pocket": {"what": "patch pocket", "on": ["front.L"], "build": "full"},
        "back_braid": {"what": "braid", "on": ["front.L"], "build": "omit", "why": "unseen"}}, "closures": {}})
    for sid in ("2", "3"):
        gr.write("m", "g", sid, "done", output={"n": sid})
    for sid in ("4", "5"):  # (drape first: 4 toile, 5 mark; the flat pattern is step 6, garment_record.FLAT)
        gr.write("m", "g", sid, "done", output={"n": sid})
    gr.write("m", "g", gr.FLAT, "done", output={"dir": str(ddir)})
    M = flat_M()
    X = bent(gd.flat_positions(M))
    bV = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * [0.1, 0.5, 0.1]
    bT = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                   [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    d = store.HOME / "m" / "chain" / "g_open"
    d.mkdir(parents=True, exist_ok=True)
    pickle.dump({"X": X, "M": M, "bV": bV, "bT": bT}, open(d / "built.pkl", "wb"))
    return d


MARKS = {"buttons": {"piece": "front.L", "points": "button*"}, "binding": {"follows": ["front.L:cf"]}}
GEOM = {"buttons": {"kind": "point", "size_mm": 11, "colour": [240, 240, 235]}, "binding": {"kind": "line", "width_mm": 6}}


def test_tool_writes_step7_and_7a(home):
    d = _record(home, MARKS)
    assert gdt.presim_step7("m", "g", {"build": "b1"})[1] is False  # (details inventoried, none placed: 7a waits)
    assert gr.load("m", "g")["steps"]["7"]["status"] == "todo"
    looks, txt = gdt.run("m", "g", GEOM)
    assert "PASS" in txt.splitlines()[0] and "buttons: 3 on front.L" in txt and "front.L:button1" in txt
    rec = gr.load("m", "g")
    assert rec["steps"]["7"]["status"] == "done" and rec["steps"]["7a"]["status"] == "done"
    assert set(rec["steps"]["7"]["output"]["details"]) == {"buttons", "binding"}
    saved = pickle.load(open(d / "details.pkl", "rb"))
    assert set(saved["built"]) == {"buttons", "binding"} and saved["built"]["binding"]["colour"] == [210, 170, 60]
    assert len(looks) == 2 and all(isinstance(p, str) for p in looks)


def test_tool_fails_and_refuses_by_name(home):
    _record(home, MARKS)
    _, txt = gdt.run("m", "g", {"buttons": GEOM["buttons"]}, look=False)
    assert "FAIL binding: not placed" in txt and gr.load("m", "g")["steps"]["7"]["status"] == "failed"
    for bad, why in (({"pocket": {"kind": "point", "size_mm": 9}}, "made of cloth"),
                     ({"back_braid": {"kind": "line", "width_mm": 3}}, "the inventory omits it"),
                     ({"zz": {"kind": "point", "size_mm": 9}}, "not in step 1's details"),
                     ({"buttons": dict(GEOM["buttons"], points="button*")}, "marked on the pattern at step 6")):
        _, txt = gdt.run("m", "g", bad, look=False)
        assert txt.startswith("garment_details REFUSED") and why in txt, txt
