"""Weights worked out over the poses (artretopo_posefit) and the turned-over check, on made-up shapes."""
import numpy as np

from hifipushie import artretopo_posefit as F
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
