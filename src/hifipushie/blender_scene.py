"""Runs inside headless Blender: keeps a model's live scene (workspace/<model>/scene.blend) and renders it.

blender -b --factory-startup --python blender_scene.py -- job.json
Jobs:
  {"mode": "pull", "blend": path, "out": json}
      Reads what a person changed in the saved scene: every instance whose transform differs from the one the
      spec gave it ({instance: 4x4 world matrix}).
  {"mode": "sync", "blend": path, "objects": [{"key", "mesh": npz, "hash", "part", "color", "prefab"}],
   "instances": [{"name", "prefab", "matrix"}]}
      Brings the scene in line with the spec: objects whose content hash changed get new mesh data, objects no
      longer in the spec go, prefab parts live in a hidden collection per prefab ("prefab:<name>", in the
      prefab's own frame) and every instance is an empty showing that collection, at the spec's transform
      (stored on it as "hp_matrix", so a later pull can tell a person's edit from the spec's placement).
  {"mode": "render", "blend": path, "views": [...as blender_render...], "size": px, "engine": "EEVEE"}
      Renders views of the scene with a simple sun + sky rig (not saved into the file).
"""

import json
from pathlib import Path
import os
import time
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_clip  # noqa: E402
import blender_hair  # noqa: E402



def image_px_m(e: dict, size) -> float:
    """A placed image's pixel at the surface (m): its world extent (planar w / h, or a wrap's angle x radius) over its
    pixels, the finer axis; 0 when unknown."""
    W, H = (int(size[0]), int(size[1])) if size else (0, 0)
    if not W or not H:
        return 0.0
    eu = e.get("w") or (e.get("su") or 0.0) * (e.get("r0") or 0.0)
    ev = e.get("h") or (e.get("sv") or 0.0) * (e.get("r0") or 0.0)
    v = [x for x in ((eu or 0.0) / W, (ev or 0.0) / H) if x > 0]
    return float(min(v)) if v else 0.0


def box_down(a, k: int):
    """(H, W, C) array averaged over k x k blocks (the edge rows / columns past a whole block dropped): one mip level."""
    import numpy as np
    H, W = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    return a[:H, :W].reshape(H // k, k, W // k, k, -1).mean((1, 3))


def prefilter_images(spacing_m: float, min_ratio: float = 1.5) -> list:
    """(s14) Every image node tagged hp_px_m whose pixel is finer than `spacing_m` / min_ratio gets a box-downsampled copy
    (factor = spacing / pixel, rounded down): what a GPU's mipmaps do in the live look, which Cycles' bake doesn't."""
    import numpy as np
    done, lines = {}, []
    for m in bpy.data.materials:
        if not m.node_tree:
            continue
        for n in m.node_tree.nodes:
            px = float(n.get("hp_px_m", 0.0)) if n.type == "TEX_IMAGE" else 0.0
            if px <= 0 or n.image is None or spacing_m / px < min_ratio:
                continue
            k = int(spacing_m / px)
            key = (n.image.name, k)
            if key not in done:
                im = n.image
                W, H = im.size
                a = np.empty(W * H * im.channels, np.float32)
                im.pixels.foreach_get(a)
                b = box_down(a.reshape(H, W, im.channels), k)
                new = bpy.data.images.new(f"{im.name}@mip{k}", b.shape[1], b.shape[0], alpha=im.channels == 4,
                                          float_buffer=im.is_float)
                new.colorspace_settings.name = im.colorspace_settings.name
                if b.shape[2] < 4:
                    b = np.concatenate([b, np.ones(b.shape[:2] + (4 - b.shape[2],), np.float32)], 2)
                new.pixels.foreach_set(b.astype(np.float32).ravel())
                done[key] = new
                lines.append(f"{im.name} {W}x{H} px {px * 1000:.3f} mm -> /{k} for {spacing_m * 1000:.3f} mm samples")
            n.image = done[key]
    return lines

def _open(path, live=False):
    """Open the scene file (headless). In a live session (a person's running Blender, which has this file open)
    the scene is already the one in memory: nothing to open."""
    import os
    if live:
        return
    if os.path.exists(path):
        bpy.ops.wm.open_mainfile(filepath=path)
    else:
        for ob in list(bpy.data.objects):
            bpy.data.objects.remove(ob)


def _coll(name, parent=None, hide=False):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(c)
    if hide:  # prefab sources: shown only through their instances
        lc = bpy.context.view_layer.layer_collection.children.get(name)
        if lc is not None:
            lc.exclude = True
    return c


def _material(part, color):
    name = f"part:{part}"
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
    rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in color[:3]]  # sRGB -> linear
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*rgb, 1.0)
    m.diffuse_color = (*rgb, 1.0)
    return m


# ---- paint as nodes (paintnodes.py compiles the spec's layers into the program these build) ---------------------

def _lin(c):
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c[:3]]


class _Nodes:
    def __init__(self, tree, quantiles, packing, prefix="hpm:"):
        self.t, self.q, self.packing = tree, quantiles, packing
        self.x = 0
        self.attrs = {}
        self.prefix, self.count, self.trees = prefix, 0, []
        self.colours = {}  # an image entry's key -> its colour (linear), for a layer with "color": "image"
        self.memo = {}  # a generator's nodes by its definition: zones and swatches are read by many layers

    def node(self, kind, **props):
        n = self.t.nodes.new(kind)
        n.location = (self.x, -len(self.t.nodes) * 3 % 4000)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def _in(self, sock, v):
        if hasattr(v, "is_output"):
            self.t.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, a, b=0.0, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self._in(n.inputs[0], a)
        self._in(n.inputs[1], b)
        return n.outputs[0]

    def vmath(self, op, a, b=None, scale=None):
        n = self.node("ShaderNodeVectorMath", operation=op)
        self._in(n.inputs[0], a)
        if b is not None:
            self._in(n.inputs[1], b)
        if scale is not None:
            self._in(n.inputs["Scale"], scale)
        return n.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else n.outputs["Vector"]

    def attr(self, name, vector=False):
        """A vector attribute (wpos, wnrm), or a scalar input: one channel of its pack (packing: name -> [pack,
        channel], so the shader reads a few vertex attributes, not dozens)."""
        key = (name, vector)
        if key not in self.attrs:
            if vector:
                n = self.node("ShaderNodeAttribute", attribute_type="GEOMETRY", attribute_name=name)
                self.attrs[key] = n.outputs["Vector"]
                self.attrs[(name, "node")] = n
            else:
                if name not in self.packing:
                    raise KeyError(f"measured input {name} isn't packed for this part (showing a pre-composited layer "
                                   f"whose mask has per-vertex entries isn't supported: evaluate it with paint_apply.layer_mask)")
                pk, ch = self.packing[name]
                if ch == 3:  # a pack is a FLOAT_COLOR: its fourth scalar is the attribute's alpha
                    self.attr(pk, True)
                    self.attrs[key] = self.attrs[(pk, "node")].outputs["Alpha"]
                    return self.attrs[key]
                if (pk, "sep") not in self.attrs:
                    sep = self.node("ShaderNodeSeparateXYZ")
                    self._in(sep.inputs[0], self.attr(pk, True))
                    self.attrs[(pk, "sep")] = sep
                self.attrs[key] = self.attrs[(pk, "sep")].outputs[ch]
        return self.attrs[key]

    def value(self, v, name=None):
        if name is None:
            return float(v)
        n = self.node("ShaderNodeValue", name=name, label=name)
        n.outputs[0].default_value = float(v)
        n["hp_set"] = float(v)  # what the spec said: a later pull reports only what a person changed from it
        return n.outputs[0]

    def stretch(self, q, st):
        """paint_patterns._stretch: squashed along a direction, or along the vertex's element (then offset by its seed)."""
        if st[0] == "grain":
            _, f, seed = st
            g = self.vmath("NORMALIZE", self.attr("grain", True))  # its length is the end-grain weight
            q = self.vmath("SUBTRACT", q, self.vmath("SCALE", g, scale=self.math(
                "MULTIPLY", self.vmath("DOT_PRODUCT", q, g), 1 - 1 / f)))
            return self.vmath("ADD", q, self.vmath("SCALE", [97.3, 61.7, 83.1], scale=self.attr(seed)))
        dx, dy, dz, f = st
        along = self.vmath("DOT_PRODUCT", q, [dx, dy, dz])
        return self.vmath("SUBTRACT", q, self.vmath("SCALE", [dx, dy, dz], scale=self.math("MULTIPLY", along, 1 - 1 / f)))

    def ramp(self, x, a, b):
        """0 at a, 1 at b (either order), smoothstep between: paint._ramp."""
        n = self.node("ShaderNodeMapRange", clamp=True)
        self._in(n.inputs["Value"], x)
        self._in(n.inputs["From Min"], a)
        self._in(n.inputs["From Max"], b)
        t = n.outputs["Result"]
        return self.math("MULTIPLY", self.math("MULTIPLY", t, t), self.math("SUBTRACT", 3.0, self.math("MULTIPLY", t, 2.0)))

    def noise(self, q, scale, octaves, seed):
        """Our fbm's distribution from Blender's Noise Texture: the raw value through a quantile curve."""
        octaves = max(1, min(int(octaves), 4))
        q = self.vmath("ADD", q, [seed * 113.7, seed * 71.3, seed * 57.1])
        n = self.node("ShaderNodeTexNoise", noise_dimensions="3D")
        self._in(n.inputs["Vector"], q)
        self._in(n.inputs["Scale"], self.math("DIVIDE", 1.0, scale) if hasattr(scale, "is_output") else 1.0 / scale)
        n.inputs["Detail"].default_value = octaves - 1
        n.inputs["Roughness"].default_value = 0.5
        n.inputs["Lacunarity"].default_value = 2.0
        c = self.node("ShaderNodeFloatCurve")
        cv = c.mapping.curves[0]
        xs, ys = self.q["blender"][str(octaves)], self.q["ours"][str(octaves)]
        pts = sorted({round(x, 5): y for x, y in zip(xs, ys)}.items())
        cv.points[0].location = pts[0]
        cv.points[1].location = pts[-1]
        for x, y in pts[1:-1]:
            cv.points.new(x, y)
        c.mapping.use_clip = True
        c.mapping.update()
        self._in(c.inputs["Value"], n.outputs["Fac"])
        return c.outputs["Value"]

    def post(self, g, post):
        b = post.get("breakup")
        if b is not None:
            b = {"amount": float(b)} if isinstance(b, (int, float)) else b
            nz = self.noise(self.attr("wpos", True), float(b.get("scale", 0.03)), int(b.get("octaves", 3)),
                            int(b.get("seed", 0)))
            s = 0.5 * (1 - min(max(float(b.get("sharpness", 0.5)), 0.0), 0.98))
            shift = self.math("MULTIPLY", self.math("SUBTRACT", self.math("MULTIPLY", nz, 2.0), 1.0),
                              float(b.get("amount", 0.5)))
            g = self.ramp(self.math("ADD", g, shift), 0.5 - s, 0.5 + s)
        lv = post.get("levels")
        if lv is not None:
            lo, hi = float(lv[0]), float(lv[1])
            g = self.math("DIVIDE", self.math("SUBTRACT", g, lo), hi - lo if hi != lo else 1e-9)
            g = self.math("MAXIMUM", self.math("MINIMUM", g, 1.0), 0.0)
            if len(lv) > 2:
                g = self.math("POWER", g, 1.0 / float(lv[2]))
        if post.get("invert"):
            g = self.math("SUBTRACT", 1.0, g)
        return g

    def blend(self, mode, a, b):
        if mode == "multiply":
            return self.math("MULTIPLY", a, b)
        if mode == "add":
            return self.math("ADD", a, b)
        if mode == "subtract":
            return self.math("SUBTRACT", a, b)
        if mode == "min":
            return self.math("MINIMUM", a, b)
        if mode == "max":
            return self.math("MAXIMUM", a, b)
        if mode == "screen":
            return self.math("SUBTRACT", 1.0, self.math("MULTIPLY", self.math("SUBTRACT", 1.0, a), self.math("SUBTRACT", 1.0, b)))
        if mode == "overlay":
            lo = self.math("MULTIPLY", self.math("MULTIPLY", a, b), 2.0)
            hi = self.math("SUBTRACT", 1.0, self.math("MULTIPLY", self.math("MULTIPLY", self.math("SUBTRACT", 1.0, a),
                                                                            self.math("SUBTRACT", 1.0, b)), 2.0))
            step = self.math("GREATER_THAN", a, 0.5)
            return self.math("ADD", lo, self.math("MULTIPLY", step, self.math("SUBTRACT", hi, lo)))
        return b

    def exposed(self, e, key, v):
        path = e.get("expose", {}).get(key)
        return self.value(v, "hp:" + json.dumps(path)) if path else float(v)

    def group(self, build):
        """build() run in a node group of its own (it returns one value); the group's output socket in the tree we
        were in. Linking a node costs time in proportion to the tree's size (1000 nodes: 10 s, 2000: 65 s), so
        every mask is its own small tree and the material's tree only mixes them."""
        g = self.subtree(build)
        return self.instance(g)

    def subtree(self, build):
        self.count += 1
        g = bpy.data.node_groups.new(f"{self.prefix}{self.count}", "ShaderNodeTree")
        g.interface.new_socket(name="v", in_out="OUTPUT", socket_type="NodeSocketFloat")
        self.trees.append((self.t, self.attrs, self.x))
        self.t, self.attrs, self.x = g, {}, 0
        try:
            v = build()
            out = self.node("NodeGroupOutput")
            if hasattr(v, "is_output"):
                g.links.new(v, out.inputs[0])
            else:
                val = self.node("ShaderNodeValue")
                val.outputs[0].default_value = float(v)
                g.links.new(val.outputs[0], out.inputs[0])
        finally:
            self.t, self.attrs, self.x = self.trees.pop()
        return g

    def instance(self, g):
        n = self.node("ShaderNodeGroup")
        n.node_tree = g
        return n.outputs[0]

    def gen(self, e):
        if e["gen"] in ("spot", "tile", "mask") and not _exposes(e) and not _has_image(e):
            # shared by every layer that reads the same (a zone, a swatch): one group, instanced
            k = json.dumps({kk: vv for kk, vv in e.items() if kk not in ("blend", "weight", "post", "expose")},
                           sort_keys=True, default=str)
            if k not in self.memo:
                self.memo[k] = self.subtree(lambda: self._gen(e))
            return self.instance(self.memo[k])
        return self._gen(e)

    def spot(self, e):
        p = self.attr("wpos", True)
        out = None
        C, R, soft = e["c"], e["r"], e["soft"]
        if e["line"] and len(C) > 1:
            for a, b, ra, rb in zip(C[:-1], C[1:], R[:-1], R[1:]):
                ba = [b[k] - a[k] for k in range(3)]
                pa = self.vmath("SUBTRACT", p, a)
                h = self.math("DIVIDE", self.vmath("DOT_PRODUCT", pa, ba), max(sum(x * x for x in ba), 1e-18), clamp=True)
                d = self.vmath("LENGTH", self.vmath("SUBTRACT", pa, self.vmath("SCALE", ba, scale=h)))
                rr = self.math("ADD", ra[0], self.math("MULTIPLY", h, rb[0] - ra[0])) if rb[0] != ra[0] else ra[0]
                v = self.ramp(self.math("DIVIDE", d, rr), 1.0, 1.0 - soft)
                out = v if out is None else self.math("MAXIMUM", out, v)
            return out
        for c, r in zip(C, R):
            q = self.vmath("MULTIPLY", self.vmath("SUBTRACT", p, c), [1.0 / x for x in r])
            v = self.ramp(self.vmath("LENGTH", q), 1.0, 1.0 - soft)
            out = v if out is None else self.math("MAXIMUM", out, v)
        return out

    def tile(self, e):
        """paint_patterns.tile_mask: the image on the three axis planes, weighted by |normal|^4; a second, larger copy mixed
        in by a patchy noise."""
        p = self.attr("wpos", True)
        sep = self.node("ShaderNodeSeparateXYZ")
        self._in(sep.inputs[0], self.vmath("ABSOLUTE", self.vmath("NORMALIZE", self.attr("wnrm", True))))
        w = [self.math("POWER", sep.outputs[k], 4.0) for k in range(3)]
        tot = self.math("MAXIMUM", self.math("ADD", self.math("ADD", w[0], w[1]), w[2]), 1e-12)
        ps = self.node("ShaderNodeSeparateXYZ")
        self._in(ps.inputs[0], p)
        im = self.image(e["path"], True)

        def tri(size, off):
            acc = None
            for k, (a, b) in enumerate(((1, 2), (0, 2), (0, 1))):
                if e.get("rotate"):
                    a, b = b, a
                uv = self.node("ShaderNodeCombineXYZ")
                self._in(uv.inputs[0], self.math("ADD", self.math("DIVIDE", ps.outputs[a], size), off))
                self._in(uv.inputs[1], self.math("ADD", self.math("DIVIDE", ps.outputs[b], size), off))
                t = self.node("ShaderNodeTexImage", interpolation="Linear", extension="REPEAT")
                t.image = im
                self._in(t.inputs["Vector"], uv.outputs[0])
                val = self.math("MULTIPLY", t.outputs["Color"], self.math("DIVIDE", w[k], tot))
                acc = val if acc is None else self.math("ADD", acc, val)
            return acc
        val = tri(e["size"], 0.0)
        if e["vary"]:
            k2, kp = e["vary_k"]
            vk = ("vary", id(self.t), kp, e["seed"])
            if vk not in self.memo:
                self.memo[vk] = self.ramp(self.noise(p, kp, 2, e["seed"] + 17), 0.4, 0.6)
            m = self.memo[vk]
            b = tri(e["size"] * k2, 0.37)
            val = self.math("ADD", val, self.math("MULTIPLY", m, self.math("SUBTRACT", b, val)))
        lo, hi = e["range"]
        if (lo, hi) != (0.0, 1.0):
            val = self.math("DIVIDE", self.math("SUBTRACT", val, lo), max(hi - lo, 1e-9), clamp=True)
        return val

    def _gen(self, e):
        g = e["gen"]
        if g == "spot":
            return self.spot(e)
        if g == "tile":
            return self.tile(e)
        if g == "facing":
            if e["dir"] == "grain":  # along the vertex's element, either way
                d = self.math("ABSOLUTE", self.vmath("DOT_PRODUCT", self.vmath("NORMALIZE", self.attr("wnrm", True)),
                                                     self.attr("grain", True)))
            else:
                d = self.vmath("DOT_PRODUCT", self.vmath("NORMALIZE", self.attr("wnrm", True)), e["dir"])
            return self.ramp(d, self.exposed(e, "range0", e["range"][0]), self.exposed(e, "range1", e["range"][1]))
        if g == "axis":
            d = self.math("ADD", self.vmath("DOT_PRODUCT", self.attr("wpos", True), e["dir"]), e["offset"])
            return self.ramp(d, self.exposed(e, "range0", e["range"][0]), self.exposed(e, "range1", e["range"][1]))
        if g == "noise":
            q = self.attr("wpos", True)
            if e["stretch"]:
                q = self.stretch(q, e["stretch"])
            scale = self.exposed(e, "scale", e["scale"])
            if e["warp"]:  # displace the lookup by another noise (3 channels): torn grunge
                wn = self.node("ShaderNodeTexNoise", noise_dimensions="3D")
                self._in(wn.inputs["Vector"], q)
                self._in(wn.inputs["Scale"], self.math("DIVIDE", 1.0, scale) if hasattr(scale, "is_output") else 1.0 / scale)
                wn.inputs["Detail"].default_value = 1
                off = self.vmath("SUBTRACT", wn.outputs["Color"], [0.5, 0.5, 0.5])
                q = self.vmath("ADD", q, self.vmath("SCALE", off, scale=self.math("MULTIPLY", scale, 2 * e["warp"] * 3.0)))
            nk = None if hasattr(scale, "is_output") else ("noise", id(self.t), scale, e["octaves"], e["seed"], e["warp"],
                                                           json.dumps(e["stretch"]))
            if nk is None or nk not in self.memo:  # the same noise read through two ranges (a band) is one node
                v = self.noise(q, scale, e["octaves"], e["seed"])
                if nk is not None:
                    self.memo[nk] = v
            else:
                v = self.memo[nk]
            return self.ramp(v, self.exposed(e, "range0", e["range"][0]), self.exposed(e, "range1", e["range"][1]))
        if g == "tiles":
            n = self.vmath("ABSOLUTE", self.attr("wnrm", True))
            sep = self.node("ShaderNodeSeparateXYZ")
            self._in(sep.inputs[0], n)
            w = [self.math("POWER", sep.outputs[k], 6.0) for k in range(3)]
            tot = self.math("MAXIMUM", self.math("ADD", self.math("ADD", w[0], w[1]), w[2]), 1e-12)
            acc = None
            for k, (dd, ee) in enumerate(e["planes"]):
                u = self.vmath("DOT_PRODUCT", self.attr("wpos", True), dd)
                v = self.vmath("DOT_PRODUCT", self.attr("wpos", True), ee)
                val = self.math("MULTIPLY", self.tiles(u, v, e), self.math("DIVIDE", w[k], tot))
                acc = val if acc is None else self.math("ADD", acc, val)
            return acc
        if g == "cells":
            q = self.attr("wpos", True)
            if e["stretch"]:
                q = self.stretch(q, e["stretch"])
            q = self.vmath("ADD", q, [e["seed"] * 31.7, e["seed"] * 17.3, e["seed"] * 23.9])

            def vor(feature):
                n = self.node("ShaderNodeTexVoronoi", voronoi_dimensions="3D", feature=feature, distance="EUCLIDEAN")
                self._in(n.inputs["Vector"], q)
                n.inputs["Scale"].default_value = 1.0 / e["scale"]
                n.inputs["Randomness"].default_value = e["jitter"]
                return n
            vk = ("vor", id(self.t), e["scale"], e["jitter"], e["seed"], json.dumps(e["stretch"]))
            if vk not in self.memo:  # a dot's shape (distance) and its dice (id) read the same cells
                self.memo[vk] = vor("F1")
            f1 = self.memo[vk]
            if e["mode"] == "edges":
                val = self.math("SUBTRACT", vor("F2").outputs["Distance"], f1.outputs["Distance"])
            elif e["mode"] == "distance":
                val = f1.outputs["Distance"]
            else:
                sep = self.node("ShaderNodeSeparateColor")
                self._in(sep.inputs[0], f1.outputs["Color"])
                val = sep.outputs[0]
            return self.ramp(val, e["range"][0], e["range"][1])
        if g == "rings":  # paint "rings": cos of (distance from the element's axis + its seed + a wobble) / spacing
            sp = e["spacing"]
            wob = self.math("MULTIPLY", self.math("SUBTRACT", self.math("MULTIPLY", self.noise(self.attr("wpos", True), 8 * sp, 2, e["seed"]), 2.0), 1.0),
                            e["warp"] * sp)
            rad = self.vmath("LENGTH", self.attr(e["vec_attr"], True))  # per pixel: circles, not triangle facets
            ph = self.math("DIVIDE", self.math("ADD", self.math("ADD", rad,
                                                                self.math("MULTIPLY", self.attr(e["seed_attr"]), 7.31 * sp)), wob), sp)
            v = self.math("ADD", 0.5, self.math("MULTIPLY", 0.5, self.math("COSINE", self.math("MULTIPLY", ph, 2 * np.pi))))
            return self.ramp(v, e["range"][0], e["range"][1])
        if g == "input":
            x = self.attr(e["attr"])
            if e.get("sign", 1.0) != 1.0:
                x = self.math("MULTIPLY", x, e["sign"])
            if e["range"] is None:
                return x
            return self.ramp(x, self.exposed(e, "range0", e["range"][0]), self.exposed(e, "range1", e["range"][1]))
        if g == "near":
            w = self.exposed(e, "within", e["within"])
            return self.ramp(self.attr(e["attr"]), self.math("ADD", w, e["soft"]), w)
        if g == "mask":
            return self.stack(e["entries"])
        if g == "image":
            m, col = self.decal(e, e, e.get("uv"))
            if e["mirror"]:  # the mirrored placement too: the stronger one wins, colour and all
                m2, col2 = self.decal(e, e["mirrored"], e.get("uv_mirrored"))
                pick = self.math("GREATER_THAN", m2, m)
                mix = self.node("ShaderNodeMix", data_type="RGBA", blend_type="MIX")
                self._in(mix.inputs[0], pick)
                self._in(mix.inputs[6], col)
                self._in(mix.inputs[7], col2)
                col, m = mix.outputs[2], self.math("MAXIMUM", m, m2)
            self.colours[e["key"]] = col
            return m
        raise ValueError(g)

    def image(self, path, data):
        """The image file as a datablock: colour (sRGB) or data (Non-Color: masks read the stored values)."""
        name = f"hp:{Path(path).stem}:{'data' if data else 'srgb'}"
        im = bpy.data.images.get(name)
        # (a saved scene stores the path relative, "//../_images/x.png", and abspath keeps the "..": compared raw, every
        # call on a re-synced scene loaded a NEW copy, x.001, x.002 ..., each one more texture sampler: gp_h6c_s11x had
        # 55 images for 26 files after one re-sync and failed "too many fragment shader texture samplers" = magenta)
        if im is None or os.path.realpath(bpy.path.abspath(im.filepath)) != os.path.realpath(path):
            if im is not None:
                print(f"hp image: reloading {name}: stored {im.filepath!r} != {path!r}", flush=True)
            im = bpy.data.images.load(path, check_existing=False)
            im.name = name
            im.colorspace_settings.name = "Non-Color" if data else "sRGB"
            im.alpha_mode = "STRAIGHT"
        return im

    def decal(self, e, fr, uv_attrs=None):
        """images_project.project + sample as nodes: the decal's u, v from the world position (per pixel; a surface decal's
        from its measured per-vertex attributes), the image clipped outside, times the depth window and the facing
        ramp. Returns (mask, linear colour)."""
        wrap = e.get("wrap", "planar")
        nrm = self.vmath("NORMALIZE", self.attr("wnrm", True))
        cut = None
        if wrap in ("surface", "uv"):  # measured coordinates (geodesic, or the model's atlas); the weight holds depth, facing and reach
            u, v, wgt = (self.attr(a) for a in uv_attrs[:3])
            if len(uv_attrs) == 6:  # the atlas' second coordinate set across its cut and side B's share (images_project.project both=True)
                cut = [self.attr(a) for a in uv_attrs[3:]]
        elif wrap in ("cylinder", "sphere"):  # images_project.wrap_coords
            q = self.vmath("SUBTRACT", self.attr("wpos", True), fr["o"])
            t = self.vmath("DOT_PRODUCT", q, fr["k"])
            x = self.vmath("DOT_PRODUCT", q, fr["dir"])
            y = self.vmath("DOT_PRODUCT", q, fr["right"])
            th = self.math("ARCTAN2", y, x)
            D = self.math("SUBTRACT", self.math("FLOORED_MODULO", self.math("SUBTRACT", th, fr["seam"]), 2 * np.pi),
                          fr["dc"])
            rho = self.math("SQRT", self.math("ADD", self.math("MULTIPLY", x, x), self.math("MULTIPLY", y, y)))
            if wrap == "cylinder":  # on the local cone fitted at the centre (radius r0 + m t)
                m = e.get("m", 0.0)
                s = float(np.sqrt(1 + m * m))
                if e.get("unroll") == "cone":  # fan-cut: angle x the centre's radius, slant distance
                    u = self.math("ADD", self.math("DIVIDE", D, e["su"]) if e["su"] else
                                  self.math("MULTIPLY", D, e["r0"] / e["w"]), 0.5)
                    dt = self.math("SUBTRACT", t, e["ta"])
                    R = self.math("SQRT", self.math("ADD", self.math("MULTIPLY", rho, rho), self.math("MULTIPLY", dt, dt)))
                    v = self.math("ADD", self.math("MULTIPLY", self.math("SUBTRACT", e["Rc"], R), e["sg"] / e["h"]), 0.5)
                else:
                    u = self.math("ADD", self.math("DIVIDE", D, e["su"]) if e["su"] else
                                  self.math("DIVIDE", self.math("MULTIPLY", rho, D), e["w"]), 0.5)
                    v = self.math("ADD", self.math("DIVIDE", t, e["h"]), 0.5)
                err = self.math("DIVIDE", self.math("SUBTRACT", rho, self.math("ADD", e["r0"], self.math("MULTIPLY", t, m))), s)
                nr = self.math("DIVIDE", self.math("ADD", self.math("MULTIPLY", self.vmath("DOT_PRODUCT", nrm, fr["dir"]), x),
                                                   self.math("MULTIPLY", self.vmath("DOT_PRODUCT", nrm, fr["right"]), y)),
                               self.math("MAXIMUM", rho, 1e-12))
                out = self.math("DIVIDE", self.math("SUBTRACT", nr, self.math("MULTIPLY", self.vmath("DOT_PRODUCT", nrm, fr["k"]), m)), s)
            else:
                u = self.math("ADD", self.math("DIVIDE", D, e["su"]) if e["su"] else
                              self.math("DIVIDE", self.math("MULTIPLY", rho, D), e["w"]), 0.5)
                R = self.vmath("LENGTH", q)
                phi = self.math("SUBTRACT", self.math("ARCSINE", self.math("DIVIDE", t, self.math("MAXIMUM", R, 1e-12)),
                                                      clamp=False), e["phic"])
                v = self.math("ADD", self.math("DIVIDE", phi, e["sv"]) if e["sv"] else
                              self.math("DIVIDE", self.math("MULTIPLY", R, phi), e["h"]), 0.5)
                err = self.math("SUBTRACT", R, e["r0"])
                out = self.math("DIVIDE", self.vmath("DOT_PRODUCT", nrm, q), self.math("MAXIMUM", R, 1e-12))
            win = self.ramp(self.math("ABSOLUTE", err), e["depth"], 0.8 * e["depth"])
            wgt = self.math("MULTIPLY", win, self.ramp(out, e["facing"] - 0.15, e["facing"]))
            if e["flip"]:
                u = self.math("SUBTRACT", 1.0, u)
        else:
            p = self.vmath("SUBTRACT", self.attr("wpos", True), fr["c"])
            u = self.math("ADD", self.math("DIVIDE", self.vmath("DOT_PRODUCT", p, fr["right"]), e["w"]), 0.5)
            if e["flip"]:
                u = self.math("SUBTRACT", 1.0, u)
            v = self.math("ADD", self.math("DIVIDE", self.vmath("DOT_PRODUCT", p, fr["up"]), e["h"]), 0.5)
            s = self.math("ABSOLUTE", self.vmath("DOT_PRODUCT", p, fr["dir"]))
            win = self.ramp(s, e["depth"], 0.8 * e["depth"])
            wgt = self.math("MULTIPLY", win, self.ramp(self.vmath("DOT_PRODUCT", nrm, fr["dir"]),
                                                       e["facing"] - 0.15, e["facing"]))
        def sample(u, v):
            uv = self.node("ShaderNodeCombineXYZ")
            self._in(uv.inputs[0], u)
            self._in(uv.inputs[1], v)

            def tex(data):
                n = self.node("ShaderNodeTexImage", interpolation="Cubic" if not data else "Linear", extension="CLIP")
                n.image = self.image(e["path"], data)
                n["hp_px_m"] = image_px_m(e, n.image.size)   # (s14) the bake prefilters images finer than its samples
                self._in(n.inputs["Vector"], uv.outputs[0])
                return n
            col = tex(False)
            ch = e["channel"]
            inside = self.math("MULTIPLY", self.math("MULTIPLY", self.math("GREATER_THAN", u, 0.0), self.math("LESS_THAN", u, 1.0)),
                               self.math("MULTIPLY", self.math("GREATER_THAN", v, 0.0), self.math("LESS_THAN", v, 1.0)))
            if ch == "coverage":
                val = inside
            elif ch == "alpha":
                val = col.outputs["Alpha"]
            else:
                data = tex(True)
                if ch == "luma":
                    sep = self.node("ShaderNodeSeparateColor")
                    self._in(sep.inputs[0], data.outputs["Color"])
                    val = self.math("ADD", self.math("ADD", self.math("MULTIPLY", sep.outputs[0], 0.2126),
                                                     self.math("MULTIPLY", sep.outputs[1], 0.7152)),
                                    self.math("MULTIPLY", sep.outputs[2], 0.0722))
                else:
                    sep = self.node("ShaderNodeSeparateColor")
                    self._in(sep.inputs[0], data.outputs["Color"])
                    val = sep.outputs["rgb".index(ch)]
                val = self.math("MULTIPLY", val, inside)
            return val, col.outputs["Color"]
        val, colour = sample(u, v)
        if cut is not None:  # across the atlas' cut: both sides' samples, mixed by side B's share
            val2, colour2 = sample(cut[0], cut[1])
            val = self.math("ADD", self.math("MULTIPLY", val, self.math("SUBTRACT", 1.0, cut[2])), self.math("MULTIPLY", val2, cut[2]))
            mix = self.node("ShaderNodeMix", data_type="RGBA", blend_type="MIX")
            self._in(mix.inputs[0], cut[2])
            self._in(mix.inputs[6], colour)
            self._in(mix.inputs[7], colour2)
            colour = mix.outputs[2]
        return self.math("MULTIPLY", val, wgt), colour

    def tiles(self, u, w, e):
        """paint_patterns._tiles on one plane: running bond, rows shifted by offset (or at random), joints gap wide."""
        L, H = e["size"]
        row = self.math("FLOOR", self.math("DIVIDE", w, H))
        if e["offset"] == "random":
            wn = self.node("ShaderNodeTexWhiteNoise", noise_dimensions="1D")
            self._in(wn.inputs["W"], self.math("ADD", row, e["seed"] * 7.13 + 0.5))
            shift = wn.outputs["Value"]
        else:
            shift = self.math("MULTIPLY", row, float(e["offset"]))
        uu = self.math("ADD", self.math("DIVIDE", u, L), shift)
        col = self.math("FLOOR", uu)
        if e["mode"] == "id":
            wn = self.node("ShaderNodeTexWhiteNoise", noise_dimensions="3D")
            cmb = self.node("ShaderNodeCombineXYZ")
            self._in(cmb.inputs[0], col)
            self._in(cmb.inputs[1], row)
            cmb.inputs[2].default_value = e["seed"] * 3.7 + 0.5
            self._in(wn.inputs["Vector"], cmb.outputs[0])
            return wn.outputs["Value"]
        fu = self.math("SUBTRACT", uu, col)
        fw = self.math("SUBTRACT", self.math("DIVIDE", w, H), row)
        d = self.math("MINIMUM", self.math("MINIMUM", self.math("MULTIPLY", fu, L),
                                           self.math("MULTIPLY", self.math("SUBTRACT", 1.0, fu), L)),
                      self.math("MINIMUM", self.math("MULTIPLY", fw, H),
                                self.math("MULTIPLY", self.math("SUBTRACT", 1.0, fw), H)))
        edge = self.ramp(d, e["gap"] / 2, e["gap"] / 2 + max(e["bevel"], 1e-6))
        return self.math("SUBTRACT", 1.0, edge) if e["mode"] == "gaps" else edge

    def stack(self, entries):
        m = None
        for e in entries:
            if e["gen"] is None:
                m = self.post(1.0 if m is None else m, e["post"])
                continue
            g = self.post(self.gen(e), e["post"])
            if m is None:
                m = g
                continue
            b = self.blend(e["blend"], m, g)
            w = e["weight"]
            m = self.math("ADD", m, self.math("MULTIPLY", self.math("SUBTRACT", b, m), w), clamp=True)
        return 1.0 if m is None else m


def _exposes(e):
    return bool(e.get("expose")) or any(_exposes(s) for s in e.get("entries") or [])


def _has_image(e):
    return e.get("gen") == "image" or any(_has_image(s) for s in e.get("entries") or [])


def _drop_groups(prefix):
    for g in list(bpy.data.node_groups):
        if g.name.startswith(prefix):
            bpy.data.node_groups.remove(g)


def _layer_mask(N, ly):
    """A layer's mask, in a group of its own unless it carries an image's colours out (those stay in the tree)."""
    if any(_has_image(e) for e in ly["entries"]):
        return N.stack(ly["entries"])
    return N.group(lambda: N.stack(ly["entries"]))


MIX = {"mix": "MIX", "multiply": "MULTIPLY", "screen": "SCREEN", "overlay": "OVERLAY", "soft_light": "SOFT_LIGHT"}


def _paint_material(part, base, layers, quantiles, prog_hash, packing, show=None, pre=None):
    """A part's material: its base channels, then every layer on it mixed in by opacity x mask. show: a layer
    name: the material shows only that layer's mask, glowing orange 0..1 on grey clay (0 where the layer isn't on
    this part). A material's name shows its first sub-layer (its main coverage)."""
    name = f"part:{part}"
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if show is None and m.get("hp_prog") == prog_hash:
        return m
    if show is not None:
        m.use_nodes = True
        t = m.node_tree
        t.nodes.clear()
        _drop_groups(f"hpm:{part}:")
        N = _Nodes(t, quantiles, packing, f"hpm:{part}:")
        ly = next((ly for ly in layers if ly["name"] == show or ly["name"].startswith(show + ":")), None)
        mask = _layer_mask(N, ly) if ly else 0.0
        # lit grey clay, the mask glowing orange on it: the shape reads where the mask is 0
        bsdf = N.node("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = (0.18, 0.18, 0.18, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.8
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.35, 0.05, 1.0)
        if ly:
            N._in(bsdf.inputs["Emission Strength"], N.math("MULTIPLY", N.math("MAXIMUM", N.math("MINIMUM", mask, 1.0), 0.0), 2.5))
        out = N.node("ShaderNodeOutputMaterial")
        t.links.new(bsdf.outputs[0], out.inputs[0])
        m["hp_prog"] = "debug"
        return m
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    _drop_groups(f"hpm:{part}:")
    N = _Nodes(t, quantiles, packing, f"hpm:{part}:")
    col = N.node("ShaderNodeRGB").outputs[0]
    col.default_value = (*_lin(base["color"]), 1.0)
    ch = {"roughness": float(base["roughness"]), "metallic": float(base["metallic"]),
          "specular": float(base["specular"])}
    if pre:  # the base as composited per vertex from the pre layers (paint_apply.precomposite): linear rgb, roughness, specular
        cmb = N.node("ShaderNodeCombineColor")
        for k in range(3):
            N._in(cmb.inputs[k], N.attr(pre[k]))
        col = cmb.outputs[0]
        ch["roughness"], ch["specular"] = N.attr(pre[3]), N.attr(pre[4])
    height = None  # painted relief (paint_apply.bump): the layers' height x mask, summed (m)
    blink = None   # a switch on the blink-faded layers (crease line, lid occlusion)
    detail = None  # a switch on the tiling micro-detail layers: the export's bakes turn them off (they ship as tiling maps)
    for i, ly in enumerate(layers):
        N.x = 400 * (i + 1)
        mask = _layer_mask(N, ly)
        if ly.get("detail"):
            if detail is None:
                dn = N.node("ShaderNodeValue", name="hp_detail", label="hp_detail")
                dn.outputs[0].default_value = 1.0
                detail = dn.outputs[0]
            mask = N.math("MULTIPLY", mask, detail)
        if ly.get("blink"):   # (skin_layers: the crease line and the lid's occlusion) the export bakes them apart: one
            if blink is None:  # switch, 0 for the base colour without them (the engine fades them by 1 - eyeBlink)
                bn = N.node("ShaderNodeValue", name="hp_blink", label="hp_blink")
                bn.outputs[0].default_value = 1.0
                blink = bn.outputs[0]
            mask = N.math("MULTIPLY", mask, blink)
        if ly.get("height"):
            hm = N.math("MULTIPLY", N.math("MAXIMUM", N.math("MINIMUM", mask, 1.0), 0.0), ly["height"]) \
                if not isinstance(mask, float) else ly["height"] * mask
            height = hm if height is None else N.math("ADD", height, hm)
        op = N.value(ly["opacity"], "hp:" + json.dumps(ly["expose"]["opacity"])) if "opacity" in ly["expose"] else ly["opacity"]
        a = N.math("MULTIPLY", op, mask if not isinstance(mask, float) else mask)
        a = N.math("MAXIMUM", N.math("MINIMUM", a, 1.0), 0.0)
        for c, v in ly["channels"].items():
            if c == "color" and v == "image":  # the picture's own colours
                mix = N.node("ShaderNodeMix", data_type="RGBA", blend_type=MIX[ly.get("mix", "mix")])
                N._in(mix.inputs[0], a)
                N._in(mix.inputs[6], col)
                N._in(mix.inputs[7], N.colours[ly["color_from"]])
                col = mix.outputs[2]
            elif c == "color":
                mix = N.node("ShaderNodeMix", data_type="RGBA", blend_type=MIX[ly.get("mix", "mix")])
                N._in(mix.inputs[0], a)
                N._in(mix.inputs[6], col)
                if "color" in ly["expose"]:  # a named node a person can change (pull reads it back)
                    rgb = N.node("ShaderNodeRGB")
                    rgb.outputs[0].default_value = (*_lin(v), 1.0)
                    rgb.name = rgb.label = "hp:" + json.dumps(ly["expose"]["color"])
                    rgb["hp_set"] = list(rgb.outputs[0].default_value)[:3]
                    N._in(mix.inputs[7], rgb.outputs[0])
                else:  # a constant on the socket: no node (Cycles keeps every leaf node's value on its stack)
                    mix.inputs[7].default_value = (*_lin(v), 1.0)
                col = mix.outputs[2]
            else:
                ch[c] = N.math("ADD", ch[c], N.math("MULTIPLY", a, N.math("SUBTRACT", float(v), ch[c])))
    N.x += 400
    bsdf = N.node("ShaderNodeBsdfPrincipled")
    out = N.node("ShaderNodeOutputMaterial")
    N._in(bsdf.inputs["Base Color"], col)
    N._in(bsdf.inputs["Roughness"], ch["roughness"])
    N._in(bsdf.inputs["Metallic"], ch["metallic"])
    N._in(bsdf.inputs["Specular IOR Level"], ch["specular"])
    tr, al = float(base.get("transmission", 0.0)), float(base.get("alpha", 1.0))
    if tr > 0:  # glass: light through it (EEVEE refracts with ray tracing; dithered so it sorts per pixel)
        bsdf.inputs["Transmission Weight"].default_value = tr
        bsdf.inputs["IOR"].default_value = float(base.get("ior", 1.45))
        m.use_raytrace_refraction = True
        m.surface_render_method = "DITHERED"
    if float(base.get("subsurface", 0.0)) > 0:  # skin: light scattered under the surface (red bleeds at the
        # ears, nose and shadow edges); radius per channel in m x scale
        bsdf.inputs["Subsurface Weight"].default_value = float(base["subsurface"])
        bsdf.inputs["Subsurface Radius"].default_value = base.get("subsurface_radius", [1.0, 0.35, 0.2])
        bsdf.inputs["Subsurface Scale"].default_value = float(base.get("subsurface_scale", 0.004))
        m["hp_skin"] = 1
    if float(base.get("coat", 0.0)) > 0:  # a second, tighter highlight (skin's oily film; lacquer)
        bsdf.inputs["Coat Weight"].default_value = float(base["coat"])
        bsdf.inputs["Coat Roughness"].default_value = float(base.get("coat_roughness", 0.1))
    if float(base.get("sheen", 0.0)) > 0:  # soft light at grazing angles (vellus hair, velvet)
        bsdf.inputs["Sheen Weight"].default_value = float(base["sheen"])
        bsdf.inputs["Sheen Roughness"].default_value = float(base.get("sheen_roughness", 0.5))
    if al < 1:  # see-through by coverage (a fade, a gauze curtain)
        bsdf.inputs["Alpha"].default_value = al
        m.surface_render_method = "BLENDED"
    if height is not None:  # shading shows the relief; the export bakes the height itself (_emit "height")
        hn = N.node("ShaderNodeMath", operation="ADD", name="hp_height")
        N._in(hn.inputs[0], height)
        hn.inputs[1].default_value = 0.0
        bump = N.node("ShaderNodeBump")
        bump.inputs["Distance"].default_value = 1.0
        t.links.new(hn.outputs[0], bump.inputs["Height"])
        t.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        t.links.new(bump.outputs["Normal"], bsdf.inputs["Coat Normal"])  # the film lies on the same relief
    t.links.new(bsdf.outputs[0], out.inputs[0])
    if float(base.get("thickness", 0.0)) > 0 and "Thickness" in out.inputs:  # EEVEE: subsurface light crosses
        tv = N.node("ShaderNodeValue")  # what is thinner than this (m): back-lit ears and nostrils glow
        tv.outputs[0].default_value = float(base["thickness"])
        t.links.new(tv.outputs[0], out.inputs["Thickness"])
        m.thickness_mode = "SLAB"
        m.use_thickness_from_shadow = True
    used = material_attributes(t)
    if len(used) > MAX_ATTRS:  # EEVEE won't compile it: the part renders magenta with no error a job sees
        raise RuntimeError(f"material {name}: reads {len(used)} vertex attributes, EEVEE takes at most {MAX_ATTRS} "
                           f"(it renders magenta): {sorted(used)}")
    files = {}
    for im in material_images(t):
        files.setdefault((os.path.realpath(bpy.path.abspath(im.filepath)), im.colorspace_settings.name), []).append(im.name)
    dup = {f: n for f, n in files.items() if len(n) > 1}
    if dup:  # every copy is one more texture sampler: past the GPU's limit the material renders magenta
        raise RuntimeError(f"material {name}: one image file loaded as several datablocks (one sampler each): {dup}")
    m["hp_prog"] = prog_hash
    return m


def material_images(tree, seen=None) -> set:
    """Image datablocks a node tree samples, its node groups included."""
    seen = set() if seen is None else seen
    out = set()
    for n in tree.nodes:
        if n.type == "TEX_IMAGE" and n.image:
            out.add(n.image)
        elif n.type == "GROUP" and n.node_tree and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            out |= material_images(n.node_tree, seen)
    return out


MAX_ATTRS = 14  # = paintnodes.MAX_ATTRS (measured on Blender 5.1.2: 15 fails "uses too many attributes")


def material_attributes(tree, seen=None) -> set:
    """Distinct geometry attribute names a node tree reads, its node groups included."""
    seen = set() if seen is None else seen
    out = set()
    for n in tree.nodes:
        if n.type == "ATTRIBUTE" and n.attribute_type == "GEOMETRY" and n.attribute_name:
            out.add(n.attribute_name)
        elif n.type == "GROUP" and n.node_tree and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            out |= material_attributes(n.node_tree, seen)
    return out


def _mesh(name, path):
    z = np.load(path)
    return _mesh_from(name, z["verts"], z["faces"], z["normals"] if "normals" in z else None)


def _mesh_from(name, verts, faces, normals=None):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    me.loops.add(faces.size)
    me.loops.foreach_set("vertex_index", faces.astype(np.int32).ravel())
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", np.arange(0, faces.size, 3, dtype=np.int32))
    me.update()
    me.shade_smooth()
    if normals is not None:
        me.normals_split_custom_set_from_vertices(normals.astype(np.float64))
    return me


def _split(path, subset):
    """An object's mesh arrays as two sets of faces: those touching `subset` (vertex indices; None = all: to bake)
    and the rest (occluders only). Returns (V, N, target faces, rest faces)."""
    z = np.load(path)
    V, F, N = z["verts"], z["faces"], z["normals"]
    if subset is None:
        return V, N, F, F[:0]
    mark = np.zeros(len(V), bool)
    mark[np.asarray(subset, np.int64)] = True
    hit = mark[F].any(1)
    return V, N, F[hit], F[~hit]


def _compact(V, N, F):
    used = np.unique(F)
    remap = np.full(len(V), -1, np.int64)
    remap[used] = np.arange(len(used))
    return V[used], N[used], remap[F], used


def _paint_sum(v):
    """What a hand-painted attribute held when the sync wrote it: pull counts it as painted only if it changed."""
    import hashlib
    return hashlib.sha1(np.round(np.asarray(v, np.float32), 3).tobytes()).hexdigest()[:16]


def _inputs(me, path):
    """Per-vertex paint inputs (ao, sky, distances, world position and normal...) as mesh attributes; masks to
    paint by hand ("hp_paint:<layer>") as colour attributes for Vertex Paint (white = 1)."""
    z = np.load(path)
    for k in z.files:
        a = z[k].astype(np.float32)
        if k.startswith("hp_paint:"):
            at = me.color_attributes.new(k, "FLOAT_COLOR", "POINT")
            rgba = np.ones((len(a), 4), np.float32)
            rgba[:, :3] = a[:, None]
            at.data.foreach_set("color", rgba.ravel())
            me[f"hp_sum:{k[9:]}"] = _paint_sum(a)
            me.color_attributes.active_color = at
            continue
        if a.ndim == 2 and a.shape[1] == 4:  # a pack of four scalars (paintnodes.PACK): rgb + alpha, read raw
            at = me.attributes.new(k, "FLOAT_COLOR", "POINT")
            at.data.foreach_set("color", a.ravel())
        elif a.ndim == 2:
            at = me.attributes.new(k, "FLOAT_VECTOR", "POINT")
            at.data.foreach_set("vector", a.ravel())
        else:
            at = me.attributes.new(k, "FLOAT", "POINT")
            at.data.foreach_set("value", a)


def _matrix(m):
    return Matrix([list(r) for r in m])


def _srgb(c):
    return [12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055 for x in c[:3]]


def pull(job):
    _open(job["blend"], job.get("live"))
    bpy.context.view_layer.update()  # a live session's moves reach matrix_world only after an update
    moved, params = {}, {}
    for ob in bpy.data.objects:
        if ob.get("hp_instance") and ob.get("hp_matrix"):
            spec_m = np.array(ob["hp_matrix"]).reshape(4, 4)
            now = np.array(ob.matrix_world)
            if np.abs(now - spec_m).max() > 1e-5:
                moved[ob["hp_instance"]] = now.tolist()
    decals = {}
    for ob in bpy.data.objects:  # decal gizmos a person moved, turned or scaled since the sync stamped them
        if ob.get("hp_decal") is not None and ob.get("hp_set") is not None:
            was = np.array(ob["hp_set"]).reshape(4, 4)
            now = np.array(ob.matrix_world)
            if np.abs(now - was).max() > 1e-5:
                decals[ob["hp_decal"]] = {"was": was.tolist(), "now": now.tolist()}
    for m in bpy.data.materials:  # paint numbers exposed as named nodes; the same layer can sit in several parts
        if not m.name.startswith("part:") or not m.node_tree:
            continue
        nodes = list(m.node_tree.nodes)  # masks live in node groups named after the part
        for g in bpy.data.node_groups:
            if g.name.startswith(f"hpm:{m.name[5:]}:"):
                nodes += list(g.nodes)
        for n in nodes:
            if not n.name.startswith("hp:"):
                continue
            v = n.outputs[0].default_value
            was = n.get("hp_set")
            if was is not None:  # untouched since the spec set it: not an edit (the spec may have moved on since)
                now = list(v)[:3] if n.type == "RGB" else [float(v)]
                was = list(was) if n.type == "RGB" else [float(was)]
                if max(abs(a - b) for a, b in zip(now, was)) < 1e-5:
                    continue
            params.setdefault(n.name[3:], []).append(
                [round(float(x), 4) for x in _srgb(v)] if n.type == "RGB" else round(float(v), 5))
    import blender_cloth
    json.dump({"moved": moved, "params": params, "painted": _pull_painted(os.path.dirname(job["out"])),
               "decals": decals, "hair": blender_hair.read(),
               "cloth": blender_cloth.read(os.path.dirname(job["out"]))}, open(job["out"], "w"))


def _pull_painted(folder):
    """Hand-painted masks: for every layer whose "hp_paint:<layer>" attribute changed on any object since the sync
    wrote it, every object's points (world position and normal where it stands, value, voxel) in one file."""
    found = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH" or ob.get("hp_key") is None:
            continue
        me = ob.data
        for at in me.color_attributes:
            if not at.name.startswith("hp_paint:") or "wpos" not in me.attributes:
                continue
            c = np.empty(len(at.data) * 4, np.float32)
            at.data.foreach_get("color", c)
            val = c.reshape(-1, 4)[:, :3].mean(1)
            if at.domain == "CORNER":  # one made by hand: average each vertex's corners
                vi = np.empty(len(me.loops), np.int32)
                me.loops.foreach_get("vertex_index", vi)
                val = np.bincount(vi, val, len(me.vertices)) / np.maximum(np.bincount(vi, None, len(me.vertices)), 1)
            ly = at.name[9:]
            found.setdefault(ly, []).append((me, val, _paint_sum(val) != me.get(f"hp_sum:{ly}"),
                                             float(ob.get("hp_voxel", 0.01))))
    out = {}
    for i, (ly, items) in enumerate(found.items()):
        if not any(changed for _, _, changed, _ in items):
            continue
        P, N, V, S = [], [], [], []
        for me, val, _, vx in items:
            for key, dst in (("wpos", P), ("wnrm", N)):
                a = np.empty(len(me.vertices) * 3, np.float32)
                me.attributes[key].data.foreach_get("vector", a)
                dst.append(a.reshape(-1, 3))
            V.append(val)
            S.append(np.full(len(val), vx, np.float32))
        f = os.path.join(folder, f"painted{i}.npz")
        np.savez(f, pos=np.concatenate(P), nrm=np.concatenate(N), val=np.concatenate(V), spacing=np.concatenate(S))
        out[ly] = f
    return out


def _decals(decals):
    """Every image decal as a wire gizmo (collection "decals", never rendered or baked): images_gizmo.gizmo's outline at
    its matrix, which is stamped as "hp_set" so a pull reports only what a person moved, turned or scaled."""
    coll = _coll("decals")
    want = {d["path"]: d for d in decals}
    for ob in list(bpy.data.objects):
        if ob.get("hp_decal") is not None and ob["hp_decal"] not in want:
            me = ob.data
            bpy.data.objects.remove(ob)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    have = {ob["hp_decal"]: ob for ob in bpy.data.objects if ob.get("hp_decal") is not None}
    for p, d in want.items():
        shape = json.dumps([d["verts"], d["edges"]])
        ob = have.get(p)
        if ob is None or ob.get("hp_shape") != shape:
            me = bpy.data.meshes.new(d["name"])
            me.from_pydata([tuple(v) for v in d["verts"]], [tuple(e) for e in d["edges"]], [])
            if ob is None:
                ob = bpy.data.objects.new(d["name"], me)
                ob["hp_decal"] = p
                coll.objects.link(ob)
            else:
                old, ob.data = ob.data, me
                if old.users == 0:
                    bpy.data.meshes.remove(old)
            ob["hp_shape"] = shape
        ob.matrix_world = _matrix(d["matrix"])
        ob["hp_set"] = [float(v) for r in d["matrix"] for v in r]
        ob.hide_render = True
        ob.display_type = "WIRE"
        ob.show_in_front = True


def sync(job):
    _open(job["blend"], job.get("live"))
    prog = job.get("program")
    rebuilt = []
    if prog:
        ph = job["prog_hash"]
        for part, base in job["bases"].items():
            h = ph.get(part) if isinstance(ph, dict) else ph  # per part: only parts whose layers changed rebuild
            m = bpy.data.materials.get(f"part:{part}")
            if m is None or m.get("hp_prog") != h:
                rebuilt.append(part)
            _paint_material(part, base, [ly for ly in prog["layers"] if part in ly["parts"] or "*" in ly["parts"]],
                            prog["quantiles"], h, prog["packing"].get(part, {}), pre=(prog.get("pre") or {}).get(part))
    print("@@rebuilt", json.dumps(rebuilt))
    parts = _coll("parts")
    insts = _coll("instances")
    want = {o["key"]: o for o in job["objects"]}
    for ob in list(bpy.data.objects):  # objects whose content changed or that are gone
        key = ob.get("hp_key")
        if key is not None and (key not in want or ob.get("hp_hash") != want[key]["hash"]):
            me = ob.data
            bpy.data.objects.remove(ob)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    have = {ob.get("hp_key") for ob in bpy.data.objects}
    made = []
    for key, o in want.items():
        if key in have:
            continue
        me = _mesh(key, o["mesh"])
        if o.get("inputs"):
            _inputs(me, o["inputs"])
        ob = bpy.data.objects.new(key, me)
        ob["hp_key"], ob["hp_hash"], ob["hp_part"], ob["hp_voxel"] = key, o["hash"], o["part"], o["voxel"]
        ob.data.materials.append(bpy.data.materials.get(f"part:{o['part']}") or _material(o["part"], o["color"]))
        (_coll(f"prefab:{o['prefab']}", hide=True) if o.get("prefab") else parts).objects.link(ob)
        made.append(key)
    for c in list(bpy.data.collections):  # prefabs that are gone
        if c.name.startswith("prefab:") and not c.objects:
            bpy.data.collections.remove(c)
    keep = {i["name"] for i in job["instances"]}
    for ob in list(bpy.data.objects):
        if ob.get("hp_instance") and ob["hp_instance"] not in keep:
            bpy.data.objects.remove(ob)
    by_inst = {ob["hp_instance"]: ob for ob in bpy.data.objects if ob.get("hp_instance")}
    for i in job["instances"]:
        ob = by_inst.get(i["name"])
        if ob is None:
            ob = bpy.data.objects.new(i["name"], None)
            ob["hp_instance"] = i["name"]
            insts.objects.link(ob)
        ob.instance_type = "COLLECTION"
        ob.instance_collection = bpy.data.collections[f"prefab:{i['prefab']}"]
        ob["hp_prefab"] = i["prefab"]
        ob.matrix_world = _matrix(i["matrix"])
        ob["hp_matrix"] = [v for r in i["matrix"] for v in r]
    _decals(job.get("decals") or [])
    for key in ("prefab",):  # prefab collections excluded from the view layer (they show through instances)
        for c in bpy.data.collections:
            if c.name.startswith("prefab:"):
                lc = bpy.context.view_layer.layer_collection.children.get(c.name)
                if lc is not None:
                    lc.exclude = True
    if job.get("hair"):
        made += blender_hair.show(job["hair"])
    if job.get("cloth") is not None:  # simulated garments (cloth.py): meshes, not fields
        import blender_cloth
        made += blender_cloth.show(job["cloth"])
    if "lashes" in job:  # eyelash ribbons (lashes.py): a mesh, not a field
        import blender_lashes
        made += blender_lashes.show(job["lashes"])
    bpy.context.scene.render.engine = "BLENDER_EEVEE"
    if not job.get("live"):  # no scene.blend1 (the scene is derived, the spec is the source); a person's own
        bpy.context.preferences.filepaths.save_version = 0  # Blender keeps its preferences
    bpy.ops.wm.save_as_mainfile(filepath=job["blend"], compress=False)
    print("@@made", json.dumps(made))


def _clip_material(m, planes):
    """Everything of this material beyond any plane ([point, normal]: the side the normal points into) renders
    transparent: a section view without touching the meshes."""
    nt = m.node_tree
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None) or \
        next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out is None or not out.inputs["Surface"].is_linked:
        return
    src = out.inputs["Surface"].links[0].from_socket
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    cut = None
    for p, n in planes:
        sub = nt.nodes.new("ShaderNodeVectorMath")
        sub.operation = "SUBTRACT"
        nt.links.new(geo.outputs["Position"], sub.inputs[0])
        sub.inputs[1].default_value = p
        dot = nt.nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        nt.links.new(sub.outputs["Vector"], dot.inputs[0])
        dot.inputs[1].default_value = n
        gt = nt.nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        nt.links.new(dot.outputs["Value"], gt.inputs[0])
        gt.inputs[1].default_value = 0.0
        if cut is None:
            cut = gt.outputs[0]
        else:
            mx = nt.nodes.new("ShaderNodeMath")
            mx.operation = "MAXIMUM"
            nt.links.new(cut, mx.inputs[0])
            nt.links.new(gt.outputs[0], mx.inputs[1])
            cut = mx.outputs[0]
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(cut, mix.inputs["Fac"])
    nt.links.new(src, mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    m.surface_render_method = "DITHERED"
    m.use_transparent_shadow = True  # what's cut away casts no shadow (the roof over a floor plan)


RENDER_SAMPLES = 64  # EEVEE's default
RT_SCALE = 1


def _light_rig(scene, lt, job, base):
    """The job's (or one view's) lighting: view transform, look, exposure, world and the suns (+ windows). Any rig
    already made (hp_sun* / hp_window*) is removed first, so every view of one Blender session can carry its own
    "lighting" (a render per view in a fresh Blender cost a scene load, a groom build and a shader compile: ~70 s a frame
    on NICO-TOP, 2026-10-16). base: the scene's own (view transform, look, exposure) before any rig, restored first."""
    for ob in list(bpy.data.objects):
        if ob.name.startswith(("hp_sun", "hp_window")) and ob.type == "LIGHT":
            ld = ob.data
            bpy.data.objects.remove(ob)
            if ld.users == 0:
                bpy.data.lights.remove(ld)
    for c in list(bpy.data.collections):   # (a window's light-linking receivers from an earlier view's rig)
        if c.name.startswith(("hp_window", "hp_sun")) and c.name.endswith("_receivers"):
            bpy.data.collections.remove(c)
    vs = scene.view_settings
    vs.view_transform = base[0]
    try:
        vs.look = base[1]
    except TypeError:
        pass
    vs.exposure = base[2]
    # lt: a style's look preset (spec["style"]["look"]): key/fill/rim suns, world, view
    # "view": the view transform (AgX by default; "Khronos PBR Neutral" keeps albedo hue and saturation, as glTF
    # viewers show an export: AgX rolled lit skin off to V 0.78 whatever its colour)
    scene.view_settings.view_transform = "Standard" if job.get("flat") else lt.get("view", "AgX")
    if lt.get("look") and not job.get("flat"):
        try:
            scene.view_settings.look = lt["look"]
        except TypeError:  # names differ between Blender versions ("AgX - Punchy" / "Punchy")
            scene.view_settings.look = lt["look"].split(" - ")[-1]
    if "exposure" in lt:
        scene.view_settings.exposure = float(lt["exposure"])
    scene.world = scene.world or bpy.data.worlds.new("w")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    wc = (lt.get("world") or {})
    bg.inputs["Color"].default_value = (*_lin(wc.get("color", [0.77, 0.81, 0.86])), 1)
    bg.inputs["Strength"].default_value = float(wc.get("strength", 0.6))
    lights = lt.get("lights") or [{"dir": job.get("sun", [-0.4, -0.7, 0.6]), "energy": 3.5, "angle": 3.0}]
    for i, L in enumerate(lights):  # each a sun: "dir" points from the model toward the light
        ld = bpy.data.lights.new(f"hp_sun{i}", "SUN")
        ld.energy, ld.angle = float(L.get("energy", 3.5)), np.radians(float(L.get("angle", 3.0)))
        ld.color = _lin(L.get("color", [1.0, 1.0, 1.0]))
        if job.get("clip") or L.get("shadow") is False:  # a section: what's cut away would still cast the
            ld.use_shadow = False  # sun's shadow (EEVEE's shadow pass doesn't see the clip)
        # a game's shadow map: its texel (m, the first cascade of a sun at 1-3 m view: 2048 px over ~5-8 m, 2.5-4 mm) and
        # its PCF filter; EEVEE's virtual shadow maps resolve sub-mm card holes, which a few TAA samples left as grain
        if "shadow_res" in L and hasattr(ld, "shadow_maximum_resolution"):
            ld.shadow_maximum_resolution = float(L["shadow_res"])
        if "shadow_filter" in L and hasattr(ld, "shadow_filter_radius"):
            ld.shadow_filter_radius = float(L["shadow_filter"])
        if "diffuse" in L:  # a highlight-only light (a catchlight: its window reflects, the sun itself lights nothing)
            ld.diffuse_factor = float(L["diffuse"])
            # (and nothing THROUGH the skin either: transmission / volume default to 1, and NVIDIA's EEVEE lit the skin's
            # transmission with a "diffuse 0" catchlight: red pin-dots on its side of the face, ears, neck; AMD's showed none)
            for k in ("transmission_factor", "volume_factor"):
                if hasattr(ld, k):
                    setattr(ld, k, min(getattr(ld, k), float(L["diffuse"])))
        if "specular" in L:  # a fill that lights without its own highlight (two round catchlights in an eye: a toy)
            ld.specular_factor = float(L["specular"])
        sun = bpy.data.objects.new(f"hp_sun{i}", ld)
        scene.collection.objects.link(sun)
        if job.get("engine") == "cycles" and float(L.get("angle", 3.0)) > 20.0:   # (Cycles reflects a broad sun's whole
            sun.visible_glossy = False   # disc: big grey patches over the irises in the cornea; EEVEE's soft highlight kept)
        sun.rotation_euler = Vector(L["dir"]).to_track_quat("Z", "Y").to_euler()
        if L.get("receivers") and not L.get("window"):   # light linking on the sun itself: ONLY these parts see it (a
            # highlight-only skin key: the photo's skin sheen comes from its key light, but a specular sun on the eyes
            # lays its disc in the cornea; the eyes keep their own catch window)
            rc = bpy.data.collections.new(f"hp_sun{i}_receivers")
            for ob in list(scene.objects):
                if ob.get("hp_part") in L["receivers"]:
                    rc.objects.link(ob)
            sun.light_linking.receiver_collection = rc
        if L.get("window"):  # the light's HIGHLIGHT comes from a rectangle (a window, a soft box) instead of the sun's
            # disc: the sun keeps the diffuse light and shadows; an area light of the same irradiance at the target
            # gives only the reflection (P = 4 pi S d^2)
            w = L["window"]
            size, dist = w.get("size", [1.0, 1.4]), float(w.get("distance", 2.5))
            ld.specular_factor = 0.0
            al = bpy.data.lights.new(f"hp_window{i}", "AREA")
            al.shape, al.size, al.size_y = "RECTANGLE", float(size[0]), float(size[1])
            al.energy = 4 * np.pi * float(L.get("energy", 3.5)) * dist ** 2 * float(w.get("gain", 1.0))
            al.color, al.diffuse_factor, al.use_shadow = ld.color, 0.0, False
            for k in ("transmission_factor", "volume_factor"):   # (the reflection only: see "diffuse" above)
                if hasattr(al, k):
                    setattr(al, k, 0.0)
            ao = bpy.data.objects.new(f"hp_window{i}", al)
            scene.collection.objects.link(ao)
            dv = Vector(L["dir"]).normalized()
            ao.location = Vector(w.get("target", lt.get("target", [0, 0, 0]))) + dv * dist
            ao.rotation_euler = dv.to_track_quat("Z", "Y").to_euler()
            if w.get("receivers"):   # light linking: ONLY these parts see the window (a catchlight window for the
                # eyes mirrored as a hard rectangle on every glossy skin / brow / lash patch: the "wet streaks" on all heads)
                rc = bpy.data.collections.new(f"hp_window{i}_receivers")
                for ob in list(scene.objects):
                    if ob.get("hp_part") in w["receivers"]:
                        rc.objects.link(ob)
                ao.light_linking.receiver_collection = rc


def _shape_pose(path):
    """Each scene mesh of a posed part takes the move of the nearest posed point of its part (the export-fine mesh
    posed by facepose.pose: per part "<p>|at" points, "<p>|d" their moves, "<p>|box" where any of them lie)."""
    from mathutils.kdtree import KDTree
    z = np.load(path)
    parts = {k.split("|")[0] for k in z.files}
    for ob in bpy.data.objects:
        pn = ob.get("hp_part")
        if ob.type != "MESH" or pn not in parts or ob.data.shape_keys:
            continue
        at, d, box = z[f"{pn}|at"], z[f"{pn}|d"], z[f"{pn}|box"]
        me = ob.data
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64)
        M = np.array(ob.matrix_world)
        W = co @ M[:3, :3].T + M[:3, 3]
        inb = np.nonzero(np.all((W >= box[0]) & (W <= box[1]), 1))[0]
        if not len(inb):
            continue
        kd = KDTree(len(at))
        for i, p in enumerate(at):
            kd.insert(p, i)
        kd.balance()
        Minv = np.linalg.inv(M[:3, :3])
        for i in inb:
            _, j, _ = kd.find(W[i])
            co[i] += Minv @ d[j]
        me.vertices.foreach_set("co", co.astype(np.float32).ravel())
        me.update()
        print(f"@@shape_pose {ob.name}: {len(inb)} vertices", flush=True)


def render(job):
    T0 = time.time()
    if not job.get("opened"):
        _open(job["blend"])
        print(f"@@phase open {time.time() - T0:.2f}", flush=True)
    scene = bpy.context.scene
    if job.get("show_layer"):  # one layer's mask on every part (not saved)
        prog = job["program"]
        for part, base in job["bases"].items():
            _paint_material(part, base, [ly for ly in prog["layers"] + (prog.get("pre_layers") or [])
                                         if part in ly["parts"] or "*" in ly["parts"]],
                            prog["quantiles"], None, prog["packing"].get(part, {}), show=job["show_layer"])
    hide = set(job.get("hide") or ())
    hair = bpy.data.collections.get("hair") if job.get("hide_hair") else None
    hair_obs = set(hair.all_objects) if hair is not None else set()
    for ob in bpy.data.objects:  # parts left out (scene objects and prefab sources alike: instances follow)
        if ob.get("hp_part") in hide or (job.get("hide_hair") and (ob in hair_obs or ob.get("hp_hair_cap"))):
            ob.hide_render = True
    if job.get("flat"):  # unlit colour: each material's base colour straight out
        for m in bpy.data.materials:
            if m.get("hp_prog") and m.node_tree:
                _emit(m, "color")
    if job.get("id_parts") is not None:  # a part-ID pass (not saved): the listed parts in flat colours, all else black
        mats = {}
        for ob in bpy.data.objects:
            if ob.type not in ("MESH", "CURVE", "CURVES") or ob.data is None or not hasattr(ob.data, "materials"):
                continue
            col = job["id_parts"].get(ob.get("hp_part"), [0.0, 0.0, 0.0])
            key = tuple(col)
            if key not in mats:
                m = bpy.data.materials.new(f"hp_id_{len(mats)}")
                m.use_nodes = True
                nt = m.node_tree
                nt.nodes.clear()
                em = nt.nodes.new("ShaderNodeEmission")
                em.inputs["Color"].default_value = (*col, 1.0)
                o = nt.nodes.new("ShaderNodeOutputMaterial")
                nt.links.new(em.outputs[0], o.inputs[0])
                mats[key] = m
            ob.data.materials.clear()
            ob.data.materials.append(mats[key])
    if job.get("clip"):  # section planes: every material turns transparent beyond them (this render only)
        for m in bpy.data.materials:
            if m.node_tree is not None:
                _clip_material(m, job["clip"])
    if job.get("caps"):  # flat fills where solids are cut, their part's colour darkened
        z = np.load(job["caps"])
        me = _mesh_from("hp_caps", z["verts"], z["faces"])
        col = me.color_attributes.new("hp_cap", "FLOAT_COLOR", "POINT")
        col.data.foreach_set("color", z["colors"].astype(np.float32).ravel())
        cm = bpy.data.materials.new("hp_caps")
        cm.use_nodes = True
        nt = cm.node_tree
        at = nt.nodes.new("ShaderNodeAttribute")
        at.attribute_name = "hp_cap"
        nt.links.new(at.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
        nt.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
        me.materials.append(cm)
        scene.collection.objects.link(bpy.data.objects.new("hp_caps", me))
    if job.get("shape_pose"):  # face shapes (facepose.py): this render only, never saved
        _shape_pose(job["shape_pose"])
    cycles = job.get("engine") == "cycles"  # path traced: real subsurface scattering, and no shader compile (EEVEE
    # compiles a material's whole node program into one GPU shader: a human skin's ~100 layers took > 5 min and 10 GB)
    scene.render.engine = "CYCLES" if cycles else "BLENDER_EEVEE"
    if cycles:
        cy = scene.cycles
        cy.device = "CPU"
        cy.samples = int(job.get("samples", 48))
        cy.use_adaptive_sampling = True
        cy.adaptive_threshold = 0.03
        cy.use_denoising = bool(job.get("denoise", True))
        cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces = 4, 2, 2
        cy.transmission_bounces, cy.volume_bounces = 2, 0
        if job.get("hair_bounces"):  # strands: light goes THROUGH hairs (the hair BSDF's TT and TRT lobes); cut off
            # after two it leaves fair hair grey and dark hair flat
            cy.max_bounces = cy.transmission_bounces = cy.glossy_bounces = int(job["hair_bounces"])
        if job.get("adaptive_threshold"):
            cy.adaptive_threshold = float(job["adaptive_threshold"])
        scene.render.threads_mode = "FIXED"
        scene.render.threads = int(job.get("threads", 12))
        for m in bpy.data.materials:
            for n in (m.node_tree.nodes if m.node_tree else []):
                if n.type == "BSDF_PRINCIPLED":
                    n.subsurface_method = "RANDOM_WALK_SKIN" if m.get("hp_skin") else "RANDOM_WALK"
    # ray-traced reflections and indirect light: without them everything indoors reflects the open sky (glossy
    # jars and cups get a bright rim) and rooms get no bounce light
    ee = scene.eevee
    ee.use_raytracing = True
    ee.ray_tracing_method = "SCREEN"
    ee.use_fast_gi = True
    ee.fast_gi_method = "GLOBAL_ILLUMINATION"
    ee.taa_render_samples = int(job.get("samples", RENDER_SAMPLES))
    ee.ray_tracing_options.resolution_scale = str(job.get("rt_scale", RT_SCALE))  # 1 full, 2 half, ...
    for k, v in (job.get("eevee") or {}).items():  # overrides by name (scene.eevee / its ray_tracing_options)
        tgt = ee.ray_tracing_options if hasattr(ee.ray_tracing_options, k) and not hasattr(ee, k) else ee
        setattr(tgt, k, type(getattr(tgt, k))(v))
    scene.render.resolution_x = scene.render.resolution_y = job.get("size", 512)
    alpha = bool(job.get("show_layer") or job.get("transparent"))  # alpha: surface vs sky, for coverage; or a look
    scene.render.film_transparent = alpha                            # to be laid on a backdrop of the caller's
    scene.render.image_settings.color_mode = "RGBA" if alpha else "RGB"
    base = (scene.view_settings.view_transform, scene.view_settings.look, scene.view_settings.exposure)
    per_view = any(v.get("lighting") is not None for v in job["views"])
    print(f"@@phase setup {time.time() - T0:.2f}", flush=True)
    _light_rig(scene, job.get("lighting") or {}, job, base)
    cam_data = bpy.data.cameras.new("hp_cam")
    cam_data.clip_start, cam_data.clip_end = float(job.get("clip_start", 0.01)), 1000
    cam = bpy.data.objects.new("hp_cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    for v in job["views"]:
        d = Vector(v["dir"]).normalized()
        up = Vector(v["up"])
        right = up.cross(d).normalized()
        up = d.cross(right).normalized()
        rot = Matrix((right, up, d)).transposed().to_4x4()
        if v.get("eye") is not None:
            cam_data.type = "PERSP"
            cam_data.angle = np.radians(v["fov"])
            cam_data.shift_x, cam_data.shift_y = v.get("shift") or (0.0, 0.0)  # a crop off the lens axis
            cam.matrix_world = Matrix.Translation(Vector(v["eye"])) @ rot
        else:
            cam_data.type = "ORTHO"
            cam_data.shift_x = cam_data.shift_y = 0.0
            cam_data.ortho_scale = v["scale"]
            cam.matrix_world = Matrix.Translation(Vector(v["center"]) + d * 50) @ rot
        scene.render.filepath = v["out"]
        scene.render.resolution_x = scene.render.resolution_y = v.get("size", job.get("size", 512))
        if v.get("lighting") is not None:  # the view's own whole rig (else the job's, or the last view's re-aimed one)
            _light_rig(scene, v["lighting"], job, base)
        elif per_view:  # views without their own go back to the job's
            _light_rig(scene, job.get("lighting") or {}, job, base)
        for i, L in enumerate(v.get("lights") or []):  # a view's own light rig (the same suns re-aimed / re-weighted:
            # several views in ONE Blender start; a start compiles shaders for ~1 min on the offload machine)
            sun = bpy.data.objects.get(f"hp_sun{i}")
            if sun is None:
                continue
            sun.data.energy = float(L.get("energy", sun.data.energy))
            sun.data.color = _lin(L.get("color", list(sun.data.color)))
            sun.rotation_euler = Vector(L["dir"]).to_track_quat("Z", "Y").to_euler()
            ao = bpy.data.objects.get(f"hp_window{i}")
            if ao is not None and L.get("window"):
                w = L["window"]
                dist = float(w.get("distance", 2.5))
                ao.data.energy = 4 * np.pi * float(L.get("energy", 3.5)) * dist ** 2 * float(w.get("gain", 1.0))
                dv = Vector(L["dir"]).normalized()
                ao.location = Vector(w.get("target", v.get("center", [0, 0, 0]))) + dv * dist
                ao.rotation_euler = dv.to_track_quat("Z", "Y").to_euler()
            elif ao is not None:
                ao.data.energy = 0.0
        bpy.context.view_layer.update()
        if any(m.get("hp_wrap") is not None for m in bpy.data.materials):  # the cards' wrapped diffuse follows the suns
            import blender_cards
            blender_cards.set_wrap_lights()
        if v.get("card_shadow") is not None:  # a hair shadow LOD per view (shading.py hair_cards: off at 3 m+)
            prox = any(ob.get("hp_shadow_proxy") for ob in bpy.data.objects)
            for ob in bpy.data.objects:  # (with a shadow proxy the proxy casts and the cards never do)
                if ob.get("hp_shadow_proxy") or (ob.get("hp_card") and not prox):
                    ob.visible_shadow = bool(v["card_shadow"]) and job.get("card_shadow") is not False
                elif ob.get("hp_card"):
                    ob.visible_shadow = False
        blender_clip.fit(scene, cam)
        t = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"@@frame {time.time() - t:.2f}", flush=True)


def _low(name, path):
    """A low-poly export part from its npz (verts, corner_vert, uv, normal per corner) as an object with UVs."""
    z = np.load(path)
    V, C, UV = z["verts"], z["corner_vert"], z["uv"]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(len(C))
    me.loops.foreach_set("vertex_index", C.astype(np.int32))
    me.polygons.add(len(C) // 3)
    me.polygons.foreach_set("loop_start", np.arange(0, len(C), 3, dtype=np.int32))
    me.update()
    me.shade_smooth()
    me.normals_split_custom_set(z["normal"].astype(np.float64))  # rays leave along the exported normals
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", UV.astype(np.float32).ravel())
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


HEIGHT_SCALE = 25.0  # painted height baked as 0.5 + h x 25: +-20 mm fits in 0..1


def _emit(mat, what):
    """Point a part material's output at an emission of what it computes: "color" (the base colour), "rms"
    (roughness, metallic, specular as RGB) or "aoh" (red: the ao_raw vertex attribute, green: painted relief in m
    as 0.5 + height x HEIGHT_SCALE). Emission sampling is off: an emissive material otherwise makes every
    triangle a light, and Cycles builds a light tree over millions of them on every bake call (~5 s each)."""
    t = mat.node_tree
    bsdf = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    out = next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL")
    em = t.nodes.get("hp_bake_em") or t.nodes.new("ShaderNodeEmission")
    em.name = "hp_bake_em"
    em.inputs["Strength"].default_value = 1.0
    mat.cycles.emission_sampling = "NONE"

    def feed(sock, name):
        inp = bsdf.inputs[name]
        if inp.is_linked:
            t.links.new(inp.links[0].from_socket, sock)
        else:
            v = inp.default_value
            sock.default_value = tuple(v) if hasattr(v, "__len__") and len(sock.default_value) == len(v) else v
    for link in list(em.inputs["Color"].links):
        t.links.remove(link)
    if what == "color":
        feed(em.inputs["Color"], "Base Color")
    else:
        cc = t.nodes.get("hp_bake_cc") or t.nodes.new("ShaderNodeCombineColor")
        cc.name = "hp_bake_cc"
        if what == "rms":
            for i, name in enumerate(("Roughness", "Metallic", "Specular IOR Level")):
                for link in list(cc.inputs[i].links):
                    t.links.remove(link)
                feed(cc.inputs[i], name)
        elif what == "aoh":  # red: the ao_raw vertex attribute, green: painted height (as for "height")
            hn = t.nodes.get("hp_height")
            sc = t.nodes.get("hp_bake_hs") or t.nodes.new("ShaderNodeMath")
            sc.name, sc.operation = "hp_bake_hs", "MULTIPLY_ADD"
            sc.inputs[1].default_value, sc.inputs[2].default_value = HEIGHT_SCALE, 0.5
            if hn is not None:
                t.links.new(hn.outputs[0], sc.inputs[0])
            else:
                sc.inputs[0].default_value = 0.0
            at = t.nodes.get("hp_bake_ao") or t.nodes.new("ShaderNodeAttribute")
            at.name, at.attribute_type, at.attribute_name = "hp_bake_ao", "GEOMETRY", "ao_raw"
            for link in list(cc.inputs[2].links):
                t.links.remove(link)
            t.links.new(at.outputs["Fac"], cc.inputs[0])
            t.links.new(sc.outputs[0], cc.inputs[1])
            cc.inputs[2].default_value = 0.0
        t.links.new(cc.outputs[0], em.inputs["Color"])
    t.links.new(em.outputs[0], out.inputs["Surface"])


def bake_maps(job):
    """The export's paint maps from the scene's materials, by Cycles "selected to active": each texel's ray from
    the low poly (along its exported normal, from `extrusion` out, up to `ray`) hits its own part's scene mesh
    and evaluates the material there. Per atlas, three float images: color (linear), rms (roughness, metallic,
    specular) and ao (the scene's raw Cycles AO, which only the part's own asset casts). One part at a time, only
    its own scene mesh selected, so a log never picks up the chinking beside it. Writes <out>/atlas<i>.npz
    {color, rms, ao} (rows top first, as the PNGs) and prints timings."""
    import time
    t0 = time.time()
    _open(job["blend"])
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    _device(scene, job.get("device", "CPU"))
    scene.cycles.samples = job.get("samples", 4)
    if job.get("osl"):  # (2026-10-18) Open Shading Language: no 255-slot SVM stack, so a part material too deep for SVM
        # (Garrett's stacked skin: 61 layers, 20 with height) bakes instead of coming out black. CPU only, slower.
        scene.cycles.device = "CPU"
        scene.cycles.shading_system = True
    if job.get("texel_m"):  # (s14) mip the paint images finer than the bake's sample spacing (Cycles point-samples them)
        ssmax = max(1, min(int(job.get("supersample", 1)), int(job.get("max_px", 8192)) // max(job["atlases"].values())))
        for line in prefilter_images(float(job["texel_m"]) / ssmax):
            print("hp prefilter: " + line, flush=True)
    if job.get("detail") is False:  # tiling micro detail stays out of the unique maps
        for m in bpy.data.materials:
            n = m.node_tree.nodes.get("hp_detail") if m.node_tree else None
            if n is not None:
                n.outputs[0].default_value = 0.0
    scene.render.bake.use_clear = False
    by_key = {ob["hp_key"]: ob for ob in bpy.data.objects if ob.get("hp_key")}
    highs = {}
    for pt in job["parts"]:
        src = by_key[pt.get("scene_key", pt["key"])]  # a part split for the atlases bakes from its whole
        if pt.get("matrix") is not None:  # a prefab's part: its mesh at the bake instance
            ob = bpy.data.objects.new(pt["key"] + "@bake", src.data)
            scene.collection.objects.link(ob)
            from mathutils import Matrix
            ob.matrix_world = Matrix(pt["matrix"])
            highs[pt["key"]] = ob
        else:
            highs[pt["key"]] = src
    WHAT = ("color", "rms", "aoh")  # ao and painted height share a pass (red, green)
    blink_nodes = [m.node_tree.nodes.get("hp_blink") for m in bpy.data.materials if m.node_tree and m.node_tree.nodes.get("hp_blink")]
    if blink_nodes:   # the blink-faded layers (crease line, lid occlusion): the base colour WITHOUT them, then a second
        WHAT = WHAT + ("color_blink",)   # colour pass WITH them: their own multiplier map (the engine fades it by 1 - eyeBlink)
    if job.get("check_only"):  # (2026-10-18) compile each part's material in every bake pass (an 8 x 8 frame, 1 sample)
        # and stop: Cycles prints "out of SVM stack space" for one too deep, which scene._blender turns into an error naming
        # it, in seconds instead of after a whole bake. asset_scene.scene_maps then bakes with OSL (job "osl").
        scene.render.resolution_x = scene.render.resolution_y = 8
        scene.cycles.samples = 1
        if scene.camera is None:
            cam = bpy.data.objects.new("hp_check_cam", bpy.data.cameras.new("hp_check_cam"))
            scene.collection.objects.link(cam)
            scene.camera = cam
        mats = {s.material for ob in highs.values() for s in ob.material_slots if s.material and s.material.node_tree}
        for ob in scene.objects:
            ob.hide_render = ob not in highs.values() and ob.type != "CAMERA"
        for what in WHAT:
            for m in mats:
                bn = m.node_tree.nodes.get("hp_blink")
                if bn is not None:
                    bn.outputs[0].default_value = 1.0 if what == "color_blink" else 0.0
                _emit(m, "color" if what == "color_blink" else what)
            bpy.ops.render.render(write_still=False)
            print(f"@@checked {what}", flush=True)
        return
    # Cycles bakes one point per texel (texel centres, no filtering): a sharp edge in the material lands on each
    # chart's own texel grid, a texel apart from one chart to the next. Bake ss x ss points per texel and average
    # them (a box filter). No margin: the texels past each island's edge are filled across its seam by
    # asset_raster._across_seams (Blender's own "Adjacent Faces" margin left a dark rim round the islands: marks like
    # dents along a ball's chart borders).
    ss = {ai: max(1, min(int(job.get("supersample", 1)), int(job.get("max_px", 8192)) // size))
          for ai, size in job["atlases"].items()}

    def new_images(what):
        out = {}
        for ai, size in job["atlases"].items():
            im = bpy.data.images.new(f"a{ai}_{what}", size * ss[ai], size * ss[ai], alpha=True, float_buffer=True)
            im.colorspace_settings.name = "Non-Color"
            im.generated_color = (0, 0, 0, 0)
            out[ai] = im
        return out

    def read(ai, im):
        """The image as (size, size, 4) rows top first, ss x ss blocks averaged over the points baked (alpha
        weighted; alpha = the share baked)."""
        n, s = job["atlases"][ai], ss[ai]
        a = np.empty((n * s) ** 2 * 4, np.float32)
        im.pixels.foreach_get(a)
        a = a.reshape(n * s, n * s, 4)[::-1]  # Blender's rows start at the bottom
        if s == 1:
            return a
        w = (a[..., 3:] > 0).astype(np.float32)
        b = (a * w).reshape(n, s, n, s, 4).sum((1, 3))
        cnt = w.reshape(n, s, n, s, 1).sum((1, 3))
        out = np.zeros((n, n, 4), np.float32)
        out[..., :3] = b[..., :3] / np.maximum(cnt, 1)
        out[..., 3] = cnt[..., 0] / (s * s)
        return out
    lows ={pt["key"]: _low("low_" + pt["key"], pt["low"]) for pt in job["parts"]}
    cages = {}
    for pt in job["parts"]:  # (r51) a per-vertex cage (asset_scene.cage_verts), same topology as the low poly
        z_ = np.load(pt["low"])
        if "cage" in z_.files:
            lo_ = lows[pt["key"]]
            cg = lo_.copy()
            cg.data = lo_.data.copy()
            cg.name = "cage_" + pt["key"]
            cg.data.vertices.foreach_set("co", z_["cage"].astype(np.float32).ravel())
            cg.data.update()
            bpy.context.scene.collection.objects.link(cg)
            cg.hide_render = True
            cages[pt["key"]] = cg
    bm = bpy.data.materials.new("hp_bake_target")
    bm.use_nodes = True
    tex = bm.node_tree.nodes.new("ShaderNodeTexImage")
    bm.node_tree.nodes.active = tex
    for low in lows.values():
        low.data.materials.append(bm)
    # Each bake call syncs every renderable object to Cycles (BVH and all): render only the pair being baked.
    # Rays only ever hit the selected high mesh, so what the others would add is set-up time, not texels.
    everything = list(scene.objects)
    times = {}
    res = {ai: {} for ai in job["atlases"]}
    for what in WHAT:
        for bn in blink_nodes:
            bn.outputs[0].default_value = 1.0 if what == "color_blink" else 0.0
        for m in {mat for ob in highs.values() for mat in ob.data.materials if mat}:
            _emit(m, "color" if what == "color_blink" else what)
        imgs = new_images(what)  # one pass's images at a time (supersampled ones are big)
        t1 = time.time()
        for i, pt in enumerate(job["parts"]):
            hi, lo = highs[pt["key"]], lows[pt["key"]]
            for ob in everything:
                ob.hide_render = ob is not hi and ob is not lo
                ob.select_set(False)
            hi.hide_render = lo.hide_render = False
            ai = str(pt["atlas"])
            tex.image = imgs[ai]
            hi.select_set(True)
            lo.select_set(True)
            bpy.context.view_layer.objects.active = lo
            cg = cages.get(pt["key"])
            if cg is not None:
                cg.hide_render = False
            bpy.ops.object.bake(type="EMIT", use_selected_to_active=True, cage_extrusion=pt["extrusion"],
                                max_ray_distance=pt["ray"], margin=0, use_clear=False, target="IMAGE_TEXTURES",
                                **({"use_cage": True, "cage_object": cg.name} if cg is not None else {}))
            if cg is not None:
                cg.hide_render = True
            print(f"@@progress {what} {i + 1}/{len(job['parts'])} {pt['key']} {time.time() - t1:.0f}s", flush=True)
        for ai, im in imgs.items():
            res[ai][what] = read(ai, im)
            bpy.data.images.remove(im)
        times[what] = round(time.time() - t1, 1)
    times["supersample"] = sorted(set(ss.values()))
    for ai, size in job["atlases"].items():
        out = res[ai]
        aoh = out.pop("aoh")
        out["ao"] = aoh[..., [0, 0, 0, 3]]
        out["height"] = aoh[..., [1, 1, 1, 3]]
        if "color_blink" in out:   # the multiplier the blink-faded layers make: with / without (<= 1), alpha as baked
            cb = out.pop("color_blink")
            ratio = np.clip(cb[..., :3] / np.maximum(out["color"][..., :3], 1e-4), 0, 1)
            out["blink"] = np.concatenate([ratio, out["color"][..., 3:]], -1)
        np.savez(f"{job['out']}/atlas{ai}.npz", **out)
    times["total"] = round(time.time() - t0, 1)
    print("@@times", json.dumps(times))


def _ao_override(ao_distance, sky_distance, samples):
    """A material that emits both openings in one colour: red = AO around the surface normal, green = sky
    (AO looking straight up), so one bake measures both (each bake call has ~20 s of fixed cost). Emission
    sampling off: every triangle of an emissive material is otherwise a light in a tree Cycles rebuilds per call."""
    m = bpy.data.materials.new("hp_ao_sky")
    m.use_nodes = True
    m.cycles.emission_sampling = "NONE"
    t = m.node_tree
    t.nodes.clear()
    outs = []
    for dist, up in ((ao_distance, False), (sky_distance, True)):
        ao = t.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = samples
        ao.inputs["Distance"].default_value = dist
        ao.inputs["Color"].default_value = (1, 1, 1, 1)
        if up:
            cmb = t.nodes.new("ShaderNodeCombineXYZ")
            cmb.inputs[2].default_value = 1.0
            t.links.new(cmb.outputs[0], ao.inputs["Normal"])
        outs.append(ao.outputs["AO"])
    rgb = t.nodes.new("ShaderNodeCombineColor")
    t.links.new(outs[0], rgb.inputs[0])
    t.links.new(outs[1], rgb.inputs[1])
    em = t.nodes.new("ShaderNodeEmission")
    out = t.nodes.new("ShaderNodeOutputMaterial")
    t.links.new(rgb.outputs[0], em.inputs["Color"])
    t.links.new(em.outputs[0], out.inputs[0])
    return m


def _device(scene, device):
    if device == "GPU":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "HIP"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type != "CPU"
        scene.cycles.device = "GPU"
    else:
        scene.cycles.device = "CPU"


def bake_inputs(job):
    """AO and sky openness per vertex by Cycles, baked as emission into a colour attribute (red AO, green sky). No
    input depends on where anything movable stands (an engine lights the assets; baked shadows of a chair on the
    floor would be wrong the moment it moves):
      1. the building (objects that aren't prefab instances): AO and sky among its own parts, props absent;
      2. props' AO: each prefab (all its parts) alone, parked in a slot far from everything: self-occlusion only;
      3. props' sky: at their bake instance under the building (whether rain reaches them where they stand).
    Everything baked in a pass is ONE mesh in world space (Cycles bakes selected objects one by one with seconds
    of set-up each). An object with a "subset" (vertex indices) bakes only the faces touching it; the rest of it
    stays as an occluder. Writes <out>/<key>.npz {idx (vertex indices in the mesh file), ao, sky}."""
    import os
    import time
    t0 = time.time()
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    _device(scene, job.get("device", "CPU"))
    scene.cycles.samples = 1
    scene.render.bake.target = "VERTEX_COLORS"
    vl = bpy.context.view_layer
    mat = _ao_override(job["ao_distance"], job["sky_distance"], job.get("samples", 32))
    mats = {i["name"]: np.asarray(i["matrix"], float) for i in job["instances"]}
    slot = 3.0 * job["sky_distance"] + 10.0
    groups = {"static": [], "slot": [], "real": []}  # target pieces: (key, V, N, F, used)
    rests = {"static": [], "slot": [], "real": []}  # occluder objects

    def xform(V, N, M, shift=None):
        v = V @ M[:3, :3].T + M[:3, 3]
        n = N @ np.linalg.inv(M[:3, :3])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        if shift is not None:
            v = v + shift
        return v, n

    def occluder(where, name, V, N, F):
        if len(F):
            v, n, f, _ = _compact(V, N, F)
            ob = bpy.data.objects.new(name, _mesh_from(name, v, f, n))
            scene.collection.objects.link(ob)
            rests[where].append(ob)
    pf_slot = {}
    for o in job["objects"]:
        sub = o.get("subset")
        if isinstance(sub, str):
            sub = np.load(sub)
        V, N, F_t, F_r = _split(o["mesh"], sub)
        if not o.get("prefab"):
            occluder("static", o["key"] + "_rest", V, N, F_r)
            if len(F_t):
                groups["static"].append((o["key"], V, N, F_t))
            continue
        M = mats[o["bake"]]
        k = pf_slot.setdefault(o["prefab"], len(pf_slot) + 1)
        for where, shift in (("slot", np.array([k * slot, 0.0, 0.0])), ("real", None)):
            v, n = xform(V.astype(np.float64), N.astype(np.float64), M, shift)
            occluder(where, f"{o['key']}_rest_{where}", v, n, F_r)
            if len(F_t):
                groups[where].append((o["key"], v, n, F_t))

    def merged(where):
        if not groups[where]:
            return None, {}
        tv, tn, tf, spans = [], [], [], {}
        for key, V, N, F in groups[where]:
            v, n, f, used = _compact(V, N, F)
            base = sum(len(x) for x in tv)
            spans[key] = (base, len(v), used)
            tv.append(v)
            tn.append(n)
            tf.append(f + base)
        me = _mesh_from("hp_targets_" + where, np.concatenate(tv), np.concatenate(tf), np.concatenate(tn))
        me.color_attributes.active_color = me.color_attributes.new("hp_bake", "FLOAT_COLOR", "POINT")
        ob = bpy.data.objects.new("hp_targets_" + where, me)
        scene.collection.objects.link(ob)
        return ob, spans
    tgt = {w: merged(w) for w in groups}
    times = {"load": round(time.time() - t0, 1)}
    vl.material_override = mat
    res = {}
    # pass: (target set, occluder sets visible, which channels it gives)
    for where, visible, chans in (("static", ("static",), ("ao", "sky")), ("slot", ("slot",), ("ao",)),
                                  ("real", ("static", "real"), ("sky",))):
        ob, spans = tgt[where]
        if ob is None:
            continue
        show = {ob} | {x for w in visible for x in rests[w]} | {tgt[w][0] for w in visible if tgt[w][0] is not None}
        for x in scene.objects:
            x.hide_render = x not in show
            x.select_set(False)
        ob.select_set(True)
        vl.objects.active = ob
        t1 = time.time()
        bpy.ops.object.bake(type="EMIT", target="VERTEX_COLORS")
        times[where] = round(time.time() - t1, 1)
        a = np.empty(len(ob.data.vertices) * 4, np.float32)
        ob.data.color_attributes["hp_bake"].data.foreach_get("color", a)
        a = a.reshape(-1, 4)
        for key, (b0, n, used) in spans.items():
            r = res.setdefault(key, {"idx": used})
            for c in chans:
                r[c] = a[b0:b0 + n, 0 if c == "ao" else 1].copy()
    vl.material_override = None
    os.makedirs(job["out"], exist_ok=True)
    for key, r in res.items():
        np.savez(os.path.join(job["out"], key.replace("/", "__") + ".npz"), **r)
    print("@@times", json.dumps(times))


def hair_stage(job):
    """The scene cropped to a box (the head): every mesh object's faces with a corner inside, saved as a small
    .blend for fast hair looks."""
    import bmesh
    _open(job["blend"])
    lo, hi = np.array(job["box"][0]), np.array(job["box"][1])
    for ob in list(bpy.data.objects):
        if ob.type != "MESH" or ob.name.startswith("hp_"):
            if ob.type in ("CURVE",) or ob.get("hp_hair_cap"):
                bpy.data.objects.remove(ob)
            continue
        if ob.get("hp_hair_cap"):
            bpy.data.objects.remove(ob)
            continue
        me = ob.data
        M = np.array(ob.matrix_world)
        v = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", v)
        v = v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
        ins = np.all((v >= lo) & (v <= hi), axis=1)
        if not ins.any():
            bpy.data.objects.remove(ob)
            continue
        if ins.all():
            continue
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        dead = [bm.verts[i] for i in np.nonzero(~ins)[0]]
        bmesh.ops.delete(bm, geom=dead, context="VERTS")
        bm.to_mesh(me)
        bm.free()
    for c in list(bpy.data.collections):
        if c.name.startswith("prefab:"):
            for ob in list(c.objects):
                bpy.data.objects.remove(ob)
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=job["out"], compress=False)


def hair_look(job):
    """Render the hair stage file with the job's hair shown (nothing saved)."""
    t = time.time()
    _open(job["blend"])
    print(f"@@phase open {time.time() - t:.2f}", flush=True)
    t = time.time()
    blender_hair.show(job.get("hair") or {})
    print(f"@@phase groom {time.time() - t:.2f}", flush=True)
    if job.get("dump"):  # the hair's evaluated vertices (world): the silhouette gate measures them
        names = []
        np.save(job["dump"], blender_hair.hair_points(names=names))
        json.dump(sorted(set(names)), open(job["dump"] + ".names.json", "w"))
        np.save(job["dump"] + ".ids.npy", np.searchsorted(sorted(set(names)), names).astype(np.int32))
    if (job.get("hair") or {}).get("strands"):
        import blender_strands
        print("@@strands", json.dumps(blender_strands.stats()), flush=True)
    if job.get("groom_shadow"):  # "opaque": the strands cast, their materials' shadow opaque (a fair source for cards
        for ob in bpy.data.objects:  # judged with a hair shadow: the dithered strands' transparent shadow cast ~none)
            if ob.get("hp_strands"):
                ob.visible_shadow = True
                for ms in ob.material_slots:
                    if ms.material is not None and hasattr(ms.material, "use_transparent_shadow"):
                        ms.material.use_transparent_shadow = job["groom_shadow"] != "opaque"
        print("@@groom_shadow", job["groom_shadow"], flush=True)
    if job.get("groom_proxy"):  # the strand groom's shadow caster (an opaque inset hull of its strands, shadow-only: the
        import blender_cards  # cards' own recipe), so the source casts the hair's shadow as the cards' proxy does
        po = blender_cards.shadow_proxy(job["groom_proxy"], [o for o in bpy.data.objects if o.get("hp_strands")])
        print("@@groom_proxy", None if po is None else len(po.data.polygons), flush=True)
    cw = float((((job.get("hair") or {}).get("strands") or {}).get("look") or {}).get("cycles_width") or 1.0)
    if job.get("look_engine") == "cycles" and cw != 1.0 and (job.get("hair") or {}).get("strands"):
        import blender_strands
        blender_strands.cycles_width(cw)
    render({**job, "opened": True, "engine": job.get("look_engine", "eevee")})
    if job.get("clay_views"):  # the same views with the hair as clay: form without the material's help
        blender_hair.clay()
        for ob in list(bpy.data.objects):
            if ob.name.startswith("hp_sun") or ob.name.startswith("hp_cam"):
                bpy.data.objects.remove(ob)
        render({**job, "views": job["clay_views"], "opened": True})
    if job.get("id_views"):  # which object each hair pixel is: the underlayer red, locks green, the rest black
        blender_hair.id_pass()
        for ob in list(bpy.data.objects):
            if ob.name.startswith("hp_sun") or ob.name.startswith("hp_cam"):
                bpy.data.objects.remove(ob)
        render({**job, "views": job["id_views"], "opened": True, "flat": False, "samples": 1})


def hair_glb_look(job):
    """An exported hair GLB as an engine gets it: Blender's own glTF importer on the head stage (the stage's hair
    removed), its materials as imported, alpha by `alpha`: "test" (the importer's MASK set-up: a hard cut at the
    material's alphaCutoff), "dither" (the texture's alpha, hashed: what TAA / alpha-to-coverage resolve to), "off"
    (every card a solid quad: what the geometry itself is)."""
    import blender_strands
    _open(job["blend"])
    blender_strands.clear()
    coll = bpy.data.collections.get("hair")
    for ob in list(coll.objects) if coll else []:
        bpy.data.objects.remove(ob)
    before = set(bpy.data.objects)
    if job.get("glb"):
        bpy.ops.import_scene.gltf(filepath=job["glb"])
    new = [o for o in bpy.data.objects if o not in before]
    info = {"objects": [], "materials": {}}
    mode = job.get("alpha", "test")
    if job.get("only_tris"):  # [[first, count], ...] of the export's triangle ranges (its report's "layers"): the rest
        # deleted, to isolate a layer (cap / layer0 / layer1 / tie) as an engine draws it
        import bmesh
        keep_ = set()
        for a_, n_ in job["only_tris"]:
            keep_.update(range(int(a_), int(a_) + int(n_)))
        for ob in new:
            if ob.type != "MESH":
                continue
            bm = bmesh.new()
            bm.from_mesh(ob.data)
            bm.faces.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep_], context="FACES")
            bm.to_mesh(ob.data)
            bm.free()
    if mode == "game":  # the export's shading notes in nodes (blender_cards): what an engine is told to draw
        import blender_cards
        aux = bpy.data.images.load(job["aux"]) if job.get("aux") else None
        built, bases = {}, {}
        gltf_ = {}
        if job.get("glb"):  # (c6) the GLB's own highlight for blender_cards (GLTF_SPEC): its first material's extensions
            import struct as _st
            from pathlib import Path as _P
            with open(job["glb"], "rb") as fh_:
                b_ = fh_.read()
            J_ = json.loads(b_[20:20 + _st.unpack("<I", b_[12:16])[0]])
            m_ = (J_.get("materials") or [{}])[0]
            ex_ = m_.get("extensions") or {}
            def _img(t_):
                if not t_:
                    return None
                u_ = J_["images"][J_["textures"][t_["index"]]["source"]].get("uri")
                return str(_P(job["glb"]).parent / u_) if u_ else None
            sp_ = ex_.get("KHR_materials_specular") or {}
            an_ = ex_.get("KHR_materials_anisotropy") or {}
            pm_ = m_.get("pbrMetallicRoughness") or {}
            gltf_ = {"spec": sp_.get("specularFactor", 1.0), "spec_color": sp_.get("specularColorFactor"),
                     "orm": _img(pm_.get("metallicRoughnessTexture")), "rough": pm_.get("roughnessFactor", 1.0),
                     "aniso": an_.get("anisotropyStrength", 0.0), "aniso_rot": an_.get("anisotropyRotation", 0.0),
                     "flow": _img(an_.get("anisotropyTexture"))}
        for ob in new:
            if ob.type != "MESH":
                continue
            ca = ob.data.color_attributes[0].name if len(ob.data.color_attributes) else None
            for ms in ob.material_slots:
                m = ms.material
                if m is None:
                    continue
                img = next((n.image for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image
                            and n.outputs["Alpha"].is_linked), None) or next(
                    (n.image for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
                key = (m.name, ca)
                if key not in built:
                    built[key] = blender_cards.game_material(f"hp_game_{m.name}", img, aux, ca,
                                                             float(job.get("cutoff", 0.33)),
                                                             {"cull": False,  # (round 40) never: Blender's glTF import DROPS a face with
                                                              # the same corners as another (the cards' BACK_FACES copies: 24246 of
                                                              # Tess's 44792 kept), so culling the doubleSided-false material hid
                                                              # every card's back (crowntop 3/4 7.9 -> 12.9 px). Double-sided here
                                                              # = what an engine draws from the GLB's own back faces
                                                              "gltf": {**gltf_, "uv": ob.data.uv_layers[0].name if len(ob.data.uv_layers) else None},
                                                              **(job.get("card_params") or {})})
                    bases[built[key].name] = img
                ms.material = built[key]
    if mode == "game" and job.get("glb") and job.get("shadow_proxy", True) is not False:  # the export's shadow caster
        import blender_cards
        sp = job["shadow_proxy"] if isinstance(job.get("shadow_proxy"), str) else job["glb"][:-4] + "_shadow.obj"
        po = blender_cards.shadow_proxy(sp, [o for o in new if o.type == "MESH"])
        info["shadow_proxy"] = None if po is None else {"file": sp, "tris": len(po.data.polygons)}
        if po is not None and job.get("card_shadow") is False:
            po.visible_shadow = False
    for ob in new:
        if ob.type != "MESH":
            continue
        me = ob.data
        if mode == "game":
            ob["hp_card"] = True
        if job.get("card_shadow") is False:  # a test pass: the cards cast no shadow (is the neck's grain their shadow?)
            ob.visible_shadow = False
        info["objects"].append({"name": ob.name, "verts": len(me.vertices), "tris": len(me.polygons),
                                "attributes": sorted(a.name for a in me.attributes),
                                "colors": sorted(a.name for a in me.color_attributes),
                                "uv": [u.name for u in me.uv_layers]})
        for m in me.materials:
            nt = m.node_tree
            info["materials"][m.name] = {"nodes": sorted(n.bl_idname for n in nt.nodes),
                                         "culling": bool(m.use_backface_culling),
                                         "method": getattr(m, "surface_render_method", "?")}
            bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
            tex = next((l.from_node for l in nt.links if l.to_node == bsdf and l.to_socket.name == "Base Color"), None)
            img = next((n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image and n.image.alpha_mode != "NONE"
                        and n.outputs["Alpha"].is_linked), None)
            if mode == "off":
                for l in list(bsdf.inputs["Alpha"].links):
                    nt.links.remove(l)
                bsdf.inputs["Alpha"].default_value = 1.0
            elif mode == "dither" and img is not None:
                for l in list(bsdf.inputs["Alpha"].links):
                    nt.links.remove(l)
                nt.links.new(img.outputs["Alpha"], bsdf.inputs["Alpha"])
            try:
                m.surface_render_method = "DITHERED"
            except (AttributeError, TypeError):
                pass
            del tex
    _glb_debug(job, [o for o in new if o.type == "MESH"])
    print("@@glb", json.dumps(info), flush=True)
    render({**job, "opened": True, "engine": job.get("look_engine", "eevee")})
    if job.get("id_views"):  # the cards' coverage as a mask (red where alpha passes the cutoff), everything else black
        import blender_cards
        black = bpy.data.materials.new("hp_id_black")
        black.use_nodes = True
        bnt = black.node_tree
        bnt.nodes.clear()
        be = bnt.nodes.new("ShaderNodeEmission")
        be.inputs["Color"].default_value = (0, 0, 0, 1)
        bnt.links.new(be.outputs[0], bnt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
        ids = {}
        for ob in bpy.data.objects:
            if ob.type != "MESH":
                continue
            for ms in ob.material_slots:
                m = ms.material
                if ob in new and m is not None:
                    img = next((n.image for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image
                                and n.outputs["Alpha"].is_linked), None)
                    if img is not None:
                        ids.setdefault(img.name, blender_cards.id_material(img, float(job.get("cutoff", 0.33))))
                        ms.material = ids[img.name]
                        continue
                ms.material = black
        for ob in list(bpy.data.objects):
            if ob.type == "LIGHT" or ob.name.startswith("hp_cam"):
                bpy.data.objects.remove(ob)
        render({**job, "views": job["id_views"], "opened": True, "flat": False, "samples": 1})


def _glb_debug(job, hair_obs):
    """Isolation switches for hair_glb_look (one per render, to find what a render fault IS before turning levers):
    "offset": move the hair's vertices this many metres along their normals; "hide_hair": the hair and its shadow
    proxy hidden (the skin alone); "probe": {view name: [[x, y], ...]} pixels ray-cast through that view's camera,
    printed as @@probe lines: every surface along the ray (object, face, front / back, distance from the first hit,
    the card texture's alpha at the hit, and the distance from a hit to the nearest non-hair surface)."""
    from mathutils import Vector, interpolate
    if job.get("offset"):
        dz = float(job["offset"])
        for ob in hair_obs:
            me = ob.data
            for v in me.vertices:
                v.co = v.co + v.normal * dz
            me.update()
    if job.get("skin_flat"):  # everything but the hair an unlit flat colour (is a dark spot the skin's shading?)
        fm = bpy.data.materials.new("hp_dbg_flat")
        fm.use_nodes = True
        fe = fm.node_tree.nodes.new("ShaderNodeEmission")
        fe.inputs["Color"].default_value = (0.8, 0.55, 0.45, 1)
        fm.node_tree.links.new(fe.outputs[0], next(n for n in fm.node_tree.nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"])
        for ob in bpy.data.objects:
            if ob.type == "MESH" and ob not in hair_obs and not ob.get("hp_shadow_proxy"):
                for ms in ob.material_slots:
                    ms.material = fm
    if job.get("hide_hair"):
        for ob in bpy.data.objects:
            if ob in hair_obs or ob.get("hp_shadow_proxy"):
                ob.hide_render = True
    if not job.get("probe"):
        return
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    sc = bpy.context.scene
    hair_names = {o.name for o in hair_obs}
    others = [o for o in sc.objects if o.type == "MESH" and o.name not in hair_names and not o.get("hp_shadow_proxy")
              and not o.hide_render]

    def alpha_at(ob, fi, p):
        poly = ob.data.polygons[fi]
        co = [ob.matrix_world @ ob.data.vertices[i].co for i in poly.vertices]
        w = interpolate.poly_3d_calc(co, p)
        if not ob.data.uv_layers:
            return None
        uvl = ob.data.uv_layers[0].data
        uv = sum((uvl[li].uv * wi for li, wi in zip(poly.loop_indices, w)), Vector((0, 0)))
        m = ob.material_slots[poly.material_index].material if ob.material_slots else None
        img = next((n.image for n in (m.node_tree.nodes if m and m.node_tree else []) if n.type == "TEX_IMAGE" and n.image
                    and n.image.size[0] > 64), None)
        if img is None:
            return None
        W_, H_ = img.size
        x, y = int(uv.x % 1 * W_), int(uv.y % 1 * H_)
        return round(img.pixels[(y * W_ + x) * 4 + 3], 3), [round(uv.x, 4), round(uv.y, 4)]

    def nearest_other(p):
        best = None
        for o in others:
            inv = o.matrix_world.inverted()
            ok, q, nrm, fi = o.closest_point_on_mesh(inv @ p)
            if ok:
                d = ((o.matrix_world @ q) - p).length
                if best is None or d < best[0]:
                    best = (d, o.name, fi)
        return best

    for v in job["views"]:
        pts = (job["probe"] or {}).get(v["name"])
        if not pts:
            continue
        d = Vector(v["dir"]).normalized()
        up = Vector(v["up"])
        right = up.cross(d).normalized()
        up = d.cross(right).normalized()
        eye = Vector(v["eye"])
        N = v.get("size", job.get("size", 512))
        t = np.tan(np.radians(v["fov"]) / 2)
        for x, y in pts:
            u, w_ = ((x + 0.5) / N * 2 - 1) * t, (1 - (y + 0.5) / N * 2) * t
            ray = (-d + right * u + up * w_).normalized()
            o_, hits, first = eye.copy(), [], None
            for _ in range(8):
                ok, p, nrm, fi, ob, _m = sc.ray_cast(dg, o_, ray)
                if not ok:
                    break
                first = p if first is None else first
                h = {"ob": ob.name, "face": fi, "side": "front" if nrm.dot(ray) < 0 else "back",
                     "at_mm": round((p - first).length * 1000, 2)}
                if ob.name in hair_names:
                    src = bpy.data.objects[ob.name]
                    h["alpha_uv"] = alpha_at(src, fi, p)
                    nb = nearest_other(p)
                    h["skin_mm"] = None if nb is None else [round(nb[0] * 1000, 2), nb[1]]
                hits.append(h)
                o_ = p + ray * 1e-5
            print("@@probe", json.dumps({"view": v["name"], "px": [x, y], "hits": hits}), flush=True)


def hair_sync(job):
    """Bring the scene's hair in line with the spec's and save (the live session: shown as it is)."""
    _open(job["blend"], job.get("live"))
    made = blender_hair.show(job.get("hair") or {})
    if not job.get("live"):
        bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=job["blend"], compress=False)
    print("@@made", json.dumps(made))


def cloth_sync(job):
    """Bring the scene's garments in line with the simulated ones and save (the live session: shown as it is)."""
    import blender_cloth
    _open(job["blend"], job.get("live"))
    made = blender_cloth.show(job.get("cloth") or [])
    if not job.get("live"):
        bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=job["blend"], compress=False)
    print("@@made", json.dumps(made))


def hair_export(job):
    """The hair's low poly + Cycles-baked maps (blender_hair.export_bake), in an empty scene."""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    blender_hair.export_bake(job)


def hair_strands_eval(job):
    """A strands job (hair_strands_job.job) built in an empty scene: every evaluated strand dumped to an npz, and / or
    written as a groom (Alembic, USD)."""
    import blender_strands
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    blender_strands.show(job["strands"])
    bpy.context.view_layer.update()
    print("@@strands", json.dumps(blender_strands.stats()), flush=True)
    if job.get("out"):
        blender_strands.dump(job["out"])
    if job.get("abc") or job.get("usd"):
        print("@@groom", json.dumps(blender_strands.export_groom(job.get("abc"), job.get("usd"))), flush=True)


MODES = {"hair_glb_look": hair_glb_look, "hair_strands_eval": hair_strands_eval, "cloth_sync": cloth_sync, "hair_export": hair_export, "hair_stage": hair_stage, "hair_look": hair_look, "hair_sync": hair_sync, "pull": pull, "sync": sync, "render": render, "bake_maps": bake_maps, "bake_inputs": bake_inputs}

if __name__ == "__main__" and "--" in sys.argv:  # run as a script by headless Blender; imported in a live session
    job = json.load(open(sys.argv[sys.argv.index("--") + 1]))
    MODES[job["mode"]](job)
