"""Inside Blender: an orthographic camera's depth range fitted to what is drawn (EEVEE's sun shadows depend on it).

EEVEE spreads a sun's shadow maps over an orthographic camera's WHOLE clip range, so their texels grow with it. At 0.01-1000 m
a person's cast shadows were gone (the raised arm's on the shoulder, the nose's on the cheek) and scraps of them stood
as hard dark triangles where the mesh turns from the light: read as a fault of Garrett's shoulders (2026-12-29). At a few metres
the same mesh and light give Cycles' shadow. A perspective camera's maps go by distance: its range does no harm."""
from __future__ import annotations

import bpy
from mathutils import Vector

MARGIN = 0.05       # m past the drawn things' boxes at both ends, and this share of their depth
MARGIN_SHARE = 0.1
_was = {}           # camera: (the caller's clip range, the fitted one)


def _boxes(scene):
    """(box, world matrix) of everything drawn: the objects as they stand, and as evaluated (posed, instanced, generated)."""
    for ob in scene.objects:
        if not ob.hide_render and ob.type not in ("LIGHT", "CAMERA", "EMPTY", "ARMATURE", "SPEAKER", "LIGHT_PROBE"):
            yield ob.bound_box, ob.matrix_world
    for it in bpy.context.evaluated_depsgraph_get().object_instances:
        ob = it.object
        if not ob.original.hide_render and ob.type not in ("LIGHT", "CAMERA", "EMPTY", "ARMATURE", "SPEAKER", "LIGHT_PROBE"):
            yield ob.bound_box, it.matrix_world.copy()


def fit(scene, cam) -> None:
    """Fit cam's clip range to the scene, in place; a perspective camera gets back the range it had before an
    orthographic view of the same camera was fitted. Call it when the camera, the pose and what is hidden are set, just
    before the render."""
    d = cam.data
    now, was = (d.clip_start, d.clip_end), _was.get(d.name)
    # the caller's range: each end as it stands, unless a fit set it
    own = tuple(o if n == f else n for n, o, f in zip(now, *was)) if was else now
    if d.type != "ORTHO":
        d.clip_start, d.clip_end = own
        return
    bpy.context.view_layer.update()
    at, way = cam.matrix_world.translation, -(cam.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
    z = [(m @ Vector(c) - at) @ way for box, m in _boxes(scene) for c in box]
    if not z:
        return
    lo, hi = min(z), max(z)
    m = MARGIN + MARGIN_SHARE * (hi - lo)
    d.clip_start = max(lo - m, 0.001)
    d.clip_end = max(hi + m, d.clip_start + 0.01)
    _was[d.name] = own, (d.clip_start, d.clip_end)
