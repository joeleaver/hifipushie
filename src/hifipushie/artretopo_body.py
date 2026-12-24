"""Artist retopo: which piece of the sculpt is the body. Decided here and nowhere else.

A fused sculpt is one or more connected shells: the character, and what it wears, holds or was given loose (horns, teeth, a lamp).
`Body(m)` settles which shell is the body, on the sculpt AS IT CAME, before anything is cut: the one with most surface. So the
answer is the same at retopo_start, whatever is cut later and in whatever order:
- the input check names it, and the other shells beside it (artretopo_leftout.pieces);
- a cut {type: shell, at} takes any shell but it (artretopo_run.cut_mask);
- high_body.ply is what the cuts leave of it (`kept`: the piece with most surface, when they split it), never another shell.
Surface, not triangles: how finely a piece is meshed says nothing of what it is (a small lamp may have more triangles than its bearer).
Not the box or the hull (a staff's box, a cloak's hull are the bigger), nor the volume (an open or an inward shell has none).
Surface can be wrong too (a character on a wide floor), so where another piece has DOUBT of the kept one's surface or more it is said,
and the artist's word goes over it: body=[x, y, z], a point on the body."""
from __future__ import annotations

from functools import cached_property

import numpy as np

from .artretopo_mesh import Mesh

DOUBT = 0.5     # of the kept piece's surface: a dropped piece this big may be the body, or half of it. Horns, eyes, teeth have a fiftieth
NEAR = 0.01     # of the sculpt's longest side: how far from the skin a point may lie and still name it (read off a sheet, rounded)


def surface(m: Mesh, lab) -> np.ndarray:
    """the area of each label's triangles"""
    t = m.tri; return np.bincount(lab, np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) / 2)


def exact(p) -> list:
    """a vertex in the fewest digits that still name it alone (a PLY holds seven to nine)"""
    return [float(str(np.float32(x))) if float(np.float32(x)) == x else float(x) for x in p]


def distance(p, T) -> np.ndarray:
    """from the point p to each triangle of T"""
    a, n = T[:, 0], np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); inside = np.ones(len(T), bool); d = np.full(len(T), np.inf)
    for k in range(3):
        q, e = T[:, k], T[:, (k + 1) % 3] - T[:, k]; w = p - q
        s = np.clip((w * e).sum(1) / np.maximum((e * e).sum(1), 1e-30), 0, 1)
        d = np.minimum(d, np.linalg.norm(w - s[:, None] * e, axis=1)); inside &= (np.cross(e, w) * n).sum(1) >= 0
    size = np.linalg.norm(n, axis=1); flat = np.abs(((p - a) * n).sum(1)) / np.maximum(size, 1e-30)
    return np.where(inside & (size > 0), np.minimum(flat, d), d)


class Body:
    """the sculpt m, its shells and the one that is the body. at: the artist's own word, a point on it"""

    def __init__(self, m: Mesh, at=None):
        self.m, self.at, self._points = m, at, {}

    @cached_property
    def shells(self) -> np.ndarray:
        """per triangle, its shell's label"""
        return self.m.components()

    @cached_property
    def area(self) -> np.ndarray:
        return surface(self.m, self.shells)

    @cached_property
    def shell(self) -> int:
        """the body's label"""
        return int(self.area.argmax()) if self.at is None else self.shell_at(self.at, "body")

    def shell_at(self, at, what) -> int:
        """the label of the shell whose skin is nearest the point `at`; what: how the refusal names who asked"""
        try:
            p = np.asarray(at, float)
        except (TypeError, ValueError):
            p = np.empty(0)
        if p.shape != (3,) or not np.isfinite(p).all():
            raise ValueError(f"{what}: a shell is named by a point on it, [x, y, z], not {at}")
        d = distance(p, self.m.tri); k = int(d.argmin()); lo, hi = self.m.bounds(); near = NEAR * (hi - lo).max()
        if d[k] > near:
            raise ValueError(f"{what}: {exact(p)} is {1000 * d[k]:.4g} mm from the nearest skin, so it names no piece (at most {1000 * near:.2g} mm). "
                             f"The sculpt spans {self._box(lo, hi)}, in metres")
        return int(self.shells[k])

    def loose(self, at, what) -> int:
        """shell_at, the body refused"""
        k = self.shell_at(at, what)
        if k == self.shell:
            raise ValueError(f"{what}: the skin at that point is the body's own, not a loose piece's. Give a point on the piece (retopo_primitives prints "
                             f"one for each it drops), or cut a sphere or a cylinder out of the body. {self.why()}; if that is a prop, name the body: body=[x, y, z]")
        return k

    def why(self) -> str:
        P = self.m.V[np.unique(self.m.F[self.shells == self.shell])]
        return f"The body is taken to be {'the piece with most surface' if self.at is None else 'the piece you named'}, {self._box(P.min(0), P.max(0))}"

    def _box(self, lo, hi) -> str:
        a, b = self.m.bounds(); fine = max(4, 3 - round(np.log10((b - a).max()))); return f"{lo.round(fine).tolist()} to {hi.round(fine).tolist()}"

    def point(self, k) -> list:
        """a point naming the shell k for a cut {type: shell, at} or for body=: its vertex furthest from the body (where they touch, both have the skin)"""
        if k not in self._points:
            P = self.m.V[np.unique(self.m.F[self.shells == k])]; P = P[:: 1 + len(P) // 2000]
            self._points[k] = exact(P[self._skin.query(P)[0].argmax()])
        return self._points[k]

    @cached_property
    def _skin(self):
        from scipy.spatial import cKDTree
        return cKDTree(self.m.V[np.unique(self.m.F[self.shells == self.shell])])

    def kept(self, gone):
        """what is left when the triangles `gone` are: (the mesh, its label per triangle, the label that is the body, each triangle's
        shell in the sculpt). Refused when nothing of the body is left"""
        whole = self.shells[~gone]
        if not (whole == self.shell).any():
            if not len(whole):
                raise ValueError("nothing of the body is left: the cut shapes take the whole sculpt")
            k = int(np.bincount(whole, self._areas[~gone]).argmax())
            raise ValueError(f"nothing of the body is left: the cut shapes take all of it. {self.why()}. If that is a prop, name the body: "
                             f"body={self.point(k)} is on the biggest piece left")
        rest = self.m.submesh(~gone); lab = rest.components(); area = surface(rest, lab)
        area[np.unique(lab[whole != self.shell])] = -1
        return rest, lab, int(area.argmax()), whole

    @cached_property
    def _areas(self):
        return surface(self.m, np.arange(len(self.m.F)))
