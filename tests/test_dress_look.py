"""dress_look: what it shows before and after a sim, beside what, and a frame that fits any body. The render is stubbed."""
from __future__ import annotations

import json
import pickle

import numpy as np
import pytest
from PIL import Image as PILImage

from hifipushie import cloth, dress_job, dress_look, server, store


def _drape(scale: float = 1.0, drop: float = 0.0) -> dict:
    """A tee-like tube with a sleeve each side on a 1.77 m body, everything times `scale`."""
    th = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    tube = lambda z, r: np.c_[r * np.cos(th), 0.6 * r * np.sin(th), np.full(24, z)]
    torso = np.r_[tube(1.50, 0.16), tube(1.13, 0.22), tube(0.90 - drop, 0.24)]
    arm = np.array([[0.22, 0, 1.46], [0.30, 0.05, 1.30], [0.30, -0.05, 1.28], [0.24, 0, 1.25]])
    X = np.r_[torso, arm, arm * [-1, 1, 1]]
    at = {"hps.L": [0.06, -0.03, 1.55], "cf_neck": [0, -0.11, 1.535], "cb_neck": [0, 0.03, 1.56], "shoulder.L": [0.217, -0.02, 1.484],
          "armpit_z": 1.36, "waist_z": 1.13, "hips_z": 0.96, "elbow.L": [0.30, 0, 1.2], "wrist.L": [0.43, 0, 0.98]}
    n = len(torso)
    return {"X": X * scale, "F": np.array([[0, 1, 25], [n, n + 1, n + 2], [n + 4, n + 5, n + 6]]), "bodyV": np.array([[0, 0, 0], [0.49, 0, 0.9], [0, 0, 1.77]]) * scale,
            "bodyT": np.array([[0, 1, 2]]), "piece": np.r_[np.zeros(n, int), np.full(4, 1), np.full(4, 2)], "names": ["front", "sleeve.L", "sleeve.R"],
            "wraps": {"front": "torso", "sleeve.L": "arm.L", "sleeve.R": "arm.R"}, "at": {k: np.asarray(v, float) * scale for k, v in at.items()}}


@pytest.fixture
def garment(tmp_path, monkeypatch):
    """m:tee's folder; `put(key, file, drape, stage)` makes a build, `shots` is what was rendered."""
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setenv("HIFIPUSHIE_HEAVY_DIR", str(tmp_path / "heavy"))
    root = tmp_path / "m" / "dress" / "tee"
    shots = []

    def render(objects, prefix, views, resolution, box, aspect):
        out = []
        for v in views:
            shots.append((v, np.asarray(box).copy(), resolution))
            PILImage.new("RGB", (int(resolution * aspect), resolution), "grey").save(p := f"{prefix}_{v}.png")
            out.append(p)
        return out
    monkeypatch.setattr(cloth, "render", render)

    def put(key, file, drape, stage, result=None):
        d = root / "jobs" / key
        d.mkdir(parents=True, exist_ok=True)
        if file:
            (d / file).write_bytes(pickle.dumps(drape))
        (d / "status.json").write_text(json.dumps({"stage": stage}))
        rec = dress_job._read_record(root)
        rec["current"] = key
        if result:
            rec["sims"].append({"key": key, "result": result, "time": "then", "facts": {"asked": {}}})
        dress_job._write(root / "record.json", rec)
    put.shots, put.root = shots, root
    return put


def _look(**k):
    return server.dress_look("m", "tee", **k)


def test_nothing_built_and_nothing_fitted_yet_say_so(garment):
    assert "nothing built yet" in _look()
    garment("a", None, None, "drafting")
    assert "nothing to see yet" in _look() and not garment.shots


def test_before_a_sim_it_shows_the_start_and_says_so(garment):
    garment("a", "start.pkl", _drape(), "settling")
    im, text = _look()
    assert "THE FITTED START, before any sim" in text and "not a settled garment" in text and "no earlier" in text
    assert [s[0] for s in garment.shots] == ["front", "side", "back"] and im.data[:4] == b"\x89PNG"


def test_after_a_sim_it_shows_the_settled_garment_over_the_previous_one_in_one_frame(garment):
    garment("a", "drape.pkl", _drape(), "done", "finished")
    garment("b", "start.pkl", _drape(), "done", "finished")
    garment("b", "drape.pkl", _drape(drop=0.1), "done")
    _, text = _look(views=["front"])
    assert "this build: settled" in text and "previous build (then): settled" in text and "START" not in text
    (_, now, _), (_, was, _) = garment.shots
    assert np.allclose(now, was) and now[0][2] < 0.8  # (the longer one's hem is in the frame of both)
    _look(views=["front"])
    assert len(garment.shots) == 2  # (the same frame is not rendered twice)
    _, text = _look(views=["front"], compare=None)
    assert "previous" not in text


def test_a_reference_picture_stands_beside(garment, tmp_path):
    garment("a", "drape.pkl", _drape(), "done", "finished")
    PILImage.new("RGB", (50, 100), "red").save(tmp_path / "ref.png")
    im, text = _look(views=["front"], references=[str(tmp_path / "ref.png")], size=300, save=str(tmp_path / "out.png"))
    px = np.asarray(PILImage.open(tmp_path / "out.png"))
    assert "ref.png" in text and ((px[..., 0] == 255) & (px[..., 1] == 0)).sum() == 150 * 300


@pytest.mark.parametrize("bad", [{"focus": "knee"}, {"views": ["top"]}, {"compare": "best"}, {"size": 20}, {"references": ["/no/such.png"]}])
def test_a_bad_argument_is_refused(garment, bad):
    garment("a", "drape.pkl", _drape(), "done", "finished")
    with pytest.raises(ValueError):
        _look(**bad)
    assert not garment.shots


@pytest.mark.parametrize("focus", [None, *dress_look.FOCUS])
def test_the_frame_follows_the_body_short_or_tall(focus):
    boxes = {s: np.asarray(dress_look.frame(_drape(s), focus)) for s in (0.45, 1.0, 1.3)}
    for s, b in boxes.items():
        assert np.allclose(b, boxes[1.0] * s, atol=1e-6), (focus, s)
    lo, hi = boxes[1.0]
    assert (hi > lo).all()
    X = _drape()["X"]
    if focus is None:
        assert (X >= lo).all() and (X <= hi).all() and lo[2] > 0.5 and hi[2] < 1.77  # (the garment, not the whole figure)
    else:
        assert hi[2] - lo[2] < 0.6 * np.ptp(X[:, 2]) or focus in ("sleeve", "hem")


def test_a_sleeveless_garment_has_no_sleeve_to_show():
    d = _drape()
    d["wraps"] = {k: "torso" for k in d["wraps"]}
    with pytest.raises(ValueError, match="no sleeve"):
        dress_look.frame(d, "cuff")


def test_a_build_run_again_under_the_same_key_is_drawn_again(garment):
    put, shots = garment, garment.shots
    put("a", "drape.pkl", _drape(), "done", "finished")
    server.dress_look("m", "tee")
    n = len(shots)
    server.dress_look("m", "tee")
    assert n and len(shots) == n  # (kept)
    put("a", "drape.pkl", _drape(drop=0.05), "done", "finished")
    server.dress_look("m", "tee")
    assert len(shots) == 2 * n


def test_a_sewn_seam_is_drawn_closed_and_a_burst_one_is_drawn_open(garment, monkeypatch):
    d = _drape()
    n = d["names"].index("sleeve.L")
    a = int(np.flatnonzero(d["piece"] == n)[0])
    d["X"][1] = d["X"][a] + [0.004, 0, 0]      # (sewn, the solver's gap apart)
    d["X"][2] = d["X"][a + 1] + [0.020, 0, 0]  # (sewn, but burst)
    d["sew"] = np.array([[1, a], [2, a + 1]])
    was, drawn = d["X"].copy(), []
    real = cloth.render
    monkeypatch.setattr(cloth, "render", lambda objs, *k, **kw: (drawn.append(objs[1]["V"].copy()), real(objs, *k, **kw))[1])
    garment("k1", "drape.pkl", d, "done")
    _look()
    V = drawn[0]
    assert np.allclose(V[1], V[a]) and np.allclose(V[1], (was[1] + was[a]) / 2)
    assert np.allclose(V[[2, a + 1]], was[[2, a + 1]])
    rest = np.setdiff1d(np.arange(len(V)), [1, a])
    assert np.allclose(V[rest], was[rest])


def test_a_burst_stitch_is_not_closed_through_its_neighbours():
    x = np.array([[0, 0, 0], [0.007, 0, 0], [0.014, 0, 0], [0.5, 0, 0], [0.504, 0, 0]])
    d = {"X": x, "sew": [[0, 1], [1, 2], [0, 2], [3, 4]]}  # (three pieces meet: two stitches held, the third burst)
    V = dress_look.closed(d)
    assert np.allclose(V[:3], x[:3])
    assert np.allclose(V[3:], [[0.502, 0, 0]] * 2)
    assert np.allclose(dress_look.closed({"X": x}), x)
