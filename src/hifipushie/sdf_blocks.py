"""A field on a block grid without its dense array, and marching cubes on it a slab at a time.

A part's field matters only near its surface: PartGrid (sdf.py) works out the values of the blocks the surface can
pass through and gives every other block one constant. BlockField stores exactly that: a character's body at 1.3 mm
is 469 million cells, 1.75 GB dense (and it used to be held three times over while meshing), but only ~0.1-0.2 GB
of blocks hold values.

`marching_cubes` reads any field (BlockField or array) a few planes at a time and returns, bit for bit, the vertices
and faces skimage gives for the whole array at once."""
from __future__ import annotations

import numpy as np
from skimage import measure

SLAB_CELLS = 24_000_000  # cells marched at a time (~100 MB of float32)


class BlockField:
    """Values of a grid of `shape` in blocks of B^3: `const` per block, and for blocks with row >= 0 vals[row]."""

    def __init__(self, shape, B: int):
        self.shape, self.B = tuple(int(n) for n in shape), B
        nb = tuple(-(-n // B) for n in self.shape)
        self.const = np.zeros(nb, np.float32)
        self.row = np.full(nb, -1, np.int32)
        self.vals = np.empty((0, B, B, B), np.float32)

    def put(self, idx, const, active, vals):
        """Replace the blocks idx (n, 3): `const` (n) where not active, `vals` (one per active block) where active."""
        at = tuple(idx.T)
        self.row[at] = -1
        kept = self.row >= 0
        old = self.vals[self.row[kept]] if kept.any() else self.vals[:0]
        self.row[kept] = np.arange(len(old), dtype=np.int32)
        self.const[at] = const
        self.row[tuple(idx[active].T)] = np.arange(len(old), len(old) + len(vals), dtype=np.int32)
        self.vals = np.concatenate([old, vals]) if len(old) else vals

    def planes(self, a: int, b: int) -> np.ndarray:
        """The dense values of planes a..b-1 along the first axis."""
        B, (_, ny, nz) = self.B, self.shape
        out = np.empty((b - a, ny, nz), np.float32)
        for i in range(a // B, (b - 1) // B + 1):
            row = self.row[i]
            m = row >= 0
            blk = np.empty((*row.shape, B, B, B), np.float32)
            blk[:] = self.const[i][:, :, None, None, None]
            blk[m] = self.vals[row[m]]
            d = blk.transpose(2, 0, 3, 1, 4).reshape(B, row.shape[0] * B, row.shape[1] * B)
            lo, hi = max(a, i * B), min(b, (i + 1) * B)
            out[lo - a:hi - a] = d[lo - i * B:hi - i * B, :ny, :nz]
        return out

    def dense(self) -> np.ndarray:
        return self.planes(0, self.shape[0])


def planes(field, a: int, b: int) -> np.ndarray:
    return field.planes(a, b) if isinstance(field, BlockField) else field[a:b]


def spans(shape) -> list[tuple[int, int]]:
    """Plane ranges of about SLAB_CELLS cells each covering the first axis."""
    n = max(8, SLAB_CELLS // max(1, int(shape[1]) * int(shape[2])))
    return [(a, min(a + n, int(shape[0]))) for a in range(0, int(shape[0]), n)]


def _padded(field, a: int, b: int, own: int, far: float) -> tuple[np.ndarray, int]:
    """Planes a..b-1 of the field with one layer of `far` all round it (so the surface is always closed), and how
    many values of planes a..own-1 were not finite (every such value becomes `far` too)."""
    nx, ny, nz = field.shape
    out = np.full((b - a, ny + 2, nz + 2), far, np.float32)
    lo, hi = max(a, 1), min(b, nx + 1)
    bad = 0
    if hi > lo:
        f = planes(field, lo - 1, hi - 1)
        ok = np.isfinite(f)
        if not ok.all():
            bad = int(np.count_nonzero(~ok[:max(0, own - lo)]))
            f = np.where(ok, f, far)
        out[lo - a:hi - a, 1:-1, 1:-1] = f
    return out, bad


def _to_whole(v: np.ndarray, vol: np.ndarray, off: int) -> np.ndarray | None:
    """A slab's vertices (float32, in cells) in the whole grid's cells, rounded as if marched there. skimage rounds
    position + fraction to float32 once; adding the offset afterwards would round twice, so the fraction along the
    first axis is worked out again by its own rule: corners weighted by 1 / (eps + |value|). None if a
    vertex doesn't come out where skimage put it (its cell is unclear: it rounded onto a corner)."""
    out = v.copy()
    if not off:
        return out
    out[:, 0] += np.float32(off)  # exact for the vertices lying in a plane
    eps = float(np.spacing(1.0))
    w = lambda i, j, k: 1.0 / (eps + np.abs(vol[i, j, k].astype(np.float64)))  # noqa: E731
    part = np.flatnonzero(v[:, 0] != np.floor(v[:, 0]))
    c = np.floor(v[part]).astype(np.int64)
    edge = (v[part, 1:] == c[:, 1:]).all(1)
    frac = np.empty(len(part))
    i, j, k = c[edge].T
    t = w(i + 1, j, k)
    frac[edge] = t / (w(i, j, k) + t)
    i, j, k = c[~edge].T  # a vertex inside its cell: the weighted mean of all eight corners
    near = w(i, j, k) + w(i, j, k + 1) + w(i, j + 1, k + 1) + w(i, j + 1, k)
    away = w(i + 1, j, k) + w(i + 1, j, k + 1) + w(i + 1, j + 1, k + 1) + w(i + 1, j + 1, k)
    frac[~edge] = away / (near + away)
    if len(part) and np.abs(c[:, 0] + frac - v[part, 0]).max() > 2e-5:
        return None
    out[part, 0] = (off + c[:, 0]) + frac
    return out


def _match(prev: np.ndarray, cur: np.ndarray) -> np.ndarray | None:
    """For each vertex of the shared plane in the new slab, its place in the last slab's; None if not one to one."""
    if len(prev) != len(cur):
        return None
    a, b = np.lexsort(prev.T), np.lexsort(cur.T)
    p, q = prev[a], cur[b]
    if not np.array_equal(p, q) or (len(p) > 1 and (p[1:] == p[:-1]).all(1).any()):
        return None
    out = np.empty(len(cur), np.int64)
    out[b] = a
    return out


def marching_cubes(field, far: float):
    """(vertices in cells of the padded grid as float32, faces, the field's lowest value, non-finite values met):
    what skimage's marching cubes gives for the whole padded field at level 0. No surface: no vertices."""
    got = _march(field, far, spans(np.add(field.shape, 2)))
    # vertices that round onto each other in a shared plane can't be told apart: march it whole
    return got if got is not None else _march(field, far, [(0, int(field.shape[0]) + 2)])


def _march(field, far, cuts):
    end = int(field.shape[0]) + 2
    V, F, n, low, bad = [], [], 0, np.inf, 0
    top = (np.empty((0, 2), np.float32), np.empty(0, np.int64))  # the last plane's vertices: (y, z), index
    for a, b in cuts:
        b1 = min(b + 1, end)  # the plane shared with the next slab
        if b1 - a < 2:
            continue
        vol, nan = _padded(field, a, b1, b, far)
        bad += nan
        last = vol[:b - a]
        low = min(low, float(last.min()))
        inside = vol <= 0
        if not inside.any() or inside.all():
            if len(top[1]):
                return None
            continue
        del inside
        v, f, _, _ = measure.marching_cubes(vol, 0.0, gradient_direction="ascent")
        v = v.astype(np.float32, copy=False)
        old = np.flatnonzero(v[:, 0] == 0) if a else np.empty(0, np.int64)
        m = _match(top[0], v[old, 1:])
        if m is None:
            return None
        ids = np.empty(len(v), np.int64)
        new = np.ones(len(v), bool)
        new[old] = False
        ids[old] = top[1][m]
        ids[new] = np.arange(n, n + int(new.sum()))
        n += int(new.sum())
        whole = _to_whole(v, vol, a)
        if whole is None:
            return None
        V.append(whole[new])
        F.append(ids[f].astype(np.int32))
        on = np.flatnonzero(v[:, 0] == b1 - 1 - a) if b1 < end else np.empty(0, np.int64)
        top = (v[on, 1:], ids[on])
    if not V:
        return np.empty((0, 3), np.float32), np.empty((0, 3), np.int32), low, bad
    return np.concatenate(V), np.concatenate(F), low, bad
