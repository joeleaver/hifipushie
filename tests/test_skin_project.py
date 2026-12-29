"""skin_project on synthetic input, no Blender (`uv run python tests/test_skin_project.py`; needs the gnm + makehuman
packs, skips without): the head's atlas and its lookup at surface points (image wrap "uv")."""
import numpy as np

from hifipushie import assets, skin_project as sp
from hifipushie import skin_project_atlas, skin_project_detail, skin_project_lookup
from hifipushie import likeness_render

B = {"body": {"source": "human", "age": 40, "sex": 1.0}, "head": {"seed": 3, "spread": 0.5}}
_C = {}


def _have():
    try:
        assets.pack("gnm")
        assets.pack("makehuman")
        return True
    except Exception as err:  # noqa: BLE001
        print("skipped:", str(err)[:80])
        return False


def setup():
    if not _C:
        _C.update(at=skin_project_atlas.atlas(B, 512), mesh=likeness_render.model_mesh(B))
    return _C


def test_atlas_and_lookup():
    if not _have():
        return
    at = setup()["at"]
    H, W = at["shape"]
    assert W == 512 and 300 < H < 512 and 0.7 < at["mm"] < 1.2, (at["shape"], at["mm"])
    assert len(at["ii"]) > 0.5 * H * W                        # the head fills most of its box
    hm = skin_project_atlas.interp(at, at["groups"]["hockey_mask"]) > 0.5
    assert hm.sum() > 0.1 * len(hm)
    # every texel's surface point looks itself up: the same atlas coordinates, weight 1 away from the cut
    X = skin_project_atlas.interp(at, at["V"])
    rng = np.random.default_rng(0)
    idx = rng.choice(len(X), 4000, replace=False)
    u, v, w = skin_project_lookup.lookup(B, X[idx])
    u0, v0, u1, v1 = at["box"]
    px = (u - u0) / (u1 - u0) * W
    py = (v1 - v) / (v1 - v0) * H
    ok = w > 0.99
    assert ok.mean() > 0.88, ok.mean()   # (0.93 before the head fades in over 15 mm from the body: the neck texels now partial)
    err = np.hypot(px - (at["jj"][idx] + 0.5), py - (at["ii"][idx] + 0.5))
    assert np.percentile(err[ok], 99) < 0.75, np.percentile(err[ok], 99)
    # off the head (the chest) and inside the mouth's sock: no weight
    far = skin_project_lookup.lookup(B, np.array([[0.0, -0.1, 1.2], [0.3, 0.0, 1.0]]))[2]
    assert (far == 0).all()
    # a point 1 mm off the surface still lands; 2 cm off does not
    N = skin_project_atlas.interp(at, likeness_render._vertex_normals(at["V"], at["T"]))
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    assert (skin_project_lookup.lookup(B, X[idx] + 0.001 * N[idx])[2][ok] > 0.9).mean() > 0.97
    assert (skin_project_lookup.lookup(B, X[idx] + 0.02 * N[idx])[2] == 0).mean() > 0.97      # (a few land on another fold of the head: an ear)


def _cut_case():
    """The atlas' cut (GNM's back midline, crown to neck) and a smooth function of position painted into the atlas
    image as its alpha: texels near the cut on both sides, their known values."""
    from hifipushie import images
    at = setup()["at"]
    H, W = at["shape"]
    X = skin_project_atlas.interp(at, at["V"])

    def f(P):
        return 0.5 + 0.4 * np.sin(60 * P[:, 2]) * np.cos(40 * P[:, 1])
    img = np.zeros((H, W))
    valid = np.zeros((H, W), bool)
    img[at["ii"], at["jj"]], valid[at["ii"], at["jj"]] = f(X), True
    pix = np.zeros((H, W, 4), np.float32)
    pix[..., 3] = skin_project_detail._bleed(img, valid)
    path = "/nonexistent/cut_test.png"
    images._PIX[path] = pix
    geo = "cut_test"
    images._UVBASE[geo] = B
    fr = {"path": path, "wrap": "uv", "geo": geo, "box": at["box"], "channel": "alpha", "flip": False, "mirror": False}
    skin_project_lookup.lookup(B, X[:1], both=True)
    ds = sp._LOOK["seam"].query(X)[0]
    return fr, f, X[ds < 0.006], images


def test_cut_continuous():
    """A uv-wrapped layer is continuous across the atlas' cut: its value at points either side of the back midline is
    the painted function (one coordinate set faded to 0 there: a light stripe down the back of the neck), and a
    triangle straddling the cut interpolates the two coordinate sets to the right value."""
    if not _have():
        return
    fr, f, P, images = _cut_case()
    from hifipushie import images_project
    N = np.tile([0.0, 1.0, 0.0], (len(P), 1))
    m, _ = images_project._one(fr, P, N)
    ua, va, w0 = skin_project_lookup.lookup(B, P)
    w = skin_project_lookup.lookup(B, P, both=True)[5]
    ok = w > 0.95                                   # (the neck's fade from the body: not the cut's business)
    assert ok.sum() > 200, ok.sum()
    err = np.abs(m - f(P) * w)[ok]
    assert np.percentile(err, 99) < 0.03 and err.max() < 0.06, (np.percentile(err, 99), err.max())
    assert w0[ok].min() < 0.05                      # (the single set's fade really was there)
    # pairs across the cut, as the corners of one triangle: the midpoint of their attributes samples their mean
    xs = P[:, 0]
    a, b = np.flatnonzero(ok & (xs > 0.0008) & (xs < 0.003)), np.flatnonzero(ok & (xs < -0.0008) & (xs > -0.003))
    from scipy.spatial import cKDTree
    d, j = cKDTree(P[b] * [0, 1, 1]).query(P[a] * [0, 1, 1])
    a, b = a[d < 0.0015], b[j[d < 0.0015]]
    assert len(a) > 30, len(a)
    at = setup()["at"]
    u0, v0, u1, v1 = at["box"]
    A = np.stack(skin_project_lookup.lookup(B, P[a], both=True), 1)
    Bb = np.stack(skin_project_lookup.lookup(B, P[b], both=True), 1)
    assert (A[:, 4] < 0.5).all() and (Bb[:, 4] > 0.5).all()          # side A is one side of the cut, B the other
    M = 0.5 * (A + Bb)
    pix = images.pixels(fr["path"])

    def at_uv(uu, vv):
        return images_project.sample(pix, (uu - u0) / (u1 - u0), (vv - v0) / (v1 - v0))[:, 3]
    val = at_uv(M[:, 0], M[:, 1]) * (1 - M[:, 4]) + at_uv(M[:, 2], M[:, 3]) * M[:, 4]
    want = 0.5 * (f(P[a]) + f(P[b]))
    assert np.abs(val - want).max() < 0.05, np.abs(val - want).max()
    one = at_uv(0.5 * (ua[a] + ua[b]), 0.5 * (va[a] + va[b]))      # one set: the midpoint lands across the atlas
    assert np.abs(one - want).max() > 0.1


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
