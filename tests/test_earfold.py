"""earfold: an ear that passes through itself is opened, and nothing else of the head moves."""
import functools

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


@functools.lru_cache
def _one_shut():
    """(open head, the same with only its left ear crossed)"""
    bad = 2.0 * np.random.default_rng(4).normal(size=170)
    good, _ = earfold.unfold(bad)
    each = earfold.crossing_each(bad)
    assert earfold.crossing(good) == 0 and each["left"] == earfold.crossing(bad) > 0 == each["right"]
    return good, bad


@need_gnm
def test_crossings_are_counted_ear_by_ear():
    bad = _one_shut()[1]
    both = earfold.crossing_each(1.05 * bad)
    assert both["left"] and both["right"] and sum(both.values()) == earfold.crossing(1.05 * bad)
    right = earfold.crossing_each(2.0 * np.random.default_rng(12).normal(size=170))
    assert right["right"] > 0 == right["left"]
    g = base_identity._gnm_data()                   # "left" is GNM's own left
    x = np.asarray(g["template_vertex_positions"], float)[:, 0]
    assert x[np.asarray(g["groups"]["left_orbital_region"], float) > .5].mean() > 0


@need_gnm
def test_easing_one_ear_alone_moves_the_other_as_much():
    """Why after_move leaves a newly shut ear beside an old fault: if this ever fails, open the one ear instead."""
    s, bad = earfold._space(), _one_shut()[1]
    m = s["left"]
    A = np.c_[s["mean"][m], np.ones(int(m.sum()))]
    V = earfold.ears(bad)
    inner = np.zeros_like(V)
    inner[m] = V[m] - A @ np.linalg.lstsq(A, V[m], rcond=None)[0]
    d = np.linalg.norm(earfold.ears(bad - s["G"] @ inner.ravel()) - V, axis=1)
    assert d[~m].mean() > 0.9 * d[m].mean()


@need_gnm
def test_a_move_that_shuts_one_ear_or_both_opens_them_again():
    good, bad = _one_shut()
    for c, shut in ((bad, ["left"]), (1.05 * bad, ["left", "right"])):
        q, rep = earfold.after_move(good, c)
        assert earfold.crossing(q) == rep["left"] == 0 and rep["ears"] == {"left": 0, "right": 0}
        assert rep["shut"] == shut and rep["crossing"] == earfold.crossing(c) and (q == earfold.unfold(c)[0]).all()
        assert [k for k in ("left", "right") if f"the {k} ear (" in rep["say"]] == shut and "both are open" in rep["say"]
    q, rep = earfold.after_move(bad, good)
    assert rep is None and (q == good).all()


@need_gnm
def test_an_ear_that_came_crossed_is_not_eased_by_another_move():
    one, both = (2.0 * np.random.default_rng(i).normal(size=170) for i in (12, 14))
    assert earfold.crossing_each(one)["left"] == 0 and all(earfold.crossing_each(both).values())
    for c0 in (one, both):
        c = 1.05 * c0
        assert earfold.crossing(c) > earfold.crossing(c0)             # a few pairs more, in an ear that had them
        q, rep = earfold.after_move(c0, c)
        assert rep is None and (q == c).all()


@need_gnm
def test_an_ear_shut_beside_one_that_came_crossed_is_said_and_left():
    bad = _one_shut()[1]
    c = 1.05 * bad
    q, rep = earfold.after_move(bad, c)
    assert (q == c).all() and rep["shut"] == ["right"] and rep["ears"] == earfold.crossing_each(c)
    assert rep["left"] == rep["crossing"] == earfold.crossing(c) and rep["share"] == 0
    assert f"shut the inner folds of the right ear ({rep['ears']['right']} " in rep["say"]
    assert "the left ear came already crossed" in rep["say"] and "eased" not in rep["say"]


@need_gnm
def test_a_move_that_opens_the_old_fault_and_shuts_the_other_ear_opens_that_one():
    c0, c = (2.0 * np.random.default_rng(i).normal(size=170) for i in (33, 12))
    was, now = earfold.crossing_each(c0), earfold.crossing_each(c)
    assert was["left"] and not was["right"] and now["right"] and not now["left"]
    q, rep = earfold.after_move(c0, c)
    assert earfold.crossing(q) == 0 and rep["shut"] == ["right"] and "both are open" in rep["say"] and "already crossed" not in rep["say"]


@need_gnm
def test_ears_the_move_shut_that_cannot_be_opened_are_said(monkeypatch):
    c = 2.0 * np.random.default_rng(6).normal(size=170)
    q, rep = earfold.after_move(np.zeros(170), c)
    assert rep["ears"] == earfold.crossing_each(q) and 0 < sum(rep["ears"].values()) == rep["left"] < rep["crossing"]
    assert f"still crossed: the left ear ({rep['ears']['left']} " in rep["say"] and "both are open" not in rep["say"]
    monkeypatch.setattr(earfold, "crossing", lambda x: 9)             # easing that changes nothing
    q, rep = earfold.after_move(np.zeros(170), c)
    assert (q == c).all() and "left as they were" in rep["say"] and "eased" not in rep["say"]


@need_gnm
def test_a_hand_step_opens_the_ear_it_shut_and_says_so(tmp_path, monkeypatch):
    """The whole step, from the move to its text; only files, the pictures' tables and the sculpt solve are stood in for."""
    from hifipushie import blockin, blockin_models, blockin_steps, gnm_controls_sculpt, store
    good, bad = _one_shut()

    def run(start, end):
        specs = {"a": {"base": {"head": {"attach": "native"}}}}
        blockin.set_identity(specs["a"], start)
        with monkeypatch.context() as m:
            m.setattr(store, "load", lambda name: specs[name])
            m.setattr(store, "HOME", tmp_path)
            m.setattr(blockin_models, "_refs", lambda name: {"cameras": [], "views": [], "blockin": {}})
            m.setattr(blockin_steps, "_save", lambda out, sp, note, rj: specs.update({out: sp}))
            for k, v in (("table", {}), ("table_delta", []), ("passes", {}), ("log", [])):
                m.setattr(blockin_steps, k, lambda *a, _v=v, **kw: type(_v)(_v))
            m.setattr(blockin_steps, "_log_path", lambda rj, out: tmp_path / "log.json")
            m.setattr(gnm_controls_sculpt, "sculpt", lambda **k: {"dc": end - start, "cost": 1.0, "released": [], "outside_mm": 0.0})
            rep = blockin_steps.step("a", {"relief:alae": 1.0}, out="b")
            return blockin.identity(specs["b"]), blockin_steps.step_text(rep)

    c, text = run(good, bad)
    assert earfold.crossing(c) == 0 and "EARS: this step shut the inner folds of the left ear" in text
    c, text = run(bad, 1.05 * bad)                  # the left ear came crossed: the right one is said, neither is eased
    assert np.allclose(c, 1.05 * bad, atol=1e-3) and "EARS: this step shut the inner folds of the right ear" in text
    old = 2.0 * np.random.default_rng(12).normal(size=170)           # one ear came crossed, the move shuts none
    c, text = run(old, 1.05 * old)
    assert np.allclose(c, 1.05 * old, atol=1e-3) and "EARS" not in text
