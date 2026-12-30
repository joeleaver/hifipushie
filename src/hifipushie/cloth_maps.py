"""A garment's maps, drawn from its flat pattern: the sewing details (seams, topstitching, hems, closures, buttons) as
height, normal, shading and colour on the pattern's atlas. The fabric's own surface is cloth_weave.py, the fine folds
cloth_detail.py; the settings (DETAIL) and the garment's rules are cloth.py's."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import cloth, cloth_weave
from .cloth_weave import _rows

def fine_folds(res: dict, g: dict, uv: np.ndarray, side: float, texture: int | None = None):
    """The fine folds authored from the drape (cloth_detail.wrinkle_height: where the sim's cloth is left compressed,
    real cloth has folds finer than the mesh), as a height map on the atlas for detail_maps(extra=...). On for method
    "settle", or detail {"folds": true}; detail "fold_gain" scales their depth, "fold_opts" overrides the fabric's
    fold sizes. None when off."""
    o = dict(cloth.DETAIL, **(cloth.expanded(g).get("detail") or {}))
    want = o["folds"] if o["folds"] is not None else cloth.method_of(cloth.expanded(g)) == "settle"
    if not want:
        return None
    from . import cloth_detail
    T = int(texture or o["texture"])
    Vd = res["V_drape"] if res.get("V_drape") is not None else res["V_sim"]
    fabn = res["fabric"].get("name", "shirting")
    if res.get("fold_dabs") is None:
        res["fold_dabs"], res["fold_info"] = cloth_detail.fold_dabs(
            res["mesh"], Vd, fabn, cloth.interfacing(res["pieces"], res["mesh"]), float(o["fold_gain"]), opts=o["fold_opts"])
    # (the big folds are in the geometry when the build put them there: the map takes the fine ones only)
    H, info = cloth_detail.wrinkle_height(res["mesh"], Vd, uv, side, T, fabn, opts=o["fold_opts"], dabs=res["fold_dabs"],
                                          big=False if res.get("folds_in_geometry") else None)
    res["fine_folds"] = dict(res.get("fold_info") or {}, **info)
    return H


def _closure_bands(M: dict, uv: np.ndarray, side: float, T: int, px, inside: np.ndarray):
    """The closures' bands and buttonholes on the atlas: (bands [(the window (rows, columns) of the atlas
    it lies in, zone (bool, that window): the band's texels, distance (m) from the closure edge there, band width, finish,
    topstitch)], the texels of any band (T, T), holes [(x, y) px, axis (pattern),
    length (m), vertex])."""
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from . import closures as closuremod
    mpt = side / T
    bands, holes, bandzone = [], [], np.zeros((T, T), bool)
    for c in M.get("closures") or []:
        exy = c.get("edge_xy") or {}
        fin = c.get("finish") or {"over": "box", "under": "french"}
        ts = float(c.get("topstitch", 0.003))
        for sd in ("over", "under"):
            if sd == "under" and c["under"] == c["over"]:
                continue
            band = c.get("band")
            w = band.get(sd) if isinstance(band, dict) else band
            if not w or exy.get(sd) is None or c[sd] not in M["names"]:
                continue
            k_ = M["names"].index(c[sd])
            ring = np.where((M["piece"] == k_) & M["border"])[0]
            vs_ = np.where(M["piece"] == k_)[0]
            if len(ring) < 3 or not len(vs_):
                continue
            off_ = uv[vs_[0]] * side - M["uv"][vs_[0]]  # the piece's place in the atlas (one scale, no turn)
            Q = (np.asarray(exy[sd], float) + off_) / side
            pm = Image.new("L", (T, T), 0)
            ImageDraw.Draw(pm).polygon([px(uv[i]) for i in ring], fill=255)
            pm = np.asarray(pm) > 0
            em = Image.new("L", (T, T), 0)
            ImageDraw.Draw(em).line([px(q) for q in Q], fill=255, width=1)
            ys, xs = np.where(pm)
            if not len(ys):
                continue
            pad = int(float(w) / mpt) + 8
            sub = (slice(max(ys.min() - pad, 0), min(ys.max() + pad + 1, T)), slice(max(xs.min() - pad, 0), min(xs.max() + pad + 1, T)))
            db = (ndimage.distance_transform_edt(np.asarray(em)[sub] == 0) * mpt).astype(np.float32)
            zone = pm[sub] & inside[sub] & (db <= float(w) + 0.004)
            bandzone[sub] |= zone
            bands.append((sub, zone, db, float(w), fin.get(sd, "plain"), ts))
        if c.get("kind") == "buttons":
            for va, vb in c.get("v") or []:
                hx, hy = px(uv[va])
                holes.append((hx, hy, closuremod.hole_axis(c, M, va, vb), float(c.get("size", 0.011)) + 0.003, int(va)))
    return bands, bandzone, holes


def _edges(H, thread, sline, d, kind, arc, banded, codes, o, ts, mpt) -> None:
    """The sewn and free edges on one band of rows, added in place to its height, thread and pressed-line darkening. Per
    texel: d metres to the nearest edge, that edge's kind (detail_maps' L) and place along the outline (m), whether a
    closure's band draws it instead; ts: the topstitching on free edges, in from the edge."""
    # dashes along the outline (topstitching): each stitch a small dent
    per = o["stitch"] + o["stitch_gap"]
    s_ = arc % per  # along the outline at the nearest edge point
    dash = np.clip((o["stitch"] - np.abs(2 * s_ - o["stitch"])) / (1.5 * mpt + 1e-9), 0, 1).astype(np.float32)
    row = lambda at: np.exp(-((d - at) / max(0.0004, 1.2 * mpt)) ** 2)
    # a sewn edge, by its finish (garment_kb.json seam_finishes): a fine groove where the two pieces meet, the
    # allowances under the cloth a faint broad rise (both sides when pressed open, the toward side when pressed to one
    # side), its rows of topstitching. A groove narrower than a texel can't be drawn: it is held to 0.8 texel (the
    # normal map would alias it into dashes). detail seam / seam_width / allowance set override every finish.
    for c in range(2, len(codes)):
        m = kind == c
        if not m.any():
            continue
        fin, sd = codes[c]
        gr = o["seam"] if o["seam"] is not None else fin["groove"]
        gw = max(o["seam_width"] if o["seam_width"] is not None else fin["groove_width"], 0.8 * mpt)
        al = o["allowance"] if o["allowance"] is not None else fin["allowance"]
        mine = fin["sides"] == "both" or sd == 1
        H -= np.where(m, gr * np.exp(-(d / gw) ** 2), 0)
        ln_ = o["seam_line"] if o.get("seam_line") is not None else fin.get("line", 0.0)
        if ln_:  # (dress-garrett aa) the pressed seam's fine line: shading, not a trench (cavity only, no height)
            lw_ = max(fin.get("line_width", 0.0008), 0.8 * mpt)
            sline[:] = np.maximum(sline, np.where(m, ln_ * np.exp(-(d / lw_) ** 2), 0))
        if mine and al:
            aw = max(fin["allowance_width"], 1.5 * mpt)
            H += np.where(m, al * np.exp(-((d - fin["allowance_at"]) / aw) ** 2), 0)
        if mine:
            for r_ in fin["rows"]:
                t_ = np.where(m, row(r_) * dash, 0).astype(np.float32)
                np.maximum(thread, t_, out=thread)
                H -= o["stitch_depth"] * t_
    free = (kind == 1) & ~banded
    # a free edge: a turned hem, the doubled cloth proud up to `hem` in, its fold rounded at the edge
    if o["hem"]:
        hem = np.clip((o["hem"] - d) / (0.15 * o["hem"]), 0, 1) * np.clip(d / 0.0015, 0, 1)
        H += np.where(free, o["hem_height"] * hem, 0)
    # topstitching on free edges (hems, a collar's or a cuff's edge): a dashed line `topstitch` in (a blind-stitched
    # hem, a tailored jacket's or trousers', shows none: the kind's hem default says 0)
    if ts:
        t_ = np.where(free, row(ts) * dash, 0).astype(np.float32)
        np.maximum(thread, t_, out=thread)
        H -= o["stitch_depth"] * t_


def detail_maps(M: dict, uv: np.ndarray, side: float, g: dict, texture: int | None = None, extra=None) -> dict:
    """The sewing details a garment artist sculpts or stamps after the sim, drawn from the pattern itself into maps on
    the flat-pattern atlas: a groove along every sewn edge with the seam allowance's ridge beside it, a dashed
    topstitch line `topstitch` in from every edge (seams and hems), a turned-up hem `hem` deep along free edges (the
    doubled cloth a little proud), and buttons (raised discs with four holes) on marks named button*, buttonholes as
    stitched slots. Returns {"height" (m, float), "normal" (uint8 RGB, tangent space +Y up the image), "cavity"
    (0..1, darkening in grooves), "thread" (0..1 where stitches show), "texels_per_m"}.

    Memory: a 2K map is 4.2 million texels, 34 MB per float64 array: what is worked out per texel of the whole atlas goes a
    band of rows at a time (_rows)."""
    from PIL import Image, ImageDraw
    from scipy import ndimage
    o = dict(cloth.DETAIL, **(cloth.expanded(g).get("detail") or {}))
    T = int(texture or o["texture"])
    mpt = side / T  # metres per texel
    px = lambda q: (q[0] * T, (1 - q[1]) * T)
    sewn = np.zeros(len(M["uv"]), bool)
    if len(M["sew"]):
        sewn[M["sew"].ravel()] = True
    # per sewn vertex its seam and side (0: the seam's first piece, 1: its second, the side a seam pressed to one side
    # lies toward), and each seam's finish (seam_kinds: garment_kb.json seam_finishes)
    sw_ = np.asarray(M["sew"]).reshape(-1, 2)
    vseam = np.full(len(M["uv"]), -1)
    vside = np.zeros(len(M["uv"]), int)
    if len(sw_):
        ss_ = np.asarray(M["sew_seam"])
        vseam[sw_[:, 0]], vside[sw_[:, 0]] = ss_, 0
        vseam[sw_[:, 1]], vside[sw_[:, 1]] = ss_, 1
    kinds = cloth.seam_kinds(M, g) if len(sw_) else {}
    fin_all = cloth.seam_finishes()
    codes = [None, None]  # L code -> (finish numbers, side); 0 none, 1 free edge
    # the fabric's own surface first, while nothing else is held: it takes the most
    knit_v = Hw = None
    if o.get("surface") == "knit":  # knitted stitches (dress-tess: "a smooth sweatshirt")
        Hk, knit_v = cloth_weave.knit_surface(M, uv, side, T, mpt, o)
    if o.get("surface") in cloth.WEAVES:  # a woven fabric's: weave + the crush of a worn, washed cloth
        Hw = cloth_weave.woven_surface(M, uv, side, T, mpt, o)
    inside = Image.new("L", (T, T), 0)
    di = ImageDraw.Draw(inside)
    L = np.zeros((T, T), np.int32)  # 1 free edge, 2+ a seam edge (codes: its finish and side)
    code_of = {}
    A = np.zeros((T, T), np.float32)  # arc length along the piece's outline (m): stitches are dashes along it
    for k in range(len(M["names"])):
        ring = np.where((M["piece"] == k) & M["border"])[0]
        if len(ring) < 3:
            continue
        di.polygon([px(uv[i]) for i in ring], fill=255)
        arc = 0.0
        for a, b in zip(ring, np.roll(ring, -1)):
            if sewn[a] and sewn[b]:
                si_ = int(vseam[a] if vseam[a] >= 0 else vseam[b])
                ck = (kinds.get(si_, "pressed_open"), int(vside[a]))
                if ck not in code_of:
                    code_of[ck] = len(codes)
                    codes.append((fin_all[ck[0]], ck[1]))
                kind = code_of[ck]
            else:
                kind = 1
            pa, pb = np.array(px(uv[a])), np.array(px(uv[b]))
            n = int(np.ceil(np.linalg.norm(pb - pa) * 2)) + 1
            f = np.linspace(0, 1, n)
            q = pa[None] + f[:, None] * (pb - pa)[None]
            xi = np.clip(np.round(q[:, 0]).astype(int), 0, T - 1)
            yi = np.clip(np.round(q[:, 1]).astype(int), 0, T - 1)
            L[yi, xi] = kind
            seg = float(np.linalg.norm(uv[b] - uv[a])) * side
            A[yi, xi] = arc + f * seg
            arc += seg
    inside = np.asarray(inside) > 0
    # (its nearest edge texel per texel: the distances themselves are worked out a band of rows at a time)
    iy, ix = ndimage.distance_transform_edt(L == 0, return_distances=False, return_indices=True)
    H = np.zeros((T, T), np.float32)
    thread = np.zeros((T, T), np.float32)
    sline = np.zeros((T, T))  # darkening of the seams' pressed line (finish "line" / detail seam_line)
    # closures' bands (closures.py), each as its `finish` makes it, from the closure's edge (its piece's pattern
    # polyline carried into the atlas): what lies in a band is drawn by the band, not as a turned hem
    bands, bandzone, holes_done = _closure_bands(M, uv, side, T, px, inside)
    ts = o["topstitch"] if o["topstitch"] is not None else cloth.hem_topstitch(g)
    for b in _rows(T):
        dy, dx = (iy[b] - np.arange(T)[b, None]).astype(float), (ix[b] - np.arange(T)).astype(float)
        d = np.sqrt(dy * dy + dx * dx) * mpt  # metres to the nearest edge
        _edges(H[b], thread[b], sline[b], d, L[iy[b], ix[b]], A[iy[b], ix[b]], bandzone[b], codes, o, ts, mpt)
    # the bands: a box placket stands its three layers proud (rounded at its folded outer edge, a crisp fold at the
    # inner edge where the tuck turns under, a faint shadow just past it) with a row of topstitching `topstitch` in
    # from each edge; a French front only rounds its folded edge (the facing is inside: no rows); a faced edge has one
    # row. (Real heights: shirting ~0.3 mm a layer; a sub-millimetre step reads only as the normal map's crisp line.)
    sstep = lambda x: (lambda t: t * t * (3 - 2 * t))(np.clip(x, 0, 1))
    rowb = lambda db, at: np.exp(-((db - at) / max(0.0004, 1.2 * mpt)) ** 2)
    shadow = np.ones((T, T), np.float32)  # darkening the relief alone can't give (stitch dimples, a slit, the tuck)
    for sub, z_, db, w, fin, ts in bands:
        if fin == "plain":
            continue
        s_b = A[iy[sub], ix[sub]] % 0.0025  # band topstitching: a shirt's fine stitch (~10 per inch: 2 mm stitches, 0.5 mm apart)
        dash_b = np.clip((0.002 - np.abs(2 * s_b - 0.002)) / (1.5 * mpt + 1e-9), 0, 1).astype(np.float32)
        rise = sstep(db / 0.0012)
        if fin == "box":
            h_ = 0.0006 * rise * (1 - sstep((db - w) / 0.0008 + 0.5))
            h_ -= 0.00025 * np.exp(-((db - w - 0.0007) / 0.0006) ** 2)  # the tuck's shadow past the inner fold
            rows_ = [ts, w - ts]
        elif fin == "french":
            h_ = 0.0004 * rise * (1 - sstep((db - w) / 0.004 + 0.5))
            rows_ = []
        else:  # facing
            h_ = 0.0004 * rise * (1 - sstep((db - w) / 0.004 + 0.5))
            rows_ = [ts]
        H[sub] += np.where(z_, h_, 0).astype(H.dtype)
        if fin == "box":  # the tuck under the inner fold throws a thin shadow on the front beside it
            # (wide enough to survive the mip levels at outfit distance: the concept reads the band by its two edges)
            shadow[sub] *= np.where(z_, 1 - 0.22 * np.exp(-((db - w - 0.0008) / 0.0011) ** 2), 1).astype(np.float32)
            shadow[sub] *= np.where(z_, 1 - 0.1 * np.exp(-((db - 0.0006) / 0.0008) ** 2), 1).astype(np.float32)  # the folded edge's shoulder
        for r_ in [r_ for r_ in rows_ if r_ > 0]:  # (topstitch 0: none, a tailored jacket's front)
            t_ = np.where(z_, rowb(db, r_) * dash_b, 0).astype(np.float32)
            thread[sub] = np.maximum(thread[sub], t_)
            H[sub] -= o["stitch_depth"] * t_
            # the row pulls the layers together: a fine shadowed line either side of the stitches
            shadow[sub] *= np.where(z_, 1 - 0.12 * np.exp(-((db - r_) / max(0.0008, 2 * mpt)) ** 2), 1).astype(np.float32)
    del L, A, iy, ix, bands
    # buttonholes, from the closures: a slit cut through, satin-stitched both sides (a bead ~1 mm wide) with a bar tack
    # at each end, `size` + 3 mm long, along the hole's axis (closures.hole_axis: down a placket, along a cuff)
    for hx_, hy_, ax_, ln_, _v in holes_done:
        ux, uy = ax_[0], -ax_[1]  # (image rows run down)
        half = 0.5 * ln_ / mpt
        bead = 0.0013 / mpt
        r0 = int(half + bead + 4)
        sub = (slice(max(int(hy_) - r0, 0), min(int(hy_) + r0 + 1, T)), slice(max(int(hx_) - r0, 0), min(int(hx_) + r0 + 1, T)))
        yy, xx = np.mgrid[sub]
        s_ = ((xx - hx_) * ux + (yy - hy_) * uy) * mpt  # along (m)
        t_ = np.abs(-(xx - hx_) * uy + (yy - hy_) * ux) * mpt  # across
        a_ = np.abs(s_)
        e_ = 0.5 * mpt
        outline = np.clip((0.5 * ln_ - a_) / e_ + 0.5, 0, 1) * np.clip((0.0013 - t_) / e_ + 0.5, 0, 1)
        slit = np.clip((0.5 * ln_ - 0.0012 - a_) / e_ + 0.5, 0, 1) * np.clip((max(0.00025, 0.4 * mpt) - t_) / e_ + 0.5, 0, 1)
        thr = np.clip(outline - slit, 0, 1).astype(np.float32)
        # the beads rounded (dense satin stitches stand ~0.4 mm), the slit a dark cut between them
        bead_h = np.clip(1 - ((t_ - 0.0007) / 0.0007) ** 2, 0, 1) * np.clip((0.5 * ln_ - a_) / 0.0006, 0, 1)
        H[sub] += (0.0004 * np.maximum(bead_h, 0.5 * thr) * (1 - slit) - 0.0012 * slit).astype(H.dtype)
        thread[sub] = np.maximum(thread[sub], 0.6 * thr)
        shadow[sub] *= (1 - 0.12 * thr) * (1 - 0.5 * slit)
    # stitch lines drawn on a piece (its pattern lines named *_stitch: a fly's J, a pocket's outline): dashes along them
    for key_, Ls in (M.get("stitch_lines") or {}).items():
        k_ = M["names"].index(key_.split(":", 1)[0]) if key_.split(":", 1)[0] in M["names"] else None
        vs_ = np.where(M["piece"] == k_)[0] if k_ is not None else []
        if not len(vs_):
            continue
        off_ = uv[vs_[0]] * side - M["uv"][vs_[0]]  # the piece's place in the atlas (one scale, no turn)
        Q = (np.asarray(Ls, float) + off_) / side
        seg_ = np.linalg.norm(np.diff(Q * side, axis=0), axis=1)
        cum_ = np.r_[0, np.cumsum(seg_)]
        per = o["stitch"] + o["stitch_gap"]
        im_ = Image.new("L", (T, T), 0)
        dr_ = ImageDraw.Draw(im_)
        for s0 in np.arange(0, cum_[-1], per):
            pa, pb = (np.array([np.interp(s_, cum_, Q[:, 0]), np.interp(s_, cum_, Q[:, 1])]) for s_ in (s0, min(s0 + o["stitch"], cum_[-1])))
            dr_.line([px(pa), px(pb)], fill=255, width=max(1, int(round(0.0009 / mpt))))
        st_ = np.asarray(im_, np.float32) / 255.0
        thread = np.maximum(thread, st_)
        H -= o["stitch_depth"] * st_
    # pressed creases (press folds standing OUT past 180 deg, a trouser's crease): the pressed edge itself, a sharp
    # ridge `crease_width` either side of the fold's row, as high as its angle asks (a mesh at 1-2 cm turns a crease
    # over a triangle's width: a soft rounded ridge, not the knife edge an iron leaves)
    cw_ = float((g.get("detail") or {}).get("crease_width", 0.0025))
    for fd in M.get("folds") or []:
        if fd.get("kind") != "press" or float(fd.get("angle", 180)) <= 182 or not fd.get("rows"):
            continue
        row_ = np.asarray(fd["rows"][0], np.int64)
        if len(row_) < 2:
            continue
        im_ = Image.new("L", (T, T), 0)
        ImageDraw.Draw(im_).line([px(uv[v]) for v in row_], fill=255, width=1)
        from scipy.ndimage import distance_transform_edt as _edt
        dc_ = _edt(np.asarray(im_) == 0) * mpt
        amp_ = 0.0006 * min(1.0, (float(fd["angle"]) - 180.0) / 25.0) * min(1.0, 0.5 + float(fd.get("strength", 0.6)))
        H += (amp_ * np.clip(1.0 - dc_ / cw_, 0.0, 1.0) ** 2).astype(H.dtype)
    # buttons and buttonholes on the pieces' marks
    btn = np.zeros((T, T), np.float32)
    # (a closure's HOLE marks are not buttons, whatever they are called: a jacket's fronts both carry "button<n>",
    # and the over front got a button drawn on its own buttonhole)
    hole_marks = {f"{c_['over']}:{a_}" for c_ in (M.get("closures") or []) if c_.get("under") != c_.get("over")
                  for a_, _b in (c_.get("pairs") or [])}
    from . import closures as closuremod_
    covered_ = closuremod_.covered_buttons(M)  # (under a closed lap: the 3D button sits on the hole over them)
    if o["buttons"]:
        for nm, v in M["marks"].items():
            mk = nm.split(":", 1)[1]
            cx, cy = px(uv[v])
            if mk.startswith("button") and not mk.startswith("buttonhole") and nm not in hole_marks and v not in covered_:
                r = 0.0055 / mpt
                yy, xx = np.ogrid[:T, :T]
                x0, x1, y0, y1 = int(cx - r - 2), int(cx + r + 3), int(cy - r - 2), int(cy + r + 3)
                sub = (slice(max(y0, 0), min(y1, T)), slice(max(x0, 0), min(x1, T)))
                rr = np.hypot(xx[:, sub[1]] - cx, yy[sub[0], :] - cy) / r
                # a flat sew-through button: a low rim round a dished middle (a dome read as a rivet)
                bump = (0.0014 + 0.0004 * np.exp(-((rr - 0.85) / 0.08) ** 2)) * np.clip((1 - rr) / 0.06, 0, 1)
                for hx, hy in ((-0.28, -0.28), (0.28, -0.28), (-0.28, 0.28), (0.28, 0.28)):
                    hr = np.hypot(xx[:, sub[1]] - (cx + hx * r), yy[sub[0], :] - (cy + hy * r)) / (0.13 * r)
                    bump -= 0.0012 * np.clip(1 - hr ** 2, 0, 1)
                H[sub] = np.maximum(H[sub], bump)
                btn[sub] = np.maximum(btn[sub], (rr < 1).astype(np.float32))
            elif mk.startswith("buttonhole") and v not in {h_[4] for h_ in holes_done}:
                w, hh = 0.0075 / mpt, 0.0012 / mpt  # a slot along the placket (pattern y)
                yy, xx = np.ogrid[:T, :T]
                sub = (slice(max(int(cy - w - 3), 0), min(int(cy + w + 3), T)),
                       slice(max(int(cx - 3 * hh - 3), 0), min(int(cx + 3 * hh + 3), T)))
                ex = np.abs(xx[:, sub[1]] - cx)
                ey = np.abs(yy[sub[0], :] - cy)
                rim = (ey < w) & (ex < 2.5 * hh)
                slot = (ey < w * 0.9) & (ex < 0.6 * hh)
                H[sub] += np.where(rim, 0.0004, 0) - np.where(slot, 0.0012, 0)
                thread[sub] = np.maximum(thread[sub], np.where(rim & ~slot, 1.0, 0))
    if knit_v is not None:
        H += Hk
        del Hk
    if Hw is not None:
        H += Hw
    if extra is not None:  # authored fine folds (fine_folds), under the sewing details
        extra = np.asarray(extra, np.float32)
        H += extra
    H *= inside
    thread *= inside
    N, cav = np.empty((T, T, 3), np.uint8), np.empty((T, T), np.float32)
    for b in _rows(T):
        # normal from the height's slope (tangent space: +x along the image's u, +y up the image); a row more each side
        a = max(b.start - 1, 0)
        gy, gx = (v[b.start - a:b.stop - a] for v in np.gradient(H[a:b.stop + 1].astype(np.float64), mpt))
        n = np.dstack([-gx, gy, np.ones_like(gx)])  # image rows run down: up the image is -row
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        N[b] = ((n * 0.5 + 0.5) * 255).round().astype(np.uint8)
        in_ = inside[b]
        Hc = H[b] - (extra[b] * in_ if extra is not None else 0)  # (folds don't darken like grooves)
        if Hw is not None:  # (nor does the cloth's crush)
            Hc = Hc - Hw[b] * in_
        c = (np.clip(1 + Hc / 0.004, 0.7, 1.0) * np.where(in_, shadow[b], 1) * (1 - sline[b] * in_)).astype(np.float32)
        if knit_v is not None:  # (yarn: the troughs between stitches darker, the fibre's fuzz a fine mottle)
            c = (c * np.where(in_, knit_v[b], 1.0)).astype(np.float32)
        cav[b] = c
    btn *= inside
    return {"height": H, "normal": N, "cavity": cav, "thread": thread.astype(np.float32), "button": btn, "inside": inside,
            "texels_per_m": T / side}


def write_maps(path_stem: Path, M: dict, uv: np.ndarray, side: float, g: dict, texture: int | None = None,
               extra=None) -> dict:
    """The garment's base colour (its colour, grooves darker, stitches in thread colour), normal and height PNGs
    from detail_maps. Returns {channel: path}."""
    from PIL import Image
    dm = detail_maps(M, uv, side, g, texture, extra)
    rgb = np.array([int(g.get("color", "#8fb3d9").lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], float)
    thread = np.array([int(((g.get("detail") or {}).get("thread") or g.get("color", "#8fb3d9")).lstrip("#")[i:i + 2], 16)
                       for i in (0, 2, 4)], float)
    if not (g.get("detail") or {}).get("thread"):
        thread = np.clip(rgb * 1.18 + 12, 0, 255)  # a shade lighter than the cloth (matched thread catches light)
    button = np.array([int(cloth.button_color(g, next((c for c in M.get("closures") or [] if c.get("kind") == "buttons"), None)).lstrip("#")[i:i + 2], 16)
                       for i in (0, 2, 4)], float)
    T = len(dm["height"])
    color, shade, height = np.empty((T, T, 3), np.uint8), np.empty((T, T), np.uint8), np.empty((T, T), np.uint16)
    for r in _rows(T):
        cav, th, bt = dm["cavity"][r], dm["thread"][r], dm["button"][r]
        C = rgb[None, None] * cav[..., None]
        t = th[..., None] * 0.8
        C = C * (1 - t) + thread[None, None] * t
        b = bt[..., None]
        C = C * (1 - b) + button[None, None] * cav[..., None] * b
        color[r] = np.clip(C, 0, 255).astype(np.uint8)
        sh = cav * (1 - th * 0.8) + th * 0.8
        sh = sh * (1 - bt) + bt * cav
        shade[r] = (np.clip(sh, 0, 1) * 255).astype(np.uint8)
        height[r] = (np.clip(0.5 + dm["height"][r] / 0.004, 0, 1) * 65535).astype(np.uint16)
    out = {}
    out["basecolor"] = Path(f"{path_stem}_basecolor.png")
    Image.fromarray(color).save(out["basecolor"])
    out["shade"] = Path(f"{path_stem}_shade.png")  # the detail's shading alone (the scene multiplies the colour by it)
    Image.fromarray(shade).save(out["shade"])
    out["normal"] = Path(f"{path_stem}_normal.png")
    Image.fromarray(dm["normal"]).save(out["normal"])
    out["height"] = Path(f"{path_stem}_height.png")
    Image.fromarray(height).save(out["height"])
    out["texels_per_m"] = dm["texels_per_m"]
    return out
