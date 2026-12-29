"""hair_clumps: cards cut by visual clumps and textured from their own strands (synthetic grooms, no Blender)."""

import numpy as np

from hifipushie import hair_cards as hc
from hifipushie import hair_cards_atlas, hair_cards_mesh
from hifipushie import hair_clumps_bake, hair_clumps_cut


def _groom(n_per=60, waves=True, seed=0):
    """Two locks of wavy strands lying side by side over a 'scalp' (z = 0), combed along -y, roots either side of a
    part at x = 0; plus a few single hairs. D like hair_strands_eval.strands_of_model's."""
    rng = np.random.default_rng(seed)
    pts, counts, lock, sub, rand, obj = [], [], [], [], [], []
    for li, x0 in enumerate((-0.02, 0.02)):
        for k in range(n_per):
            y0 = rng.uniform(0.0, 0.03)
            x = x0 + rng.normal(0, 0.006)
            t = np.linspace(0.0, 0.15, 40)
            ph = 0.0 if li == 0 else 1.3
            P = np.stack([x + (0.008 * np.sin(2 * np.pi * t / 0.06 + ph) if waves else 0.0) + np.sign(x0) * 0.2 * t,
                          y0 - t, 0.01 + 0.002 * rng.uniform(size=40)], 1)
            pts.append(P)
            counts.append(len(P))
            lock.append(li)
            sub.append(k % 4)
            rand.append(rng.uniform())
            obj.append(0)
    for k in range(6):  # single hairs standing off
        t = np.linspace(0.0, 0.08, 20)
        P = np.stack([np.full(20, 0.0 + 0.004 * k), -t, 0.012 + 0.1 * t], 1)
        pts.append(P)
        counts.append(20)
        lock.append(2)
        sub.append(0)
        rand.append(rng.uniform())
        obj.append(1)
    D = {"names": np.array(["hair_guides", "hair_guides_wisp"]), "pts": np.concatenate(pts).astype(np.float32),
         "counts": np.array(counts, np.int32), "lock": np.array(lock, np.int32), "sub": np.array(sub, np.float32),
         "rand": np.array(rand, np.float32), "radius": np.full(len(counts), 4e-5, np.float32),
         "obj": np.array(obj, np.int32)}
    locks = [{"name": "tg0_1"}, {"name": "tg0_2"}, {"name": "th1", "hairs": 1, "free": 1.0}]
    return D, locks


S = {"segment": 0.008}
C = np.array([0.0, 0.0, -0.08])


def side_of(R):
    R = np.asarray(R, float)
    return np.sign(R[:, 0]), np.abs(R[:, 0])


def test_bake_draws_each_cards_strands_into_its_island():
    D, locks = _groom()
    cards = hair_clumps_cut.cut(D, locks, C, S, side_of=side_of, triangles=600)
    St = cards[0].pop("_St")
    B = hair_clumps_bake.bake(cards, St, 256, 128)
    assert B["alpha"].shape == (128, 256) and B["tone"].shape == (128, 256)
    for c, (x, y, w, h) in zip(cards, B["islands"]):
        assert 0 <= x and x + w <= 256 and 0 <= y and y + h <= 128
        isl = B["alpha"][y:y + h, x:x + w]
        assert isl.max() > 0.2, "an island with nothing drawn"
        # the picture fades in at the root and out at the sides: no hard card edge
        assert isl[0].max() < 0.35 and isl[:, 0].max() < 0.35 and isl[:, -1].max() < 0.35
    # islands don't overlap
    occ = np.zeros((128, 256), int)
    for x, y, w, h in B["islands"]:
        occ[y:y + h, x:x + w] += 1
    assert occ.max() == 1


def test_atlas_stacks_the_bake_and_remaps_tile_uvs():
    D, locks = _groom()
    cards = hair_clumps_cut.cut(D, locks, C, S, side_of=side_of, triangles=600)
    St = cards[0].pop("_St")
    Sx = {**hc.STRANDS, "atlas": 256, "source": "drawn"}
    top = hair_cards_atlas.atlas(Sx, {})
    W = top["color"].shape[1]
    B = hair_clumps_bake.bake(cards, St, W, 128)
    at = hair_cards_atlas.atlas(Sx, {}, bake={**B, "key": "t"})
    assert at["color"].shape[0] == top["color"].shape[0] + 128 and at["rows"] == top["color"].shape[0]
    m = {"uv": np.array([[0.1, 0.0], [0.2, 1.0]], np.float32)}
    r = hair_cards_atlas.remap_v(m, at)
    vb = 128 / at["rows_total"]
    assert np.allclose(r["uv"][:, 1], [vb, 1.0])
    # a baked card's uv lands in its island
    Ht, Hall = at["rows"], at["rows_total"]
    x, y, w, h = B["islands"][0]
    c = dict(cards[0])
    c["island"] = ((x + 0.5) / W, (x + w - 0.5) / W, 1 - (Ht + y + 0.5) / Hall, 1 - (Ht + y + h - 0.5) / Hall)
    c["tone_k"] = at["bake_k"]
    mm = hair_cards_mesh.mesh([c], Sx, {}, at["tiles"])
    assert mm["baked"].all()
    assert mm["uv"][:, 0].min() >= x / W - 1e-6 and mm["uv"][:, 0].max() <= (x + w) / W + 1e-6
    assert mm["uv"][:, 1].min() >= 1 - (Ht + y + h) / Hall - 1e-6 and mm["uv"][:, 1].max() <= 1 - (Ht + y) / Hall + 1e-6
