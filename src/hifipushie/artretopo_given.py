"""Artist retopo: the rig step for a skeleton given as named bones (retopo_armature bones=[...]): what the skeleton is checked against,
which body it goes into, the Blender job, and the finished file put on the skeleton's own rest (artretopo_unturned).

The body: final.glb (or the raw bake, or the pressed cage: artretopo_steps.rig_source), or `mesh`: a .glb of that same body finished
elsewhere (painted on, its eyes and tags joined in, turned round for a game). Its skin must still be low.ply's, so the
cage's groups and the record of what was made from what hold for it; it is kept here as painted.glb."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from . import artretopo_made as made
from . import artretopo_skeleton as skeleton
from . import artretopo_unturned as unturned
from .artretopo_mesh import Mesh
from .artretopo_state import Run

NEAR = 0.01             # of the body's largest side: how far the given mesh's skin may lie from the pressed one


def within(tri):
    """a function of points -> which lie inside a closed surface (the angle it fills, seen from there)"""
    T = np.asarray(tri, float)

    def f(P):
        out = []
        for p in np.asarray(P, float):
            a, b, c = (T[:, k] - p for k in range(3)); la, lb, lc = (np.linalg.norm(v, axis=1) for v in (a, b, c))
            top = np.einsum("ij,ij->i", a, np.cross(b, c)); under = la * lb * lc + np.einsum("ij,ij->i", a, b) * lc + np.einsum("ij,ij->i", b, c) * la + np.einsum("ij,ij->i", c, a) * lb
            out.append(abs(np.arctan2(top, under).sum() / (2 * np.pi)) > 0.5)
        return np.array(out)
    return f


def points(path) -> tuple[np.ndarray, list, bool]:
    """a .glb's vertices in the frame here (z up; the front as the file has it, +z = -y), without its lod objects; those objects' names;
    whether it has tangents"""
    J, B = unturned.read(path); W = unturned.worlds(J); P, lods, tangents = [], [], False
    if J.get("skins") or J.get("animations"):
        raise ValueError(f"mesh: {Path(path).name} has a skeleton or clips already: give the body without them")
    for n, M in zip(J["nodes"], W):
        if "mesh" not in n:
            continue
        if str(n.get("name", "")).startswith("lod"):
            lods.append(n["name"]); continue
        for p in J["meshes"][n["mesh"]]["primitives"]:
            v = unturned.table(J, B, p["attributes"]["POSITION"]).astype(float); P.append(v @ M[:3, :3].T + M[:3, 3]); tangents |= "TANGENT" in p["attributes"]
    if not P:
        raise ValueError(f"mesh: {Path(path).name} holds no body")
    P = np.concatenate(P); return np.c_[P[:, 0], -P[:, 2], P[:, 1]], lods, tangents


def same_skin(P, low: Mesh, turned: bool, name: str):
    """refuse a mesh whose skin is not the pressed body's: every low.ply vertex must have one of its close by"""
    size = float(np.ptp(low.V, axis=0).max()); half = np.array([-1.0, -1.0, 1.0])
    off = lambda Q: float(np.percentile(cKDTree(Q).query(low.V)[0], 98)) / size
    is_, other = off(P * half if turned else P), off(P if turned else P * half)
    if is_ > NEAR:
        way = ("+z", "-z")[not turned]
        raise ValueError(f"mesh: {name} is not the body pressed here: its skin lies {is_ * size * 1000:.0f} mm from low.ply's" + (
            f'. Turned half round it fits: say facing="{way}"' if other <= NEAR else ". Give a copy of this character's final.glb (painted, pieces joined in, but the same shape), or press "
            "and bake its new shape here"))


def rig(name: str, bones: list, mesh: str | None = None, rides: list | None = None, facing: str = "+z") -> dict:
    from .artretopo_steps import GB, _part_lows, blender, rig_source
    if facing not in ("+z", "-z"):
        raise ValueError(f'facing: "+z" (glTF\'s own front) or "-z", not {facing!r}: which way the creature looks in the file, y up')
    d = Run.open(name).w; src = rig_source(d); made.require(d, "low"); low = Mesh.load(d / "low.ply"); S = skeleton.resolve(bones, within(low.tri))
    read = lambda f: json.loads((d / f).read_text()) if (d / f).exists() else {}
    skeleton.followed(S, read("low_groups.json")); names = {b["name"] for b in S["bones"]}
    for r in rides or []:
        if not isinstance(r, dict) or set(r) != {"at", "bone"} or np.shape(r["at"]) != (3,) or r["bone"] not in names:
            raise ValueError(f'rides: [{{"at": [x, y, z] (on the loose piece, z up, facing -y), "bone": one of the skeleton\'s}}], not {r!r}')
    info, tangents, lods = {}, False, None
    if mesh:
        f = Path(mesh)
        if f.suffix.lower() != ".glb" or not f.is_file():
            raise ValueError(f"mesh: a .glb of the finished body, not {mesh}")
        P, lods, tangents = points(f); same_skin(P, low, facing == "-z", f.name)
        of = made.begin(d, "painted", src)
        if f.resolve() != (d / "painted.glb").resolve():
            shutil.copyfile(f, d / "painted.glb")
        made.done(d, "painted", of); info["warning"] = [] if src == "final" else [f"the body here is not finished ({src}): a trial only; retopo_assemble, then retopo_armature again"]
        src = "painted"
    else:
        info["warning"] = [w for w in (
            "rigged on the raw bake (its maps not repaired): a trial only" if src == "bake" else None,
            "the mesh given to an earlier retopo_armature (painted.glb) is not used: give it as mesh again if it should be" if (d / "painted.glb").exists() else None) if w]
    lows = _part_lows(d) if src == "low" else []; of = made.begin(d, "rig", src, *lows)
    (d / "joints.json").write_text(json.dumps({"bones": bones, "rides": rides or [], "facing": facing}, indent=1))
    blender("rig", {"dir": str(d), "joints": {"skeleton": S}, "helpers": [], "source": made.FILES[src][0], "parts": [f"part_{s[4:]}_low.ply" for s in lows],
                    "bind": None, "rides": rides or [], "turned": facing == "-z", "tangents": tangents}, GB["rig"], timeout=3600)
    done = unturned.rewrite(d / "rigged.glb", S["bones"], facing == "-z"); made.done(d, "rig", of)
    out = json.loads((d / "rig.json").read_text())["info"]; warn = info["warning"] + ([out.pop("warning_no_skin")] if "warning_no_skin" in out else [])
    if lods == [] or (mesh is None and not json.loads((d / "rig.json").read_text())["lods"]):
        warn.append("no LOD1: " + ("the mesh given holds no object named lod1" if mesh else "the press made none (after=1 or more does)"))
    return {**out, "file": done, "skeleton": skeleton.said(S), **({"warnings": warn} if warn else {})}
