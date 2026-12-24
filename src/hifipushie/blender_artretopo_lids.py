"""Artist retopo, inside Blender: do the eyelids shut (blender_artretopo_posecheck.py, on a rig with lids)? Measured on the body
and the pieces that ride a lid, against the eyeball as a true sphere, centre c and radius R (its own mesh's, so a hinge that is
not at its centre shows; the joints' where the rig has no eyeball yet):
  seen     the share of the ball's surface that shows, from five directions round the way the eye looks, at rest, half shut,
           shut and wide open. A ball poking through the skin counts: it is seen.
  through  the part of that where the lid is there, but inside the ball: the ball pokes through it.
  sinks    how deep a lid's point goes into the ball where the ball then shows through; lifts: how far the lid rises off it.
  best     the lids turned on to twice the shut angle: the first turn at which the ball is covered, or the least left uncovered
           (what pokes through apart: no turn cures that).
artretopo_extra.lid_lines says what to do about it."""
import math
import re

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

import artretopo_extra as EXTRA
import blender_artretopo_common as C
import blender_artretopo_rom as ROM

EYEBALL = re.compile(r"eye_\d+(\.\d+)?")          # retopo_primitives' eyes
N = 1500                                    # points on the ball
DIRS = np.array([(math.cos(a) * r, math.sin(a) * r, z) for k in range(N) for z, a in [(1 - (2 * k + 1) / N, math.pi * (1 + 5 ** 0.5) * (k + 0.5))]
                 for r in [math.sqrt(1 - z * z)]])
POSES = {"rest": 0.0, "half": 0.5, "shut": 1.0, "wide": -1.0}


def _views(look):
    f = Vector(look); side = f.cross(Vector((0, 0, 1))).normalized()
    return [f] + [Matrix.Rotation(math.radians(a), 3, "Z") @ f for a in (-35, 35)] + [Matrix.Rotation(math.radians(a), 3, side) @ f for a in (-25, 25)]


def _world(o):
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get()); m = ev.to_mesh(); M = np.array(ev.matrix_world)
    co = np.array([v.co[:] for v in m.vertices]); ev.to_mesh_clear()
    return co @ M[:3, :3].T + M[:3, 3]


class Eye:
    """one eye: its ball, the faces round it, and what follows its lids"""
    def __init__(self, side, ball, joints, body, props, PFX):
        self.c, self.R = np.array(ball["c"]), ball["R"]; found = [b for o in props if EYEBALL.fullmatch(o.name) for b in [EXTRA.sphere_of(_world(o))] if b]
        self.c, self.R = min((b for b in found if np.linalg.norm(b[0] - self.c) < self.R), key=lambda b: np.linalg.norm(b[0] - self.c), default=(self.c, self.R))
        self.look = np.array(ball["look"]); self.up = EXTRA.above(ball["axis"]); self.views = _views(self.look)
        lids = [side + EXTRA.LIDS[k][0] for k in joints["lids"]["turn"]]; self.parts, held = [], dict.fromkeys(lids, 0)
        for o in [body, *props]:
            if EYEBALL.fullmatch(o.name):
                continue
            co = _world(o); near = np.linalg.norm(co - self.c, axis=1) < 3 * self.R; share = np.zeros(len(co))
            for b in lids:
                if o.parent_type == "BONE":
                    w = np.full(len(co), float(o.parent_bone == PFX + b))
                else:
                    g = o.vertex_groups.get(PFX + b); w = np.zeros(len(co))
                    for v in o.data.vertices if g else ():
                        w[v.index] = next((x.weight for x in v.groups if x.group == g.index), 0)
                held[b] += int((w > 0.5).sum()); share += w
            faces = [tuple(p.vertices) for p in o.data.polygons if near[list(p.vertices)].any()]
            if faces:
                self.parts.append((o, faces, self.outer(co, faces, share), share, np.linalg.norm(co - self.c, axis=1)))
        self.loose = [b for b, n in held.items() if not n]

    def outer(self, co, faces, share):
        """the lid's faces that look away from the ball: its lining and what is tucked into the ball are no lid to poke through"""
        out = []
        for q in faces:
            if min(share[list(q)]) > 0.5:
                P = co[list(q)]; n = np.cross(P[1] - P[0], P[2] - P[0]) + (np.cross(P[2] - P[0], P[3] - P[0]) if len(q) == 4 else 0); d = P.mean(0) - self.c
                if n @ d > 0.3 * np.linalg.norm(n) * np.linalg.norm(d):
                    out.append(q)
        return out

    def shows(self, trees, d):
        p = Vector(self.c + d * self.R); d = Vector(d)
        return any(d.dot(v) > 0.2 and all(t.ray_cast(p, v)[0] is None for t in trees) for v in self.views)

    def at(self):
        """the pose now: (which of the ball's points show, which of them through the lid, by how much, (depth, place, how many) of what sank, how far the lid rose)"""
        now = [(_world(o), f, g, s, r0) for o, f, g, s, r0 in self.parts]
        trees = [BVHTree.FromPolygons(co.tolist(), f) for co, f, *_ in now]
        seen = np.array([self.shows(trees, d) for d in DIRS]); deep, place, many, rise = 0.0, None, 0, 0.0
        lids = [BVHTree.FromPolygons(co.tolist(), g) for co, _, g, _, _ in now if g]
        c = Vector(self.c); through, poke = np.zeros(N, bool), 0.0
        for k in np.nonzero(seen)[0]:
            hit = [h for t in lids for h in [t.ray_cast(c, Vector(DIRS[k]), self.R)[3]] if h is not None and h > 0.7 * self.R]
            if hit:
                through[k] = True; poke = max(poke, self.R - max(hit))
        for co, _, _, s, r0 in now:
            r = np.linalg.norm(co - self.c, axis=1); lid = (s > 0.05) & (r0 > 0.995 * self.R) & (r0 < 1.35 * self.R)
            for i in np.nonzero(lid & (r < 0.998 * self.R))[0]:
                if self.shows(trees, (co[i] - self.c) / r[i]):
                    many += 1
                    if self.R - r[i] > deep:
                        deep, place = self.R - r[i], co[i].round(3).tolist()
            face = lid & (s > 0.5) & (r0 < 1.2 * self.R); rise = max(rise, float((r - r0)[face].max()) if face.any() else 0)
        return seen, through, poke, (deep, place, many), rise

    def where(self, seen, side):
        """the middle of what shows, in words: along the lid's hinge (the corners) and square to it (above, below)"""
        d = DIRS[seen].mean(0); out = np.array([1.0 if side == "Left" else -1.0, 0, 0]); out -= self.look * (out @ self.look); out -= self.up * (out @ self.up)
        if np.linalg.norm(out) < 0.3:                       # an eye on the side of the head: its corners are front and back
            out, corner = np.array([0, 1.0, 0]) - self.look * self.look[1] - self.up * self.up[1], ("at the front corner", "at the back corner")
        else:
            corner = ("toward the nose", "at the outer corner")
        up = math.degrees(math.asin(np.clip(d @ self.up / np.linalg.norm(d), -1, 1))); across = float(d @ out)
        said = (["above the middle"] if up > 12 else ["below the middle"] if up < -12 else ["across the middle"]) + ([corner[across > 0]] if abs(across) > 0.3 else [])
        return ", ".join(said) + f", near {(self.c + d / np.linalg.norm(d) * self.R).round(3).tolist()}"


def check(rig, body, props, J, BONES, HELP, PFX) -> dict:
    JT = J["joints"]; turn = JT["lids"]["turn"]; set_ = lambda s: ROM.set_pose(rig, s, J, BONES, HELP, PFX); set_([])
    eyes = {s: Eye(s, b, JT, body, props, PFX) for s, b in JT["lids"]["eyes"].items()}
    out = {s: {"R_mm": round(e.R * 1000, 1), "loose": e.loose, "seen": {}, "through": {}, "poke_mm": 0.0, "sinks_mm": 0.0, "lifts_mm": 0.0, "sinking": 0, "where": "",
               "wide_deg": {k: t["wide"] for k, t in turn.items()}} for s, e in eyes.items()}
    pct = lambda seen: round(100 * float(seen.mean()), 1)
    for name, part in POSES.items():
        set_(EXTRA.lids_at(JT, part))
        for s, e in eyes.items():
            seen, through, poke, (deep, place, many), rise = e.at(); r = out[s]; r["seen"][name] = pct(seen); r["through"][name] = pct(through)
            r["poke_mm"] = max(r["poke_mm"], round(poke * 1000, 1)); bare = seen & ~through
            if name == "shut" and bare.any():
                r["where"] = e.where(bare, s)
            if deep * 1000 > r["sinks_mm"]:
                r.update(sinks_mm=round(deep * 1000, 2), sinking=many, sinks_pose=name, sinks_at=place)
            if rise * 1000 > r["lifts_mm"]:
                r.update(lifts_mm=round(rise * 1000, 2), lifts_pose=name)
    for s, e in eyes.items():
        best = None
        for k in range(1, 21):
            if max(t["shut"] for t in turn.values()) * k / 10 > 180:       # the joints take no more
                break
            set_(EXTRA.lids_at(JT, k / 10)); seen, through, *_ = e.at(); p = pct(seen & ~through)
            if best is None or p < best[0]:
                best = (p, k / 10)
            if p <= EXTRA.SEEN:
                break
        out[s]["best"] = {"seen": best[0], "part": best[1], "turn": {k: round(t["shut"] * best[1]) for k, t in turn.items()}}
    set_([])
    return out


def pictures(sc, rig, body, LODS, J, BONES, HELP, PFX):
    """both eyes from the front and the left one from its outer side, as painted, in the four poses: lids_<pose>_{front,side}.png"""
    e = J["joints"]["lids"]["eyes"]["Left"]; c = Vector(e["c"]); look = Vector(e["look"]); R = e["R"]
    C.workbench(sc, 480, colour="TEXTURE").show_cavity = False; cam = sc.camera
    for o in LODS:
        o.hide_render = True
    for name, part in POSES.items():
        ROM.set_pose(rig, EXTRA.lids_at(J["joints"], part), J, BONES, HELP, PFX)
        for v, target, d, scale in (("front", Vector((0, c.y, c.z)), Vector((0, -1, 0)), 2 * abs(c.x) + 3.5 * R),
                                    ("side", c, Matrix.Rotation(math.radians(35), 3, "Z") @ look, 3.2 * R)):
            cam.data.ortho_scale = scale; C.aim(cam, target, d)
            sc.render.filepath = f"{J['dir']}/lids_{name}_{v}.png"; bpy.ops.render.render(write_still=True)
    ROM.set_pose(rig, [], J, BONES, HELP, PFX)
