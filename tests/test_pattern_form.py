"""Known answers for the virtual dress form (pattern_form.on_form): a tube sleeve keeps its pattern ease on a cylinder,
the neck point lands on the body's, lapped fronts end layered, and the thread rules of the fit.
Run: uv run python tests/test_pattern_form.py"""
import math
import sys
import types

import numpy as np
import pytest

from hifipushie import cloth, pattern_form as pf


def _piece(P, names=None, marks=None, wrap=None):
    return {"P": np.asarray(P, float), "names": names or {}, "marks": marks or {}, "lines": {}, "wrap": wrap or {}}


def _B(pieces, seams=(), folds=(), refine=None):
    B = {"pieces": pieces, "seams": [list(s) for s in seams], "stitches": [], "folds": list(folds)}
    if refine:
        B["mesh_refine"] = refine
    return B


def _flat(M):
    return np.c_[M["uv"], np.zeros(len(M["uv"]))]


def _cyl_body(r=0.05, z0=0.0, z1=0.5, m=96):
    th = np.linspace(0, 2 * np.pi, m + 1)[:-1]
    zs = np.linspace(z0, z1, 41)
    V = np.array([[r * math.cos(t), r * math.sin(t), z] for z in zs for t in th])
    T = []
    for i in range(len(zs) - 1):
        for j in range(m):
            a, b = i * m + j, i * m + (j + 1) % m
            T += [[a, b, a + m], [b, b + m, a + m]]
    return types.SimpleNamespace(V=V, T=np.asarray(T), at={})


def test_sleeve_tube_ease():
    """A tube 'sleeve' (pattern width 2 pi (r + 12 mm)) on a 50 mm cylinder: it stands off by its ease, within 1 mm."""
    r, ease = 0.05, 0.012
    W = 2 * math.pi * (r + ease)
    P = [[0, 0], [W, 0], [W, 0.3], [0, 0.3]]
    B = _B({"s": _piece(P, names={"a0": 0, "a1": 1, "a2": 2, "a3": 3})}, seams=[["s:a0>a3", "s:a1>a2"]])
    M = cloth.mesh(B, 0.01)
    body = _cyl_body(r, -0.1, 0.5)
    th = M["uv"][:, 0] / W * 2 * math.pi
    R0 = r + 0.03
    X0 = np.c_[R0 * np.cos(th), R0 * np.sin(th), 0.05 + M["uv"][:, 1]]
    out = pf.assemble({"mesh": M, "X0": X0}, body, iters=150, ease=0.003)
    V = out["V"]
    got = float(np.median(np.linalg.norm(V[:, :2], axis=1))) - r
    print(f"sleeve tube: ease {got * 1000:.2f} mm (pattern {ease * 1000:.0f}), stretch {out['info']['stretch_pct']}")
    assert abs(got - ease) < 0.001, got


def _neck_body():
    """A torso cylinder with a neck cylinder on it; the neck point (hps.L) where they meet."""
    neck = _cyl_body(0.06, 1.2, 1.7)
    tor = _cyl_body(0.16, 0.9, 1.45)
    return types.SimpleNamespace(V=np.r_[tor.V, neck.V], T=np.r_[tor.T, neck.T + len(tor.V)],
                                 at={"hps.L": np.array([0.06 * math.cos(-0.9), 0.06 * math.sin(-0.9), 1.45])})


def test_neck_point_on_hps():
    """The neck point is pinned softly (pf.NECK_PIN_W): it lands on the body's neck point when the cloth can get there.
    A panel round a cylinder neck, its neck point slid 30 mm round from the body's (a stretch-free move): on the form
    within 2 mm of it (+ ease), threads p99 < 3 %."""
    body = _neck_body()
    hps = body.at["hps.L"]
    _, nrm, _ = pf._body_surface(body).signed(hps[None])
    tgt = hps + 0.003 * nrm[0]
    R = 0.063
    M = cloth.mesh(_B({"front.L": _piece([[0, 0], [0.1, 0], [0.1, 0.08], [0, 0.08]], names={"hps": 0})}), 0.01)
    v = M["points"]["front.L:hps"]
    th = -0.9 + (M["uv"][:, 0] + 0.03) / R
    X0 = np.c_[R * np.cos(th), R * np.sin(th), 1.455 + M["uv"][:, 1]]
    out = pf.assemble({"mesh": M, "X0": X0}, body, iters=120, ease=0.003)
    e1, g1 = float(np.linalg.norm(out["V"][v] - tgt)), out["info"]["grain_stretch_pct"]["p99"]
    print(f"neck point, reachable: start {np.linalg.norm(X0[v] - tgt) * 1000:.0f} mm off, on the form {e1 * 1000:.2f} mm, "
          f"threads p99 {g1} %")
    assert np.linalg.norm(X0[v] - tgt) > 0.025 and e1 < 0.002 and g1 < 3.0, (e1, g1)


def _woven_square(grain=90.0, h=0.01):
    B = _B({"sq": _piece([[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2]])})
    B["pieces"]["sq"]["grain"] = grain
    M = cloth.mesh(B, h)
    F = np.asarray(M["F"])
    W = pf._woven_setup(M, B, F, pf._edges(F), np.zeros(len(M["uv"]), bool))
    return M, W


def _grain_map(M, grain, A):
    """X = R A R^T uv: the 2x2 map A applied in the grain frame (weft, warp) of a piece cut at `grain` deg."""
    g = math.radians(grain)
    R = np.array([[math.sin(g), math.cos(g)], [-math.cos(g), math.sin(g)]])  # columns weft, warp
    uv = np.asarray(M["uv"], float)
    return np.c_[uv @ (R @ A @ R.T).T, np.zeros(len(uv))]


def _shear_A(deg):
    """Pure shear: warp and weft keep their length, the angle between them closes by deg (split both ways)."""
    h = math.radians(deg) / 2
    return np.array([[math.cos(h), math.sin(h)], [math.sin(h), math.cos(h)]])


def test_woven_fit_shears_a_held_sheet_instead_of_stretching():
    """(fit round 14; rewritten for the muslin fit, C166) A sheet placed sheared 20 deg: where something DRIVES the
    cloth (the solve's SHEAR_STIFF weight: as if the form or a pin held it) WOVEN keeps most of the shear (warp / weft at
    length, only the shear rigidity pulls it back) while FIT (all edges isometric) pulls it square; FREE (nothing drives
    it, SHEAR_FREE: the shear hysteresis) it relaxes square under both. A sheet placed stretched 3 % along the warp
    relaxes to its length every way."""
    M, W = _woven_square(90.0, 0.02)
    out = {}
    saved = (pf.WOVEN, pf.SHEAR_FREE)
    try:
        for woven, held in ((False, False), (True, False), (True, True)):
            pf.WOVEN = woven
            pf.SHEAR_FREE = pf.SHEAR_STIFF if held else saved[1]
            for nm, A in (("shear", _shear_A(20.0)), ("stretch", np.diag([1.0, 1.03]))):
                X0 = _grain_map(M, 90.0, A)
                V = pf.assemble({"mesh": M, "X0": X0}, None, iters=30, attract=0.0)["V"]
                Fg = pf._woven_grad(W, V)[0]
                out[(woven, held, nm)] = (round(float(np.median(pf.woven_shear_deg(W, V))), 1),
                                          round(float(np.median(np.linalg.norm(Fg[:, :, 1], axis=1)) - 1) * 100, 2))
    finally:
        pf.WOVEN, pf.SHEAR_FREE = saved
    print("held / free sheet", out)
    assert out[(False, False, "shear")][0] < 5.0 and out[(True, True, "shear")][0] > 10.0, out
    assert out[(True, False, "shear")][0] < 5.0, out  # (free: nothing drives the shear)
    assert all(abs(out[(w, h, "stretch")][1]) < 0.5 for w, h in ((False, False), (True, False), (True, True))), out


if __name__ == "__main__":
    fails = 0
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            try:
                f()
                print("PASS", k)
            except Exception as ex:  # noqa: BLE001
                fails += 1
                import traceback
                traceback.print_exc()
                print("FAIL", k, ex)
    sys.exit(1 if fails else 0)


def _lapped_case(r=0.10, lap=0.04, h=0.3, over_r=0.008, under_r=0.025):
    """Two fronts round a cylinder (its CF at -Y), each from the back (+Y) round its own side to `lap` past CF: front.L
    (+X) the closure's over piece, front.R the under one. The start puts the over piece INSIDE the under one (Garrett's
    placement: the over front 23 mm behind), both off the cylinder."""
    R = r + 0.004
    half = math.pi * R + lap
    P = [[0, 0], [half, 0], [half, h], [0, h]]
    nmz = {"a0": 0, "a1": 1, "a2": 2, "a3": 3}
    B = _B({"front.L": _piece(P, names=nmz), "front.R": _piece(P, names=nmz)})
    M = cloth.mesh(B, 0.008)
    M["closures"] = [{"name": "front", "kind": "buttons", "over": "front.L", "under": "front.R", "state": "open",
                      "pairs": [], "v": []}]
    pid = np.asarray(M["piece"])
    X0 = np.zeros((len(pid), 3))
    for nm, sg, rr in (("front.L", 1.0, r + over_r), ("front.R", -1.0, r + under_r)):
        k = pid == M["names"].index(nm)
        th = math.pi / 2 - sg * (M["uv"][k, 0] / R)  # (uv x 0 at the back, `half` at the lap's edge past CF)
        X0[k] = np.c_[rr * np.cos(th), rr * np.sin(th), 0.1 + M["uv"][k, 1]]
    return M, X0, _cyl_body(r, -0.1, 0.6)


def test_lapped_fronts_end_layered(verbose=True):
    """(fit round 21) A LAPPED CLOSURE IS LAYERED (pattern_form.LAP_LAYER): two fronts lapped 40 mm at CF on a cylinder,
    the over one started INSIDE the under one, end with the over front outside the under one wherever they lap (gap
    p50 >= 1 mm, nothing behind by more than 0.5 mm) and nothing crossing; the cloth unstretched (p99 < 3 %). Without
    LAP_LAYER the over front stays inside / through the under one (the control)."""
    M, X0, body = _lapped_case()
    res = {}
    for on in (True, False):
        old = pf.LAP_LAYER
        pf.LAP_LAYER = on
        try:
            out = pf.assemble({"mesh": M, "X0": X0}, body, iters=120)
        finally:
            pf.LAP_LAYER = old
        V = out["V"]
        lg = pf.lap_gaps(M, V, body)["front"]
        E = pf._edges(M["F"])
        l0 = np.linalg.norm(M["uv"][E[:, 0]] - M["uv"][E[:, 1]], axis=1)
        sv = np.abs(np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1) / l0 - 1)
        res[on] = (lg, float(np.percentile(sv, 99)))
        if verbose:
            print(f"LAP_LAYER {on}: {lg}, stretch p99 {res[on][1] * 100:.2f} %, finish {out['info'].get('lap_finish')}")
    lg, p99 = res[True]
    assert lg["crossing"] == 0 and lg["lap_n"] > 50, lg
    assert lg["gap_mm"]["p50"] >= 1.0 and lg["gap_mm"]["min"] >= -0.5, lg
    assert p99 < 0.03, p99
    lg0 = res[False][0]
    assert lg0["crossing"] > 0 or lg0["gap_mm"]["p50"] < 0.5, lg0  # (the control: not layered)


def test_pocket_flap_is_a_patch_on_its_front():
    """(fit round 26, C95) pattern_form.patches: a piece stitched only to the INTERIOR of one other piece (a pocket flap
    on its pocket line) is a patch of that piece; a piece sewn to another's border (a collar on a stand) is not, nor one
    joined to two pieces."""
    def grid(nx, ny, x0, y0, s, off):
        V = [(x0 + i * s, y0 + j * s, 0.0) for j in range(ny) for i in range(nx)]
        F = []
        for j in range(ny - 1):
            for i in range(nx - 1):
                a = off + j * nx + i
                F += [(a, a + 1, a + nx + 1), (a, a + nx + 1, a + nx)]
        return V, F
    _, F0 = grid(6, 6, 0, 0, 0.01, 0)          # 0 front: verts 0..35
    _, F1 = grid(3, 2, 0.015, 0.03, 0.01, 36)  # 1 flap: verts 36..41 (its top row 39..41)
    _, F2 = grid(6, 2, 0, 0.06, 0.01, 42)      # 2 collar: sewn to the front's top border (30..35)
    M = {"names": ["front", "flap", "collar"], "piece": [0] * 36 + [1] * 6 + [2] * 12, "F": F0 + F1 + F2,
         "sew": [[30 + i, 42 + i] for i in range(6)],
         "stitch": [[39, 20], [40, 21], [41, 22]]}  # (front 20..22: interior)
    got = [(M["names"][k], M["names"][b], len(v)) for k, b, v in pf.patches(M)]
    assert got == [("flap", "front", 6)], got
    M2 = dict(M, stitch=M["stitch"] + [[36, 43]])  # the flap also stitched to the collar: not a patch
    assert pf.patches(M2) == [], pf.patches(M2)


def test_the_muslin_fit_is_the_default_for_every_garment(monkeypatch):
    """C162 / C165 (Joe 2026-10-22: the muslin fit, always; no garment held on the old fit): the form fit holds warp /
    weft (WOVEN), pins the neck softly and never squashes threads; fit_holds is empty (current garments are not a
    baseline); the garment key fit_model and a hold (mechanism kept) override."""
    assert pf.WOVEN and pf.NECK_PIN_W == 2.0 and not pf.WOVEN_SLACK and pf.LEGACY_NECK_PIN_W == 200.0
    holds = {k: v for k, v in (cloth._kb().get("fit_holds") or {}).items() if not k.startswith("_")}
    assert holds == {}, holds
    for m, g in (("gc_garrett", "shirt"), ("gc_garrett", "jacket"), ("dt_tess", "coat"), ("wf_simon", "shirt")):
        assert pf.fit_model_for(m, g, {}) is None, (m, g)  # the default: the muslin fit
    assert pf.fit_model_for("wf_simon", "shirt", {"fit_model": "isometric"}) == "isometric"
    kb = dict(cloth._kb(), fit_holds={"x_model:*": "a test hold"})
    monkeypatch.setattr(cloth, "_kb", lambda: kb)
    assert pf.fit_model_for("x_model", "coat", {}) == "isometric"
    assert pf.fit_model_for("x_model", "coat", {"fit_model": "woven"}) == "woven"  # a refit lifts the hold
    with pytest.raises(ValueError):
        pf.fit_model_for("wf_simon", "shirt", {"fit_model": "stretchy"})


def test_thread_limit_locks_a_jammed_shear():
    """(C235) _thread_limit with lock_deg: one triangle sheared 50 deg with a 10 % stretched warp comes back to its
    cap and to the lock angle (the warp / weft opened apart about their bisector)."""
    q = np.array([[0.0, 0.0], [0.01, 0.0], [0.0, 0.01]])
    W = {"F": np.array([[0, 1, 2]]), "q": q[None], "Dinv": np.linalg.inv(np.stack([q[1] - q[0], q[2] - q[0]], -1))[None]}
    a = math.radians(50.0)
    X = np.array([[0.0, 0.0, 0.0], [0.01, 0.0, 0.0], [0.011 * math.sin(a), 0.011 * math.cos(a), 0.0]])
    Y = pf._thread_limit(W, X, 0.02, 30, lock_deg=35.0)
    Fg = np.stack([Y[1] - Y[0], Y[2] - Y[0]], -1) @ W["Dinv"][0]
    ln = np.linalg.norm(Fg, axis=0)
    shear = math.degrees(math.asin(abs(Fg[:, 0] @ Fg[:, 1]) / (ln[0] * ln[1])))
    assert np.all(np.abs(ln - 1) < 0.0201) and shear < 35.01, (ln, shear)


def test_a_knit_piece_stretches_as_far_as_its_seams_ask():
    """(C235) piece_stretch_asked: a rib band drafted at 85 % of the hem it is sewn to must stretch 17.6 %; the body
    sewn to it asks nothing (it is eased, not stretched)."""
    body_ = _piece([[0, 0], [0.4, 0], [0.4, 0.2], [0, 0.2]], names={"h0": 0, "h1": 1})
    band = _piece([[0, 0], [0.34, 0], [0.34, 0.05], [0, 0.05]], names={"t0": 3, "t1": 2})
    B = _B({"front": body_, "band": band}, seams=[["front:h0>h1", "band:t0>t1"]])
    M = cloth.mesh(B, 0.01)
    F = np.asarray(M["F"])
    a = pf.piece_stretch_asked(np.asarray(M["uv"], float), pf._edges(F), np.asarray(M["piece"]), np.asarray(M["sew"]))
    names = list(M["names"])
    assert abs(a[names.index("band")] - 0.4 / 0.34 + 1) < 0.01 and a.get(names.index("front"), 0.0) < 0.001, a


def test_flush_band_is_one_leaning_layer_with_its_fold_in_the_maps():
    """(C237, Joe 2026-10-27: a tee's rib band reads as a seam + texture; geometry or maps is the agent's call)
    garment_blocks.generate with represent "flush" on a folded ring band: one layer at the finished height (half the
    cut), cut as a cone leaning in (top edge shorter than the sewn edge), no fold entry, a topstitch line for the maps,
    and the piece records what the pattern really is; "folded" (the default) keeps the fold and sews both raw edges."""
    from hifipushie import garment_blocks as gb, pattern
    pts = [("a0", [0, 0]), ("a1", [0.5, 0]), ("a2", [0.5, 0.3]), ("a3", [0, 0.3])]
    pcs = {"front": pattern.from_spec("front", {"outline": gb._outline(pts)})}
    base = {"band": "neckband", "along": "front:a3>a2", "ratio": 0.9, "height": 0.036, "ring": True, "fold": True}
    ex_f, ex_l = {}, {}
    fo, seams_f, _, _ = gb.generate(pcs, dict(base), ex_f)
    fl, seams_l, _, _ = gb.generate(pcs, dict(base, represent="flush"), ex_l)
    nb_f, nb_l = fo["neckband"], fl["neckband"]
    assert ex_f.get("folds") and not ex_l.get("folds")
    assert any(s[0].startswith("neckband:nw>n>ne") for s in seams_f) and not any(s[0].startswith("neckband:nw") and ">n>" in s[0] for s in seams_l)
    Pl = np.asarray(nb_l["P"])
    h_l = float(np.linalg.norm(Pl[nb_l["names"]["n"]] - Pl[nb_l["names"]["s"]]))  # (across the band at its middle)
    assert np.ptp(np.asarray(nb_f["P"])[:, 1]) == pytest.approx(0.036, abs=1e-9)
    assert h_l == pytest.approx(0.018, abs=1e-6), h_l  # (one layer at the finished height)
    top = pattern.length(np.asarray(nb_l["P"])[[nb_l["names"][k] for k in ("ne", "n", "nw")]])
    sew = pattern.length(np.asarray(nb_l["P"])[[nb_l["names"][k] for k in ("sw", "s", "se")]])
    assert top < sew - 0.01, (top, sew)  # (the cone: its free edge shorter, it leans onto the slope)
    assert "top_stitch" in nb_l["lines"] and nb_l["represent"]["fold"] == "maps"
    assert nb_l["represent"]["cut_height"] == pytest.approx(0.036)
