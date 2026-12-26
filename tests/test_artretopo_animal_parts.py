"""Artist retopo, a given skeleton, inside Blender: what a separate piece rides, and a body whose node mirrors it (blender_artretopo_animal's
prop_bone and straight), each by itself on made-up shapes, in one Blender run."""
import json
import subprocess
from pathlib import Path

import pytest

from hifipushie import render, resources

SCRIPT = """
import json, sys
sys.path.insert(0, %r)
import bpy, numpy as np
from mathutils import Matrix, Vector
import blender_artretopo_animal as A
out = {}
bpy.ops.wm.read_factory_settings(use_empty=True)

def ball(name, at, r=0.1):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=at, segments=24, ring_count=16); o = bpy.context.object; o.name = name; return o

def volume(o):
    o.data.calc_loop_triangles(); P = [v.co for v in o.data.vertices]
    return sum(P[t.vertices[0]].dot(P[t.vertices[1]].cross(P[t.vertices[2]])) for t in o.data.loop_triangles) / 6

# a skin of two balls, each held by a bone of its own; the other pieces are nodes
for head in ("skull", "Head"):
    body = ball("body", (0, -1, 1)); foot = ball("foot", (0.2, 0, 0)); n = len(body.data.vertices)
    bpy.ops.object.select_all(action="DESELECT"); body.select_set(True); foot.select_set(True); bpy.context.view_layer.objects.active = body; bpy.ops.object.join()
    side = [(body.matrix_world @ v.co).z > 0.5 for v in body.data.vertices]
    for g, want in ((head, True), ("fore.L_03", False)):
        body.vertex_groups.new(name=g).add([i for i, s in enumerate(side) if s == want], 1.0, "REPLACE")
    arm = bpy.data.armatures.new("a"); rig = bpy.data.objects.new("a", arm); bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig; bpy.ops.object.mode_set(mode="EDIT")
    for g, at in ((head, (0, -1, 1)), ("fore.L_03", (0.2, 0, 0))):
        e = arm.edit_bones.new(g); e.head = at; e.tail = Vector(at) + Vector((0, 0, 0.1))
    bpy.ops.object.mode_set(mode="OBJECT")
    hoof, horn = ball("hoof", (0.2, 0, -0.12), 0.04), ball("horn", (0, -1, 1.12), 0.04)
    out[head] = {"hoof": A.prop_bone(hoof, None, body, arm), "horn": A.prop_bone(horn, None, body, arm), "asked": A.prop_bone(hoof, head, body, arm),
                 "jaw": A.prop_bone(horn, "Jaw", body, arm)}
    for o in (hoof, horn, body, rig):
        bpy.data.objects.remove(o)

# the same half ball as it is, under a mirroring node, and with normals of its own
for name, scale, own in (("plain", 1, False), ("mirrored", -1, False), ("mirrored_own", -1, True)):
    o = ball(name, (0, 0, 0), 0.5)
    for v in o.data.vertices:
        v.co.x += 0.3 * v.co.y                              # (no longer its own mirror image)
    if own:
        o.data.normals_split_custom_set([Vector(o.data.vertices[l.vertex_index].co).normalized() for l in o.data.loops])
    o.shape_key_add(name="Basis"); k = o.shape_key_add(name="up")
    for q in k.data:
        q.co.x += 0.25
    o.matrix_world = Matrix.Diagonal((scale, 1, 1, 1)); at = [scale * v.co.x for v in o.data.vertices]
    A.straight([o], False); d = o.data; N = d.corner_normals
    out[name] = {"volume": volume(o), "moved": max(abs(a - v.co.x) for a, v in zip(at, d.vertices)), "key": d.shape_keys.key_blocks["up"].data[5].co.x - d.vertices[5].co.x,
                 "outward": min(N[l.index].vector.dot(d.vertices[l.vertex_index].co.normalized()) for l in d.loops)}
print("OUT" + json.dumps(out))
"""


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    f = tmp_path_factory.mktemp("parts") / "s.py"; f.write_text(SCRIPT % str(Path(render.__file__).parent))
    with resources.heavy("artretopo animal parts", gb=1.0):
        r = subprocess.run([render.BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(f)], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    return json.loads(next(l for l in r.stdout.splitlines() if l.startswith("OUT"))[3:])


@pytest.mark.slow
@pytest.mark.parametrize("head", ["skull", "Head"])
def test_a_separate_piece_rides_the_bone_nearest_unless_one_is_asked_for(out, head):
    o = out[head]; assert o["hoof"][0] == "fore.L_03" and "hoof" in o["hoof"][1] and "fore.L_03" in o["hoof"][1] and o["horn"][0] == head
    assert o["asked"] == [head, None] and o["jaw"][0] == head and "'Jaw'" in o["jaw"][1]


@pytest.mark.slow
@pytest.mark.parametrize("name", ["mirrored", "mirrored_own"])
def test_a_mirroring_node_does_not_turn_the_body_inside_out(out, name):
    o = out[name]; assert out["plain"]["volume"] > 0.4 and o["volume"] == pytest.approx(out["plain"]["volume"], rel=1e-4)
    assert o["moved"] < 1e-6 and o["key"] == pytest.approx(-0.25, abs=1e-5) and out["plain"]["key"] == pytest.approx(0.25, abs=1e-5) and o["outward"] > (0.999 if name.endswith("own") else 0.9)
