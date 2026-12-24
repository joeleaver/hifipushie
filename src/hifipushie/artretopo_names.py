"""Artist retopo: the names and the weights a cage's groups may not have (`Cage.sound` refuses them, before anything is written).

The press makes a vertex group of each and writes them all into low.ply, one property a group. So a name is in the way when it is one the press gives
its own groups (Blender calls the second one "press.001", and the tool's values are read for the artist's), one the bake gives a colour it paints by
(it paints under that name and gets another), one Blender keeps its own data under (Blender crashes on the mesh read back), or one low.ply's readers
take for a point or a colour. Each was tried in Blender 5.1; "green", "nx", "normal", "UVMap" and the like do no harm and stay allowed."""
from __future__ import annotations

import math

import numpy as np

TAKEN = {"press": "the press keeps which skin it presses under it", **dict.fromkeys(("m", "place", "diffused"), "the bake paints by it"),
         **dict.fromkeys(("material_index", "sharp_face", "uv_seam"), "Blender keeps its own data under it"),
         **dict.fromkeys(("x", "y", "z", "red"), "a mesh file keeps its points or colours under it")}
OWN = "press: "                     # the press's own groups start so
LONG = 63                           # bytes Blender keeps of a name


def why(name: str) -> str | None:
    """what is wrong with a group's name, or None"""
    if name in TAKEN:
        return TAKEN[name]
    if name.startswith(OWN):
        return "the press's own groups start so"
    if name.startswith("."):
        return "Blender keeps names that start with a dot for its own data"
    if not name.strip():
        return "it is empty"
    if "\n" in name or "\r" in name:
        return "it runs over two lines"
    if len(name.encode()) > LONG:
        return f"it is longer than the {LONG} bytes Blender keeps"
    return None


def check(names):
    for name in map(str, names):
        if bad := why(name):
            raise ValueError(f"c.groups[{name!r}]: a group can't be called that: {bad}. Give it another name (the ones the tools follow: jaw, mouth_inside, "
                             "freeze, head_only, tail, ear, lid, lid_low)")


def _number(w) -> bool:
    try:
        return np.ndim(w) == 0 and not isinstance(w, (str, bytes)) and math.isfinite(float(w))
    except (TypeError, ValueError, OverflowError):
        return False


def weights(groups: dict, used):
    """refuse a weight that is no finite number, on a vertex the cage uses (the others are not saved). A group that is a set or a list has none"""
    for name, g in groups.items():
        bad = [i for i in used if i in g and not _number(g[i])] if isinstance(g, dict) else []
        if bad:
            raise ValueError(f"c.groups[{name!r}]: vertex {bad[0]} has the weight {g[bad[0]]!r:.80}, which is no finite number ({len(bad)} of the group's {len(g)} are not): "
                             "give each vertex one number, 0 to 1")
