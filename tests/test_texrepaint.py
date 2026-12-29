"""Texture repaint on a synthetic model (a UV sphere, no Blender): the concept outvoting a wrong back,
the contradiction found and located, and the painted maps."""
import numpy as np

from hifipushie import texrepaint_paint as Pn
from hifipushie import texrepaint_regions as Rg
from hifipushie.texrepaint_surface import Surface, View

CREAM, BLACK = [230, 215, 195], [40, 35, 30]


def sphere(n=24, m=48, r=0.5):
    P, N, UV = [], [], []
    for i in range(n):
        for j in range(m):
            q = []
            for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)):
                th, ph = np.pi * a / n, 2 * np.pi * b / m
                p = np.array([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)]) * r
                q.append((p, p / r, (b / m, 1 - a / n)))
            for t in ((0, 1, 2), (0, 2, 3)):
                P.append([q[k][0] for k in t]); N.append([q[k][1] for k in t]); UV.append([q[k][2] for k in t])
    T = len(P)
    meta = {"images": ["color"], "objects": ["ball", "ball_LOD1"], "normal_of": {}}
    return Surface(np.array(P, np.float32), np.array(N, np.float32), np.array(UV, np.float32),
                   np.zeros(T, np.int32), np.zeros(T, np.int32), meta)


def test_concept_outvotes_a_wrong_back_and_reports_it():
    s = sphere(); tx = s.texels("color", 128)
    tex = np.tile(np.array(CREAM, np.float32), (len(tx.idx), 1))
    wrong = (tx.pos[:, 1] > 0.3) & (np.abs(tx.pos[:, 2]) < 0.2)       # a black patch on the BACK (+y)
    tex[wrong] = BLACK
    # the "concept": a back view showing it all cream; projected through View like a registered panel
    v = View("back", s, 200, *s.bounds()); vis, cos, _ = v.visible(tx.pos, tx.nrm)
    con = np.tile(np.array(CREAM, np.float32), (len(tx.idx), 1)); w = np.where(vis, np.clip(cos, 0, 1) ** 2, 0)
    mats = [{"name": "cream", "colour": CREAM}, {"name": "black", "colour": BLACK}]
    area = Rg.texel_area(s, tx)
    R = Rg.fuse(tx, tex, con, w.astype(np.float32), mats, 0.03, 0.02, area=area, min_area=1e-4)
    assert (R["P"].argmax(1)[wrong] == 0).mean() > 0.9                  # repainted cream
    big = R["contradictions"][0]
    assert big["texture_has"] == "black" and big["concept_shows"] == "cream" and "back" in big["where"]


def test_paint_gives_clean_regions_and_valid_maps():
    s = sphere(); tx = s.texels("color", 128)
    P = np.zeros((len(tx.idx), 2), np.float32); P[:, 0] = (tx.pos[:, 2] > 0); P[:, 1] = 1 - P[:, 0]
    mats = [{"name": "cream", "colour": CREAM, "kind": "clay"}, {"name": "black", "colour": BLACK, "kind": "gloss"}]
    col, nrm, rough, lab_ = Pn.paint(tx, {"P": P}, mats, np.array([CREAM, BLACK], np.float32),
                                     np.full((8, 8, 3), (128, 128, 255), np.uint8), np.zeros((len(tx.idx), 3)), 1.0)
    top = col.reshape(-1, 3)[tx.idx[tx.pos[:, 2] > 0.2]].mean(0); bot = col.reshape(-1, 3)[tx.idx[tx.pos[:, 2] < -0.2]].mean(0)
    assert np.abs(top - CREAM).max() < 25 and np.abs(bot - BLACK).max() < 15
    n = nrm.reshape(-1, 3)[tx.idx].astype(float) / 127.5 - 1
    assert (n[:, 2] > 0.7).all() and rough.reshape(-1)[tx.idx[tx.pos[:, 2] < -0.2]].mean() < rough.reshape(-1)[tx.idx[tx.pos[:, 2] > 0.2]].mean()
