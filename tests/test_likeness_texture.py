"""A reference picture projected onto the head (likeness_texture.project; likeness_read.project_reference shares its
visibility rule), on a synthetic head with a synthetic "photo": the model's own lit render with coloured marks at
known landmarks. uv run python tests/test_likeness_texture.py"""
import sys

import numpy as np

from hifipushie import assets, likeness_texture as lt
from hifipushie import humanfit_views
from hifipushie import likeness_render


def _have():
    try:
        assets.pack("gnm")
        assets.pack("makehuman")
        return True
    except Exception as err:
        print("skipped:", str(err)[:80])
        return False


_C = {}


def setup():
    if _C:
        return _C
    b = {"body": {"source": "human", "age": 40, "sex": 1.0}, "head": {"seed": 3, "spread": 0.5}}
    mesh = likeness_render.model_mesh(b)
    L = np.asarray(mesh["L"], float)
    w, h = 640, 800
    cam = {"r": [0.0, 0.0, 0.0], "yaw": 0.0, "centre": L[:68].mean(0).tolist(), "t": [0.0, 0.0, 1.6], "f": 2400.0, "size": [w, h]}
    im, k = likeness_render.render(mesh, cam, (0.0, 0.0, float(w), float(h)), px=max(w, h), brows=False)[:2]
    photo = np.asarray(im.convert("RGB").resize((w, h)), float)
    marks = {30: (255, 0, 0), 54: (0, 255, 0), 27: (0, 0, 255)}         # nose tip, the left mouth corner, nasion
    yy, xx = np.mgrid[0:h, 0:w]
    for i, c in marks.items():
        u, v = humanfit_views.project(cam, L[i][None])[0]
        photo[(xx - u) ** 2 + (yy - v) ** 2 < 5 ** 2] = c
    _C.update(b=b, mesh=mesh, L=L, cam=cam, photo=photo, marks=marks)
    return _C


def _texel(r, cam_o, X):
    u, v = humanfit_views.project(cam_o, np.asarray(X, float)[None])[0]
    return r["rgba"][int(round(v - 0.5)), int(round(u - 0.5))]


def test_projection_lands_where_the_camera_saw_it():
    """The marks painted on the picture at three landmarks come out at those landmarks' own texels of the
    orthographic image; the decal's frame is the camera's; the picture is not laid on ears, under the jaw, or on
    skin turned away from the camera."""
    c = setup()
    r = lt.project(c["mesh"], c["cam"], c["photo"], delight=False, match=None)
    n = r["rgba"].shape[0]
    io = float(np.linalg.norm(c["L"][36:42].mean(0) - c["L"][42:48].mean(0)))
    cam_o = lt.ortho_camera(c["cam"], c["L"][:68].mean(0), 2.1 * io, r["px_per_m"])
    assert cam_o["size"][0] == n
    for i, col in c["marks"].items():
        px = _texel(r, cam_o, c["L"][i]).astype(int)
        want = np.array(col)
        assert np.abs(px[:3] - want).max() < 90, (i, px, want)
    assert _texel(r, cam_o, c["L"][30])[3] > 200                       # the nose tip faces the camera: trusted
    assert np.allclose(r["dir"], [0, -1, 0], atol=1e-6) and np.allclose(r["up"], [0, 0, 1], atol=1e-6)
    assert abs(r["size"][0] - 4.2 * io) < 1e-4
    assert 0.15 < r["coverage"] < 0.9, r["coverage"]
    V = np.asarray(c["mesh"]["V"])
    ears = V[c["mesh"]["ears"]]
    a_ear = [int(_texel(r, cam_o, p)[3]) for p in ears[:: max(len(ears) // 60, 1)]]
    assert max(a_ear) < 40, max(a_ear)
    under = c["L"][8] + np.array([0.0, 0.02, -0.03])                    # under the chin, on the neck
    assert _texel(r, cam_o, under)[3] < 10
    side = c["L"][2]                                                    # the jaw's side by the ear: turned away
    assert _texel(r, cam_o, side)[3] < 128


if __name__ == "__main__":
    if _have():
        for k in sys.argv[1:] or [k for k in dict(globals()) if k.startswith("test_")]:
            globals()[k]()
            print("ok", k)
