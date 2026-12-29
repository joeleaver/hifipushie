"""Artist retopo: the repaired maps show the sculpt's own colours. A thin part's short bake counts only where it hit, a hole
takes its colour from texels that hold one, and skin beside an eye, a prop or a cut part keeps what its bake read."""
import json

import numpy as np
import pytest
from PIL import Image

from hifipushie import artretopo_fill as fill
from hifipushie.artretopo_steps import blender

N, SKIN = 48, (200, 120, 40)
FULL = lambda v=255: np.full((N, N), v, np.uint8)
FLAT = lambda c=SKIN: np.tile(np.array(c, np.uint8), (N, N, 1))


def _maps(d, tag="low", **maps):
    """a bake's folder of made-up maps, and the repaired colour and normals of its tag"""
    name = lambda k: f"{k}.png" if tag == "low" and k.split("_")[0] in ("color", "normal") else f"{tag}_{k}.png"
    for k, a in {"color": FLAT(), "normal": FLAT((128, 128, 255)), "cover": FULL(), "island": FULL(), **maps}.items():
        Image.fromarray(a).save(d / name(k))
    (d / "out").mkdir(exist_ok=True); rep = fill.repair(str(d), tag, str(d / "out"))
    return (*(np.asarray(Image.open(d / "out" / name(k))).astype(int) for k in ("color", "normal")), rep)


@pytest.mark.parametrize("tag", ["low", "lod1"])
def test_a_thin_parts_short_bake_counts_only_where_it_hit(tmp_path, tag):
    """the short bake hit the left half and is black in the right one; the normal bake missed two rows"""
    hit = FULL(); hit[:, 24:] = 0; other = FLAT((40, 160, 90)); other[:, 24:] = 0; nor = FLAT((90, 128, 230)); nor[:, 24:] = 0
    cov = FULL(); cov[10:12] = 0; col = FLAT(); col[10:12] = 0; thin = FULL(); thin[30:] = 128
    c, n, rep = _maps(tmp_path, tag, color=col, cover=cov, thin=thin, cover_thinbake=hit, color_thinbake=other, normal_thinbake=nor)
    assert np.abs(c[:30, :23] - (40, 160, 90)).max() <= 1 and np.abs(n[:30, :23] - (90, 128, 230)).max() <= 1      # it hit: its own
    assert np.abs(c[32:, :23] - (120, 140, 65)).max() <= 1                                                         # half thin: half of each
    assert np.abs(c[13:, 24:] - SKIN).max() <= 1 and np.abs(n[13:, 24:] - (128, 128, 255)).max() <= 1              # it did not: the normal bake, up to the edge
    assert rep["misses"] == 2 * 24 and c.max(-1).min() > 100                                                       # neither did: a hole, filled


def test_a_hole_never_takes_an_invented_texels_raw_colour(tmp_path):
    """a hole beside an invented patch the bake left black: skin, not black; nor does the patch's soft edge show it"""
    col, cov, inv, dif = FLAT(), FULL(), FULL(0), FLAT((190, 110, 50)); inv[10:38, 20:34] = 255; cov[10:38, 14:34] = 0; col[cov == 0] = 0
    c, _, rep = _maps(tmp_path, color=col, cover=cov, invented=inv, diffused=dif)
    assert rep["misses"] == 28 * 6 and c.max(-1).min() >= 188, c.max(-1).min()


def test_beside_a_prop_only_the_misses_are_repainted(tmp_path):
    """a colour edge beside an eye stays as sharp as it was baked; the hole the eye was cut out of takes the surface's colour"""
    col, cov = FLAT(), FULL(); col[:, 24:] = (30, 30, 200); cov[4:40, 4:40] = 0; col[cov == 0] = 0; nor = FLAT((90, 128, 230))
    c, n, _ = _maps(tmp_path, color=col, normal=nor, cover=cov, beside=FULL(), diffused=FLAT((90, 200, 90)))
    on = np.ones((N, N), bool); on[3:41, 3:41] = False
    assert (c[on] == col[on]).all() and (n[on] == nor[on]).all()
    assert np.abs(c[18:26, 18:26] - (90, 200, 90)).max() <= 1 and np.abs(n[18:26, 18:26] - (128, 128, 255)).max() <= 1
    assert c.max(-1).min() > 85                                                             # no dark rim between


def test_lod1_takes_what_it_missed_or_hit_too_deep_from_the_mended_full_mesh(tmp_path):
    """lod1's islands lie turned round on low's: a hole, and a patch where the ray found the inside; the rest is its own"""
    x, y = np.meshgrid((np.arange(N) + 0.5) / N, 1 - (np.arange(N) + 0.5) / N); deep = np.zeros((N, N)); deep[4:44, 36:44] = 1
    np.save(tmp_path / "lod1_at.npy", np.dstack([1 - x, y, deep]).astype(np.float32))
    low = FLAT((30, 26, 24)); low[24:] = SKIN; low[:, :8] = (30, 30, 200); inv = FULL(0); inv[:, 20:28] = 255; low, _, _ = _maps(tmp_path, color=low, invented=inv, diffused=low)
    col, cov, nor = FLAT((90, 200, 90)), FULL(), FLAT((90, 128, 230)); cov[4:44, 4:12] = 0; col[cov == 0] = 0
    c, n, _ = _maps(tmp_path, "lod1", color=col, cover=cov, normal=nor); took = np.zeros((N, N), bool); took[3:45, 3:13] = took[3:45, 35:45] = True
    want = np.where(took[..., None], low[:, ::-1], col)      # to the texel: low's colour edges and all, its invented skin no reason
    assert (c == want).all() and (n == np.where(took[..., None], (128, 128, 255), nor)).all()


RED, BLUE, GREEN = (200, 20, 20), (20, 20, 200), (20, 200, 20)
THINGS = {"eye": (-0.12, 0.010), "rod": (-0.04, 0.010), "bead": (0.04, 0.010), "comb": (0.12, 0.010)}      # x, radius; all at z = 0
DEEP = 0.014


def _slab(step):
    """a closed box of quads, 0.36 x DEEP x 0.08, facing -y; its seams are its edges"""
    size = np.array([0.36, DEEP, 0.08]); n = np.maximum(np.round(size / step).astype(int), 1); at, V, F, seams = {}, [], [], set()

    def add(i):
        if tuple(i) not in at:
            at[tuple(i)] = len(V); V.append(np.array(i) / n * size - size * [0.5, 0, 0.5])
        return at[tuple(i)]
    for k in range(3):
        a, b = (k + 1) % 3, (k + 2) % 3
        for end in (0, n[k]):
            for i in range(n[a]):
                for j in range(n[b]):
                    q = []
                    for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        p = [0, 0, 0]; p[k], p[a], p[b] = end, i + u, j + v; q.append(add(p))
                    F.append(q if end else q[::-1])
                    for p, r in zip(q, q[1:] + q[:1]):
                        if sum((np.isclose(V[p], V[r])) & (np.isclose(np.abs(V[p] - [0, DEEP / 2, 0]), size / 2))) >= 2:
                            seams.add((min(p, r), max(p, r)))
    return np.array(V), F, [list(map(int, s)) for s in sorted(seams)]


@pytest.mark.slow
def test_skin_beside_an_eye_a_prop_and_a_cut_part_keeps_its_own_bake(tmp_path):
    from hifipushie.artretopo_mesh import write_ply
    V, F, _ = _slab(0.002); K = np.where(V[:, 2:] > 0.003, RED, BLUE); K[V[:, 1] > DEEP - 1e-6] = GREEN; K[(V[:, 1] < 1e-6) & (np.hypot(V[:, 0], V[:, 2] + 0.02) < 0.005)] = GREEN; K = np.c_[K, np.full(len(K), 255)].astype(np.uint8)
    mid = np.array([V[q].mean(0) for q in F]); gone = {k: (mid[:, 1] < 1e-6) & (np.hypot(mid[:, 0] - x, mid[:, 2]) < r + 0.002) for k, (x, r) in THINGS.items()}
    keep = lambda m: [q for q, on in zip(F, m) if on]
    write_ply(tmp_path / "high.ply", V, F, K); write_ply(tmp_path / "high_body.ply", V, keep(~np.any(list(gone.values()), axis=0)), K)
    used = sorted({i for q in keep(gone["comb"]) for i in q}); to = {i: k for k, i in enumerate(used)}
    write_ply(tmp_path / "part_comb.ply", V[used], [[to[i] for i in q] for q in keep(gone["comb"])], K[used])
    lv, lf, seams = _slab(0.01); write_ply(tmp_path / "low.ply", lv, lf, np.full((len(lv), 4), 255, np.uint8)); (tmp_path / "low_seams.json").write_text(json.dumps(seams))
    write_ply(tmp_path / "lod1.ply", lv, lf, np.full((len(lv), 4), 255, np.uint8)); (tmp_path / "lod1_seams.json").write_text(json.dumps(seams))
    drawn = np.nonzero((lv[:, 1] < 1e-6) & (np.abs(lv[:, 0]) < 0.011) & (np.abs(lv[:, 2] + 0.02) < 0.011))[0]      # invented skin over the sculpt's green spot
    assert len(drawn) == 9; (tmp_path / "low_invented.json").write_text(json.dumps(drawn.tolist()))
    at = {k: {"c": [x, 0, 0], "R": r} for k, (x, r) in THINGS.items()}
    (tmp_path / "props.json").write_text(json.dumps({"eyes": [at["eye"]], "cut_parts": [{"name": "comb", "file": "part_comb.ply", "bone": "Head"}], "props": [
        {"name": "rod", "type": "cylinder", "axis": "y", "length": 0.02, **at["rod"]}, {"name": "bead", "type": "sphere", **at["bead"]}]}))
    blender("bake", {"dir": str(tmp_path), "high": "high_body.ply", "res": 512, "lod_res": 512, "extrusion": 0.006, "reach": 0.024}, 4)
    (tmp_path / "out").mkdir(); fill.repair(str(tmp_path), "low", str(tmp_path / "out"))
    px = lambda f: np.asarray(Image.open(tmp_path / f).convert("RGB")).astype(int)
    fill.repair(str(tmp_path), "lod1", str(tmp_path / "out")); l1 = (px("lod1_island.png")[..., 0] > 128) & (px("lod1_cover.png")[..., 0] < 128)
    a, b, c = (px(f)[l1] for f in ("lod1_color.png", "out/lod1_color.png", "out/color.png"))
    assert len(a) > 100 and (a.argmax(1) == 1).mean() > 0.9 and np.abs(b - c).max() <= 3      # the same mesh, the same uvs: the full mesh's mended texels, to the texel
    at = np.load(tmp_path / "lod1_at.npy"); spot = (px("low_invented.png")[..., 0] > 200) & (px("lod1_color.png").argmax(-1) == 1)      # drawn skin, but the ray hit right there: its own
    assert spot.sum() > 30 and (px("out/lod1_color.png")[spot] == px("lod1_color.png")[spot]).all() and not np.nan_to_num(at[..., 2])[spot].any()
    from scipy import ndimage as nd
    deep = nd.distance_transform_edt(l1); rim = l1 & (deep < 0.5 * deep.max())      # up to 6 mm from a 24 mm hole's rim, the far wall 14 mm down: past a nearer surface
    assert rim.sum() > 100 and np.nan_to_num(at[..., 2])[rim].mean() > 0.9
    raw, out, hit, island, beside = px("color.png"), px("out/color.png"), px("low_cover.png")[..., 0] > 128, px("low_island.png")[..., 0] > 128, px("low_beside.png")[..., 0] > 64
    green = lambda a: (a[..., 1] > a[..., 0]) & (a[..., 1] > a[..., 2])
    hole = island & ~hit; blobs, n = nd.label(hole); size = nd.sum(hole, blobs, range(1, n + 1)); big = [k + 1 for k, s in enumerate(size) if s > 100]
    assert len(big) == 4, size                                                              # one for each thing: the coverage sees them all
    for k in big:
        assert green(raw)[blobs == k].mean() > 0.9 and not green(out)[blobs == k].any()     # it looked through to the back; the repair does not show it
    own = beside & island & hit & ~nd.binary_dilation(hole, iterations=2) & ~nd.binary_dilation(px("low_invented.png")[..., 0] > 0, iterations=16)
    assert own.sum() > 1000 and np.abs(out - raw)[own].max() <= 3, np.abs(out - raw)[own].max()                      # colour edges and all
