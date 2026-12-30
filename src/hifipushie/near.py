"""Neighbours of many points in a cKDTree, a bounded number at a time.

`query_ball_point` answers in Python lists, about 40 bytes a hit, and what is worked out per hit takes several hundred more.
Asked for all points at once, with a radius that follows the largest triangle of a mesh, that was 0.45 GB for a sweater's
edges against a coat, and it grows with the largest triangle. Here no more than HELD hits are ever held, whatever the radius:
a point has at most as many hits as the tree has points."""
from __future__ import annotations

import numpy as np

HELD = 1_000_000  # hits held at a time


def ball_lists(tree, P: np.ndarray, r):
    """For each point of P in order, (its index, the list of the tree's points within r of it, in order).
    r: one, or per point."""
    step = max(1, HELD // max(tree.n, 1))
    each = np.ndim(r) > 0
    for a in range(0, len(P), step):
        yield from enumerate(tree.query_ball_point(P[a:a + step], r[a:a + step] if each else r, return_sorted=True), a)


def ball_pairs(tree, P: np.ndarray, r):
    """The same hits as index arrays (points of P, points of the tree), HELD at most a time; batches without a hit left out."""
    step = max(1, HELD // max(tree.n, 1))
    each = np.ndim(r) > 0
    for a in range(0, len(P), step):
        near = tree.query_ball_point(P[a:a + step], r[a:a + step] if each else r, return_sorted=False)
        pi = np.repeat(np.arange(a, a + len(near)), [len(x) for x in near])
        if len(pi):
            yield pi, np.fromiter((t for x in near for t in x), dtype=np.int64, count=len(pi))
