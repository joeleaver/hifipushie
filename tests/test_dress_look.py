"""dress_look: what it shows before anything is built and after a sim, what it refuses, and that a rebuilt garment is
drawn again. The render is stubbed."""
from __future__ import annotations

import json
import pickle

import numpy as np
import pytest
from PIL import Image as PILImage

from hifipushie import cloth, dress_job, server, store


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


@pytest.mark.parametrize("bad", [{"focus": "knee"}, {"views": ["top"]}, {"compare": "best"}, {"size": 20}, {"references": ["/no/such.png"]}])
def test_a_bad_argument_is_refused(garment, bad):
    garment("a", "drape.pkl", _drape(), "done", "finished")
    with pytest.raises(ValueError):
        _look(**bad)
    assert not garment.shots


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
