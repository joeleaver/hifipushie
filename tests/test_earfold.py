"""earfold: an ear that passes through itself is opened, and nothing else of the head moves."""
import numpy as np
import pytest

from hifipushie import base_identity, blockin, earfold

try:
    base_identity._gnm_data()
    HAVE = True
except Exception:
    HAVE = False
need_gnm = pytest.mark.skipif(not HAVE, reason="GNM's assets are not installed")


def _tri(*pts):
    return np.array(pts, float)


def test_crossing_triangles_are_told_from_near_and_touching_ones():
    flat = _tri([0, 0, 0], [1, 0, 0], [0, 1, 0])
    F = np.array([[0, 1, 2], [3, 4, 5]])
    through = _tri([.2, .2, -.5], [.2, .2, .5], [.3, .9, .5])
    assert earfold.crossings(np.r_[flat, through], F).tolist() == [[0, 1]]
    assert earfold.crossings(np.r_[through, flat], F).tolist() == [[0, 1]]            # whichever is pierced
    assert len(earfold.crossings(np.r_[flat, flat + [0, 0, .01]], F)) == 0            # close and parallel
    assert len(earfold.crossings(np.r_[flat, through + [2, 0, 0]], F)) == 0           # beside it
    assert len(earfold.crossings(np.r_[flat, through[:1]], np.array([[0, 1, 2], [0, 1, 3]]))) == 0     # neighbours share an edge


@need_gnm
def test_a_head_whose_ears_are_open_comes_back_as_it_was():
    for c in (np.zeros(170), np.asarray(blockin.data()["m_f"], float), np.random.default_rng(0).normal(size=170)):
        q, rep = earfold.unfold(c)
        assert rep is None and (q == c).all()


@need_gnm
def test_a_crossed_ear_is_opened_and_the_face_stays():
    c = 2.0 * np.random.default_rng(1).normal(size=170)
    assert earfold.crossing(c) > 0
    q, rep = earfold.unfold(c)
    assert earfold.crossing(q) == rep["left"] == 0 and "EARS" in rep["say"]
    g = base_identity._gnm_data()
    move = 1000 * np.linalg.norm(np.tensordot(q - c, np.asarray(g["vertex_identity_basis"], float)[:170], 1), axis=1)
    ear = np.asarray(g["groups"]["ears"], float) > .5
    face = (np.asarray(g["skin"]) > .5) & ~ear
    assert move[face].mean() < 0.1 * move[ear].mean() and np.percentile(move[face], 95) < 0.3


@need_gnm
def test_an_ear_that_cannot_be_opened_is_said(monkeypatch):
    c = 2.0 * np.random.default_rng(6).normal(size=170)
    q, rep = earfold.unfold(c)
    assert 0 < rep["left"] < rep["crossing"] and rep["left"] == earfold.crossing(q) and "look at the ears" in rep["say"]
    n = rep["crossing"]
    for worse in (0, 5):                            # easing that changes nothing, and easing that only adds crossings
        with monkeypatch.context() as m:
            m.setattr(earfold, "crossing", lambda x: n + worse * bool((x != c).any()))
            q, rep = earfold.unfold(c)
        assert (q == c).all() and rep["left"] == rep["crossing"] == n and rep["share"] == 0 and rep["ear_mm"] == 0
        assert "left as they were" in rep["say"] and "eased" not in rep["say"]


@need_gnm
def test_opening_an_ear_stays_within_what_heads_do():
    for i in (4, 5, 8):
        c = 2.0 * np.random.default_rng(i).normal(size=170)
        q, rep = earfold.unfold(c)
        assert rep["left"] == 0 and np.abs(q).max() < np.abs(c).max() + 0.5


@need_gnm
def test_a_move_that_shuts_an_ear_opens_it_again_and_an_old_fault_is_left_alone():
    bad = 2.0 * np.random.default_rng(4).normal(size=170)
    good, _ = earfold.unfold(bad)
    assert earfold.crossing(good) == 0 < earfold.crossing(bad)
    q, rep = earfold.after_move(good, bad)
    assert earfold.crossing(q) == 0 and rep["crossing"] == earfold.crossing(bad)
    q, rep = earfold.after_move(bad, bad)
    assert rep is None and (q == bad).all()
    q, rep = earfold.after_move(bad, good)
    assert rep is None and (q == good).all()


@need_gnm
def test_a_hand_step_opens_the_ear_it_shut_and_says_so(monkeypatch):
    from hifipushie import blockin, blockin_models, blockin_steps, gnm_controls_sculpt, store
    bad = 2.0 * np.random.default_rng(4).normal(size=170)
    good, _ = earfold.unfold(bad)
    spec = {"base": {"head": {"attach": "native"}}}
    blockin.set_identity(spec, good)
    monkeypatch.setattr(store, "load", lambda name: spec)
    monkeypatch.setattr(blockin_models, "_refs", lambda name: {})
    monkeypatch.setattr(gnm_controls_sculpt, "sculpt", lambda **k: {"dc": bad - good, "cost": 1.0, "released": [], "outside_mm": 0.0})
    got = []

    class Stop(Exception):
        pass

    def catch(sp, c):
        got.append(np.asarray(c, float))
        raise Stop

    monkeypatch.setattr(blockin_steps, "set_identity", catch)
    with pytest.raises(Stop):
        blockin_steps.step("a", {"relief:alae": 1.0}, out="b")
    assert earfold.crossing(got[0]) == 0
    e = {"to": "b", "round": 1, "from": "a", "c_norm": 1.0, "read": {}, "coupled": [], "passes": {}, "ears": "EARS: eased"}
    text = blockin_steps.step_text({"entry": e, "c0": 1.0, "big": [], "delta": "", "table": {}, "before": {}, "manual": None})
    assert "EARS: eased" in text
