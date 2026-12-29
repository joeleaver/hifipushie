"""The engine-agnostic rig notes beside an exported GLB: <asset>_rig.json (machine-readable: every driven joint and
pose corrective with its driver) and <asset>_rig.md (the same for a person, with one line per engine for wiring it).
What travels in the file (skeleton, weights, morph targets) works in any engine as is; these are the drivers glTF can't
carry (twist and bend helpers, pose correctives). Written by asset.export next to the shading notes."""
from __future__ import annotations

import json
from pathlib import Path

ENGINES = {
    "unreal": "Import the GLB / FBX as a Skeletal Mesh. Twist and bend helpers: a Control Rig (or AnimBP) after the "
              "animation: twist = 'Get Transform' of the driver, swing-twist about the segment axis, 'Set Rotation' x "
              "share; bend = 'Copy Bone' at weight 0.5. Pose correctives: a Pose Driver node per joint (Swing, driven "
              "curves named as the targets) or the Control Rig writing the curves from the formula below.",
    "unity": "Humanoid or Generic avatar from the GLB (glTFast / UniGLTF). Twist: Twist Correction constraint (Animation "
             "Rigging) per twist bone at its share; bend: Multi-Rotation Constraint at 0.5 on the helper. Pose "
             "correctives: a LateUpdate script setting SkinnedMeshRenderer.SetBlendShapeWeight(index of the target, "
             "100 x weight) from the joint's localRotation.",
    "godot": "Import the GLB (Skeleton3D + MeshInstance3D). Twist / bend: a script (or SkeletonModifier3D) after the "
             "AnimationPlayer setting set_bone_pose_rotation of each helper from its driver's pose. Pose correctives: "
             "MeshInstance3D.set_blend_shape_value(find_blend_shape_by_name(target), weight) in the same script.",
}


KNOWN_GAPS = [  # what the weights + correctives don't fix (2026-12-28, bare Tess and Garrett, docs/state/body_rig.md)
    "A person's deep bends (knee and elbow past 120 deg, hips at 90): the skin inside the fold presses flat but a few faces still "
    "cross there, with a small pinch where the fold ends.",
    "A person's raised arm needs the collar bone's rise with it (the step above). Without that step, a clip that lifts the Arm "
    "joint alone does not read as a real body overhead.",
    "A person's arm raised forward (not to the side) has no corrective of its own: it is bent by its weights alone.",
]


def write(info: dict, out_dir: Path, aname: str) -> tuple[Path, Path] | None:
    rig = info.get("rig")
    if not rig:
        return None
    data = {"asset": aname, "bones": len(rig.get("bones", [])), "base_bones": rig.get("base_bones"),
            "rest": rig.get("rest"), "twist": rig.get("twist", []), "twist_recipe": rig.get("twist_recipe"),
            "bend": rig.get("bend", []), "bend_recipe": rig.get("bend_recipe"),
            "correctives": rig.get("correctives", []), "corrective_recipe": rig.get("corrective_recipe"),
            "collar": rig.get("collar"), "head": rig.get("head"), "engines": ENGINES, "known_gaps": KNOWN_GAPS,
            "face_shapes": {k: v for k, v in (info.get("face_shapes") or {}).items()
                            if k in ("rest", "rest_how", "correctives")},
            "axes": "Blender axes (Z up, the character faces -Y); glTF axes = (x, z, -y)"}
    jp = out_dir / f"{aname}_rig.json"
    jp.write_text(json.dumps(data, indent=1))
    L = [f"# {aname}: rig notes", "", f"{data['bones']} joints ({data['base_bones']} Mixamo-named base joints, then "
         "twist and bend helpers). The skeleton, skin weights and morph targets are in the GLB and work in any engine; "
         "the drivers below are what glTF can't carry. Without them the character still deforms, a little worse at "
         "rolled forearms, bent elbows / knees and raised arms.", "", f"Axes: {data['axes']}.", ""]
    if data["collar"]:
        L += ["## Collar bone under a raised arm (run first)", "", data["collar"]["step"], "",
              "| arm's elevation (deg) | collar bone's rise (deg) |", "|---|---|"]
        L += [f"| {a:g} | {b:g} |" for a, b in data["collar"]["elevation_deg_to_collar_rise_deg"]] + [""]
    if data["twist"]:
        L += ["## Twist joints", "", str(data["twist_recipe"].get("what") if isinstance(data["twist_recipe"], dict)
                                         else data["twist_recipe"]), "", "| joint | driver | share |", "|---|---|---|"]
        L += [f"| {t.get('bone')} | {t.get('driver')} | {t.get('share')} |" for t in data["twist"]] + [""]
    if data["bend"]:
        L += ["## Bend helpers", "", str(data["bend_recipe"]), "", "| helper | parent | driver | share |",
              "|---|---|---|---|"]
        L += [f"| {b['bone']} | {b['parent']} | {b['driver']} | {b['share']} |" for b in data["bend"]] + [""]
    if data["correctives"]:
        L += ["## Pose correctives", "", str(data["corrective_recipe"]), "",
              "| target | joint | axis_rest (Blender) | from | key | to |", "|---|---|---|---|---|---|"]
        L += [f"| {c['target']} | {c['joint']} | {c['axis_rest']} | {c['from_deg']} | {c['key_deg']} | "
              f"{c['to_deg'] if c['to_deg'] is not None else '-'} |" for c in data["correctives"]] + [""]
    fs = data["face_shapes"]
    if fs:
        L += ["## Face shapes: rest expression", "", ("Rest: " + ", ".join(f"{k} {v:.2f}" for k, v in fs["rest"].items())
                                                      if fs.get("rest") else "Rest: the neutral (no face_shapes.rest)."),
              "", str(fs.get("rest_how", "")), ""]
        if fs.get("correctives"):
            L += ["Correctives, every frame: " + ", ".join(f"{c} = {f}" for c, f in fs["correctives"].items()), ""]
    L += ["## Known gaps", "", "What the weights and correctives don't fix yet (judged in game-like EEVEE renders):", ""]
    L += [f"- {g}" for g in KNOWN_GAPS] + [""]
    L += ["## Wiring per engine", ""] + [f"- {k.title()}: {v}" for k, v in ENGINES.items()] + [""]
    mp = out_dir / f"{aname}_rig.md"
    mp.write_text("\n".join(L))
    return jp, mp
