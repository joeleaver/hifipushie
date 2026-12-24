"""Artist retopo, step 1: the LOW CAGE, written by the artist (an LLM) as code, from contour rings sliced off the sculpt.

What an artist does with RetopoFlow / Quad Draw, as functions on `Cage` (guide(topic="retopo") is the playbook):
  ring(origin, normal, u, v, dirs)   a contour: slice the sculpt with a plane, take the region round a point, put a
                                     vertex where a ray at each given direction leaves it (star-shaped round its centre)
  hring(z, dirs)                     a horizontal ring (body, neck, head, limbs hanging down)
  ring_even(..., n, pick, start)     a contour resampled EVENLY by length: thin curved sheets (ears) where rays fail
  bridge(a, b, skip)                 quads between two loops of equal length (skip = holes left in the band)
  cap_grid(r, nx, ny, interior)      close a loop of 2(nx+ny) with a grid (crown, pelvis floor, nose pad)
  inset(loop, centre_xz, scale)      a concentric copy of a face loop, pressed on from the front (muzzle, eyes)
  tracks(prev, ring0, down)          smooth (Hermite) vertex tracks from a limb's root hole to its first free ring
  snap_to_sphere(loop, c, R, axis, th)  a loop onto the circle where an eyeball meets the skin (keeps each angle)
  mouth(r1, r2, ...)                 the lip slit, the mouth bag ("sock") and the jaw / mouth_inside / freeze groups
  pin(...) / seam(...) / groups      invented (not pressed) vertices, UV seams, weighted vertex groups
  trace(points, kind) / meets(c, R)  a line read off the sculpt: a brow's edge, a lip's crease / where an eyeball meets the skin
  spread(line, n, at)                n points along such a line, its corners kept
  join(a, b) / loops(a, b, at)       two loops of different counts in quads / concentric rings along the skin between them
  cut_out(pick)                      take faces away; the loops round the holes, in order
  eye(hole, c, R, brow) / lips(line) an eyeball's rim and the pocket behind it / a closed mouth on its line, with its bag
  slot(line, width)                  a cleft narrower than a quad: the line down its floor opens to three columns, lip | floor | lip
  land(ids)                          pinned vertices that must come out of the subdivision where they are drawn
  follow(name, loop, line)           the line a rim or loop is meant to lie on: the report says how far it strays
Coordinates: z up, faces -y, left = +x, mirror plane x = 0. Ring directions: az(deg), 0 = front, 90 = +x.

The cage is saved as cage.ply + cage_{pinned,seams,groups}.json (and cage_lines.json, cage_drawn.json, cage_bag.json); then press
(Blender: subdivide, press onto the sculpt along normals, relax) and bake. `c.s` is the sculpt the rings are sliced from (the
whole, closed sculpt); `c.body` the one rays and snaps land on (the body with the rebuilt eyes / props cut out)."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import artretopo_land as land_
from . import artretopo_loops as loops_
from . import artretopo_names as names_
from . import artretopo_trace as trace_
from . import artretopo_sag as sag_
from .artretopo_lines import steps
from .artretopo_sculpt import Sculpt

X, Y, Z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)


def az(deg):
    """horizontal ring direction in the (x, y) plane: 0 = front (-y), 90 = +x side, 180 = back, 270 = -x"""
    r = math.radians(deg)
    return (math.sin(r), -math.cos(r))


class Cage:
    def __init__(self, sculpt: Sculpt, body: Sculpt | None = None):
        self.s, self.body = sculpt, body or sculpt
        self.V, self.F, self.names, self.pinned = [], [], {}, set()
        self.seams, self.groups, self.lines = set(), {}, {}
        self.bags = []                       # [(an opening's loop, the vertices behind it)]: the bake paints a mouth dark by it
        self.landing, self.landed, self.notes = {}, {}, []
        self.drawn = set()                   # the vertices of the lids `lid` was given: the press never takes them for the sculpt's skin
        self.eyes = []                       # retopo_primitives' eyeballs [{c, R, axis}]: `lid` reads the hinge of an eye set aslant
        self.levels = 1                      # the `levels` retopo_press will be called with: `land` allows for it, and the note on long edges
        self.openings = []                   # (centre, edge) of each eye `eye` drew: how far a lid over it has to reach
        self.slots = []                      # the edges of each line `slot` has opened: it isn't opened twice
        self.pressed = True                  # False: a lid that is its own piece, which retopo_press leaves as drawn

    # ---- vertices
    def add(self, p):
        self.V.append(np.asarray(p, float)); return len(self.V) - 1

    def put(self, i, p):
        self.V[i] = np.asarray(p, float)

    def pin(self, *ids):
        """invented vertices: kept where you put them (not pressed onto the sculpt; subdivision interpolates them)"""
        for i in ids:
            self.pinned.update(i if isinstance(i, (list, tuple, set)) else [i])

    # ---- rays and snaps (on the body)
    def hit(self, origin, d, last=False):
        return self.body.hit(origin, d, last)

    def front(self, x, z):
        return self.body.front(x, z)

    def top(self, x, y):
        return self.body.top(x, y)

    def bottom(self, x, y):
        return self.body.bottom(x, y)

    def crease(self, x, z_lo, z_hi):
        return self.body.crease(x, z_lo, z_hi)

    def closest(self, p):
        return self.body.closest([p])[0]

    def extreme(self, lo_box, hi_box, direction):
        """where a horn / ear really ends: the WHOLE sculpt's furthest vertex along direction inside the box"""
        return self.s.extreme(lo_box, hi_box, direction)

    def centre_of(self, z, pick=(0.0, 0.0)):
        """a body ring's centre (0, y) at height z, read on the WHOLE sculpt: rings are cut from the whole sculpt
        (_region), so their centres must be too. Read on the cut body, a height where a soft part was cut away
        (a ribbon, a strap) had no slice or a shifted one, and the ring missed its own contour."""
        return self.s.centre_of(z, pick)

    # ---- contours
    def _region(self, origin, normal, u, v, pick2d):
        polys = self.s.slice(origin, normal, u, v)
        if not polys:
            raise ValueError(f"empty slice at {tuple(np.round(origin, 4))} normal {normal}")
        return min(polys, key=lambda p: (0 if p.contains(pick2d) else 1, p.distance(pick2d)))

    def ring(self, origin, normal, u, v, dirs, centre2d=None, pick2d=(0.0, 0.0), name=None):
        """dirs: 2D directions in the plane's (u, v). Returns the new vertex indices."""
        poly = self._region(origin, normal, u, v, pick2d)
        c = np.asarray(centre2d if centre2d is not None else poly.centroid, float)
        o, u, v = np.asarray(origin, float), np.asarray(u, float), np.asarray(v, float)
        out = []
        for d in dirs:
            p = poly.ray_exit(c, d)
            if p is None:
                raise ValueError(f"ray {tuple(np.round(d, 3))} from {tuple(np.round(c, 4))} misses the contour at "
                                 f"{tuple(np.round(origin, 4))}: is the centre inside this region?")
            out.append(self.add(o + p[0] * u + p[1] * v))
        if name:
            self.names[name] = out
        return out

    def hring(self, z, dirs, centre=None, pick=(0.0, 0.0), name=None):
        return self.ring((0, 0, z), Z, X, Y, dirs, centre, pick, name)

    def ring_even(self, origin, normal, u, v, n, pick2d, start_dir, ccw=True):
        """a contour resampled evenly by length, from where it lies furthest along start_dir, counter-clockwise in
        (u, v): thin curved sheets (ears) whose sections are crescents (rays from a centre fail there)"""
        poly = self._region(origin, normal, u, v, pick2d)
        o, u, v = np.asarray(origin, float), np.asarray(u, float), np.asarray(v, float)
        return [self.add(o + q[0] * u + q[1] * v) for q in poly.even(n, start_dir, ccw)]

    def ring_clip(self, origin, normal, u, v, n, keep_side, pick2d, start_dir, ccw=True, pin_inner=True):
        """the part of a contour beyond a line in the plane (keep_side = ((x, y) on the line, the outward normal)),
        resampled evenly by length from where it lies furthest along start_dir: a limb FUSED to the body (a wing pressed
        to the flank, an arm glued to the side) gets its own cross-section; its cut edge is its invented inner side
        (those vertices pinned when pin_inner)"""
        from .artretopo_poly import Poly, clip
        poly = self._region(origin, normal, u, v, pick2d)
        (cx, cy), nn = keep_side
        piece = clip(poly.exterior, (cx, cy), nn)
        if len(piece) < 3:
            raise ValueError(f"ring_clip: nothing of the contour at {tuple(np.round(origin, 4))} lies beyond the line")
        o, u, v = np.asarray(origin, float), np.asarray(u, float), np.asarray(v, float)
        nn = np.asarray(nn, float) / np.linalg.norm(nn); out = []
        for q in Poly(piece).even(n, start_dir, ccw):
            out.append(self.add(o + q[0] * u + q[1] * v))
            if pin_inner and abs((q - np.array([cx, cy])) @ nn) < 0.004:
                self.pinned.add(out[-1])
        return out

    def dirs_from(self, loop, centre_xy, axes=(0, 1)):
        """directions from a centre to a loop's vertices: the next ring down a limb keeps the hole's directions"""
        return [np.asarray(self.V[i])[list(axes)] - np.asarray(centre_xy) for i in loop]

    # ---- faces
    def quad(self, *q):
        self.F.append(list(q))

    def bridge(self, a, b, skip=()):
        n = len(a)
        if n != len(b):
            raise ValueError(f"bridge: loops of {n} and {len(b)} vertices")
        for i in range(n):
            if i in skip:
                continue
            j = (i + 1) % n
            self.F.append([a[i], a[j], b[j], b[i]])

    def bridge_new(self, prev, pts, pin=False):
        """new vertices at pts, bridged to prev; returns them"""
        r = [self.add(p) for p in pts]
        if pin:
            self.pinned.update(r)
        self.bridge(prev, r)
        return r

    def cap_grid(self, r, nx, ny, interior):
        """close loop r (2(nx+ny) long, r[0] at the middle of row 0) with an nx x ny grid; interior(i, j, guess)
        -> the inner vertex's point (guess = between rows 0 and ny). Returns {(i, j): vertex}"""
        walk = ([(i, 0) for i in range(nx)] + [(nx, j) for j in range(ny)] + [(i, ny) for i in range(nx, 0, -1)]
                + [(0, j) for j in range(ny, 0, -1)])
        k0 = walk.index((nx // 2, 0)); walk = walk[k0:] + walk[:k0]
        if len(walk) != len(r):
            raise ValueError(f"cap_grid {nx} x {ny} needs a loop of {len(walk)}, got {len(r)}")
        g = {ij: r[k] for k, ij in enumerate(walk)}
        for i in range(1, nx):
            for j in range(1, ny):
                p = ((ny - j) * np.asarray(self.V[g[(i, 0)]]) + j * np.asarray(self.V[g[(i, ny)]])) / ny
                g[(i, j)] = self.add(interior(i, j, p))
        return g

    def fill(self, g, nx, ny, holes=()):
        for i in range(nx):
            for j in range(ny):
                if (i, j) not in holes:
                    self.quad(g[(i, j)], g[(i + 1, j)], g[(i + 1, j + 1)], g[(i, j + 1)])

    def cap6(self, r):
        self.quad(r[0], r[1], r[2], r[3]); self.quad(r[3], r[4], r[5], r[0])

    def cap8(self, r, centre_pt, pin=False):
        m = self.add(centre_pt)
        if pin:
            self.pinned.add(m)
        self.quad(r[0], r[1], m, r[7]); self.quad(r[1], r[2], r[3], m)
        self.quad(m, r[3], r[4], r[5]); self.quad(r[7], m, r[5], r[6])

    def close_to(self, r, tip_pt):
        """close an even loop to one point (a horn / ear tip: the sculpt's extreme vertex there)"""
        t = self.add(tip_pt)
        for k in range(0, len(r), 2):
            self.quad(r[k], r[k + 1], r[(k + 2) % len(r)], t)
        return t

    def close_small(self, r, tip_pt, toward=None, shrink=0.45, back=0.004):
        """close a 4-vertex tube end at its real tip: a small ring at the tip (the ring shrunk round its centre) and one
        quad (four quads fanned to a point fold onto each other)"""
        tip = np.asarray(tip_pt, float); ctr = np.mean([self.V[i] for i in r], axis=0)
        d = np.asarray(toward if toward is not None else tip - ctr, float); d = d / np.linalg.norm(d)
        end = [self.add(tip + shrink * (np.asarray(self.V[i]) - ctr) - d * back) for i in r]
        self.bridge(r, end); self.quad(*end)
        return end

    def extreme_cone(self, origin, direction, deg=12.0, min_dist=0.03, box=None):
        """a toe's (a claw's, a finger's) real tip: the whole sculpt's furthest vertex along `direction` from `origin`
        inside a cone of `deg` round it (box: (lo, hi) to keep to one foot)"""
        V = self.s.m.V; o = np.asarray(origin, float); g = np.asarray(direction, float); g = g / np.linalg.norm(g)
        rel = V - o; dist = np.linalg.norm(rel, axis=1)
        sel = (rel @ g > np.cos(np.radians(deg)) * dist) & (dist > min_dist)
        if box is not None:
            sel &= np.all((V >= np.asarray(box[0])) & (V <= np.asarray(box[1])), axis=1)
        if not sel.any():
            raise ValueError(f"nothing of the sculpt in a {deg} deg cone from {tuple(np.round(o, 3))} along {tuple(np.round(g, 3))}")
        return V[sel][np.argmax(rel[sel] @ g)]

    def split(self, path, offset=(0.0, 0.0, 0.0015), above=None):
        """split the cage along a path of vertices (a beak's or a muzzle's opening): each inner vertex gets a copy moved
        by `offset`; the faces on the upper side (their centre above `above`, default the path's mean height) take the
        copies; both lines pinned. Returns {vertex: its upper copy}"""
        z = np.mean([self.V[i][2] for i in path]) if above is None else above
        up = {}
        for i in path:
            up[i] = self.add(np.asarray(self.V[i]) + np.asarray(offset, float)); self.pinned.update([i, up[i]])
        ps = set(path)
        for k, f in enumerate(self.F):
            if ps & set(f) and np.mean([self.V[i][2] for i in f]) > z:
                self.F[k] = [up.get(i, i) for i in f]
        return up

    def bag(self, mouth, rings=((0.75, 0.045, 0.016), (0.5, 0.075, 0.022))):
        """a mouth bag behind any opening loop `mouth` (corner, lower edge ..., corner, upper edge ...; even length):
        ellipse rings and a (len/2 - 2) x 2 cap; all pinned. Each ring is (shrink, depth, height): its width as a
        fraction of the opening's width (0-1], how far behind the opening's centre it sits (metres, > 0, deeper each
        ring) and its FULL height (metres, > 0). Returns (rings, cap grid)"""
        from .artretopo_mouth import sock
        last = 0.0
        for k, r in enumerate(rings):
            if len(r) != 3:
                raise ValueError(f"bag ring {k}: (shrink, depth, height), got {r!r}")
            shrink, depth, height = r
            if not (0 < shrink <= 1 and depth > last and height > 0):
                raise ValueError(f"bag ring {k} {tuple(r)!r}: needs 0 < shrink <= 1, depth (metres behind the "
                                 f"opening) > the ring before's ({last}), height (full, metres) > 0")
            last = depth
        mc = np.mean([self.V[i] for i in mouth], axis=0); ring = mouth; out = []
        for shrink, depth, height in rings:
            ring = self.bridge_new(ring, sock(self, mouth, mc, shrink, depth, height), pin=True); out.append(ring)
        half = len(mouth) // 2; nx = half - 2; m = half // 2         # cap_grid starts at the lower edge's middle
        g = self.cap_grid(ring[m:] + ring[:m], nx, 2, lambda i, j, p: p)
        self.fill(g, nx, 2); self.pinned.update(g.values()); self.bags.append((list(mouth), {i for r in out for i in r} | set(g.values())))
        return out, g

    # ---- face loops
    def inset(self, loop, centre_xz, scale):
        """a smaller copy of a face loop, pressed onto the surface from the front (concentric loops)"""
        out = []
        for i in loop:
            p = np.asarray(self.V[i]); q = np.asarray(centre_xz) + scale * (p[[0, 2]] - np.asarray(centre_xz))
            out.append(self.add(self.front(q[0], q[1])))
        return out

    def snap_to_sphere(self, loop, centre, R, axis, theta_deg):
        """points for a loop on the circle theta degrees from the sphere's axis, each vertex keeping its own angle
        round the axis (order and flow kept): eyelid rings round an eyeball"""
        centre, axis = np.asarray(centre, float), np.asarray(axis, float) / np.linalg.norm(axis)
        e1 = np.cross(axis, [0, 0, 1.0]); e1 /= np.linalg.norm(e1); e2 = np.cross(axis, e1)
        th = math.radians(theta_deg); out = []
        for i in loop:
            d = np.asarray(self.V[i]) - centre; phi = math.atan2(d @ e2, d @ e1)
            out.append(centre + R * (math.cos(th) * axis + math.sin(th) * (math.cos(phi) * e1 + math.sin(phi) * e2)))
        return out

    def tracks(self, prev, ring0, down, pinned_out=None, n=2):
        """n rings on smooth vertex tracks (cubic Hermite) from a root hole `prev` to the limb's first free ring
        `ring0`: each leaves the body along the sculpt's normal and arrives along the limb (`down`). A track starting
        on a pinned (invented) vertex leaves along pinned_out (if given) and stays invented."""
        down = np.asarray(down, float); down = down / np.linalg.norm(down)
        mids = [[] for _ in range(n)]
        for a_, b_ in zip(prev, ring0):
            P0, P1 = np.asarray(self.V[a_]), np.asarray(self.V[b_])
            inv = a_ in self.pinned and pinned_out is not None
            n0 = np.asarray(pinned_out, float) if inv else self.body.normal_at(P0)
            L = np.linalg.norm(P1 - P0); T0, T1 = n0 * L, down * L
            for m_, k in zip(mids, range(1, n + 1)):
                t = k / (n + 1)
                h00, h10, h01, h11 = 2*t**3 - 3*t**2 + 1, t**3 - 2*t**2 + t, -2*t**3 + 3*t**2, t**3 - t**2
                m_.append(self.add(h00 * P0 + h10 * T0 + h01 * P1 + h11 * T1))
                if inv:
                    self.pinned.add(m_[-1])
        return mids

    def limb_root(self, hole, target, steps=3, push=None, bulge=0.0, outer=None, min_x=None, pin=True):
        """a limb grown FLUSH out of a designed socket: `steps` rings lofted from the socket loop `hole` (cage vertex
        ids) to `target` (the limb's own section at its root: points, same count and order as the hole), bridged from
        the hole; ring k at t = k / steps is (1 - t) * (hole + push) + t * target, so the last ring IS the target.
        push (a vector, metres): moves the early rings off the body (fades out with t) so the skin leaves the torso
        before it turns. bulge (metres) rounds the root's cap: vertices on the `outer` side (a direction: the shoulder's
        top and outside) swell out from the section's centre by bulge * sin(pi t). min_x keeps |x| >= min_x (the
        limb's inner side off the torso). pin: the rings are invented (a raised arm's skin, not the fused sculpt).
        Returns the rings; bridge the last to the limb's next ring yourself."""
        if len(hole) != len(target):
            raise ValueError(f"limb_root: a hole of {len(hole)} vertices and a target of {len(target)} points")
        if steps < 1:
            raise ValueError("limb_root: steps >= 1")
        H = np.array([self.V[i] for i in hole], float); E = np.asarray(target, float)
        push = np.zeros(3) if push is None else np.asarray(push, float)
        ec = E.mean(axis=0); rad = E - ec; rad /= np.maximum(np.linalg.norm(rad, axis=1, keepdims=True), 1e-9)
        if outer is not None and bulge:
            o = np.asarray(outer, float); o /= np.linalg.norm(o); w = np.clip(rad @ o, 0.0, None)
        else:
            w = np.zeros(len(E))
        rings, prev = [], list(hole)
        for k in range(1, steps + 1):
            t = k / steps
            P = (1 - t) * (H + push) + t * E + (bulge * math.sin(math.pi * t) * w)[:, None] * rad
            if min_x is not None:
                P[:, 0] = np.sign(P[:, 0]) * np.maximum(np.abs(P[:, 0]), min_x)
            prev = self.bridge_new(prev, list(P), pin=pin); rings.append(prev)
        return rings

    # ---- the mouth (artretopo_mouth has the reasons)
    def mouth(self, r1, r2, lip=(1, 2, 3), **kw):
        from .artretopo_mouth import build
        return build(self, r1, r2, list(lip), **kw)

    # ---- a face: lines off the sculpt, loops between them (artretopo_trace, artretopo_loops, artretopo_eye)
    def trace(self, points, kind="ridge", closed=False, size=0.004, reach=0.008, name=None):
        """the line [x, y, z] along an edge the eye reads, through a few rough points (each within `reach` of it): kind "ridge" (a brow's
        edge, a pit's rim) or "valley" (between the lips, round a muzzle's ball). size: the patch the bend is read over"""
        line, weak = trace_.trace(self.s, points, kind, closed, size, reach)
        self.notes += trace_.notes(name or kind, points, kind, weak)
        return line

    def meets(self, centre, R, gap=0.003):
        """the closed line where an eyeball meets the skin (the skin `gap` off it)"""
        return trace_.meets(self.body, centre, R, gap)

    def spread(self, line, n, closed=False, at=()):
        return trace_.spread(line, n, closed, at)

    def join(self, a, b, pin=False):
        """quads between two loops of different counts (the difference even); returns the vertices it added, on the sculpt or (pin) invented"""
        return loops_.join(self, a, b, pin=pin)

    def loops(self, a, b, at=(0.33, 0.67), hold=(), pin=False, coarse=0):
        """rings between loops a and b (b as fine or finer), all joined: at fractions `at` of the way along the skin, then `hold` metres
        from b (supporting rings); the first `coarse` rings keep a's count; returns the rings"""
        return loops_.loops(self, a, b, at, hold, pin, coarse)

    def cut_out(self, pick):
        """remove the faces whose middle pick(point) says yes to, or that touch a set of vertices; the loops round what that leaves open, longest first, each in order"""
        return loops_.cut_out(self, pick)

    def slide(self, loop, line):
        """the vertices of a (hole's) loop onto a closed line, evenly along it, each as near to where it was as that allows"""
        loops_.slide(self, loop, line)

    def even(self, ids, rounds=5):
        """free vertices each toward the middle of its neighbours, along the skin: evens out slivers beside what was drawn; the rest stays"""
        loops_.even(self, ids, rounds)

    def slot(self, line, width=None):
        """a cleft narrower than a quad (a cloven hoof's, between two fused fingers): line = the vertices down its floor, in order, from where it closes to where it
        closes or parts two fingers. It opens to three columns, the lips read off the sculpt, `width` metres apart at most; returns (left lip, right lip)"""
        from .artretopo_slot import slot
        return slot(self, line, width)

    def eye(self, hole, centre, R, brow=None, n=12, out=0.008, gap=0.002, lid=None, hold=(0.02,)):
        from .artretopo_eye import build
        return build(self, hole, centre, R, brow, n, out, gap, lid, hold)

    def lid(self, line, centre, R, group="lid", **kw):
        """put a drawn lid's edge on a line across the eye (a brow's edge), just outside the ball (cover=True: on past the eye's corners); returns the edge's
        vertices along the line"""
        from .artretopo_lid import put
        return put(self, trace_.points(line, "lid"), centre, R, group, **kw)

    def lips(self, line, n=16, **kw):
        """closed lips along a line: {"mouth": the opening, "support": the loop round it, to join yours to}"""
        from .artretopo_mouth import lips
        return lips(self, line, n, **kw)

    def land(self, *ids):
        """pinned vertices that must come OUT where they are now: saved moved out by what the subdivision will take"""
        for i in ids:
            for v in (i if isinstance(i, (list, tuple, set)) else [i]):
                if v not in self.pinned:
                    raise ValueError(f"land: vertex {v} isn't pinned: the press puts a free one on the sculpt itself")
                self.landing[v] = np.array(self.V[v], float)

    # ---- seams, output
    def seam(self, loop, closed=True):
        """mark the edges along a chain (or loop) of cage vertices as a UV seam"""
        n = len(loop)
        for k in range(n if closed else n - 1):
            a, b = loop[k], loop[(k + 1) % n]; self.seams.add((min(a, b), max(a, b)))

    def follow(self, name, loop, line, closed=False, within=0.004):
        """loop (vertices in order, each joined to the next by an edge) is meant to lie on line (points [x, y, z] in order, off the
        sculpt: a brow's edge, a lip, a crease). Reported once subdivided, and again once pressed: how far it strays, and where.
        within: how far it may (metres)"""
        loop, line = [int(i) for i in loop], np.asarray(line, float)
        if line.ndim != 2 or line.shape[1] != 3 or len(line) < 2 or not np.isfinite(line).all():
            raise ValueError(f"follow {name!r}: line is 2 or more points [x, y, z]")
        if len(loop) < 2 + closed or not within > 0:
            raise ValueError(f"follow {name!r}: a loop of {2 + closed} or more vertices and within > 0 are needed")
        self.lines[name] = {"loop": loop, "line": line.tolist(), "closed": bool(closed), "within": float(within)}

    def _lines(self, remap):
        """the lines with the saved cage's vertex numbers; a loop that isn't one of the cage's own edges is refused"""
        edges = {frozenset(e) for q in self.F for e in zip(q, q[1:] + q[:1])}
        for name, it in self.lines.items():
            gap = [e for e in steps(it["loop"], it["closed"]) if frozenset(e) not in edges]
            if gap:
                raise ValueError(f"follow {name!r}: no edge of the cage joins vertices {gap[0][0]} and {gap[0][1]}: give the loop in order")
        return {name: {**it, "loop": [remap[i] for i in it["loop"]]} for name, it in self.lines.items()}

    def sound(self):
        """refuse what can't be saved (a group's name or weight, a vertex that is no point, a line that is no loop of the cage), before anything is written"""
        names_.check(self.groups); used = sorted({i for q in self.F for i in q}); names_.weights(self.groups, used)
        bad = [i for i in used if np.shape(self.V[i]) != (3,) or not np.isfinite(np.asarray(self.V[i], float)).all()]
        if bad:
            raise ValueError(f"vertex {bad[0]} is no point: {np.asarray(self.V[bad[0]], float).tolist()} ({len(bad)} of the cage's {len(used)} are not): the cage code worked "
                             "it out from a division by zero, a root of a negative number, or a ray that met nothing, or gave it other than three numbers")
        self._lines({i: i for i in used})

    def save(self, path):
        """cage.ply + _pinned / _seams / _groups json, _lines json when `follow` was used, _drawn json when `lid` was, _bag json when an opening has a bag
        (unused vertices dropped, indices remapped)"""
        path = str(path); self.sound()
        used = sorted({i for q in self.F for i in q}); remap = {o: n for n, o in enumerate(used)}; lines = self._lines(remap)
        V = np.array([self.V[i] for i in used]); F = [[remap[i] for i in q] for q in self.F]
        want = {remap[i]: p for i, p in self.landing.items() if i in remap}
        if want and all(len(set(q)) == 4 for q in F):
            V, self.landed = land_.settle(V, F, {remap[i] for i in self.pinned if i in remap}, want, self.body.m if self.body else None, self.levels)
            self.notes += land_.notes(V, self.landed)
        if self.body and self.pressed and F and all(len(set(q)) == 4 for q in F):
            fixed = {remap[i] for i in self.pinned if i in remap}
            groups = {k: {remap[i]: g[i] if isinstance(g, dict) else 1.0 for i in g if i in remap} for k, g in self.groups.items()}
            self.notes += sag_.notes(V, F, fixed, groups, self.body.m, self.levels)
        with open(path, "w") as f:
            f.write(f"ply\nformat ascii 1.0\nelement vertex {len(V)}\nproperty float x\nproperty float y\nproperty float z\n"
                    f"element face {len(F)}\nproperty list uchar int vertex_indices\nend_header\n")
            for p in V:
                f.write(f"{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}\n")
            for q in F:
                f.write(f"{len(q)} " + " ".join(map(str, q)) + "\n")
        json.dump(sorted(remap[i] for i in self.pinned if i in remap), open(path.replace(".ply", "_pinned.json"), "w"))
        json.dump(sorted([remap[a], remap[b]] for a, b in self.seams if a in remap and b in remap),
                  open(path.replace(".ply", "_seams.json"), "w"))
        json.dump({k: ({str(remap[i]): float(w) for i, w in v.items() if i in remap} if isinstance(v, dict)
                       else sorted(remap[i] for i in v if i in remap)) for k, v in self.groups.items()},
                  open(path.replace(".ply", "_groups.json"), "w"))
        kept = Path(path.replace(".ply", "_lines.json")); kept.unlink(missing_ok=True)      # not the last cage's
        if lines:
            kept.write_text(json.dumps(lines))
        kept = Path(path.replace(".ply", "_drawn.json")); kept.unlink(missing_ok=True); drawn = sorted(remap[i] for i in self.drawn if i in remap)
        if drawn:
            kept.write_text(json.dumps(drawn))
        kept = Path(path.replace(".ply", "_bag.json")); kept.unlink(missing_ok=True)
        lips, bag = ({remap[i] for b in self.bags for i in b[k] if i in remap} for k in (0, 1))
        if bag:                              # c.lips has its bag begin at the roll behind the lips: that ring opens c.bag, and is bag itself
            kept.write_text(json.dumps({"lips": sorted(lips - bag), "bag": sorted(bag)}))
        return V, F
