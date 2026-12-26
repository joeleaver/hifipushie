"""Artist retopo: the character's folder and the steps run on it (the MCP tools in tools_retopo.py call these).

A character's folder holds a record (state.json) and one folder per sculpt; which sculpt is current, and why nothing is
ever overwritten, is artretopo_state's docstring. Everything below lies in the CURRENT sculpt's folder:
  high.ply            the fused sculpt (z up, facing -y, mirror x = 0), with vertex colours      (start, clean, repose)
  props.json          eyes and props rebuilt as primitives + the cut shapes                       (props)
  high_body.ply       the sculpt with the props cut out (rays, press and bake land on it)        (props)
  cage_v<N>.py, cage.py   the artist's cage code: every version tried, and the one cage.ply is from (cage)
  cage.ply + cage_{pinned,seams,groups}.json, cage_lines.json (what each loop is to follow), cage_drawn.json (the lids c.lid drew),
                      cage_bag.json (which vertices are a mouth's bag)                        (cage)
  low.ply, lod1.ply, low_*.json, wire_*.png                                                      (press)
  color.png, normal.png, *_cover / island / invented / thin masks, low_uv.glb (bake)
  filled/             the repaired maps, under the same names                                     (fill)
  final.glb, fin_*.png                                                                           (assemble)
  joints.json, rigged.glb, rom.json, rom_*.png, close_*.png, rom_sheet.jpg, close_rom.jpg         (rig)
  made.json           what was made from what, by content (artretopo_made)                        (each of them)
Every Blender step runs headless under resources.heavy (one job per step; renders take the GPU lock)."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import artretopo_check as check
from . import artretopo_leftout as leftout
from . import artretopo_lines as lines_
from . import artretopo_made as made
from . import artretopo_mouth as mouth_
from .artretopo_body import Body
from .artretopo_cage import X, Y, Z, Cage, az
from .artretopo_extra import hinged
from .artretopo_mesh import Mesh, write_ply
from .artretopo_sculpt import Sculpt, fit_sphere
from .artretopo_state import Run, folder, sha, work

HERE = Path(__file__).parent


# ---- start
def start(name: str, mesh: str, concept: str | None = None, align: bool = True, four_legged: bool | None = None) -> dict:
    """take the fused mesh (PLY; a GLB/OBJ is refused: give oxidegen's mesh_ply) and the concept into the folder; check
    the input. align: when the sculpt isn't mirror-symmetric about x = 0 (oxidegen turns it by the concept camera's yaw:
    a 3/4 concept leaves the character turned ~30 deg), turn it about z so its own mirror plane is x = 0 and its face
    toward -y (the turn is reported; judge the facing by eye).
    four_legged: True for an animal on four legs: whole views are then as wide as it is long (remembered; left out: as it was said before).
    Again on a sculpt this folder knows (the current one, an earlier one, the file it came from): goes back to it as it
    is, with everything made from it; one that a clean, a repose or an alignment made is never aligned again."""
    src = Path(mesh)
    if src.suffix.lower() != ".ply":
        raise ValueError("mesh: give the fused sculpt as PLY (oxidegen make_point_cloud's mesh_ply file; a library version's is \"<version id>/mesh_ply\")")
    if not src.is_file():
        raise ValueError(f"mesh: no file {src}")
    r = Run(folder(name)); old = r.cur; m = Mesh.load(src)
    given = sha(src)[:16]; known = r.state["sculpts"].get(given)
    new = r.add(lambda f: f.write_bytes(src.read_bytes())); entries = {}
    rep = check.check_input(m)
    if not known or known["by"] == "start":
        entries[new] = {"by": "start", "from": None, "how": {"mesh": src.name}, "report": rep}
        if align and any("mirror" in f for f in rep["faults"]):
            yaw, _, err = check.symmetry_yaw(m.V)
            if err < 0.5 * rep["mirror_error_p95"]:
                a = check.align_yaw(m, yaw); before = rep["mirror_error_p95"]; first = new
                new = r.add(lambda f: write_ply(f, a.V, a.F, a.C)); rep = check.check_input(Mesh.load(r.d / new / "high.ply"))
                rep["aligned"] = (f"turned {yaw:+.2f} deg about z and centred on x = 0 (mirror error {before} -> "
                                  f"{rep['mirror_error_p95']}): the concept's view is now {-yaw:+.1f} deg off the front")
                entries[new] = {"by": "align", "from": first, "how": {"yaw": yaw}, "report": rep}
    r.switch(entries, new, r.add_concept(Path(concept)) if concept else None, four_legged)
    lo, hi = Mesh.load(r.w / "high.ply").bounds()
    if "four_legged" not in r.state and hi[1] - lo[1] > hi[2] - lo[2]:
        rep["longer_than_tall"] = "an animal on four legs? Call again with four_legged=True: the whole views are as wide as it is tall, and crop it (two legs: False, and this is not asked again)"
    return {**rep, "sculpt": str(r.w / "high.ply"), "made_by": r.entry["by"], **r.left_behind(old)}


# ---- props: eyes and accessories rebuilt as primitives, cut from the sculpt
def _shape_mask(P, sh) -> np.ndarray:
    """points inside a cut shape: sphere {c, R} or cylinder {axis, c, R, span: [lo, hi] along the axis}; optional
    "bounds": {"x"|"y"|"z": [lo, hi]} limits it to a box"""
    P = np.asarray(P, float); c = np.asarray(sh["c"], float)
    if sh["type"] == "sphere":
        m = np.linalg.norm(P - c, axis=1) < sh["R"]
    elif sh["type"] == "cylinder":
        ax = "xyz".index(sh["axis"]); other = [k for k in range(3) if k != ax]
        r = np.linalg.norm(P[:, other] - c[other], axis=1)
        lo, hi = sh.get("span", [-1e9, 1e9])
        m = (r < sh["R"]) & (P[:, ax] >= lo) & (P[:, ax] < hi)
    else:
        raise ValueError(f"cut shape type {sh['type']!r}: sphere, cylinder or shell")
    return m & _in_bounds(P, sh)


def _in_bounds(P, sh) -> np.ndarray:
    m = np.ones(len(P), bool)
    for a, (lo, hi) in (sh.get("bounds") or {}).items():
        k = "xyz".index(a); m &= (P[:, k] >= lo) & (P[:, k] < hi)
    return m


def cut_mask(body: Body, shapes, recorded=False) -> np.ndarray:
    """which triangles of the sculpt (body.m) the cut shapes take: a sphere or a cylinder those whose middle is in it (_shape_mask);
    {type: shell, at: [x, y, z]} the whole loose piece (connected shell) with the skin at that point, every triangle of it (in its
    "bounds", if any) and none of the body's: the body itself can't be named so (artretopo_body). recorded:
    the shapes of a props.json, taken as they stand: what a call may name was settled then, and which piece is the body is not asked again"""
    shell = (lambda at, what: body.shell_at(at, what, far=True)) if recorded else body.loose
    mid = body.m.tri.mean(1); out = np.zeros(len(mid), bool)
    for sh in shapes:
        out |= ((body.shells == shell(sh.get("at"), f"cut shape {sh}")) & _in_bounds(mid, sh)) if sh.get("type") == "shell" else _shape_mask(mid, sh)
    return out


PART = 40       # bytes of a part's name: Blender keeps 63 of "part_<name>_low" and what it adds


def _check_parts(parts):
    """refuse, before anything is computed or written, a part no file can be made for"""
    names = [pt.get("name") for pt in parts]
    for k, (pt, n) in enumerate(zip(parts, names)):
        if not isinstance(n, str) or not n.strip() or not n.isprintable() or set(n) & set("/\\:"):
            raise ValueError(f"parts[{k}] needs a name (its file is part_<name>.ply; no / \\ or :, nothing unprintable), not {n!r}: {json.dumps(pt)}")
        if len(n.encode()) > PART:
            raise ValueError(f"parts[{k}]: its name has {len(n.encode())} bytes, at most {PART} (files and Blender's objects are called after it): {n[:PART]!r}...")
        if n in names[:k]:
            raise ValueError(f"two parts are called {n!r}: each has a file of its own, part_<name>.ply")
        if not pt.get("cut"):
            raise ValueError(f"part {n!r} needs its cut: [shapes], what of the sculpt it is")


def props(name: str, eyes=None, items=None, cut=None, margin: float = 0.006, parts=None, body=None) -> dict:
    """(parts: [{name, cut: [shapes (cut_mask)], bone, extrusion, reach, near}]: extrusion / reach for its bake, near: how far
    up from the body its texels are invented, its base reading the skin)"""
    """eyes: [{c, R}] spheres (from fit_sphere; "axis" for an eye set aslant: artretopo_extra.hinged); items: [{type: cylinder|sphere, axis, c, R, length, bone}] the props
    (bone "Head" or "Jaw": a prop held in the teeth rides the jaw); cut: extra cut shapes (default: every eye and item
    grown by margin); parts: [{name, cut: [shapes], bone}] soft parts of the sculpt kept as pieces of their own
    (part_<name>.ply: a comb, a wattle; skin within 2.5 cm of one keeps its bake, its holes filled smoothly); one whose cut keeps nothing is refused. body: [x, y, z],
    a point on the body, asked for when the piece with most surface is not the one with most triangles, and right whenever it is given (artretopo_body). Writes props.json and high_body.ply (what the cuts
    leave of the body); `dropped` names every other piece (artretopo_leftout.pieces). A refused call changes nothing."""
    d = work(name); parts = parts or []; _check_parts(parts)
    eyes = hinged(eyes or []); items = items or []
    shapes = list(cut) if cut else (
        [{"type": "sphere", "c": e["c"], "R": e["R"] + margin} for e in eyes]
        + [{"type": "cylinder", "axis": it["axis"], "c": it["c"], "R": it["R"] + margin,
            "span": [it["c"]["xyz".index(it["axis"])] - it["length"] / 2 - margin,
                     it["c"]["xyz".index(it["axis"])] + it["length"] / 2 + margin]} if it["type"] == "cylinder"
           else {"type": "sphere", "c": it["c"], "R": it["R"] + margin} for it in items])
    m = Mesh.load(d / "high.ply")
    whose = Body(m, body); kill = cut_mask(whose, shapes); takes = [cut_mask(whose, pt["cut"]) for pt in parts]
    for pt, pk in zip(parts, takes):      # refused before anything is written
        if not pk.any():
            raise ValueError(f"part {pt['name']!r} keeps nothing: no triangle of the sculpt has its middle in its cut {json.dumps(pt['cut'])}. The sculpt spans "
                             f"{m.V.min(0).round(4).tolist()} to {m.V.max(0).round(4).tolist()}: move or grow the cut, or name a loose piece by a point on it, {{type: shell, at: [x, y, z]}}")
    kill = np.logical_or.reduce([kill, *takes]); rest, lab, big, _ = left = whose.kept(kill)
    dropped = leftout.or_words(leftout.pieces, whose, left, eyes)
    cut_parts = [{"name": pt["name"], "file": f"part_{pt['name']}.ply", "bone": pt.get("bone", "Head"), "asked": "bone" in pt, "triangles": int(pk.sum()),
                  "extrusion": pt.get("extrusion", 0.006), "reach": pt.get("reach", 0.02), "near": pt.get("near", 0.01)} for pt, pk in zip(parts, takes)]
    J = {"eyes": eyes, "props": items, "cut": shapes, "cut_parts": cut_parts, **({"body": body} if body is not None else {})}
    J = json.dumps(J, indent=1); of = made.begin(d, "props")
    for c_, pk in zip(cut_parts, takes):      # soft parts of the sculpt kept as their own pieces (a comb, a wattle): cut out whole
        piece = m.submesh(pk); write_ply(d / c_["file"], piece.V, piece.F, piece.C)
    kept = rest.submesh(lab == big); write_ply(d / "high_body.ply", kept.V, kept.F, kept.C)
    (d / "props.json").write_text(J); made.done(d, "props", of)
    return {"removed_triangles": int(kill.sum()), "parts_after_cut": len(np.unique(lab)), "kept_triangles": len(kept.F),
            "eyes": len(eyes), "props": len(items), "cut_parts": [(c_["name"], c_["triangles"]) for c_ in cut_parts],
            "dropped": dropped}


# ---- the cage
CAGE_SCOPE_DOC = ("c (Cage), s (the body sculpt), full (the whole sculpt), low (the pressed body, if any), props (props.json), "
                  "az, X, Y, Z, np, math, fit_sphere, repose (after retopo_repose: its record + turn / unturn / arm_axes, "
                  "else None)")
UNTESTED_CAGES = 2     # closed body cages allowed before the attachment poses have been tried (retopo_rom)


def _watched(f: Path) -> tuple[Sculpt, list]:
    """a Sculpt and a list that fills as soon as anything of it is read, by whatever code (exec from a file, eval, a
    helper it is handed to): reading the cage code for its name misses those, and takes a variable called alike for it"""
    seen = []

    class Watched(Sculpt):
        def __getattribute__(self, k):
            seen.append(k) if not seen else None
            return super().__getattribute__(k)
    s = Watched(f); seen.clear(); return s, seen


def cage(name: str, code: str, part: str | None = None) -> dict:
    """run the artist's cage code (Python; in scope: CAGE_SCOPE_DOC) and save the cage; refuse a broken one.
    part: a separate part's own cage (part_<name>_cage.ply; rings and rays on the WHOLE sculpt; `low` is the pressed
    body, to clip the part's base under the body's own surface)"""
    r = Run.open(name); d = r.w; P0 = made.props(d)
    full = Sculpt(d / "high.ply")
    stem = f"part_{part}_cage" if part else "cage"
    if part:
        if part not in [c_["name"] for c_ in (P0 or {}).get("cut_parts", [])]:
            raise ValueError(f"no cut part {part!r}: cut it out first (retopo_primitives parts=[{{name, cut, bone}}])")
        body = full
    else:
        body = Sculpt(d / "high_body.ply") if P0 else full
    c = Cage(full, body)
    P = P0 or {"eyes": [], "props": []}; c.eyes = P["eyes"]
    c.pressed = not any(q["name"] == part and "EyeLid" in q["bone"] for q in P.get("cut_parts", []))
    n = 1 + max([int(p.stem[len(stem) + 2:]) for p in d.glob(f"{stem}_v*.py") if p.stem[len(stem) + 2:].isdigit()] or [0])
    passed = [] if part else made.gate_shut(d, UNTESTED_CAGES)
    if passed:
        raise ValueError(f"cage v{n} refused: {len(passed)} closed body cages (v{', v'.join(map(str, passed))}) and the "
                         "attachments never moved. Press one, rig it "
                         "(retopo_armature works on the pressed cage, no bake) and run retopo_rom poses=[\"attach\"] "
                         "(a person: arms up 30 deg off vertical, arms down, arms forward, knee up, crouch, head turn; an animal: each leg "
                         "reached out and folded, the neck down) first: the shoulder and hip roots decide the cage, and every round spent on a cage they will tear is lost.")
    (d / f"{stem}_v{n}.py").write_text(code)
    low, read = _watched(d / "low.ply") if not made.fault(d, "low") else (None, [])
    from . import artretopo_repose as RP
    scope = {"c": c, "s": body, "full": full, "low": low, "props": P, "az": az, "X": X, "Y": Y, "Z": Z, "np": np,
             "math": math, "fit_sphere": fit_sphere, "repose": RP.scope(r.entry)}
    exec(compile(code, str(d / f"{stem}_v{n}.py"), "exec"), scope); c.sound()          # refused before the last good cage is marked as being replaced
    step = f"cage:{part}" if part else "cage"
    of = made.begin(d, step, *(["props"] if P0 else []), *(["low"] if part and read else []))      # read: clipped to the body
    (d / f"{stem}.py").write_text(code)              # only now: code that raised made no cage
    V, F = c.save(str(d / f"{stem}.ply"))
    rep = check.check_cage(V, F); rep["notes"] += c.notes + mouth_.notes(c)
    if c.landed:
        rep["landed_mm"] = {"vertices": len(c.landed), "worst": max(c.landed.values())}
    rep.update({"version": n, "press_levels": c.levels, "pinned": len(c.pinned & {i for q in c.F for i in q}), "seam_edges": len(c.seams),
                "groups": {k: len(v) for k, v in c.groups.items()}})
    if c.lines and not rep["faults"]:         # not pressed yet: retopo_press says where the loops really came out
        rep["lines_unpressed"] = lines_.report(*lines_.smoothed(V, F, c.levels + 1), json.loads((d / f"{stem}_lines.json").read_text()))
        rep["notes"] += lines_.notes(rep["lines_unpressed"])
    (d / f"{stem}_check.json").write_text(json.dumps(rep, indent=1))
    if not rep["faults"]:                     # a cage with faults has no mark: nothing is pressed from it
        made.done(d, step, of, None if part else n)
    return rep
