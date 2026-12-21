"""Artist retopo: REPOSE the sculpt's arms into an A-pose before the cage (retopo_repose), and the turn helpers the
cage code gets in scope (`repose`).

Why: a concept sculpt is posed for a picture: its arms hang down, pressed or fused to the torso, with no armpit. A
character bound that way tears in the armpit the first time it lifts an arm past ~120 deg (Max, 2026-12-21: five
rounds of shoulder loops, pivots and weights on an arms-down bind all left arms_up crushed below and stretched above).
Rigged characters bind in an A-pose for this reason: from 65 deg out, arms-up is +85 deg and arms-down -65 deg, each
well inside what one joint's skin can take. So the sculpt is turned first, then the cage is designed on it:
  1. each arm turns out `theta` (default 65) about `pivot` (the LEFT shoulder's pivot; the right one is mirrored),
     rigidly, everything outside the cut band: |x| past gap[1], above `floor` (the legs and hips stay), below top[1];
  2. every face in the band (|x| between gap[0] and gap[1], or z between top[1] and top[0]), and every face joining a
     turned vertex to a still one, is deleted: arm and torso
     come apart where the sculpt had fused them, each hole filled and relaxed;
  3. the torso's sides from floor + 0.05 up to top[0] are pulled onto one smooth mirrored surface fitted to the
     torso itself (a cos series round the body times a quintic up it, fitted robustly so lumps and the old join don't
     count); the filled patches go onto it whole. Front and back keep their sculpted detail.
The arm's inner side and the armhole are then DESIGNED in the cage (Cage.limb_root), never pressed from the cut.
Writes high.ply (reposed), keeps high_rest.ply (the sculpt as it came: a rerun starts from it), repose.json (the
turn: the rig keeps it as its bind so retopo_rom's arms_down turns the arms back to the concept's pose)."""
from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np

GB = 4.0
THETA = 65.0


def sha(f: Path) -> str:
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()


def place(src: Path, dst: Path):
    """src copied to dst whole or not at all"""
    tmp = dst.with_name(dst.name + ".part"); shutil.copy(src, tmp); tmp.replace(dst)


def is_turned(d: Path) -> bool:
    """high.ply is a mesh a repose made (its record lists every one by content), not a sculpt put there since"""
    f = d / "repose.json"
    if not f.exists():
        return False
    made = json.loads(f.read_text()).get("turned")          # None: a record from before contents were noted
    return made is None or sha(d / "high.ply") in made


def unturned(d: Path) -> Path:
    """the sculpt as it came or as cleaned, whatever call stopped halfway"""
    return d / ("high_rest.ply" if is_turned(d) else "high.ply")


def _turn(p, sd, piv, theta_deg, inverse=False):
    """a point on the sd arm: the rest sculpt's frame -> the reposed one (inverse: back)"""
    px, pz = piv[0] * sd, piv[2]; t = (-1 if inverse else 1) * sd * math.radians(theta_deg)
    co, si = math.cos(t), math.sin(t); rx, rz = p[0] - px, p[2] - pz
    return np.array([px + rx * co - rz * si, p[1], pz + rx * si + rz * co])


def scope(d: Path):
    """the cage code's `repose`: None before retopo_repose; else theta, pivot (left), turn(p, sd) / unturn(p, sd)
    (a rest-frame point on the sd arm to the reposed frame and back: design an arm where the concept drew it, then
    turn it) and arm_axes(sd) (the turned arm's out, forward and along-the-arm-up unit vectors)"""
    f = Path(d) / "repose.json"
    if not f.exists():
        return None
    R = json.loads(f.read_text())
    if R.get("turned") and sha(Path(d) / "high.ply") != R["turned"][-1]:
        raise ValueError("high.ply is not the mesh repose.json describes (a call stopped halfway): call retopo_repose again")
    th, piv = R["theta"], R["pivot"]

    def arm_axes(sd):
        t = math.radians(th)                  # out: the shoulder's top / outer side; fwd: -y (the face); up the arm
        return (np.array([sd * math.cos(t), 0.0, math.sin(t)]), np.array([0.0, -1.0, 0.0]),
                np.array([-sd * math.sin(t), 0.0, math.cos(t)]))
    return SimpleNamespace(theta=th, pivot=tuple(piv), record=R, arm_axes=arm_axes,
                           turn=lambda p, sd: _turn(p, sd, piv, th), unturn=lambda p, sd: _turn(p, sd, piv, th, True))


def repose(name: str, pivot, gap, floor: float, theta: float = THETA, top=None, armpit: float | None = None,
           reach: float = 0.05) -> dict:
    """pivot [x, y, z] the LEFT shoulder pivot (x > 0: on the arm's axis where it leaves the torso); gap [x_in, x_out]
    the cut band: x_in = the torso's own half width under the arm, x_out a couple of cm out, where the arm alone
    starts; floor: nothing below it moves (the hips and legs); top [z_still, z_turned]: the shoulder top's band, nothing
    above z_still moves (the neck, the head), the arm turns whole below z_turned (default pivot z + 0.09 / + 0.04).
    Only
    the skin connected to the shoulder pivot turns (a hanging ear or a knee past gap[0] stays).
    armpit: below this height arm and torso are apart (the slices show two regions): there the arm is told by its own
    skin (its regions that never come near the middle), whatever its x, and nothing is cut, so a round belly wider than
    gap[0] under a hanging arm keeps its skin (Puddles); refused when no such region exists (still fused: lower it). reach: how far from the
    cut the torso's skin is rebuilt on the fit (full within reach / 3).
    Refused after retopo_primitives (repose first: props are cut from the reposed sculpt)."""
    from .artretopo_run import folder, need
    from .artretopo_steps import blender
    d = folder(name); need(d, "high.ply")
    if (d / "props.json").exists():
        raise ValueError("repose before retopo_primitives: the props are cut from the reposed sculpt (delete props.json "
                         "and high_body.ply, repose, then cut them again)")
    pivot = [float(v) for v in pivot]; gap = [float(v) for v in gap]
    if pivot[0] <= 0 or not 0 < gap[0] < gap[1]:
        raise ValueError("pivot is the LEFT shoulder (x > 0); gap = [x_in, x_out] with 0 < x_in < x_out")
    if not 0 < theta <= 90:
        raise ValueError("theta: degrees out from hanging, 0 < theta <= 90 (65 is the A-pose bind)")
    top = [float(v) for v in (top or (pivot[2] + 0.09, pivot[2] + 0.04))]
    if armpit is not None and not floor < float(armpit) < top[1]:
        raise ValueError("armpit: a height between floor and top[1] (where the arm comes free of the torso)")
    if not 0.005 <= reach <= 0.2:
        raise ValueError("reach: metres from the cut, 0.005-0.2")
    if not (top[0] > top[1] > floor):
        raise ValueError("top = [z_still, z_turned] with z_still > z_turned > floor")
    again = is_turned(d)
    if not again:                             # high.ply is the sculpt as it came or as cleaned: any high_rest.ply is older
        place(d / "high.ply", d / "high_rest.ply")
    job = {"dir": str(d), "src": "high_rest.ply", "dst": "high_reposed.ply", "theta": theta, "pivot": pivot, "gap": gap,
           "top": top, "floor": float(floor), "armpit": None if armpit is None else float(armpit), "reach": float(reach)}
    blender("repose", job, GB)
    rep = json.loads((d / "repose_report.json").read_text())
    rec = {**{k: job[k] for k in ("theta", "pivot", "gap", "top", "floor", "armpit", "reach")}, **rep}
    for f in ("cage.ply", "low.ply"):         # a cage or press of the old pose no longer fits: say so, keep the files
        if (d / f).exists():
            rec.setdefault("stale", []).append(f)
    for f in ("cage_passed.json", "rom.json", "attach_tested.json"):               # the attachment gate counts cages of THIS pose
        (d / f).unlink(missing_ok=True)
    warn = []
    if rep["parts"] != 3:
        warn.append(f"{rep['parts']} parts, expected 3 (the torso and two arms): an arm still joined to the torso "
                    "(gap / top too narrow, armpit too high) or a hand left behind below floor; look, then call again")
    if rep.get("pulled_vertices"):
        warn.append(f"{rep['pulled_vertices']} vertices of skin that hangs beside the cut but is not the torso's side (an "
                    f"ear, a strap) were pulled up to {rep['pulled_max_mm']} mm onto the torso's fit: a smaller reach "
                    "leaves them alone; look at them close up")
    if warn:
        rec["warning"] = "; ".join(warn)
    # the record first (it lists every mesh turned from this high_rest.ply), then the mesh: whatever stops in between,
    # high.ply's content says whether it is the sculpt or a turned one
    old = json.loads((d / "repose.json").read_text()).get("turned") or [sha(d / "high.ply")] if again else []
    rec["turned"] = old + [sha(d / "high_reposed.ply")]
    tmp = d / "repose.json.part"; tmp.write_text(json.dumps(rec, indent=1)); tmp.replace(d / "repose.json")
    (d / "high_reposed.ply").replace(d / "high.ply")
    return rec
