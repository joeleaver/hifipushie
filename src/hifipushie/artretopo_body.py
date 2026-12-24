"""Artist retopo: which piece of the sculpt is the body. Decided here and nowhere else.

A fused sculpt is one or more connected shells: the character, and what it wears, holds or was given loose (horns, teeth, a lamp).
`Body(m)` settles which shell is the body, on the sculpt AS IT CAME, before anything is cut. So the answer is the same whatever is cut later
and in whatever order:
- the input check names it, and the other shells beside it (artretopo_leftout.pieces);
- a cut {type: shell, at} takes any shell but it (artretopo_run.cut_mask);
- high_body.ply is what the cuts leave of it (`kept`: one piece, when they split it), never another shell.

Two measures, most SURFACE and most TRIANGLES (`best`). Each is wrong alone: a small lamp may be meshed finer than its bearer, a floor of two triangles is wider.
Where they name the same piece, that is the body. Where they differ nobody guesses: `shell` (and `kept`, of the pieces the cuts leave)
raises `Unsettled`, which names both and asks for the artist's word, body=[x, y, z], a point on the body. The word goes over both measures, and
picks the piece left by the cuts too, when the point is on it. What must not stop (the input check) reads `question` first.
Not used: the box or the hull (a staff's box, a cloak's hull are the bigger), nor the volume (an open or an inward shell has none).

Both can still name the wrong piece: a floor or a backdrop as finely meshed as the character, a cloak round it, the bigger of two characters. No
question is asked then, so every piece that is dropped is named, and DOUBT and `taller` say when one may be the body (artretopo_leftout)."""
from __future__ import annotations

from functools import cached_property

import numpy as np

from .artretopo_mesh import Mesh

DOUBT = 0.5     # of the kept piece's surface or triangles: a dropped piece this big may be the body, or half of it. Horns, eyes, teeth have a fiftieth
SAME = 1e-6     # two surfaces this near each other (their share) are equal: twins, summed in another order. Of the sculpt's longest side: skins this near touch
CRUMB = 0.01    # of the body's surface: cuts that leave less than this of it have taken the body, not trimmed it
BY = 0.05       # of the same: other pieces this near are what a printed point keeps away from
NEAR = 0.01     # of the sculpt's longest side: how far from the skin a point may lie and still name it (read off a sheet, rounded)


def surface(m: Mesh, lab) -> np.ndarray:
    """the area of each label's triangles"""
    t = m.tri; return np.bincount(lab, np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) / 2)


def best(area, count) -> tuple[int, int]:
    """the piece with most surface and the one with most triangles, as indices (area < 0: not a candidate); the same one twice when a tie in
    one measure lets the other decide"""
    area, count = np.asarray(area, float), np.where(np.asarray(area) < 0, -1, count); a, n = int(area.argmax()), int(count.argmax())
    if count[a] == count[n]:
        return a, a
    return (n, n) if area[n] >= area[a] * (1 - SAME) else (a, n)


class Unsettled(ValueError):
    """the two measures name different pieces, and the artist has not said which is the body"""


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
        self.m, self.at, self._points, self._rest = m, at, {}, None

    @cached_property
    def shells(self) -> np.ndarray:
        """per triangle, its shell's label"""
        return self.m.components()

    @cached_property
    def area(self) -> np.ndarray:
        return surface(self.m, self.shells)

    @cached_property
    def count(self) -> np.ndarray:
        return np.bincount(self.shells)

    @cached_property
    def shell(self) -> int:
        """the body's label"""
        if self.at is not None:
            return self.shell_at(self.at, "body")
        if self.question:
            raise Unsettled(self.question)
        return best(self.area, self.count)[0]

    @cached_property
    def question(self) -> str:
        """what to ask the artist, when the measures differ and no point was given; else empty"""
        a, n = best(self.area, self.count)
        return "" if self.at is not None or a == n else _ask("the sculpt's pieces", self._told(self.m, self.shells, a), self._told(self.m, self.shells, n))

    def presumed(self) -> Body:
        """a Body that answers whatever happens, for what must not stop: where there is a question, the piece with most surface stands in"""
        if not self.question:
            return self
        b = Body(self.m); b.shells, b.question, b.shell = self.shells, "", best(self.area, self.count)[0]; return b

    def _told(self, m, lab, k) -> str:
        """a candidate in words, and a point that names it"""
        f = m.F[lab == k]; P = m.V[np.unique(f)]; lo, hi = P.min(0), P.max(0)
        return (f"{self.size(lo, hi)}, {self._box(lo, hi)}, {len(f)} triangles, {surface(m, (lab == k).astype(int))[1]:.3g} m2 of surface: "
                f"{word(self.point(k) if m is self.m else self.scrap(m, lab, k))}")

    def size(self, lo, hi) -> str:
        return " x ".join(f"{1000 * x:.3g}" if 1000 * x < 100 else f"{1000 * x:.0f}" for x in hi - lo) + " mm (x, y, z)"

    def shell_at(self, at, what, far=False) -> int:
        """the label of the shell whose skin is nearest the point `at`; what: how the refusal names who asked; far: however far (a record, not a request)"""
        try:
            p = np.asarray(at, float)
        except (TypeError, ValueError):
            p = np.empty(0)
        if p.shape != (3,) or not np.isfinite(p).all():
            raise ValueError(f"{what}: a shell is named by a point on it, [x, y, z], not {at}")
        d = distance(p, self.m.tri); k = int(d.argmin()); lo, hi = self.m.bounds(); near = NEAR * self._size
        if d[k] > near and not far:
            raise ValueError(f"{what}: {exact(p)} is {1000 * d[k]:.4g} mm from the nearest skin, so it names no piece (at most {1000 * near:.2g} mm). "
                             f"The sculpt spans {self._box(lo, hi)}, in metres")
        k = int(self.shells[k]); other = self.shells != k
        if not far and other.any() and d[other].min() <= d.min() + SAME * self._size:
            raise ValueError(f"{what}: {exact(p)} is on the skin of two pieces that touch there, so it names neither. Give a point on the one you mean, away from the other")
        return k

    def loose(self, at, what) -> int:
        """shell_at, the body refused"""
        k = self.shell_at(at, what)
        if k == self.shell:
            raise ValueError(f"{what}: the skin at that point is the body's own, not a loose piece's. Give a point on the piece (retopo_primitives prints "
                             f"one for each it drops), or cut a sphere or a cylinder out of the body. {self.why()}; if that is a prop, name the body: body=[x, y, z]")
        return k

    def why(self) -> str:
        P = self.m.V[np.unique(self.m.F[self.shells == self.shell])]; lo, hi = P.min(0), P.max(0)
        return (f"The body is taken to be {'the piece with most surface and most triangles' if self.at is None else 'the piece you named'}, {self.size(lo, hi)}, "
                f"{self._box(lo, hi)}, {self.count[self.shell]} triangles, {100 * self.area[self.shell] / self.area.sum():.3g}% of the sculpt's surface")

    def _box(self, lo, hi) -> str:
        a, b = self.m.bounds(); fine = max(4, 3 - round(np.log10((b - a).max()))); return f"{lo.round(fine).tolist()} to {hi.round(fine).tolist()}"

    def point(self, k):
        """a point naming the shell k alone, for a cut {type: shell, at} or for body= (spot)"""
        if k not in self._points:
            self._points[k] = self._spot(self.m.tri[self.shells == k], (self._boxed, self.shells != k))
        return self._points[k]

    def scrap(self, rest, lab, k):
        """the same for the piece k (by lab) that cuts left of the body, in the mesh `rest`; of the sculpt's other shells, cut away or not, it is clear too"""
        if self._rest is None or self._rest.T is not rest.tri:
            self._rest = Boxed(rest.tri)
        return self._spot(rest.tri[lab == k], (self._rest, lab != k), (self._boxed, self.shells != self.shell))

    def _spot(self, T, *others):
        """spot, of `others` (Boxed, which of them) only what is near T"""
        near = [(b, b.near(T.min((0, 1)), T.max((0, 1)), BY * self._size), which) for b, which in others]
        return spot(T, np.concatenate([b.T[at[which[at]]] for b, at, which in near]), self._size)

    @cached_property
    def _boxed(self):
        return Boxed(self.m.tri)

    @cached_property
    def _size(self) -> float:
        return float(np.ptp(self.m.bounds(), axis=0).max())

    def kept(self, gone):
        """what is left when the triangles `gone` are: (the mesh, its label per triangle, the label that is the body, each triangle's
        shell in the sculpt). Of a body the cuts split, the piece the artist's point is on; without one (or with the point in what was cut) the
        piece both measures name, asked for when they differ. Refused when nothing of the body is left, or a crumb nobody named"""
        whole = self.shells[~gone]; mine = whole == self.shell
        if not len(whole):
            raise ValueError("nothing of the body is left: the cut shapes take the whole sculpt")
        if not mine.any():
            self._eaten("nothing of the body is left: the cut shapes take all of it", whole, gone)
        rest = self.m.submesh(~gone); lab = rest.components(); area = surface(rest, lab); area[np.unique(lab[~mine])] = -1
        if self.at is not None:                                   # the very triangle that was named, when it is still there
            d = distance(np.asarray(self.at, float), self.m.tri); left = d[~gone]; left[~mine] = np.inf
            if left.min() <= d.min() + SAME * self._size:
                return rest, lab, int(lab[left.argmin()]), whole
        a, n = best(area, np.bincount(lab))
        if area[a] < CRUMB * self.area[self.shell]:
            self._eaten(f"next to nothing of the body is left: the cut shapes take all but {100 * area[a] / self.area[self.shell]:.2g}% of it", whole, gone, rest, lab, a)
        if a != n:
            raise Unsettled(_ask("the pieces your cuts split the body into", self._told(rest, lab, a), self._told(rest, lab, n))
                            + (". The point you gave is in what your cuts take" if self.at is not None else ""))
        return rest, lab, a, whole

    def _eaten(self, what, whole, gone, rest=None, lab=None, k=None):
        """refuse: the cuts leave nothing of the body, or the crumb k"""
        size = np.bincount(whole, self._areas[~gone]); size[self.shell:self.shell + 1] = 0; other = int(size.argmax()); at = self.point(other) if size[other] > 0 else None
        way = f". If that is a prop, name the body: body={at} is on the biggest other piece left" if at else ""
        crumb = f". If the crumb is what you want, {word(self.scrap(rest, lab, k))}" if k is not None else ""
        raise ValueError(f"{what}. {self.why()}{way}{crumb}. Else shrink the cuts")

    @cached_property
    def _areas(self):
        return surface(self.m, np.arange(len(self.m.F)))


def _ask(whose, a, n) -> str:
    return (f"which piece is the body? Of {whose}, one has most surface, another most triangles, so the tool will not choose. Most surface: {a}. Most triangles: {n}. "
            "Look at both (retopo_look on high), then call retopo_primitives with body= the character's and all else as you had it; the other is then dropped, "
            "unless you keep it as a part")


class Boxed:
    """triangles, each with its box: which lie near a place, quickly, for a sculpt of a million triangles and many pieces"""

    def __init__(self, T):
        self.T, self.lo, self.hi = T, np.ascontiguousarray(T.min(1).T), np.ascontiguousarray(T.max(1).T)

    def near(self, lo, hi, pad) -> np.ndarray:
        """the indices of those whose box comes within pad of the box lo..hi"""
        at = np.flatnonzero((self.hi[0] >= lo[0] - pad) & (self.lo[0] <= hi[0] + pad))
        for x in (1, 2):
            at = at[(self.hi[x][at] >= lo[x] - pad) & (self.lo[x][at] <= hi[x] + pad)]
        return at


def spot(T, others, size):
    """a point that names the triangles T alone: on one of them, clear of every triangle of `others`, or a cut or a body= given
    it could take the other piece. The furthest from the others' vertices nearby; with nothing near, the middle of the biggest triangle.
    size: the sculpt's longest side. None when they lie on every spot tried, some 2000 all over T"""
    from scipy.spatial import cKDTree
    touch = SAME * size; lo, hi = T.min((0, 1)), T.max((0, 1))
    O = others[Boxed(others).near(lo, hi, BY * size)]; big = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    if len(T) > 200:                                              # the middle of each; of a few big ones, more: something may rest on it
        T = T[::1 + len(T) // 2000]; big = big[::1 + len(big) // 2000]; w = np.full((1, 3), 1 / 3)
    else:
        w = np.array([[i, j, 6 - i - j] for i, j in ((2, 2), (1, 1), (1, 4), (4, 1), (1, 2), (2, 1), (1, 3), (3, 1), (2, 3), (3, 2))]) / 6
    P = np.einsum("wk,tkx->twx", w, T).reshape(-1, 3).round(int(np.ceil(1 - np.log10(touch))))
    if len(O):
        far = cKDTree(O.reshape(-1, 3)[::1 + len(O) // 10000]).query(P)[0]
    else:
        far = np.repeat(big, len(w))
    O = Boxed(O)
    for p in P[np.argsort(-far, kind="stable")]:
        at = O.T[O.near(p, p, 2 * touch)]
        if not len(at) or distance(p, at).min() > 2 * touch:
            return p.tolist()
    return None


def word(at) -> str:
    """how to name the body by the point `at`, when there is one (spot)"""
    return f"body={at}" if at is not None else "no point names it alone, for another piece lies on all of its skin: cut that one away first, with a sphere or a cylinder"
