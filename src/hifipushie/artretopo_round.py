"""Artist retopo: the pressed mesh moved until its ROUNDED surface lies on the sculpt (numpy only: used by `Cage.land`'s forecast, and
inside Blender as a sibling module, so that the press and the forecast are one rule).

The press ends with every free point on the sculpt. The last subdivision, unpressed, then draws the surface inside those points: the
more a form bends between two loops, the more it loses (a muzzle's sides 5-8 mm, with creases left standing between them). Nothing
pressed it back. So the points move out first, by what their surface still misses.

What it misses is measured from the surface to the NEAREST skin, and only along the surface's normal. Moving a point until the
surface comes back to where that same point was pressed also undoes the slide along the skin, which does nothing for the form and
crumples the mesh (three times the edges bent over 40 degrees on a finished face)."""
import numpy as np

ROUNDS = 2                  # the wide misses are gone by then; more rounds follow the sculpt's small bumps and sharpen edges
ON = 1e-3                   # a point further than this from the sculpt was never pressed onto it (metres): it stays


def fit(X, share, surface, nearest, rounds: int = ROUNDS) -> np.ndarray:
    """X (the pressed points) moved. share: 0..1 a point, its press weight (pinned skin keeps its points). surface(X) -> (points,
    normals) of the rounded surface over each point; nearest(points) -> (points, normals) on the sculpt, its normals turned out"""
    P = np.array(X, float); X = P.copy(); share = np.asarray(share, float); at = np.nonzero(share > 1e-4)[0]
    if len(at):
        at = at[np.linalg.norm(nearest(P[at])[0] - P[at], axis=1) < ON]
    if not len(at):
        return X
    for _ in range(rounds):
        S, N = (a[at] for a in surface(X)); Q, M = nearest(S)
        behind = (M * N).sum(1) <= 0                        # a thin part's other side is nearer: back to its own side, where it was pressed
        Q = np.where(behind[:, None], P[at], Q)
        X[at] += (share[at] * ((Q - S) * N).sum(1))[:, None] * N
    return X
