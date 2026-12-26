"""A blob turned and scaled, whatever its shape is placed by. Part of assemble (arrays, instances and weather move blobs through this).

Most shapes lie where "at" + "offset" say and turn by "rot". Some don't, and an array or an instance that wrote only those left every
copy on top of the first, or turned the place and not the shape: a sheet lies along its "spine" (from "at"), a sweep along its "path"
(in the world; it has no "at"), a stroke's dabs along "pts" (from "at"). An aimed blob ("aim") has its turn worked out from words. And
some shapes have their size in keys of their own, not in "size" (a loft's sections, an outline's loops).

middle(s, name, bl)    the point a blob's own turns go round, in the frame it is written in
turned(name, bl, R, f) a new blob: turned by R and f times as large, its points taken from `about` and put down at `to`
                       (a sweep's; the others' round their "at")
The caller moves "at" and "offset", and scales "size", "blend", "join", "hollow"."""
from __future__ import annotations

import copy

import numpy as np

from .assemble import _euler_of, _r
from .spec import SpecError, euler_matrix, resolve_point

POINTS = {"sheet": ("spine", ()), "sweep": ("path", ("N", "U")), "displace": ("pts", ("nrm",)), "flatten": ("pts", ("nrm",))}  # shape: (its points, its directions)
LENGTHS = {"sheet": ("root", "tip"), "outline": ("loops", "depth", "bevel", "round", "grow"), "text": ("height", "depth", "bevel", "round", "grow", "arc"),
           "lids": ("r", "thickness"), "blade": ("cup", "bend"), "collar": ("thickness", "lean", "fall", "points"),
           "displace": ("width", "depth"), "flatten": ("width", "soft", "height")}  # (angles, shares and counts stay as they are)
# what the compile takes for a length left out, where that is a length of its own (sheet, lids, sweep: a share of the others, or none)
LEFT_OUT = {"outline": {"depth": 0.02}, "text": {"height": 0.1, "depth": 0.02}, "collar": {"thickness": 0.0025, "lean": 0.004, "fall": 0.035, "points": 0.02}}
_PARTS = {"sheet": ("stations", ("half_width", "half_thickness", "cup")), "loft": ("sections", ("z", "half_width", "half_depth", "offset_y"))}
_RATIOS = ("point", "phi")  # of a sweep's values: a share, an angle


def _times(v, f):
    return [_times(q, f) for q in v] if isinstance(v, (list, tuple)) else round(float(v) * f, 6)


def middle(s: dict, name: str, bl: dict) -> np.ndarray:
    """what an array turns a blob about when no pivot is given, and moves from: its place, or the middle of its own points"""
    try:
        base = resolve_point(s, bl.get("at", [0, 0, 0])) + np.asarray(bl.get("offset", [0, 0, 0]), float)
    except SpecError as e:
        raise SpecError(f"blob {name!r}: an array needs its position resolvable from plain joints ({e})")
    if bl.get("shape") not in POINTS:
        return base
    P = _points(name, bl); mid = (P.min(0) + P.max(0)) / 2
    return mid if bl["shape"] == "sweep" else base + mid


def _points(name: str, bl: dict) -> np.ndarray:
    key = POINTS[bl["shape"]][0]
    try:
        P = np.asarray(bl.get(key) or [], float)
    except (TypeError, ValueError):
        P = np.zeros(0)
    if P.ndim != 2 or P.shape[1] != 3:
        raise SpecError(f"blob {name!r}: a {bl['shape']}'s {key} is a list of [x, y, z] points")
    return P


def turned(name: str, bl: dict, R: np.ndarray, f: float = 1.0, about=(0.0, 0.0, 0.0), to=(0.0, 0.0, 0.0)) -> dict:
    """bl turned by R and scaled by f. A sheet's or a stroke's points stay relative to "at"; a sweep's are put down round `to`"""
    out = copy.deepcopy(bl); shape = bl.get("shape", "ellipsoid"); same = np.allclose(R, np.eye(3), atol=1e-12)
    if shape in POINTS:
        key, ways = POINTS[shape]
        if shape == "sweep" and bl.get("mirror") and not (same and f == 1.0 and np.allclose(about, to, atol=1e-12)):
            raise SpecError(f"blob {name!r}: a sweep with \"mirror\" is evaluated on both sides of x = 0, so a copy of it cannot be moved: write its "
                            "whole path without \"mirror\", then place it")
        if shape == "sheet" and not same:            # left to itself the axis is read off the spine, and may come out the other way round once turned
            from .sheet import width_axis
            out["width_axis"] = _r(R @ width_axis(name, bl, SpecError))
        out[key] = [_r(R @ (f * (p - np.asarray(about))) + (np.asarray(to) if shape == "sweep" else 0.0)) for p in _points(name, bl)]
        for k in ways:
            if k in bl:
                out[k] = [_r(R @ np.asarray(v, float)) for v in bl[k]]
        if shape == "sweep" and f != 1.0:
            out["values"] = {k: v if k in _RATIOS else _times(v, f) for k, v in (bl.get("values") or {}).items()}
    elif bl.get("aim") is not None:
        if not same:                                 # (the words are the world's: a turned copy has a turn of its own)
            from .spec_hands import _aim
            out.pop("aim"); out["rot"] = _euler_of(R @ _aim(name, bl, np.asarray(bl.get("size", [0.05] * 3), float)))
    else:
        out["rot"] = _euler_of(R @ euler_matrix(bl.get("rot", [0, 0, 0])))
    if f != 1.0:
        for k in LENGTHS.get(shape, ()):
            v = bl[k] if bl.get(k) is not None else LEFT_OUT.get(shape, {}).get(k)
            if v is not None:
                out[k] = _times(v, f)
        if shape in _PARTS:
            k, keys = _PARTS[shape]
            out[k] = [{q: _times(v, f) if q in keys else v for q, v in row.items()} for row in bl.get(k) or []]
        if shape == "loft":
            for end in ("bottom", "top"):            # a cap: a height, or {"z": height, "round": its exponent}
                if bl.get(end) is not None:
                    out[end] = {**bl[end], **({"z": _times(bl[end]["z"], f)} if "z" in bl[end] else {})} if isinstance(bl[end], dict) else _times(bl[end], f)
    return out
