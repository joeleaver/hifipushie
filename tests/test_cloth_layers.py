"""Layered garments, geometry only (no sim): the padded body, layer crossings, hidden faces, supports' errors.
uv run python tests/test_cloth_layers.py"""
import numpy as np
from scipy.spatial import ConvexHull

from hifipushie import cloth, cloth_layers


def _sphere(r=0.1, n=1500, seed=1):
    rng = np.random.default_rng(seed)
    P = rng.normal(size=(n, 3))
    P /= np.linalg.norm(P, axis=1, keepdims=True)
    F = ConvexHull(P).simplices
    c = P[F].mean(1)
    nrm = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    flip = (nrm * c).sum(1) < 0
    F[flip] = F[flip][:, [0, 2, 1]]
    return P * r, F


def _shell(V, F, r, zmax=None):
    V2 = V / np.linalg.norm(V, axis=1, keepdims=True) * r
    if zmax is not None:
        F = F[(V2[F][:, :, 2] < zmax).all(1)]
    E = np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1)
    ue, cnt = np.unique(E, axis=0, return_counts=True)
    border = np.zeros(len(V2), bool)
    border[ue[cnt == 1].ravel()] = True
    return {"V": V2, "mesh": {"F": F, "sew": np.zeros((0, 2), np.int64), "border": border}}


def test_padded_body_covers_the_under_garment():
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    U = V[V[:, 2] > 0] * 1.08  # a cap worn 8 mm off the upper half
    pb = cloth.padded_body(body, {}, U, air=0.003)
    r = np.linalg.norm(pb.V, axis=1)
    top, bottom = V[:, 2] > 0.03, V[:, 2] < -0.085  # (the pad runs on ~6 cm past the garment's edge)
    assert r[top].min() > 0.108 + 0.002 and np.abs(r[bottom] - 0.1).max() < 1e-9, (r[top].min(), r[bottom].max())
    assert pb.clearance(U).max() < 0  # every point of the under garment is inside the padded body


def test_crossings_between_layers():
    A = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.0]])
    B = np.array([[0.2, 0.2, -0.5], [0.3, 0.2, 0.5], [0.2, 0.3, 0.5]])
    F = np.array([[0, 1, 2]])
    assert cloth_layers.between_crossings(A, F, B, F) >= 1
    assert cloth_layers.between_crossings(A, F, B + [0, 0, 2.0], F) == 0


def test_hidden_faces_keep_a_margin_at_the_openings():
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    under = _shell(V, F, 0.103)
    outer = dict(_shell(V, F, 0.108, zmax=0.05), body=body)  # open above z = 0.05
    h = cloth_layers.hidden(under, outer, margin=0.02, rule="margin")
    z = under["V"][under["mesh"]["F"]].mean(1)[:, 2]
    assert h[z < 0.0].mean() > 0.97 and not h[z > 0.06].any(), (h[z < 0].mean(), h[z > 0.06].sum())
    assert not h[(z > 0.04)].any()  # the margin inside the opening stays


def test_cut_by_visibility_and_crossings():
    # merge-and-cut: an under shell inside an outer one open above z = 0.05. Cut: what the outer shell hides from every
    # direction, and a patch pushed out through it far from the opening; kept: the cloth seen through the opening, a
    # patch crossing beside the opening (it shows there), and the `keep` vertices (a collar) wherever they are
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    under = _shell(*_sphere(seed=2), 0.103)  # (its own triangulation: crossings never land on the outer's edges)
    Vu = under["V"].copy()
    far = (Vu[:, 2] < -0.07) & (Vu[:, 0] > 0.03)  # pokes out through the outer shell, 12+ cm from its opening
    near = (Vu[:, 2] > 0.035) & (Vu[:, 2] < 0.045) & (Vu[:, 0] > 0.05)  # crosses it just inside the opening
    Vu[far | near] *= 1.1
    under["V"] = Vu
    outer = dict(_shell(V, F, 0.108, zmax=0.05), body=body)
    keep = (Vu[:, 2] < -0.07) & (Vu[:, 0] < -0.05)  # (a "collar" deep under the outer shell: never cut)
    h, info = cloth_layers.cut(under, outer, keep=keep, n_ring=6, px=0.004)
    Fu = under["mesh"]["F"]
    z = Vu[Fu].mean(1)[:, 2]
    assert not h[z > 0.06].any(), info  # seen through the opening
    from scipy.spatial import cKDTree
    away_ = cKDTree(Vu[far | keep]).query(Vu[Fu].mean(1))[0] > 0.05  # (what pokes out shows, and a few rings round it)
    assert h[(z < -0.06) & away_].mean() > 0.95, info  # hidden from every direction (looking straight down the
    # 5 mm gap between body and outer shell sees the under one to the equator: grown 3 rings that is z -0.05)
    assert h[far[Fu].all(1)].all() and info["crossing_cut_vertices"] > 0, info  # crossing far from the opening: cut
    assert not h[near[Fu].all(1)].any(), info  # crossing where it shows: kept
    assert not h[keep[Fu].all(1)].any(), info  # never cut


def test_tuck_lays_under_the_made_parts_not_the_pieces_they_replace():
    # the outer garment's band z 0..0.05 is "collar", simulated at r 0.108 but drawn as a made part at r 0.115; under
    # cloth at r 0.110 there lies 5 mm under what is drawn: it stays (laid under the hidden simulated piece it moved in)
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    Vi, Fi = _sphere(seed=2)
    under = _shell(Vi, Fi, 0.110)
    outer = dict(_shell(V, F, 0.108, zmax=0.05), body=body)
    Vo = outer["V"]
    outer["mesh"]["piece"] = np.where(Vo[:, 2] >= 0.0, 1, 0)
    outer["mesh"]["names"] = ["front", "collar"]
    band = F[((Vo[F][:, :, 2] >= -0.004) & (Vo[F][:, :, 2] < 0.05)).all(1)]
    made = {"parts": [{"name": "collar", "V": Vo / 0.108 * 0.115, "F": band, "thickness": 0.002, "replaces": ["collar"]}]}
    zu = under["V"][:, 2]
    mid = (zu > 0.012) & (zu < 0.035)  # (under the band, clear of its edges)
    Vn, _ = cloth_layers.tucked(under, outer)
    Vm, _ = cloth_layers.tucked(under, dict(outer, made=made))
    mv_n = np.linalg.norm(Vn - under["V"], axis=1)[mid]
    mv_m = np.linalg.norm(Vm - under["V"], axis=1)[mid]
    assert np.median(mv_n) > 0.004 and np.median(mv_m) < 0.001, (np.median(mv_n), np.median(mv_m))


def test_support_kinds_are_checked():
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    assert cloth.supports(body, None) is None and cloth.supports(body, ["shoulder_pad"]) is None  # no shoulders: none


def test_tuck_leaves_what_shows_bit_identical():
    """cloth_layers.tucked (keep_shown, the default): every vertex not covered by the outer garment is EXACTLY the
    finished under garment's (no feather onto visible cloth); covered ones are laid under; keep_shown=False feathers."""
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    under = _shell(V, F, 0.103)
    outer = dict(_shell(V, F, 0.102, zmax=0.05), body=body)  # (the outer cloth INSIDE the under one: everything moves)
    Vt, cov = cloth_layers.tucked(under, outer)
    assert cov.any() and (~cov).any()
    assert np.array_equal(Vt[~cov], under["V"][~cov])  # bit-identical where it shows
    assert (np.linalg.norm(Vt[cov] - under["V"][cov], axis=1) > 1e-4).all()
    Vf, cov_f = cloth_layers.tucked(under, outer, keep_shown=False)
    assert np.abs(Vf[~cov_f] - under["V"][~cov_f]).max() > 1e-4  # (the old feather moves uncovered cloth)


def test_tuck_never_lays_the_under_garment_into_the_body():
    """cloth_layers.tucked: where the outer cloth lies ON the skin (a jacket's forepart pressed onto the chest under a
    rolled lapel), the under garment is laid on the skin, never through it (Garrett's right chest, cloth12: shirt moved
    38 mm into the body, the skin drew over it in the production cut); `hold` vertices never move."""
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    under = _shell(V, F, 0.104)
    outer = dict(_shell(V, F, 0.1005, zmax=0.05), body=body)  # (on the skin: `gap` under it is inside the body)
    Vt, cov = cloth_layers.tucked(under, outer)
    assert cov.sum() > 100
    moved = np.linalg.norm(Vt - under["V"], axis=1) > 1e-6
    assert moved.sum() > 100
    assert body.clearance(Vt[moved]).min() >= cloth_layers.TUCK_BODY - 1e-4, body.clearance(Vt[moved]).min()
    hold = under["V"][:, 2] < -0.05
    Vh, cov_h = cloth_layers.tucked(under, outer, hold=hold)
    assert np.array_equal(Vh[hold], under["V"][hold]) and not cov_h[hold].any()
    assert np.linalg.norm(Vh[~hold] - under["V"][~hold], axis=1).max() > 1e-3


def test_worn_together_lays_under_every_garment_above():
    """cloth.worn_together is transitive: a garment is laid under EVERY garment over it in the `over` chain, not just
    the next one. A garment is simulated over the one directly under it only (model_body), so cloth further down is
    not in its collider (dt_tess b01: the coat, over the sweater, hung over the thighs where only the jeans are; the
    drawn jeans came out through its lower fronts at 437-450 vertices, up to +23 mm). Drawn: 0 crossings with
    every garment above."""
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})

    def res(sh):
        n_ = len(sh["V"])
        return dict(sh, body=body, pieces={"interfaced": []}, mesh=dict(sh["mesh"], names=["p"], piece=np.zeros(n_, np.int64),
                                                        uv=np.zeros((n_, 2))))
    Vj, Fj_ = _sphere(seed=2)  # (its own triangulation: on the same one every crossing lies on a shared edge)
    jeans = res(_shell(Vj, Fj_, 0.104))
    # the jeans stand out at the bottom, where only the coat is over them (its collider never had them)
    lowj = jeans["V"][:, 2] < -0.04
    jeans["V"] = np.where(lowj[:, None], jeans["V"] * (0.111 / 0.104), jeans["V"])
    sweater = res(_shell(V, F, 0.106))
    sweater["mesh"]["F"] = sweater["mesh"]["F"][(sweater["V"][sweater["mesh"]["F"]][:, :, 2] > 0.0).all(1)]
    coat = res(_shell(V, F, 0.109, zmax=0.06))
    items = [("jeans", {}, jeans), ("sweater", {"over": "jeans"}, sweater), ("coat", {"over": "sweater"}, coat)]
    J0, Fj = jeans["V"], np.asarray(jeans["mesh"]["F"])
    Vc, Fc = coat["V"], np.asarray(coat["mesh"]["F"])
    assert cloth._layer_crossing_verts(J0, Fj, Vc, Fc).sum() > 5  # (it did come through the coat)
    assert (np.linalg.norm(J0, axis=1) > 0.109).sum() > 50
    out = {gn: r for gn, _, r in cloth.worn_together(items)}
    Jd = np.asarray(out["jeans"]["V"])
    assert cloth._layer_crossing_verts(Jd, Fj, Vc, Fc).sum() == 0
    Sd = np.asarray(out["sweater"]["V"])
    assert cloth._layer_crossing_verts(Jd, Fj, Sd, np.asarray(sweater["mesh"]["F"])).sum() == 0
    assert out["jeans"]["covered"][lowj].mean() > 0.9
    assert (np.linalg.norm(Jd[lowj & (J0[:, 2] < -0.05)], axis=1) < 0.109).all()  # under the coat's cloth


def _collar_scene():
    """A body (sphere), an outer shell open above z = 0.05 (a jacket at its neck), an under shell (a shirt) open above
    z = 0.09 whose top band is a made piece "collar" standing in view above the outer's opening and lying 2-4 mm OVER
    the outer's rim (as a shirt collar lies on a jacket collar)."""
    V, F = _sphere()
    body = cloth.Body({"V": V, "F": [list(f) for f in F], "J": {}})
    Vu, Fu = _sphere(seed=2)
    u = Vu / np.linalg.norm(Vu, axis=1, keepdims=True)
    r = np.full(len(u), 0.103)
    zc = u[:, 2] * 0.103
    ramp = np.clip((zc - 0.035) / 0.012, 0, 1)
    r = r + ramp * 0.0085  # 0.103 -> 0.1115: 3.5 mm outside the outer shell (0.108) from z ~0.047 up
    Vu = u * r[:, None]
    Fu = Fu[(Vu[Fu][:, :, 2] < 0.09).all(1)]
    collar = Vu[Fu].mean(1)[:, 2] > 0.035
    piece = np.zeros(len(Vu), np.int64)
    piece[np.unique(Fu[collar])] = 1
    collar = (piece[Fu] == 1).all(1)
    under = {"V": Vu, "mesh": {"F": Fu, "sew": np.zeros((0, 2), np.int64), "border": np.zeros(len(Vu), bool),
                               "piece": piece, "names": ["body", "collar"], "made": ["collar"]}}
    outer = dict(_shell(V, F, 0.108, zmax=0.05), body=body)
    return under, outer, collar


def test_cull_never_hides_cloth_a_judged_view_sees():
    """Every under triangle with a corner seen in a judged view (the outer and body not in front of it) is kept (the
    one exception, C183: plain cloth poking out THROUGH the outer where it covers; made pieces never)."""
    under, outer, _ = _collar_scene()
    h = cloth_layers.hidden(under, outer)
    Vo, Fo = outer["V"], np.asarray(outer["mesh"]["F"])
    b = outer["body"]
    occ = cloth_layers.occluded(under["V"], np.r_[Vo, b.V], np.r_[Fo, np.asarray(b.T) + len(Vo)],
                                cloth_layers.judged_dirs(), tol=cloth_layers.HIDE_TOL)
    seen_v = ~occ.all(0)
    assert not h[seen_v[np.asarray(under["mesh"]["F"])].any(1)].any()


def test_zbuffer_matches_the_per_face_loop():
    V, F = _sphere()
    P = np.random.default_rng(3).normal(size=(300, 3)) * 0.06
    dirs = cloth_layers.view_dirs(6, (0.0, 30.0))
    g = cloth_layers.occluded(P, V, F, dirs, gaps=True)
    # reference: the per-face loop it replaced, on one direction
    d = dirs[1] / np.linalg.norm(dirs[1])
    a = np.cross(d, [0.0, 0.0, 1.0]); a /= np.linalg.norm(a); b = np.cross(d, a)
    uv = np.c_[V @ a, V @ b] / 0.002
    lo = np.floor(uv.min(0)).astype(int) - 1
    W, H = (np.ceil(uv.max(0)).astype(int) - lo + 2)
    Z = np.full((W, H), np.inf)
    T, Dz = uv[F] - lo, (V @ d)[F]
    for f in range(len(F)):
        xs = np.arange(int(np.floor(T[f, :, 0].min())), int(np.ceil(T[f, :, 0].max())) + 1)
        ys = np.arange(int(np.floor(T[f, :, 1].min())), int(np.ceil(T[f, :, 1].max())) + 1)
        gx, gy = np.meshgrid(xs + 0.5, ys + 0.5, indexing="ij")
        (x0, y0), (x1, y1), (x2, y2) = T[f]
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        l0 = ((y1 - y2) * (gx - x2) + (x2 - x1) * (gy - y2)) / den
        l1 = ((y2 - y0) * (gx - x2) + (x0 - x2) * (gy - y2)) / den
        ins = (l0 >= -0.02) & (l1 >= -0.02) & (1 - l0 - l1 >= -0.02)
        z = l0 * Dz[f, 0] + l1 * Dz[f, 1] + (1 - l0 - l1) * Dz[f, 2]
        sub = Z[xs[0]:xs[-1] + 1, ys[0]:ys[-1] + 1]
        np.minimum(sub, np.where(ins, z, np.inf), out=sub)
    q = (np.c_[P @ a, P @ b] / 0.002 - lo).astype(int)
    ok = (q[:, 0] >= 0) & (q[:, 0] < W) & (q[:, 1] >= 0) & (q[:, 1] < H)
    ref = np.full(len(P), np.inf)
    ref[ok] = Z[q[ok, 0], q[ok, 1]] - (P @ d)[ok]
    fin = np.isfinite(ref)
    assert np.array_equal(fin, np.isfinite(g[1])) and np.allclose(ref[fin], g[1][fin])


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
