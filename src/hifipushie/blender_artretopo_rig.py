"""Artist retopo, step 4 (Blender): rig (Mixamo names), weight, LOD1 weights, export (the ROM is its own step:
blender_artretopo_posecheck.py loads rigged.blend).
    blender -b --factory-startup --python blender_artretopo_rig.py -- job.json
job: dir, joints ({name: [x, y, z]}, the LEFT side (+x) for paired joints; see JOINTS; "fingers": {name: [4 points
from the knuckle to the tip]} adds Left/RightHand<name>1..3 chains: a hand's fingers, a wing tip's feathers),
helpers (joints that get a half-angle bend helper: default Arm, ForeArm = shoulder, elbow; Leg (knee) only on request:
it made short legs rubbery), source (final.glb, low_uv.glb or low.ply: artretopo_steps.rig_source), bind (the
repose: {theta, pivot}, kept in rig.json for the arms_down pose), clavicle (the share of an arm's lift past
60 deg the clavicle takes: 0.3), helper_smooth, jaw_smooth, (nothing else).
"extra" in the joints (artretopo_extra.resolve): a tail's, the ears' and the lids' bones.
"skeleton" in the joints (artretopo_skeleton.resolve): the bones as they were given, any names and any number of legs, instead of all the
above: no prefix, no helpers, and of the passes only those of blender_artretopo_animal.py. With it: rides ([{at, bone}] of loose
pieces), turned (the source faces -z), tangents (write them into rigged.glb).
Reads the source (low.ply = the EARLY rig on the pressed cage: no UVs, its separately pressed parts part_<name>_low.ply
and lod1.ply beside it), low.ply + low_groups.json (the jaw), props.json (which bone holds each prop).
Writes rigged.glb, rigged.blend, rig.json (bones, helpers, joints, object names, weighting numbers).

Weighting: import with merge_vertices=True, then on a copy welded along the UV seams (blender_artretopo_skin.py): Blender
bone heat, then the passes in blender_artretopo_weights.py (helpers, jaw, fingers, head_only, shoulder midline, neck
ramp, empty, normalise), then the shares fitted over all the test poses together (artretopo_posefit.py: no triangle turned over, edges
keep their length, folds round), at most four bones a vertex, body and LOD1. No global smoothing and no limb fade: both made the ROM worse.
Props parent rigidly to a bone: eyes to Head, a prop held in the teeth to Jaw (props.json "bone")."""
import json
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_artretopo_animal as ANIMAL  # noqa: E402
import blender_artretopo_common as C  # noqa: E402
import blender_artretopo_skin as SKIN  # noqa: E402
import blender_artretopo_lodweights as LODW  # noqa: E402
import blender_artretopo_weights as W  # noqa: E402

J = C.job(); D = J["dir"]; JT = J["joints"]; GIVEN = JT.get("skeleton"); PFX = "" if GIVEN else "mixamorig:"
sc = C.reset()
SRC = f"{D}/{J.get('source') or ('final.glb' if os.path.exists(f'{D}/final.glb') else 'low_uv.glb')}"
if SRC.endswith(".ply"):                      # the early rig: the pressed cage, its parts and LOD1, no bake
    for f in [SRC] + [f"{D}/{p}" for p in J.get("parts", [])] + ([f"{D}/lod1.ply"] if os.path.exists(f"{D}/lod1.ply") else []):
        bpy.ops.wm.ply_import(filepath=f)
        bpy.context.selected_objects[0].name = os.path.basename(f)[:-4]
else:
    bpy.ops.import_scene.gltf(filepath=SRC, merge_vertices=True)
meshes = [o for o in sc.objects if o.type == "MESH"]
if J["source"] == "painted.glb":              # a file from elsewhere: nodes of its own, perhaps facing the other way
    ANIMAL.straight(meshes, J.get("turned"))
body = max(meshes, key=lambda o: len(o.data.vertices)); body.name = "body"
LODS = [o for o in meshes if o.name.startswith("lod")]
props = [o for o in meshes if o is not body and o not in LODS]
PJ = json.load(open(f"{D}/props.json")) if os.path.exists(f"{D}/props.json") else {"eyes": [], "props": []}
HOLD = {it.get("name", f"prop_{k}"): it.get("bone", "Head") for k, it in enumerate(PJ["props"])}
HOLD.update({cp["name"]: cp.get("bone", "Head") for cp in PJ.get("cut_parts", [])})     # parts ride a bone by name

# a given skeleton takes no bone for granted: only what was asked for by name ("asked" is not in an older record: Head was its default)
ASKED = {it.get("name", f"prop_{k}"): it.get("bone") for k, it in enumerate(PJ["props"])}
ASKED.update({cp["name"]: cp.get("bone") for cp in PJ.get("cut_parts", []) if cp.get("asked", cp.get("bone") != "Head")}); PLACED = []

# ---- skeleton: (bone, parent, head joint, tail joint)
BONES = [("Hips", None, "hips", "spine"), ("Spine", "Hips", "spine", "spine1"), ("Spine1", "Spine", "spine1", "spine2"),
         ("Spine2", "Spine1", "spine2", "neck"), ("Neck", "Spine2", "neck", "head"), ("Head", "Neck", "head", "head_top"),
         ("HeadTop_End", "Head", "head_top", "head_top+")]
for side, sg in (("Left", 1), ("Right", -1)):
    S = lambda n, sg=sg: f"{n}.{sg}"
    BONES += [(f"{side}Shoulder", "Spine2", S("clavicle"), S("shoulder")), (f"{side}Arm", f"{side}Shoulder", S("shoulder"), S("elbow")),
              (f"{side}ForeArm", f"{side}Arm", S("elbow"), S("wrist")), (f"{side}Hand", f"{side}ForeArm", S("wrist"), S("hand_end")),
              (f"{side}UpLeg", "Hips", S("hip"), S("knee")), (f"{side}Leg", f"{side}UpLeg", S("knee"), S("ankle")),
              (f"{side}Foot", f"{side}Leg", S("ankle"), S("toe")), (f"{side}ToeBase", f"{side}Foot", S("toe"), S("toe_end"))]
if "jaw" in JT:
    BONES.append(("Jaw", "Head", "jaw", "jaw_tip"))      # an extra leaf bone after the Mixamo set
for fname, pts in (JT.get("fingers") or {}).items():    # Mixamo finger chains (a hand's fingers; feathers at a wing tip)
    for side, sg in (("Left", 1), ("Right", -1)):
        prev = f"{side}Hand"
        for k in range(3):
            JT[f"f_{fname}_{k}"], JT[f"f_{fname}_{k + 1}"] = pts[k], pts[k + 1]
            bn = f"{side}Hand{fname}{k + 1}"; BONES.append((bn, prev, f"f_{fname}_{k}.{sg}", f"f_{fname}_{k + 1}.{sg}")); prev = bn
if GIVEN:
    BONES = ANIMAL.bones(JT)
for e in JT.get("extra", []):                            # a tail, ears, lids (artretopo_extra.resolve)
    at = f"at_{e['bone']}"; JT[at], JT[at + "_end"] = e["head"], e["tail"]; BONES.append((e["bone"], e["parent"], at, at + "_end"))


def jp(name):
    if name.endswith("+"):
        return jp(name[:-1]) + Vector((0, 0, 0.05))
    if "." in name:
        n, sg = name.split("."); p = Vector(JT[n]); return Vector((p.x * int(sg), p.y, p.z))
    return Vector(JT[name])


arm_d = bpy.data.armatures.new("rig"); rig = bpy.data.objects.new("rig", arm_d); sc.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig; bpy.ops.object.mode_set(mode="EDIT")
for n, par, h, t in BONES:
    b = arm_d.edit_bones.new(PFX + n); b.head, b.tail = jp(h), jp(t)
    if par:
        b.parent = arm_d.edit_bones[PFX + par]; b.use_connect = (b.parent.tail - b.head).length < 1e-4
for b in arm_d.edit_bones:          # rolls: z forward (-y), so bending forward is about local x for every limb
    b.align_roll(Vector((0, -1, 0)))
if GIVEN:
    ANIMAL.edit(arm_d, JT)
LIDS = [e for e in JT.get("extra", []) if "x" in e]
for e in LIDS:                      # a lid's own x is its hinge
    b = arm_d.edit_bones[PFX + e["bone"]]; b.use_connect = False; b.align_roll(Vector(e["x"]).cross(b.tail - b.head))
    b.use_deform = False            # bone heat cannot tell a lid from the brow
bpy.ops.object.mode_set(mode="OBJECT")

# ---- 2. bone heat, on a copy with no seams: every pass below sees one unbroken skin
skin, place = SKIN.welded(body)
C.select_only(skin, rig, active=rig)
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
for e in LIDS:
    arm_d.bones[PFX + e["bone"]].use_deform = True

# ---- 3-8: helpers, jaw, fingers, head_only, shoulder midline, neck ramp, empty, normalise (blender_artretopo_weights)
J["joints"] = JT
if GIVEN:
    G = json.load(open(f"{D}/low_groups.json")) if os.path.exists(f"{D}/low_groups.json") else {}; HELP = {}
    STILL, winfo = ANIMAL.weights(J, D, skin, G, W.low_lookup(D, skin) if G else None)
else:
    STILL = []; HELP, winfo = W.run(J, D, skin, rig, BONES, PFX)
winfo["skin"] = {"seam_doubles": len(place) - len(skin.data.vertices), **SKIN.fitted(skin, rig, J, BONES, HELP, PFX, still=STILL)}
SKIN.take_from(body, skin, place); bpy.data.objects.remove(skin)
VG = body.vertex_groups
mw = body.matrix_world.copy(); body.parent = rig; body.matrix_world = mw
body.modifiers.new("arm", "ARMATURE").object = rig
for o in props:
    base = o.name.split(".")[0]
    key = base[5:-4] if base.startswith("part_") and base.endswith("_low") else base    # the early rig's part_<name>_low
    bone = HOLD.get(key, HOLD.get(base, "Head"))            # (the eyeballs, eye_0 and eye_1, are not in HOLD: Head)
    if bone == "Jaw" and "jaw" not in JT and not GIVEN:
        bone = "Head"
    if GIVEN:
        bone, told = ANIMAL.prop_bone(o, ASKED.get(key, ASKED.get(base)), body, arm_d); PLACED += [told] if told else []
    if PFX + bone not in arm_d.bones:
        raise SystemExit(f"{o.name} rides {bone!r}, which this rig does not have: {[b.name[len(PFX):] for b in arm_d.bones]}")
    mw = o.matrix_world.copy(); o.parent = rig; o.parent_type = "BONE"; o.parent_bone = PFX + bone
    bpy.context.view_layer.update(); o.matrix_world = mw
info = {"source": os.path.basename(SRC), "bones": len(arm_d.bones), **winfo,
        "props": {o.name: o.parent_bone for o in props}, "groups": len(VG), **({"props_placed": PLACED} if PLACED else {})}
print("RIG", json.dumps(info))

# ---- LOD1 weights (nearest face, interpolated; same skeleton), save, export
for lo in LODS:
    LODW.from_body(lo, body, D, PFX + "Jaw" if not GIVEN else GIVEN["parts"]["jaw"] or "")
    W.fill_empty(lo); STILL = ANIMAL.ride(lo)[0] if GIVEN else []; W.normalise(lo); counts = SKIN.fitted(lo, rig, J, BONES, HELP, PFX, own=True, still=STILL)
    am = lo.modifiers.new("arm", "ARMATURE"); am.object = rig; lo.parent = rig
    info["lod1"] = {"faces": len(lo.data.polygons), "groups": len(lo.vertex_groups), **counts}
json.dump({"bones": BONES, "helpers": HELP, "joints": JT, "prefix": PFX, "body": body.name, "rig": rig.name,
           "bind": J.get("bind"), "faces": "-z" if J.get("turned") else "+z", "tangents": bool(J.get("tangents")), "early": SRC.endswith(".ply"),
           "lods": [o.name for o in LODS], "props": [o.name for o in props], "info": info},
          open(f"{D}/rig.json", "w"), indent=1)
C.select_only(body, rig, *LODS, *props, active=rig)
bpy.ops.export_scene.gltf(filepath=f"{D}/rigged.glb", use_selection=True, export_format="GLB", export_tangents=bool(J.get("tangents")))
bpy.ops.wm.save_as_mainfile(filepath=f"{D}/rigged.blend")
print("RIGGED")
