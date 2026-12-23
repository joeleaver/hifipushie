"""Artist retopo, step 3b: repair each bake (numpy / scipy / PIL; the spike used OpenCV).

Per tag ("low", "lod1", every prop):
  thin parts     -> the short-offset bake, where low_thin.png says the part is thin AND that bake hit the sculpt (both
                    maps and the coverage); where it hit nothing its maps are black, and the normal bake stands
  misses         -> (coverage black inside an island: the rays found nothing) filled from the nearest texels that hold a
                    colour of the sculpt's (covered, not invented), then smoothed over the hole (the spike's TELEA
                    inpaint, approximated)
  lod1           -> what its bake missed or hit past a nearer surface (a ray through a lid: the head's inside) takes low's MENDED
                    colour at the same place (both in lod1_at.npy; low is repaired first), normals flat
  beside an eye, a prop, a cut part -> (<tag>_beside.png) what the bake hit stands; a miss wider than a few
                    texels, or whose nearest colour is another island's, takes the SURFACE-diffused colour
                    (<tag>_diffused.png) and flat normals
  invented skin  -> (pinned surfaces, lids; prop texels touching the body) colour: the SURFACE-diffused colour (else a
                    pull-push of the trusted colour, for props); normals FLAT (no sculpted detail there)
  mouth inside   -> dark (RGB 70, 22, 38), flat normals
  a cut part's contact shadow -> (texels darker than 0.6 x the part's median luminance: the splat baked the body's
                    shadow into it) refilled from the part's own colour. Only for cut parts: an eye's pupil is dark
                    on purpose
  margins        -> the whole gutter takes its nearest island's colour (no seams at mip levels)
Reads the raw maps and masks (color.png, normal.png / <tag>_color.png, <tag>_normal.png ...) and writes the repaired ones
under the same names into another folder; the raw ones stay."""
from __future__ import annotations

import os

import numpy as np
from PIL import Image
from scipy import ndimage as nd

FLAT = np.array([128, 128, 255], np.float32)          # a flat tangent-space normal (RGB)
MOUTH = np.array([70, 22, 38], np.float32)


def _read(p):
    return np.asarray(Image.open(p)) if os.path.exists(p) else None


def _grey(a):
    return a if a is None or a.ndim == 2 else a[..., 0]


def pull_push(img, known):
    """unknown texels from a smooth multi-scale average of the known ones"""
    img = img.astype(np.float32); w = known.astype(np.float32)
    levels = [(img * w[..., None], w)]
    while min(levels[-1][1].shape) > 2:
        a, ww = levels[-1]
        h, wd = (ww.shape[0] // 2) * 2, (ww.shape[1] // 2) * 2
        a2 = a[:h, :wd].reshape(h // 2, 2, wd // 2, 2, -1).sum((1, 3)); w2 = ww[:h, :wd].reshape(h // 2, 2, wd // 2, 2).sum((1, 3))
        levels.append((a2, w2))
    a, ww = levels[-1]; filled = a / np.maximum(ww, 1e-6)[..., None]
    for a, ww in reversed(levels[:-1]):
        up = nd.zoom(filled, (ww.shape[0] / filled.shape[0], ww.shape[1] / filled.shape[1], 1), order=1)
        mine = a / np.maximum(ww, 1e-6)[..., None]; k = np.clip(ww * 4, 0, 1)[..., None]
        filled = mine * k + up * (1 - k)
    return filled


def inpaint(rgb, mask, source, passes=6):
    """fill masked texels: copy the nearest `source` texel, then average inside the hole a few times. Without a source
    there is nothing to copy: as it was"""
    if not mask.any() or not source.any():
        return rgb
    iy, ix = nd.distance_transform_edt(~source, return_distances=False, return_indices=True)
    out = rgb[iy, ix].astype(np.float32)
    for _ in range(passes):
        sm = nd.uniform_filter(out, size=(3, 3, 1))
        out[mask] = sm[mask]
    return np.clip(out, 0, 255).astype(np.uint8)


def over(base, base_hit, top, top_hit, share):
    """top laid over base by share (0..1), each only where its bake hit the sculpt"""
    w = np.where(top_hit, np.where(base_hit, share, share > 0), 0.0).astype(np.float32)[..., None]
    return (base * (1 - w) + top * w).astype(np.uint8)


def softened(mask, island, sigma):
    """the mask, 0..1, blurred within each island alone: neither the gutter nor the island across it thins it at a border"""
    out = np.zeros(mask.shape, np.float32); lab, _ = nd.label(island, np.ones((3, 3), bool)); pad = 4 * sigma + 1
    at = nd.find_objects(lab)
    for k in np.unique(lab[mask & island]):
        s = tuple(slice(max(a.start - pad, 0), a.stop + pad) for a in at[k - 1]); me = lab[s] == k
        blur = lambda a: nd.gaussian_filter(a.astype(np.float32), sigma)
        out[s][me] = np.minimum(blur(me & mask[s]) / np.maximum(blur(me), 1e-6), 1)[me]
    return out


def repair(D: str, tag: str, out_dir: str, part: bool = False) -> dict:
    j = lambda f: os.path.join(D, f)
    cpath = j("color.png") if tag == "low" else j(f"{tag}_color.png")
    npath = j("normal.png") if tag == "low" else j(f"{tag}_normal.png")
    col, nor = _read(cpath), _read(npath)
    hit = _grey(_read(j(f"{tag}_cover.png"))) > 128
    island = _grey(_read(j(f"{tag}_island.png"))) > 128
    thin, short = _grey(_read(j(f"{tag}_thin.png"))), _grey(_read(j(f"{tag}_cover_thinbake.png")))
    if thin is not None and short is not None:
        short, share = short > 128, thin.astype(np.float32) / 255
        col, nor = (over(a, hit, _read(p.replace(".png", "_thinbake.png")), short, share) for a, p in ((col, cpath), (nor, npath)))
        hit = hit | (short & (share > 0))
    inv = _grey(_read(j(f"{tag}_invented.png")))
    beside, dif = _grey(_read(j(f"{tag}_beside.png"))), _read(j(f"{tag}_diffused.png"))
    lod = tag == "lod1" and os.path.exists(j("lod1_at.npy"))
    if lod:      # the full mesh, mended already, at the same place: its colour; a hit past a nearer surface is a miss
        at = np.load(j("lod1_at.npy")); known = np.isfinite(at[..., 0])
        y, x = nd.distance_transform_edt(~known, return_distances=False, return_indices=True); at = at[y, x]
        there = lambda a: a[np.clip(((1 - at[..., 1]) * a.shape[0]).astype(int), 0, a.shape[0] - 1), np.clip((at[..., 0] * a.shape[1]).astype(int), 0, a.shape[1] - 1)]
        dif = there(_read(os.path.join(out_dir, "color.png"))); hit = hit & (at[..., 2] < 0.5)
    invented = (inv > 64) & island if inv is not None else np.zeros_like(island)
    shadow = 0
    if part:     # a separate part is one coloured piece: where it touched the body the splat baked the CONTACT SHADOW
        lum = col[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
        ok = island & hit & ~invented
        med = float(np.median(lum[ok])) if ok.any() else 0.0
        sh = island & (lum < 0.6 * med); shadow = int(sh.sum()); invented = invented | sh
    rgb_c, rgb_n = col[..., :3].copy(), nor[..., :3].copy()
    lost = island & ~hit; miss = lost & ~invented
    own = island & hit & ~invented; own = own if own.any() else island & hit      # the texels that hold the sculpt's own
    mk = nd.binary_dilation(lost, np.ones((3, 3), bool))                          # invented misses too: their soft edge shows
    rgb_c, rgb_n = (inpaint(a, mk, own & ~mk if (own & ~mk).any() else own) for a in (rgb_c, rgb_n))
    if lod:
        rgb_c[mk & island], rgb_n[mk & island] = dif[mk & island][:, :3], FLAT
    elif beside is not None and dif is not None:
        deep = (miss & (beside > 64)).astype(np.float32)
        if own.any():                                   # by the way to the nearest texel of its own; none on its island: wholly
            far, (y, x) = nd.distance_transform_edt(~own, return_indices=True); isle = nd.label(island, np.ones((3, 3)))[0]
            deep *= np.where(isle[y, x] == isle, np.clip((far - 2) / 6, 0, 1), 1)
        w = deep[..., None]
        rgb_c = (rgb_c * (1 - w) + dif[..., :3] * w).astype(np.uint8); rgb_n = (rgb_n * (1 - w) + FLAT * w).astype(np.uint8)
    if invented.any():
        grow = nd.binary_dilation(invented, np.ones((5, 5), bool))
        known = own & ~grow
        pp = dif[..., :3].astype(np.float32) if dif is not None else pull_push(rgb_c, known if known.any() else own)
        soft = softened(grow, island, 3)[..., None]
        rgb_c[invented & lost], rgb_n[invented & lost] = pp[invented & lost], FLAT    # what `inpaint` found nearest may be another island's
        rgb_c = (rgb_c * (1 - soft) + pp * soft).astype(np.uint8)
        rgb_n = (rgb_n * (1 - soft) + FLAT * soft).astype(np.uint8)
    mouth = _grey(_read(j(f"{tag}_mouth.png")))
    if mouth is not None:
        mm = (mouth.astype(np.float32) / 255)[..., None]
        rgb_c = (rgb_c * (1 - mm) + MOUTH * mm).astype(np.uint8)
        rgb_n = (rgb_n * (1 - mm) + FLAT * mm).astype(np.uint8)
    if island.any():                                # the gutter takes its nearest island's colour, all of it: smaller mips never mix in the background
        y, x = nd.distance_transform_edt(~island, return_distances=False, return_indices=True)
        rgb_c, rgb_n = rgb_c[y, x], rgb_n[y, x]
    for arr, pth, orig in ((rgb_c, cpath, col), (rgb_n, npath, nor)):
        out = np.dstack([arr, orig[..., 3]]) if orig.ndim == 3 and orig.shape[2] == 4 else arr
        Image.fromarray(out).save(os.path.join(out_dir, os.path.basename(pth)))
    return {"tag": tag, "misses": int(miss.sum()), "invented": int(invented.sum()), "shadow": shadow}


def repair_all(D: str, out_dir: str) -> list[dict]:
    """every baked tag in the folder; low first, lod1 copies from it"""
    tags = ["low"] + (["lod1"] if os.path.exists(os.path.join(D, "lod1_cover.png")) else [])
    tags += sorted(f[:-10] for f in os.listdir(D) if f.endswith("_cover.png") and f[:-10] not in ("low", "lod1")
                   and not f.endswith("_thick_cover.png"))
    import json
    pj = os.path.join(D, "props.json")
    parts = {c["name"] for c in json.load(open(pj)).get("cut_parts", [])} if os.path.exists(pj) else set()
    return [repair(D, t, out_dir, part=t in parts) for t in tags]
