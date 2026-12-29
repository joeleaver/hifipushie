"""The export's paint maps baked by Cycles from the scene's materials (the "bake_maps" job of blender_scene.py; runs in
Blender's Python): paint images prefiltered to the bake's spacing, the low poly, each pass's emission, the bake."""

import json
import os
import time

import bpy
import numpy as np


STRIP_POINTS = 2048 * 2048  # points baked at once: Cycles takes ~215 bytes for each while it bakes (0.9 GB)


def box_down(a, k: int):
    """(H, W, C) array averaged over k x k blocks (the edge rows / columns past a whole block dropped): one mip level."""
    H, W = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    return a[:H, :W].reshape(H // k, k, W // k, k, -1).mean((1, 3))


def prefilter_images(spacing_m: float, min_ratio: float = 1.5) -> list:
    """(s14) Every image node tagged hp_px_m whose pixel is finer than `spacing_m` / min_ratio gets a box-downsampled copy
    (factor = spacing / pixel, rounded down): what a GPU's mipmaps do in the live look, which Cycles' bake doesn't."""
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
    for im in [bpy.data.images.get(name) for name in {name for name, _ in done}]:
        if im is not None and im.users == 0:  # only its mip is baked: a 4K float original holds 270 MB
            bpy.data.images.remove(im)
    return lines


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


def _emit(mat, what):
    """Point a part material's output at an emission of what it computes: "color" (the base colour), "rms"
    (roughness, metallic, specular as RGB) or "aoh" (red: the ao_raw vertex attribute, green: painted relief in m
    as 0.5 + height x blender_scene.HEIGHT_SCALE). Emission sampling is off: an emissive material otherwise makes every
    triangle a light, and Cycles builds a light tree over millions of them on every bake call (~5 s each)."""
    from blender_scene import HEIGHT_SCALE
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
    its own scene mesh selected, so a log never picks up the chinking beside it. Writes <out>/atlas<i>_<map>.npy
    (color, rms, ao, height, blink: rows top first, as the PNGs) and prints timings.

    Memory: Cycles takes ~215 bytes per point of the image it bakes, whatever the part's size (measured, Blender 5.1:
    3.8 GB for 4096^2 = a 2K atlas at 2 x 2). So an atlas over STRIP_POINTS is baked in strips, one after another, and
    nothing else that can wait is held: the finished maps on disk, nothing in the file that isn't baked. Cycles seeds
    each point's jitter by its place in the image, so a strip's noise is another draw than a whole image's (Joe's
    choice, 2026-12-29); each strip has its own seed, or they would all repeat the first one's."""
    from blender_scene import _device, _open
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
    scene.cycles.use_adaptive_sampling = False  # (never takes effect at these few samples; its buffers cost 16 bytes a point)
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
    blink = any(m.node_tree and m.node_tree.nodes.get("hp_blink") for m in bpy.data.materials)
    keep = set(highs.values())
    for ob in keep:  # one hung under something that goes stays where it is
        if ob.parent is not None:
            M = ob.matrix_world.copy()
            ob.parent = None
            ob.matrix_world = M
    for ob in [ob for ob in bpy.data.objects if ob not in keep]:  # hair, garments, lashes, other prefabs: never baked
        bpy.data.objects.remove(ob)
    bpy.data.orphans_purge(do_recursive=True)
    WHAT = ("color", "rms", "aoh")  # ao and painted height share a pass (red, green)
    blink_nodes = [m.node_tree.nodes.get("hp_blink") for m in bpy.data.materials if m.node_tree and m.node_tree.nodes.get("hp_blink")]
    if blink:   # the blink-faded layers (crease line, lid occlusion): the base colour WITHOUT them, then a second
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

    def strips(ai):
        """[(first row, rows)] of points baked together, from the bottom (v = 0) up, whole texels each."""
        n = job["atlases"][ai] * ss[ai]
        h = min(n, max(1, STRIP_POINTS // n // ss[ai]) * ss[ai])
        return [(y, min(h, n - y)) for y in range(0, n, h)]

    def new_image(ai, what, rows):
        im = bpy.data.images.new(f"a{ai}_{what}", job["atlases"][ai] * ss[ai], rows, alpha=True, float_buffer=True)
        im.colorspace_settings.name = "Non-Color"
        im.generated_color = (0, 0, 0, 0)
        return im

    def read(ai, im, out, y0):
        """The strip `im` (from point row y0) into out, the atlas's (size, size, 4) rows top first: ss x ss blocks
        averaged over the points baked (alpha weighted; alpha = the share baked). The image is freed."""
        n, s, rows = job["atlases"][ai], ss[ai], im.size[1]
        a = np.empty(rows * n * s * 4, np.float32)
        im.pixels.foreach_get(a)
        bpy.data.images.remove(im)
        a = a.reshape(rows, n * s, 4)[::-1]  # Blender's rows start at the bottom
        out = out[n - (y0 + rows) // s:n - y0 // s]
        if s == 1:
            out[:] = a
            return
        for y in range(0, len(out), 64):  # a few rows at a time
            p = a[y * s:(y + 64) * s]
            m = len(p) // s
            w = (p[..., 3:] > 0).astype(np.float32)
            b = (p * w).reshape(m, s, n, s, 4).sum((1, 3))
            cnt = w.reshape(m, s, n, s, 1).sum((1, 3))
            out[y:y + m, :, :3] = b[..., :3] / np.maximum(cnt, 1)
            out[y:y + m, :, 3] = cnt[..., 0] / (s * s)

    path = lambda ai, key: f"{job['out']}/atlas{ai}_{key}.npy"  # noqa: E731
    lows = {pt["key"]: _low("low_" + pt["key"], pt["low"]) for pt in job["parts"]}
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
    uvs = {pt["key"]: np.load(pt["low"])["uv"].astype(np.float64) for pt in job["parts"]}
    seed = scene.cycles.seed
    for what in WHAT:
        for bn in blink_nodes:
            bn.outputs[0].default_value = 1.0 if what == "color_blink" else 0.0
        for m in {mat for ob in highs.values() for mat in ob.data.materials if mat}:
            _emit(m, "color" if what == "color_blink" else what)
        t1, done = time.time(), 0
        for ai, size in job["atlases"].items():
            out = np.zeros((size, size, 4), np.float32)
            here, n = [pt for pt in job["parts"] if str(pt["atlas"]) == ai], size * ss[ai]
            for k, (y0, rows) in enumerate(strips(ai) if here else []):
                tex.image = im = new_image(ai, what, rows)
                scene.cycles.seed = seed + k
                for pt in here:
                    hi, lo, uv = highs[pt["key"]], lows[pt["key"]], uvs[pt["key"]]
                    if rows < n:  # the strip fills the image: v runs over it alone, what lies outside isn't drawn
                        if uv[:, 1].max() * n < y0 - 1 or uv[:, 1].min() * n > y0 + rows + 1:
                            continue
                        uv = np.stack([uv[:, 0], (uv[:, 1] * n - y0) / rows], 1)
                        lo.data.uv_layers.active.data.foreach_set("uv", uv.astype(np.float32).ravel())
                        lo.data.update()
                    for ob in everything:
                        ob.hide_render = ob is not hi and ob is not lo
                        ob.select_set(False)
                    hi.hide_render = lo.hide_render = False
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
                read(ai, im, out, y0)
            np.save(path(ai, what), out)
            done += len(here)
            print(f"@@progress {what} {done}/{len(job['parts'])} atlas {ai} {time.time() - t1:.0f}s", flush=True)
        times[what] = round(time.time() - t1, 1)
    times["supersample"] = sorted(set(ss.values()))
    for ai in job["atlases"]:
        aoh = np.load(path(ai, "aoh"))
        np.save(path(ai, "ao"), aoh[..., [0, 3]])  # (value, share baked)
        np.save(path(ai, "height"), aoh[..., [1, 3]])
        os.remove(path(ai, "aoh"))
        if "color_blink" in WHAT:   # the multiplier the blink-faded layers make: with / without (<= 1), alpha as baked
            cb, c = np.load(path(ai, "color_blink")), np.load(path(ai, "color"))
            ratio = np.clip(cb[..., :3] / np.maximum(c[..., :3], 1e-4), 0, 1)
            np.save(path(ai, "blink"), np.concatenate([ratio, c[..., 3:]], -1))
            os.remove(path(ai, "color_blink"))
    times["total"] = round(time.time() - t0, 1)
    print("@@times", json.dumps(times))
