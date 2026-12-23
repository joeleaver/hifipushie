"""Weights worked out over the poses (artretopo_posefit) and the turned-over check, on made-up shapes."""
import numpy as np
import pytest

from hifipushie import artretopo_posefit as F
from hifipushie import artretopo_poses as PO
from hifipushie import artretopo_skin as SK


def _tube(n=25, m=12, r=0.12):
    """a tube 1 m long along x, open at its ends"""
    x = np.linspace(0, 1, n); a = np.arange(m) * 2 * np.pi / m; at = lambda i, j: i * m + j % m
    P = np.array([[u, r * np.cos(t), r * np.sin(t)] for u in x for t in a])
    return P, [[at(i, j), at(i, j + 1), at(i + 1, j + 1), at(i + 1, j)] for i in range(n - 1) for j in range(m)]


def _bend(degrees, at=0.5):
    """(pose, 2 bones, 4, 4): the second bone turned about y at x = `at`"""
    M = np.tile(np.eye(4), (len(degrees), 2, 1, 1)); c = np.array([at, 0, 0])
    for k, d in enumerate(np.radians(degrees)):
        R = np.array([[np.cos(d), 0, np.sin(d)], [0, 1, 0], [-np.sin(d), 0, np.cos(d)]]); M[k, 1, :3, :3] = R; M[k, 1, :3, 3] = c - R @ c
    return M


def _hard(P):
    w = np.clip((P[:, 0] - 0.48) / 0.04, 0, 1); return np.c_[1 - w, w]


def _posed(W, P, M):
    return np.einsum("vb,kbij,vj->kvi", W, M[:, :, :3], np.c_[P, np.ones(len(P))])


def test_a_whole_turn_is_not_turned_over_and_a_mirrored_triangle_is():
    P, faces = _tube(); T = F.triangles(faces); W = np.zeros((len(P), 2)); W[:, 1] = 1
    assert len(T) == 4 * len(faces)                              # either diagonal
    assert not F.turned(W, P, T, _bend([170, 90])).any()          # turned with its bone: not inside out
    M = np.eye(4)[None, None].copy(); q = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float); M = np.repeat(M, 2, 1)
    M[0, 1, 0, 3] = -2                                           # one corner carried past the others
    assert F.turned(np.array([[1, 0], [0, 1], [1, 0.]]), q, np.array([[0, 1, 2]]), M).all()


def test_fit_clears_every_pose_and_keeps_far_rows_and_lengths():
    P, faces = _tube(); M = _bend([0, 100, -100]); W = _hard(P); T = F.triangles(faces); assert F.turned(W, P, T, M).sum() > 20
    got, said = F.fit(W, P, faces, M)
    assert said["turned_over_before"] > 20 and said["turned_over"] == 0 == F.turned(got, P, T, M).sum()
    assert np.allclose(got.sum(1), 1) and got.min() >= 0
    ends = (P[:, 0] < 0.2) | (P[:, 0] > 0.8); assert np.abs(got - W)[ends].max() < 0.02
    E = np.array([[f[0], f[3]] for f in faces]); L = lambda w: np.linalg.norm(np.diff(_posed(w, P, M)[:, E], axis=2)[:, :, 0], axis=2)
    l0 = np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1); assert (L(got) / l0).max() < (L(W) / l0).max()


def test_frozen_rows_and_kept_bones_stay():
    P, faces = _tube(); M = _bend([0, 60]); W = _hard(P); free = P[:, 0] > 0.5
    got, _ = F.fit(W, P, faces, M, free=free); assert (got[~free] == W[~free]).all() and (got[free] != W[free]).any()
    # a third bone (a jaw) moving with the second: its share is kept where nothing turns over
    W3 = np.c_[W * 0.8, np.full(len(P), 0.2)]; M3 = np.concatenate([M, np.tile(np.eye(4), (2, 1, 1, 1))], 1)
    got, said = F.fit(W3, P, faces, M3, kept=[2]); assert said["turned_over"] == 0 and np.allclose(got[:, 2], 0.2, atol=1e-6)
    assert not np.allclose(got[:, :2], W3[:, :2])


def test_seven_soft_bones_end_as_four_with_nothing_turned_over():
    P, faces = _tube(); c = np.linspace(0, 1, 7); W = np.exp(-((P[:, :1] - c) / 0.2) ** 2); W /= W.sum(1, keepdims=True)
    M = np.tile(np.eye(4), (3, 7, 1, 1))
    for k, d in ((1, 12), (2, -12)):                             # a chain, each bone turned on from the one before
        for b in range(1, 7):
            M[k, b] = M[k, b - 1] @ _bend([d], at=(c[b] + c[b - 1]) / 2)[0, 1]
    E = np.unique(np.sort([[f[k], f[(k + 1) % 4]] for f in faces for k in range(4)], 1), axis=0); assert (W > SK.FAINT).sum(1).max() > 4
    T = F.triangles(faces); limit = lambda w: SK.limit(w, P, E, M, [])[0]
    pulled = W.copy(); at = np.arange(len(P))[::7]; pulled[at] = np.roll(W[at], 3, 1)          # some rows follow a bone far along the chain
    assert F.turned(limit(pulled), P, T, M).sum() > 20                                         # four bones alone do not clear it
    got, said = F.fit(pulled, P, faces, M, limit=limit)
    assert said["turned_over_before"] > 20 and F.turned(got, P, T, M).sum() == 0
    assert (got > 0).sum(1).max() <= 4 and np.allclose(got.sum(1), 1) and said["turned_over"] == 0


TERMS = ("STRETCH", "SQUASH", "TURN", "ROUND", "THICK", "EVEN", "HOLD")


def _faults(w, P, faces, M):
    """what each term is there to lessen, by its name"""
    E = np.unique(np.sort([[f[k], f[(k + 1) % 4]] for f in faces for k in range(4)], 1), axis=0); a, b = E.T; X = _posed(w, P, M)
    q = np.linalg.norm(X[:, a] - X[:, b], axis=2) / np.linalg.norm(P[a] - P[b], axis=1)

    def lap(x):                                                  # where the neighbours' middle lies from each vertex
        m = np.zeros_like(x); np.add.at(m, a, x[b]); np.add.at(m, b, x[a]); return m / np.bincount(E.ravel())[:, None] - x
    R = np.einsum("vb,kbij->kvij", w, M[:, :, :3, :3]); fold = [((lap(x) - np.einsum("vij,vj->vi", r, lap(P))) ** 2).sum() for x, r in zip(X, R)]
    return {"STRETCH": (np.maximum(q - 1, 0) ** 2).sum(), "SQUASH": (np.maximum(1 - q, 0) ** 2).sum(), "ROUND": sum(fold),
            "TURN": F.turned(w, P, F.triangles(faces), M).sum(), "EVEN": ((w[a] - w[b]) ** 2).sum()}


def _solved(W, P, faces, M):
    return F._solve(W, P, faces, M, np.ones(len(W), bool), False, F.STEPS, F.across(P, faces))


@pytest.mark.parametrize("term", ["STRETCH", "SQUASH", "TURN", "ROUND", "EVEN"])
def test_each_term_alone_lessens_its_own_fault(term, monkeypatch):
    """alone, as in company one term hides another's absence (stretch and round also clear what turned over)"""
    for other in TERMS:
        if other != term:
            monkeypatch.setattr(F, other, 0.0)
    P, faces = _tube(); W = _hard(P); M = _bend([0, 60]); before = _faults(W, P, faces, M)[term]; assert before > 0
    assert _faults(_solved(W, P, faces, M), P, faces, M)[term] < 0.5 * before


def test_the_solve_itself_clears_what_turned_over():
    P, faces = _tube(); M = _bend([0, 40, -40]); x = np.clip((P[:, 0] - 0.5) / 0.5 + 0.5, 0, 1)
    x = np.clip(x + np.random.default_rng(1).normal(0, 0.12, len(P)), 0, 1)                      # shares as uneven as a bad paint job's
    _, said = F.fit(np.c_[1 - x, x], P, faces, M); assert said["turned_over_before"] > 5 and said["turned_over_fitted"] == 0


def test_a_wide_gentle_spread_is_held(monkeypatch):
    """nothing bends it, and evening out alone would flatten it"""
    P, faces = _tube(61, 8); x = 0.5 - 0.4 * np.cos(np.pi * P[:, 0]); W = np.c_[1 - x, x]; M = _bend([0])
    moved = lambda: np.abs(_solved(W, P, faces, M) - W).max()
    on = moved(); monkeypatch.setattr(F, "HOLD", 0.0); assert on < 0.12 < 0.18 < moved()


def test_a_loose_point_and_a_row_all_on_a_kept_bone_stay():
    P, faces = _tube(); P = np.r_[P, [[0.5, 0, 0.5]]]; W = np.r_[_hard(P[:-1]), [[0.3, 0.7]]]; W = np.c_[W, np.zeros(len(W))]; W[0] = 0, 0, 1
    M = np.concatenate([_bend([0, 60]), np.tile(np.eye(4), (2, 1, 1, 1))], 1)
    with np.errstate(all="raise", under="ignore"):
        got, _ = F.fit(W, P, faces, M, kept=[2])
    assert (got[-1] == W[-1]).all() and (got[0] == W[0]).all() and np.isfinite(got).all()


def test_the_body_keeps_its_thickness(monkeypatch):
    P, faces = _tube(); pairs = F.across(P, faces); assert len(pairs) == len(P)
    assert np.allclose(P[pairs[:, 0], 1:], -P[pairs[:, 1], 1:], atol=0.07)          # through to the far side
    # a limb's bone that reaches into the front of a finely meshed body and pushes it in: its edges hardly notice
    P, faces = _tube(41, 32); a, b = F.across(P, faces).T; front = (P[a, 2] > 0.1) & (np.abs(P[a, 0] - 0.5) < 0.1); a, b = a[front], b[front]
    push = np.clip(P[:, 2] / 0.12, 0, 1) * np.exp(-((P[:, 0] - 0.5) / 0.2) ** 2) * 0.7; W = np.c_[1 - push, push]
    M = np.tile(np.eye(4), (2, 2, 1, 1)); M[1, 1, 2, 3] = -0.06
    q = lambda w: _posed(w, P, M)[1]; lost = lambda w: 1 - (np.linalg.norm(q(w)[a] - q(w)[b], axis=1) / np.linalg.norm(P[a] - P[b], axis=1)).mean()
    on = lost(F.fit(W, P, faces, M)[0]); monkeypatch.setattr(F, "THICK", 0.0)
    assert on < 0.8 * lost(F.fit(W, P, faces, M)[0]) < lost(W)


def test_a_figures_size_does_not_matter():
    P, faces = _tube(13, 8); M = _bend([0, 80]); big = M.copy(); big[..., :3, 3] *= 100
    a, b = F.fit(_hard(P), P, faces, M)[0], F.fit(_hard(P), P * 100, faces, big)[0]; assert np.allclose(a, b, atol=2e-3)


def test_each_pose_has_its_mirror_image():
    for name, spec in PO.POSES.items():
        assert PO.mirrored(PO.mirrored(spec)) == [tuple(s) for s in spec], name
    leg = PO.mirrored(PO.POSES["knee_up_100"]); assert {b for b, *_ in leg} == {"RightUpLeg", "RightLeg"}
    assert dict((b, v) for b, _, v in PO.mirrored([("LeftArm", "aim", (0.4, -0.3, -0.8))])) == {"RightArm": (-0.4, -0.3, -0.8)}
    assert PO.mirrored([("Head", (0, 0, 1), 60)])[0][0] == "Head"
    assert {"sit", "sit_head_turn", "head_turn_back_60"} <= set(PO.POSES)


def _stages(monkeypatch, results):
    """fit's solves and untwists replaced: each untwist hands back the next of `results`, and what each was given is noted"""
    given = []; results = iter(results)
    monkeypatch.setattr(F, "_solve", lambda W, *a, **k: W)
    monkeypatch.setattr(F, "untwist", lambda W, *a, **k: (given.append(W), next(results))[1]); return given


def test_the_fewest_turned_over_is_what_comes_out(monkeypatch):
    """whichever stage made it: a later one that is worse, or only as good, is not taken"""
    P, faces = _tube(); M = _bend([0, 100, -100]); T = F.triangles(faces); hard = _hard(P); soft = np.clip((P[:, 0] - 0.2) / 0.6, 0, 1)
    mix = lambda s: hard * (1 - s) + np.c_[1 - soft, soft] * s; n = lambda w: F.turned(w, P, T, M).sum()
    a, b, c, d = mix(0.4), mix(0.6), mix(0.7), mix(0.8); assert n(a) > n(b) > n(c) > n(d) > 0
    like = c.copy(); like[0] = 0.999, 0.001; assert n(like) == n(c)
    for made, best in (([b, c, d, a], d), ([b, d, c, a], d), ([d, c, b, a], d), ([c, like, a, b], c)):          # untwist, then three rounds
        with monkeypatch.context() as m:
            _stages(m, made); got, said = F.fit(a, P, faces, M)
        assert (got == best).all() and said["turned_over"] == n(best)
    for last, best in ((a, d), (c, d)):                          # and the pass in which a kept bone gives way
        with monkeypatch.context() as m:
            given = _stages(m, [d, c, b, a, last]); got, _ = F.fit(d, P, faces, M, kept=[1])
        assert (given[-1] == d).all() and (got == best).all()
    with monkeypatch.context() as m:                             # the first untwist too
        _stages(m, [a, a, a, a]); assert (F.fit(d, P, faces, M)[0] == d).all()


def test_rounds_that_do_not_help_are_not_taken(monkeypatch):
    """uneven shares, some rows held, bent both ways further than can be cleared: the rounds here once ended worse than they began"""
    P, faces = _tube(13, 8); M = _bend([0, 160, -160]); T = F.triangles(faces); free = np.random.default_rng(55).random(len(P)) > 0.3
    x = np.clip(np.clip((P[:, 0] - 0.5) / 0.3 + 0.5, 0, 1) + np.random.default_rng(5).normal(0, 0.25, len(P)), 0, 1)
    seen = []; real = F.untwist; monkeypatch.setattr(F, "untwist", lambda *a, **k: (seen.append(real(*a, **k)), seen[-1])[1])
    got, said = F.fit(np.c_[1 - x, x], P, faces, M, free=free); counts = [F.turned(w, P, T, M).sum() for w in seen]
    assert len(counts) == 4 and said["turned_over"] == F.turned(got, P, T, M).sum() <= min(counts)


def test_only_free_rows_and_those_on_a_kept_bone_give_way():
    """a lip: rows held between head (0) and jaw (1) may move where a triangle turns over, rows the head holds alone may not"""
    P, faces = _tube(); M = _bend([0, 100]); T = F.triangles(faces); W = _hard(P); none = np.zeros(len(P), bool)
    head = W[:, 1] == 0; before = F.turned(W, P, T, M).sum(); assert before > 0
    edges = np.unique(np.sort(np.concatenate([np.c_[f, np.roll(f, -1)] for f in faces]), 1), axis=0)
    assert (F.untwist(W, P, T, M, edges, ~none) != W)[head].any()                                 # let go, the head's own rows would move
    got, said = F.fit(W, P, faces, M, free=none, kept=[1])
    assert (got[head] == W[head]).all() and (got != W).any() and said["turned_over"] < before


def test_a_firm_bone_never_gives_way():
    """a lid drawn with a hard edge on the head: its triangles turn over as it shuts, and it stays whole all the same"""
    P, faces = _tube(); W = _hard(P); M = _bend([0, 150])
    soft, _ = F.fit(W, P, faces, M, kept=[1]); firm, _ = F.fit(W, P, faces, M, kept=[1], firm=[1])
    assert np.abs(soft - W).max() > 0.05 and np.allclose(firm, W)
