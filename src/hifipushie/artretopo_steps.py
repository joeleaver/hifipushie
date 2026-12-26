"""Artist retopo: the Blender steps, each its own tool, each a headless Blender job under resources.heavy:
press -> bake -> fill (Python) -> assemble -> compare; rig -> rom; lod. `dir` for each is the current sculpt's folder
(artretopo_state; the files in it: artretopo_run's docstring); what a step was made from is noted by content and checked
(artretopo_made), so a step never runs on files of an older cage, bake or rig; the contact sheets are artretopo_sheets."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import numpy as np

from . import artretopo_animal as animal
from . import artretopo_extra as extra
from . import artretopo_fill as fill_mod
from . import artretopo_leftout as leftout
from . import artretopo_lines as lines_
from . import artretopo_made as made
from . import artretopo_poses as poses_
from . import artretopo_sheets as sheets
from . import artretopo_unturned as unturned
from .artretopo_mesh import Mesh
from .artretopo_state import Run, need, work

HERE = Path(__file__).parent
GB = {"press": 3.0, "bake": 6.0, "assemble": 3.0, "compare": 3.0, "rig": 4.0, "posecheck": 4.0, "look": 2.0}


def blender(script: str, job: dict, gb: float, timeout: float = 3600, gpu: bool = False) -> str:
    """run blender_artretopo_<script>.py on a job; raise with the tail of its log on failure"""
    from . import render, resources
    with tempfile.TemporaryDirectory(prefix="hifipushie-artretopo-") as tmp:
        p = Path(tmp) / "job.json"; p.write_text(json.dumps(job))
        with resources.heavy(f"artretopo {script}", gb=gb, gpu=gpu):
            r = resources.run([render.BLENDER, "-b", *render._threads(), "--factory-startup", "--python-exit-code", "1",
                               "--python", str(HERE / f"blender_artretopo_{script}.py"), "--", str(p)],
                              capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"blender {script} failed:\n{r.stdout[-3000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def _on_four(V, lo, hi) -> bool:
    """a figure longer than it is tall that stands, at the front and at the back, on a left and a right foot: not a person with a long tail"""
    W, L, H = (hi - lo).tolist(); g = V[V[:, 2] < lo[2] + 0.06 * H]; y = g[:, 1]
    if L <= H or np.ptp(y) < 0.35 * L:
        return False
    ends = g[y < y.min() + 0.3 * np.ptp(y)], g[y > y.max() - 0.3 * np.ptp(y)]; mid = (lo[0] + hi[0]) / 2
    return all(e[:, 0].max() - mid > 0.1 * W and mid - e[:, 0].min() > 0.1 * W for e in ends)


def framing(d: Path, figure: bool = True) -> dict:
    """whole-figure centre / scale and a head close-up from the sculpt's bounds (the head: the top third's centroid; of a figure standing on
    four legs, its foremost part, the view as wide as it is long). figure: a creature, not a hard-surface object"""
    m = Mesh.load(d / "high.ply"); lo, hi = m.bounds(); H = float(hi[2] - lo[2]); L = float(hi[1] - lo[1])
    if figure and _on_four(m.V, lo, hi):
        fore = m.V[m.V[:, 1] < lo[1] + 0.25 * L]; fore = fore[fore[:, 2] > np.percentile(fore[:, 2], 40)]        # (without a hoof held out)
        return {"centre": ((lo + hi) / 2).round(4).tolist(), "scale": round(1.15 * L, 4), "head": [0.0, *(round(float(x), 4) for x in fore[:, 1:].mean(0))],
                "head_scale": round(0.42 * L, 4)}
    top = m.V[m.V[:, 2] > hi[2] - 0.35 * H]
    head = [0.0, float(np.percentile(top[:, 1], 30)), float(top[:, 2].mean())]
    return {"centre": ((lo + hi) / 2).round(4).tolist(), "scale": round(1.15 * H, 4), "head": [round(x, 4) for x in head],
            "head_scale": round(0.42 * H, 4)}


def _cut(d: Path) -> tuple[str, list]:
    """the sculpt the body is pressed from and baked from (without its props, when they were cut), and what it is of"""
    return ("high_body.ply", ["props"]) if made.props(d) else ("high.ply", [])


def _part_lows(d: Path) -> list:
    """the parts of their own (a comb) that go with the body: each cut part with a cage, or with a pressed mesh, a press
    killed halfway included (whoever takes them checks them: it is refused there, never left out quietly)"""
    P = made.props(d) or {}; m = made.read(d)["steps"]; names = [c["name"] for c in P.get("cut_parts", [])]
    return [f"low:{n}" for n in names if f"low:{n}" in m or f"cage:{n}" in m or (d / f"part_{n}_low.ply").exists()]


def _drop_maps(d: Path):
    """an earlier bake's maps and masks: one this bake does not write again (a mouth the new cage has not) would be
    taken for its own"""
    tags = {"low", "lod1"} | {f.name[:-len(e)] for e in ("_cover.png", "_island.png") for f in d.glob(f"*{e}")}
    (d / "lod1_at.npy").unlink(missing_ok=True)
    for t in tags:
        for k in ("color", "normal", "cover", "island", "thin", "invented", "beside", "mouth", "diffused"):
            for e in ("", "_thick", "_thinbake"):
                (d / f"{t}_{k}{e}.png").unlink(missing_ok=True)
                if t == "low":
                    (d / f"{k}{e}.png").unlink(missing_ok=True)


def left_out(d: Path, part: str | None = None, **reaches) -> dict:
    """the sculpt's features that the body, with its primitives and the parts pressed from their cages now (part: this one too),
    does not carry (artretopo_leftout): the biggest leftout.KEPT, `more`: how many others. Never raises: `failed` says what went wrong"""
    def look():
        names = [c["name"] for c in (made.props(d) or {}).get("cut_parts", [])]
        return leftout.left_out(d, [n for n in names if n == part or not made.fault(d, f"low:{n}")], **reaches)
    r = leftout.or_words(look); found = r.get("places", [])
    return {**r, "places": found[:leftout.KEPT], "more": max(0, len(found) - leftout.KEPT)}


# ---- press
def press(name: str, levels: int = 1, relax: int = 6, after: int = 1, part: str | None = None) -> dict:
    """the body (part None), or a separate part's own cage (pressed onto the whole sculpt, no LOD1)"""
    d = work(name); body, props = _cut(d)
    cn, on = (f"part_{part}_cage", f"part_{part}_low") if part else ("cage", "low")
    step, src = (f"low:{part}", f"cage:{part}") if part else ("low", "cage")
    clipped = ["low"] if part and "low" in made.read(d)["steps"].get(src, {}).get("of", {}) else []
    of = made.begin(d, step, src, *props, *clipped)
    job = {"dir": str(d), "cage": cn, "out": on, "high": "high.ply" if part else body, "levels": levels,
           "relax": relax, "after": after, **framing(d)}
    job["scale"] = round(job["scale"] / 1.15 * 1.1, 4); P = made.props(d) or {}; job["eyes"] = P.get("eyes", [])
    if part:
        job["lid"] = any(c["name"] == part and "EyeLid" in c["bone"] for c in P.get("cut_parts", []))
        from .artretopo_mesh import Mesh as _M
        lo, hi = _M.load(d / f"{cn}.ply").bounds(); job["centre"] = ((lo + hi) / 2).round(4).tolist()
        job["scale"] = round(float(max(hi - lo)) * 1.6, 4)
    blender("press", job, GB["press"])
    out = json.loads((d / ("press.json" if not part else f"{on}_press.json")).read_text())
    followed = lines_.of_press(d, cn, on); told = d / f"{cn}_check.json"
    drawn = json.loads(told.read_text()) if told.exists() else {}; out["levels"] = levels
    if drawn.get("landed_mm") and not after:            # after=2 or more: the smoothing left takes half a mm at most
        out["notes"] = ["pressed with after=0, but the cage's landed vertices (c.land, c.lips, c.eye) are moved out by what the subdivision after the press takes: "
                        "without it they come out 2 to 3 mm too far. Press with after=1"]
    if drawn.get("landed_mm") and drawn.get("press_levels", 1) != levels:
        out["notes"] = out.get("notes", []) + [f"pressed with levels={levels}, but the cage's landed vertices (c.land, c.lips, c.eye) allow for levels={drawn.get('press_levels', 1)}: "
                        f"they come out elsewhere. Say c.levels = {levels} in the cage's code and make it again"]
    if any(n.startswith("long edges") for n in drawn.get("notes", [])) and drawn.get("press_levels", 1) != levels:
        out["notes"] = out.get("notes", []) + [f"pressed with levels={levels}, but the cage's note on its long edges was reckoned for levels={drawn.get('press_levels', 1)}: "
                        f"it is out of date, which edges and how far. Say c.levels = {levels} in the cage's code and make it again"]
    if followed:
        out["lines"] = followed; out["lines_notes"] = lines_.notes(followed)
    kept = d / ("press.json" if not part else f"{on}_press.json"); kept.write_text(json.dumps(out, indent=1))
    vs = ("front", "side", "back", "3q"); pre = "wire" if not part else f"wire_{on}"
    sheet = d / ("wire_sheet.jpg" if not part else f"wire_{on}_sheet.jpg")
    sheets.grid(sheet, [d / f"{pre}_{t}_{v}.png" for t in ("cage", "low") for v in vs],
                cols=4, tile=420, labels=[f"{t} {v}" for t in ("cage", "low") for v in vs])
    made.done(d, step, of)
    if not part or not made.fault(d, "low"):            # what of the sculpt the bake will not find on this mesh either. Last: the press
        out["left_out"] = left_out(d, part=part)        # stands, whatever becomes of its warning
        kept.write_text(json.dumps(out, indent=1))
    return {**out, "sheet": str(sheet)}


# ---- bake, fill, assemble, compare
def bake(name: str, res: int = 2048, extrusion: float = 0.012, reach: float = 0.03, thin_extrusion: float = 0.004,
         thin_reach: float = 0.015) -> dict:
    d = work(name); body, props = _cut(d); lows = _part_lows(d); of = made.begin(d, "bake", "low", *props, *lows); _drop_maps(d)
    blender("bake", {"dir": str(d), "high": body, "parts": [s[4:] for s in lows], "res": res, "extrusion": extrusion, "reach": reach,
                     "thin_extrusion": thin_extrusion, "thin_reach": thin_reach}, GB["bake"], timeout=5400)
    out = {**json.loads((d / "bake.json").read_text()), "extrusion": extrusion, "reach": reach}
    (d / "bake.json").write_text(json.dumps(out, indent=1))      # what it reached: retopo_report measures by it
    tags = ["low"] + (["lod1"] if (d / "lod1_color.png").exists() else []) + out.get("props", [])
    sheets.grid(d / "bake_sheet.jpg", [d / ("color.png" if t == "low" else f"{t}_color.png") for t in tags[:2]]
                + [d / ("normal.png" if t == "low" else f"{t}_normal.png") for t in tags[:2]], cols=2, tile=512,
                labels=[f"{t} colour" for t in tags[:2]] + [f"{t} normal" for t in tags[:2]])
    made.done(d, "bake", of)
    bare = [c["name"] for c in (made.props(d) or {}).get("cut_parts", []) if f"low:{c['name']}" not in lows]
    if bare:
        out["warning"] = f"cut parts without a cage of their own, not in the baked character: {', '.join(bare)}"
    return out


def fill(name: str) -> list[dict]:
    """the repaired maps, in filled/: the bake's own stay raw, so it can run again and a killed one is seen"""
    d = work(name); of = made.begin(d, "fill", "bake"); out = d / "filled"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(); rep = fill_mod.repair_all(str(d), str(out)); made.done(d, "fill", of)
    return rep


def assemble(name: str) -> dict:
    d = work(name); of = made.begin(d, "final", "fill"); (d / "final_cmp.jpg").unlink(missing_ok=True)
    blender("assemble", {"dir": str(d), "maps": str(d / "filled")}, GB["assemble"]); made.done(d, "final", of)
    return {"final": str(d / "final.glb")}


def compare(name: str, result: str = "final.glb", views: list | None = None, head=None) -> Path:
    """the sculpt and the result rendered alike: whole figure 3/4, back, head (default) or your own views
    [{name, view: [dx, dy, dz], target: [x, y, z], scale}]"""
    d = work(name); need(d, result)
    fr = framing(d)
    if head:
        fr["head"] = list(head)
    std = views is None
    views = views or [{"name": "body", "view": [-0.8, -1, 0.4], "target": fr["centre"], "scale": fr["scale"]},
                      {"name": "head", "view": [-0.6, -1, 0.25], "target": fr["head"], "scale": fr["head_scale"]},
                      {"name": "back", "view": [0.7, 1, 0.3], "target": fr["centre"], "scale": round(fr["scale"] * 0.87, 4)}]
    blender("compare", {"dir": str(d), "result": result, "views": views, "turned": turned(d, result)}, GB["compare"])
    if std:
        sheets.final_cmp(d); return d / "final_cmp.jpg"
    out = d / "compare_sheet.jpg"
    sheets.grid(out, [d / f"fin_{v['name']}_{t}.png" for v in views for t in ("high", "final")], 2, 500,
                [f"{v['name']} {t}" for v in views for t in ("sculpt", "result")])
    return out


# ---- rig, range of motion, LOD1
JOINTS = ("hips", "spine", "spine1", "spine2", "neck", "head", "head_top", "clavicle", "shoulder", "elbow", "wrist",
          "hand_end", "hip", "knee", "ankle", "toe", "toe_end")


HELPERS = ("Arm", "ForeArm")     # no Leg (knee) helper by default: on short legs it spread the bend (Max's rubbery crouch)


def rig_source(d: Path) -> str:
    """the step the rig weights: the baked character (final, else bake) when it comes from the low.ply here now; else low
    itself (the EARLY rig: the pressed cage straight after the press, no bake, so the attachment poses are tried on the
    first cage; a bake of an older cage is never rigged)"""
    return next((s for s in ("final", "bake") if not made.fault(d, s)), "low")


def turned(d: Path, file: str) -> bool:
    """does a .glb here face -z (it was rigged for a game whose creatures do)?"""
    f = d / "rig.json"
    return file in ("rigged.glb", "lod1_rigged.glb", "painted.glb") and f.exists() and json.loads(f.read_text()).get("faces") == "-z"


def rig(name: str, joints: dict | None = None, helpers=None, helper_smooth: int = 6, jaw_smooth: int = 4, bones: list | None = None,
        mesh: str | None = None, rides: list | None = None, facing: str = "+z") -> dict:
    """the two-legged rig from `joints`, or any skeleton from `bones` (artretopo_given; mesh, rides and facing go with it)"""
    if (joints is None) == (bones is None):
        raise ValueError("give joints (a two-legged character: the Mixamo rig) or bones (any other skeleton, as named bones): one of them")
    if bones is not None:
        if helpers:
            raise ValueError("helpers belong to the two-legged rig: a skeleton given as bones is kept exactly as it is")
        from . import artretopo_given as given
        return given.rig(name, bones, mesh, rides, facing)
    if mesh or rides or facing != "+z":
        raise ValueError("mesh, rides and facing go with bones")
    helpers = HELPERS if helpers is None else helpers; r = Run.open(name); d = r.w; src = rig_source(d)
    miss = [j for j in JOINTS if j not in joints]
    if miss:
        raise ValueError(f"joints missing: {miss} (paired joints are given for the LEFT side, +x; 'jaw' + 'jaw_tip' "
                         "add a jaw bone)")
    if ("jaw" in joints) != ("jaw_tip" in joints):
        raise ValueError("give both 'jaw' and 'jaw_tip' (or neither)")
    for j in ("clavicle", "shoulder", "elbow", "wrist", "hand_end", "hip", "knee", "ankle", "toe", "toe_end"):
        if joints[j][0] <= 0:
            raise ValueError(f"joint {j} is at x = {joints[j][0]}: paired joints are given for the LEFT side (+x)")
    read = lambda f: json.loads((d / f).read_text()) if (d / f).exists() else {}
    known = read("props.json"); built = extra.resolve(joints, known.get("eyes", []))
    rigged = {s[4:] for s in (_part_lows(d) if src == "low" else made.read(d)["steps"]["bake"]["of"]) if s.startswith("low:")}; pieces = [c for c in known.get("cut_parts", []) if c["name"] in rigged]     # no cage yet: not in the rig
    alone = extra.followed(built, read("low_groups.json"), pieces)
    lows = _part_lows(d) if src == "low" else []; of = made.begin(d, "rig", src, *lows)
    (d / "joints.json").write_text(json.dumps(joints, indent=1))
    bind = {k: r.entry["how"][k] for k in ("theta", "pivot")} if r.entry["by"] == "repose" else None
    blender("rig", {"dir": str(d), "joints": built, "helpers": list(helpers), "helper_smooth": helper_smooth,
                    "jaw_smooth": jaw_smooth, "source": made.FILES[src][0], "parts": [f"part_{s[4:]}_low.ply" for s in lows],
                    "bind": bind}, GB["rig"], timeout=3600)
    made.done(d, "rig", of)
    info = json.loads((d / "rig.json").read_text())["info"]
    if alone:
        info["only_pieces_follow"] = alone
    if src == "bake":
        info["warning"] = ("rigged on the raw bake (its maps not repaired): a trial only. For the finished character: "
                           "retopo_fill, retopo_assemble, then retopo_armature again")
    return info


def rom(name: str, poses: list | None = None, clavicle: float = 0.3, close: dict | None = None,
        close_ups: bool = True) -> dict:
    """poses: standard names and / or {name: [[bone, [axis], degrees] | [bone, "aim", [direction]], ...]}. A skeleton given as bones has its
    own standard poses; `skipped`: what was not run on it, and why"""
    d = work(name); of = made.begin(d, "rom", "rig")
    job = {"dir": str(d), "clavicle": clavicle, "close_ups": close_ups}
    if poses:
        job["poses"] = poses
    if close:
        job["close"] = close
    for f in list(d.glob("close_*.png")) + list(d.glob("close_*.jpg")) + list(d.glob("lids_*.png")):
        f.unlink()
    blender("posecheck", job, GB["posecheck"], timeout=5400)
    out = json.loads((d / "rom.json").read_text()); joints = json.loads((d / "rig.json").read_text())["joints"]; S = joints.get("skeleton")
    if json.loads((d / "rig.json").read_text()).get("early"):
        out["early_rig"] = "the pressed cage (no bake): the attachment test; re-rig after retopo_assemble"
    sheets.rom_sheet(d, list(out["poses"]), ("side", "3q") if S else ("front", "3q"))
    sheets.close_sheet(d, list(animal.close(S, 1.0)) if S else None)
    if out.get("lids"):
        sheets.lid_sheet(d)
    lines = [f"{k} {v}" for k, v in out["poses"].items()]
    if out.get("lod1"):
        lines.append(f"LOD1 faces {out['lod1'].get('faces')} groups {out['lod1'].get('groups')}")
    for part, n in (out.get("skin") or {}).items():
        if n["over_4"]:
            lines.append(f"{part}: {n['over_4']} vertices with more than four bones (up to {n['max_bones']}): the shipped file "
                         "moves differently from this check; run retopo_armature again")
    for part, key in (("body", "turned_over"), ("LOD1", "lod1_turned_over")):
        over = {k: v[key] for k, v in out["poses"].items() if v.get(key)}
        if not over:
            continue
        lines.append(f"TURNED OVER, {part} (triangles inside out): {over}: the weights could not clear it; look there, then at the cage's loops "
                     "or a joint's place")
    lines += extra.lid_lines(out.get("lids") or {})
    if S:
        out["skipped"] = [animal.PEOPLE, *animal.poses(S)[1]]; lines += [f"NOT RUN: {s}" for s in out["skipped"]]
        (d / "rom.json").write_text(json.dumps(out, indent=1))
    (d / "rom_final.txt").write_text("\n".join(lines) + "\n")
    made.done(d, "rom", of)
    if poses_.gate(joints) <= set(out["poses"]):     # the cage gate opens
        made.attached(d)
    return out


def shipped_rig(d: Path):
    """refuse an EARLY rig (the pressed cage, rigged for the attachment test) or a rig of the raw bake where the finished
    character is needed: re-rig after retopo_assemble"""
    made.require(d, "rig")
    steps = made.read(d)["steps"]; of = steps["rig"]["of"]
    if "final" not in (steps["painted"]["of"] if "painted" in of else of):
        raise ValueError("the rig is of the pressed cage or the raw bake, not the finished character: run retopo_armature again after "
                         "retopo_assemble (same joints), then retopo_rom")


def lod(name: str) -> dict:
    d = work(name); shipped_rig(d); of = made.begin(d, "lod", "rig")
    R = json.loads((d / "rig.json").read_text())
    if not R["lods"]:
        raise ValueError("this rig has no LOD1: " + ("the mesh given to retopo_armature holds no object named lod1" if "painted" in made.read(d)["steps"]["rig"]["of"] else
                         "retopo_press makes one with after=1 or more; then bake, fill, assemble and rig again"))
    blender("posecheck", {"dir": str(d), "mode": "lod"}, GB["posecheck"])
    if "skeleton" in R["joints"]:
        unturned.rewrite(d / "lod1_rigged.glb", R["joints"]["skeleton"]["bones"], R["faces"] == "-z")
    made.done(d, "lod", of)
    return json.loads((d / "lod1.json").read_text())


def check_low(name: str) -> dict:
    """the pressed mesh's numbers again: folds (and where), volume, faces"""
    d = work(name); made.require(d, "low")
    m = Mesh.load(d / "low.ply")
    out = json.loads((d / "press.json").read_text())
    out.update({"low_volume": round(m.signed_volume(), 5), "low_open_edges": m.edges_open()})
    return out
