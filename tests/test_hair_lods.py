"""Hair / lash LODs in the character export (round 28): every hair tier's uv must index the atlas its GLB wears
(asset's LOD1-3 hair read LOD0's 2048 x 2048 atlas with uv made for a 2048 x 1024 one: a bald crown, a torn tail),
and the lashes fit what the eyes / teeth leave of their budget."""
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from hifipushie import lods_part
from hifipushie import hair_export


def _atlas(d: Path, img: np.ndarray) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    f = {}
    for k in ("basecolor", "normal", "aux"):
        f[k] = d / f"hair_{k}.png"
        Image.fromarray(img).save(f[k])
    f["specular"] = d / "hair_specular_gltf.png"
    Image.fromarray(np.full((4, 4, 4), 255, np.uint8)).save(f["specular"])
    return f


def _alpha_at(img: np.ndarray, uv: np.ndarray) -> np.ndarray:  # glTF-style lookup of uv made with v up
    H, W = img.shape[:2]
    x = np.clip((uv[:, 0] * W).astype(int), 0, W - 1)
    y = np.clip(((1 - uv[:, 1]) * H).astype(int), 0, H - 1)
    return img[y, x, 3]


def test_share_atlas():
    rng = np.random.default_rng(0)
    tiles = rng.integers(0, 255, (64, 128, 4), dtype=np.uint8)
    bake = rng.integers(0, 255, (64, 128, 4), dtype=np.uint8)
    hero = np.concatenate([tiles, bake], 0)  # the hero tier: tiles over the baked block
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        f0, f1 = _atlas(t / "hero", hero), _atlas(t / "main", tiles)
        uv = rng.random((500, 2)).astype(np.float32)
        want = _alpha_at(tiles, uv)
        part = {"uv": uv.copy()}
        assert not np.array_equal(_alpha_at(hero, uv), want)  # the round-27 fault: tier uv on LOD0's atlas
        assert hair_export.share_atlas(part, f1, f0)
        assert np.array_equal(_alpha_at(hero, part["uv"]), want), "tier uv must land on the same texels"
        same = {"uv": uv.copy()}
        assert hair_export.share_atlas(same, f0, f0) and np.array_equal(same["uv"], uv)
        other = _atlas(t / "other", rng.integers(0, 255, (64, 128, 4), dtype=np.uint8))
        keep = {"uv": uv.copy()}
        assert not hair_export.share_atlas(keep, other, f0) and np.array_equal(keep["uv"], uv)  # different pictures: own maps


def _ribbons(n, seg=4):
    V, T = [], []
    for i in range(n):
        b = len(V)
        for j in range(seg + 1):
            V += [[i * 0.01, 0.0, j * 0.002], [i * 0.01 + 0.0002, 0.0, j * 0.002]]
        for j in range(seg):
            a0, b0, a1, b1 = b + 2 * j, b + 2 * j + 1, b + 2 * j + 2, b + 2 * j + 3
            T += [[a0, b0, b1], [a0, b1, a1]]
    c = np.array(T).ravel()
    return {"verts": np.array(V, np.float32), "corner_vert": c, "uv": np.zeros((len(c), 2), np.float32),
            "normal": np.zeros((len(c), 3)), "tangent": np.zeros((len(c), 3)), "sign": np.ones(len(c))}


def test_lash_budget_fit():
    """Round 29: Tess's eyes_mouth_lashes was 5,699 of the hero's 5,000. The lashes fit what the eyes / teeth / tongue
    leave (asset_budget.lash_cap + lods_part.ribbon_fit), whole lashes, widened; under the cap nothing changes; the lower lid's
    lashes are 2 segments (lashes.triangles counts per lid)."""
    from hifipushie import lashes
    from hifipushie import asset_budget
    rb = {"parts": {"eyes_mouth_lashes": {"default": 5000}}}
    rep = {"eyes": {"triangles": 795}, "teeth_lower": {"triangles": 24}, "body": {"triangles": 30000}}
    cap = asset_budget.lash_cap(rb, rep)
    assert cap == 5000 - 819, cap
    assert asset_budget.lash_cap({"parts": {}}, rep) is None
    p = _ribbons(300)  # 2400 triangles
    q, r = lods_part.ribbon_fit(p, 2000)
    assert r["triangles"] <= 2000 and r["triangles"] >= 2000 - 8, r  # as many whole lashes as fit
    assert r["widen"] > 1.0 and len(q["verts"]) == len(p["verts"])
    q2, r2 = lods_part.ribbon_fit(p, 5000)
    assert q2 is p and r2["triangles"] == 2400
    cfg = lashes.wanted({"base": {"body": {"source": "human", "sex": 0.0}, "head": {"x": 1}, "lashes": {}}})
    n = lashes.triangles({"base": {"body": {"source": "human", "sex": 0.0}, "head": {"x": 1}, "lashes": {}}})
    assert cfg["lower"]["segments"] == 2 and n == 4 * (cfg["upper"]["count"] * cfg["segments"] + cfg["lower"]["count"] * 2), n
    assert n == 4280, n  # (4880 before round 29)


if __name__ == "__main__":
    for f in (test_share_atlas, test_lash_budget_fit):
        f()
        print("ok", f.__name__)
