"""A fabric's own surface as relief on a garment's flat-pattern atlas: the weave and crush of a woven cloth, a knit's
stitches and ribs. The settings (WOVEN, KNIT) are cloth.py's; cloth_maps.py adds these to the sewing details."""
from __future__ import annotations

import re

import numpy as np

from . import cloth

ROWS = 128  # rows of a map worked on at a time (a 2K map is 34 MB per float64 array, and a stitch takes a dozen)


def _rows(T: int) -> list:
    """The rows of a T-texel map in bands."""
    return [slice(a, min(a + ROWS, T)) for a in range(0, T, ROWS)]


def _metres(b: slice, T: int, mpt: float) -> tuple:
    """(x, y) in metres of a band of rows of the atlas (y up; pattern x = weft, y = warp: islands keep the grain)."""
    yy, xx = np.mgrid[b.start:b.stop, 0:T].astype(np.float64)
    return xx * mpt, (T - yy) * mpt


def woven_surface(M: dict, uv: np.ndarray, side: float, T: int, mpt: float, o: dict) -> np.ndarray:
    """Height (m) of a woven cloth's surface on the flat-pattern atlas: twill ribs where resolvable + the crush."""
    wp = dict(cloth.WOVEN, **(o.get("woven") or {}))
    p = float(wp["pitch"])
    fade = float(np.clip((p / mpt - 2.0) / 2.0, 0.0, 1.0)) if o.get("surface") == "twill" else 0.0
    Hc, top = None, 1.0
    if float(wp["crush"]) > 0:
        rng = np.random.default_rng(int(wp["seed"]))
        f, c = (float(v) for v in wp["crush_size"])
        st = max(float(wp["crush_stretch"]), 1.0)
        # orientation field: the creases lie along `crush_dir` (deg from the weft; 90 = down the warp, as cloth hangs)
        # +- `crush_spread` (deg, the field's std), varying over ~`crush_patch` m
        th = ndimage_gaussian(rng.standard_normal((T, T)), float(wp["crush_patch"]) / mpt)
        th = np.radians(float(wp["crush_dir"])) + np.radians(float(wp["crush_spread"])) * th / max(float(th.std()), 1e-9)
        Hc = np.zeros((T, T))
        spec, ridge = np.empty((T, T), complex), np.empty((T, T))
        for lam, wgt in ((f, 0.45), (c, 1.0)):
            out = np.zeros((T, T))
            # anisotropic: noise filtered in the frequency domain (periodic: no edges) along 4 axes, each weighted by
            # how near the local direction is (cos^8, normalised: 8 axes, no visible steps)
            ky = np.fft.fftfreq(T)[:, None] * 2 * np.pi
            kx = np.fft.fftfreq(T)[None, :] * 2 * np.pi
            sig_l, sig_w = st * lam / (2 * np.pi) / mpt, lam / (2 * np.pi) / mpt
            wsum = np.zeros((T, T))
            for k in range(8):
                ak = np.pi * k / 8
                np.fft.fft2(rng.standard_normal((T, T)), out=spec)
                for b in _rows(T):
                    ku, kv = kx * np.cos(ak) + ky[b] * np.sin(ak), -kx * np.sin(ak) + ky[b] * np.cos(ak)
                    spec[b] *= np.exp(-0.5 * ((ku * sig_l) ** 2 + (kv * sig_w) ** 2))
                r = np.fft.ifft2(spec, out=spec).real
                r /= max(float(r.std()), 1e-12)
                for b in _rows(T):  # crests where the noise crosses 0
                    ridge[b] = (1.0 - np.minimum(np.abs(r[b]), 2.5) / 2.5) ** float(wp["crush_sharp"])
                mean = ridge.mean()
                for b in _rows(T):
                    wk = np.cos(th[b] - ak) ** 8
                    out[b] += wk * (ridge[b] - mean)
                    wsum[b] += wk
            out /= wsum
            top = max(float(out.std()), 1e-12)
            for b in _rows(T):
                Hc[b] += wgt * out[b] / top
        top = max(float(Hc.std()), 1e-12)
    H = np.zeros((T, T), np.float32)
    for b in _rows(T):
        h = np.zeros((b.stop - b.start, T))
        if fade > 0:
            X, Y = _metres(b, T, mpt)
            a = np.radians(float(wp["angle"]))
            ph = (X * np.sin(a) - Y * np.cos(a)) / p  # across the ribs
            h += fade * float(wp["weave_depth"]) * (np.abs(((ph % 1.0) - 0.5)) * 4 - 1)
        if Hc is not None:
            h += float(wp["crush"]) * Hc[b] / top / 2.0
        H[b] = h
    return H


def knit_surface(M: dict, uv: np.ndarray, side: float, T: int, mpt: float, o: dict) -> tuple:
    """(height m, shade 0..1) of knitted stitches on the flat-pattern atlas, per piece by its name / role."""
    from PIL import Image, ImageDraw
    kp = dict(cloth.KNIT, **(o.get("knit") or {}))
    ids = Image.new("I", (T, T), 0)
    dr = ImageDraw.Draw(ids)
    for k in range(len(M["names"])):
        ring = np.where((M["piece"] == k) & M["border"])[0]
        if len(ring) >= 3:
            dr.polygon([(uv[i][0] * T, (1 - uv[i][1]) * T) for i in ring], fill=k + 1)
    ids = np.asarray(ids)
    w, c = float(kp["wale"]), float(kp["course"])
    rng0 = np.random.default_rng(11)
    jit = ndimage_gaussian(rng0.standard_normal((T, T)), max(1.0, 0.6 * w / mpt))
    jit *= float(kp["jitter"]) / max(float(np.abs(jit).std()) * 2.5, 1e-9)  # (yarn: stitches a little uneven)
    rib_roles = set(kp["rib"])
    rib_k = [k for k, nm in enumerate(M["names"]) if re.sub(r"\.(L|R)$", "", nm) in rib_roles]
    fans = []  # (piece, centre in the atlas, radius of the sewn edge, side)
    if rib_k:
        for k in rib_k:  # a band cut as an annular sector (generate top_ratio): its ribs run radially, not along x
            nm_ = M["names"][k]
            q = [(M.get("points") or {}).get(f"{nm_}:{p_}") for p_ in ("sw", "s", "se")]
            if any(v_ is None for v_ in q):
                continue
            A, Bq, Cq = (np.asarray(M["uv"][v_], float) for v_ in q)
            d_ = 2 * ((A[0] - Cq[0]) * (Bq[1] - Cq[1]) - (Bq[0] - Cq[0]) * (A[1] - Cq[1]))
            if abs(d_) < 1e-9 or np.linalg.norm(A - Cq) < 1e-6:
                continue  # straight: x is already along the band
            a2, b2, c2 = A @ A, Bq @ Bq, Cq @ Cq
            ctr = np.array([(a2 * (Bq[1] - Cq[1]) + b2 * (Cq[1] - A[1]) + c2 * (A[1] - Bq[1])) / d_,
                            (a2 * (Cq[0] - Bq[0]) + b2 * (A[0] - Cq[0]) + c2 * (Bq[0] - A[0])) / d_])
            R_ = float(np.linalg.norm(Bq - ctr))
            if R_ > 5.0:
                continue
            sel_ = M["piece"] == k  # the piece's atlas offset (atlas_uv only translates pieces)
            off = (np.asarray(uv[sel_], float) * side).mean(0) - np.asarray(M["uv"][sel_], float).mean(0)
            c_at = ctr + off
            fans.append((k, c_at, R_, np.sign(ctr[1] - Bq[1] or 1.0)))
    rng = np.random.default_rng(7)
    fz = ndimage_gaussian(rng.standard_normal((T, T)), 1.2)
    fz /= max(float(np.abs(fz).max()), 1e-9)
    H, S = np.empty((T, T), np.float32), np.empty((T, T), np.float32)
    for b in _rows(T):
        X, Y = _metres(b, T, mpt)  # (pattern x, y: islands keep the grain straight)
        fu = ((X / w + jit[b]) % 1.0) - 0.5  # across a column: -0.5 .. 0.5
        v = ((Y / c + 0.7 * jit[b]) % 1.0)  # up a stitch
        # a stitch: two legs leaning in to a V (each leg a bump centred off the column's middle by a share that narrows
        # up the stitch), the legs' tops tucked under the next course
        leg = 0.26 - 0.12 * v
        bump = np.exp(-((np.abs(fu) - leg) / 0.14) ** 2) * (0.55 + 0.45 * np.sin(np.pi * v))
        st = bump - 0.35  # (0 mean-ish: grooves between the columns and the courses)
        Hs = float(kp["depth"]) * st
        shade = 1.0 - float(kp["trough"]) * np.clip(-st / 0.35, 0, 1)
        if rib_k:
            m = np.isin(ids[b], [k + 1 for k in rib_k])
            per = (int(kp["rib_knit"]) + int(kp["rib_purl"])) * w
            Xr = X.copy()
            for k, c_at, R_, sg_ in fans:
                m_k = ids[b] == k + 1
                ang_ = np.arctan2(X[m_k] - c_at[0], -(Y[m_k] - c_at[1]) * sg_)
                Xr[m_k] = ang_ * R_ + 10.0  # arc length along the sewn edge
            ph = (Xr % per) / per  # knit columns raised, purl columns sunk
            kn = float(kp["rib_knit"]) / (int(kp["rib_knit"]) + int(kp["rib_purl"]))
            rib = 0.5 + 0.5 * np.tanh((kn / 2 - np.abs(ph - kn / 2)) / 0.06)
            Hr = float(kp["rib_depth"]) * (rib - 0.5) + float(kp["rib_stitch"]) * Hs * rib
            Hs = np.where(m, Hr, Hs)
            shade = np.where(m, 1.0 - float(kp["rib_shade"]) * (1 - rib), shade)
        shade = shade * (1.0 + float(kp["fuzz"]) * fz[b])
        H[b], S[b] = Hs * (ids[b] > 0), np.clip(shade, 0.5, 1.15)
    return H, S


def ndimage_gaussian(a, s):
    from scipy import ndimage
    return ndimage.gaussian_filter(a, s)
