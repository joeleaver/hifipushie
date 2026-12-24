"""Artist retopo: a mouth sculpted with its lips apart, pressed and baked in Blender: its inside comes out dark; and one painted
on a closed face: its lips keep their paint (slow)."""
import json

import numpy as np
import pytest
from scipy.spatial import cKDTree

from hifipushie import artretopo_run as R
from hifipushie.artretopo_mesh import read_ply, write_ply
from hifipushie.artretopo_state import work
from test_artretopo_lidskin import _uv
from test_artretopo_mouth_lids import HEAD, _ball

GAP = 0.006
CAGE = """
H, GAP = 0.15, 0.006
on = lambda p: H * np.asarray(p) / np.linalg.norm(p)
x = np.linspace(-0.05, 0.05, 41); line = np.array([[a, -np.sqrt(H * H - a * a - 0.0009), -0.03] for a in x]); t = np.arange(16) * np.pi / 8
hole = [c.add(on([0.095 * np.cos(k), -0.11, -0.03 + 0.06 * np.sin(k)])) for k in t]
L = c.lips(line); m = L["mouth"]
%sc.loops(hole, L["support"], at=(0.5,)); r = hole; h = np.array([c.V[i] for i in hole])
for u in (0.35, 0.65, 1.0):
    a = np.arctan2(h[:, 2], h[:, 0]); d = np.stack([np.cos(a), np.zeros(16), np.sin(a)], 1); up = np.arcsin(h[:, 1] / H) * (1 - u) + 0.9 * u
    r = c.bridge_new(r, list(H * (d * np.cos(up)[:, None] + np.sin(up)[:, None] * [0, 1, 0]))); c.seam(r)
c.fill(c.cap_grid(r, 4, 4, lambda i, j, p: on(p)), 4, 4)
"""
APART = """for ks, s in ((range(1, 8), -1), (range(9, 16), 1)):
    for k in ks:
        c.V[m[k]] = on(c.V[m[k]] + np.array([0, 0, s * GAP / 2])); c.landing[m[k]] = np.array(c.V[m[k]])
"""


def _face(folder, deep=0.03):
    """a ball of a head, all of it pale, with a slot GAP high and `deep` deep for a mouth"""
    def grow(U):
        x, z = HEAD * U[:, 0], HEAD * U[:, 2] + 0.03
        return -deep * np.clip((GAP / 2 - abs(z)) / 0.0015 + 0.5, 0, 1) * np.clip((0.05 - abs(x)) / 0.01, 0, 1) * (U[:, 1] < 0)
    m = _ball(HEAD, n=360, grow=grow); f = folder / "face.ply"
    write_ply(f, m.V, m.F, np.tile(np.array([225, 190, 165, 255], np.uint8), (len(m.V), 1))); return f


@pytest.mark.slow
def test_the_inside_of_an_open_mouth_is_dark_and_the_lips_are_not(tmp_path):
    from PIL import Image

    from hifipushie import artretopo_steps as S
    d = str(tmp_path / "face"); R.start(d, str(_face(tmp_path)), align=False); rep = R.cage(d, CAGE % APART); assert not rep["faults"], rep["faults"]
    S.press(d); b = S.bake(d, res=512); S.fill(d); w = work(d); assert "notes" not in b
    V = read_ply(w / "low.ply")[0]; G = json.loads((w / "low_groups.json").read_text()); inside = np.array(G["freeze"]) > 0.99          # lips, walls and back
    P, U, T = _uv(w); im = np.asarray(Image.open(w / "filled" / "color.png").convert("RGB"), float).mean(2); u = U[T].mean(1) * len(im)
    lum = im[u[:, 1].astype(int), u[:, 0].astype(int)]; near = cKDTree(V).query(P)[1][T]                    # the faces' middles; a slit's points belong to one lip or the other
    lips = V[inside & (np.linalg.norm(V, axis=1) > HEAD - 0.001)]; far = cKDTree(lips).query(P[T].mean(1))[0]
    wall = inside[near].all(1) & (far > 0.007); skin = ~inside[near].any(1) & (far > 0.007)
    print("walls", wall.sum(), np.percentile(lum[wall], [0, 10, 50, 100]).round(), "skin", skin.sum(), np.percentile(lum[skin], [0, 50, 100]).round())
    assert wall.sum() > 100 and lum[wall].max() < 60 and lum[skin].min() > 150


def _painted(m, C, P):
    """the sculpt's own colour at the points nearest P, blended over its faces as light is (sRGB in, sRGB out)"""
    q, f = m.closest(P)[:2]; a, b, c = (m.V[m.F[f][:, k]] for k in range(3)); area = lambda u, v, w: np.linalg.norm(np.cross(v - u, w - u), axis=1)
    w = np.stack([area(q, b, c), area(a, q, c), area(a, b, q)], 1); w /= w.sum(1)[:, None]; x = np.asarray(C)[:, :3] / 255
    x = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4); y = (w[:, :, None] * x[m.F[f]]).sum(1)
    return 255 * np.where(y <= 0.0031308, 12.92 * y, 1.055 * y ** (1 / 2.4) - 0.055)


@pytest.mark.slow
@pytest.mark.parametrize("n, paint", ((360, 0.004), (72, 0.007)), ids=["fine", "coarse"])
def test_closed_lips_keep_the_paint_the_sculpt_has_on_them(tmp_path, n, paint):
    """a red line painted where the lips meet, and no form there: the skin on it has the sculpt's colour, at both detail levels, and no skin beyond is red.
    n: points round the sculpt; the coarse one's lie 13 mm apart, further from most of the lips than their paint is looked for"""
    from PIL import Image

    from hifipushie import artretopo_steps as S
    m = _ball(HEAD, n=n); red = (abs(m.V[:, 2] + 0.03) < paint) & (abs(m.V[:, 0]) < 0.06) & (m.V[:, 1] < 0); f = tmp_path / "face.ply"
    C = np.where(red[:, None], (200, 40, 40, 255), (225, 190, 165, 255)).astype(np.uint8); write_ply(f, m.V, m.F, C)
    d = str(tmp_path / "face"); R.start(d, str(f), align=False); rep = R.cage(d, CAGE % ""); assert not rep["faults"], rep["faults"]
    S.press(d); b = S.bake(d, res=512); S.fill(d); w = work(d)
    for mesh, name in (("low", "color"), ("lod1", "lod1_color")):
        P, U, T = _uv(w, mesh); im = np.asarray(Image.open(w / "filled" / f"{name}.png").convert("RGB")).astype(float); at = P[T].mean(1); u = U[T].mean(1) * len(im)
        q = im[u[:, 1].astype(int), u[:, 0].astype(int)]; skin = (np.linalg.norm(P[T], axis=2) > HEAD - 0.0025).all(1) & (at[:, 1] < 0); off = abs(P[T][:, :, 2] + 0.03).max(1)
        on = skin & (off < 0.0035) & (abs(at[:, 0]) < 0.045); far = skin & (abs(P[T][:, :, 2] + 0.03).min(1) > 0.012); wrong = abs(q - _painted(m, C, at)).max(1)
        print(b["lip_verts"], mesh, "on the paint", on.sum(), "off by", np.percentile(wrong[on], [50, 90, 100]).round(), "beyond it", far.sum(), "red", (q[far][:, 0] > 2 * q[far][:, 1]).mean().round(3))
        assert on.sum() >= 8 and np.median(wrong[on]) < 32 and not (q[far][:, 0] > 2 * q[far][:, 1]).any()
