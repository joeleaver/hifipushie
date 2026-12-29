"""Cloth checks that need no Blender: validation, coarse -> fine transfer, the clean-up pass, detail maps.
Run: uv run python tests/test_cloth.py"""
import numpy as np

from hifipushie import cloth


def _tablecloth(h):
    g = {"pieces": {"cloth": {"rect": [1.2, 0.8],
                              "wrap": {"to": "flat", "at": [0, 0, 0.8]}}}, "state": "draped"}
    B = cloth.pieces(g, {})
    return g, B, cloth.mesh(B, h)


def test_validate():
    ok = {"base": {"body": {"source": "makehuman"}}, "cloth": {"shirt": {"pattern": {"from": "simon"}}}}
    cloth.validate(ok)
    for bad, word in (({"pattern": {"from": "nope"}}, "pattern"), ({"pattern": {"from": "simon"}, "fabric": "x"}, "fabric"),
                      ({"pattern": {"from": "simon"}, "state": {"hang": {"hanger": {"kind": "plastic"}}}}, "hanger"),
                      ({"pattern": {"from": "simon"}, "state": {"hang": {"hanger": {}, "rack": []}}}, "hang"),
                      ({"pattern": {"from": "simon"}, "colour": "#fff"}, "unknown keys"),
                      ({"pattern": {"from": "simon", "ease": {"chestt": 0.1}}}, "ease")):
        try:
            cloth.validate({"base": ok["base"], "cloth": {"g": bad}})
        except cloth.ClothError as e:
            assert word in str(e), (word, str(e))
        else:
            raise AssertionError(f"not rejected: {bad}")
    # a tablecloth needs no body; a wrapped piece on a model without one is refused
    cloth.validate({"cloth": {"t": _tablecloth(0.05)[0]}})
    try:
        cloth.validate({"cloth": {"s": {"pattern": {"from": "simon"}}}})
    except cloth.ClothError as e:
        assert "base" in str(e)
    else:
        raise AssertionError("a shirt on a model without a body")


def test_transfer():
    _, B, Mc = _tablecloth(0.08)
    _, _, Mf = _tablecloth(0.03)
    # a curved sheet: z = f(u, v); the fine mesh carried from the coarse lies on the coarse triangles
    f = lambda uv: np.c_[uv, 0.1 * np.sin(3 * uv[:, 0]) + 0.05 * uv[:, 1] ** 2]
    Vf = cloth.transfer(Mc, f(Mc["uv"]), Mf)
    err = np.abs(Vf - f(Mf["uv"])).max()
    assert err < 0.01, err  # linear interpolation of a smooth surface at 8 cm
    assert np.allclose(Vf[:, :2], Mf["uv"], atol=1e-3)


def test_cleanup_keeps_folds():
    _, B, M = _tablecloth(0.01)
    uv = M["uv"]
    rng = np.random.default_rng(1)
    fold = 0.02 * np.sin(uv[:, 0] * 2 * np.pi / 0.25)  # 25 cm folds, 2 cm deep
    V = np.c_[uv, fold + 0.002 * rng.standard_normal(len(uv))]  # + 2 mm crinkle
    body = cloth.Body({"V": np.zeros((0, 3)), "F": np.zeros((0, 3), int), "J": {}})
    X, info = cloth.cleanup(V, M, body, {"clear": 0})
    s0, s1 = cloth.shape_numbers(V, M), cloth.shape_numbers(X, M)
    assert s1["crinkle_mm"] < 0.6 * s0["crinkle_mm"], (s0, s1)
    inner = ~M["border"]
    assert np.abs(X[inner, 2] - fold[inner]).mean() < 0.0025  # the folds stay


def test_detail_maps():
    g, B, M = _tablecloth(0.05)
    uv, side = cloth.atlas_uv(M)
    dm = cloth.detail_maps(M, uv, side, g, texture=512)
    assert dm["normal"].shape == (512, 512, 3)
    assert dm["thread"].max() > 0.5  # a topstitch line along the hem
    assert dm["height"].max() > 0  # the turned hem stands proud
    # a pressed crease (a press fold past 180 deg) is a sharp ridge along its row, in the middle of the cloth
    k = np.where(M["piece"] == 0)[0]
    mid = k[np.abs(M["uv"][k, 0] - np.median(M["uv"][k, 0])) < 0.026]
    row = mid[np.argsort(M["uv"][mid, 1])]
    M2 = dict(M, folds=[{"piece": M["names"][0], "kind": "press", "angle": 205.0, "strength": 0.6, "rows": [row.tolist()]}])
    dm2 = cloth.detail_maps(M2, uv, side, dict(g, detail={"hem": 0, "topstitch": 0}), texture=512)
    dm0 = cloth.detail_maps(M, uv, side, dict(g, detail={"hem": 0, "topstitch": 0}), texture=512)
    assert (dm2["height"] - dm0["height"]).max() > 0.0004  # ~0.6 mm proud on the row


def test_piece_crossings():
    _, B, M = _tablecloth(0.1)
    X = np.c_[M["uv"], np.zeros(len(M["uv"]))]
    assert cloth._piece_crossings(X, M) == set()
    Y = X.copy()  # fold the cloth's right half down through its left half
    r = M["uv"][:, 0] > 0.1
    Y[r] = np.c_[0.1 - (M["uv"][r, 0] - 0.1), M["uv"][r, 1], 0.05 * np.sin(8 * M["uv"][r, 1])]
    assert ("cloth", "cloth") in cloth._piece_crossings(Y, M)


def test_a_kb_fabrics_real_numbers_reach_the_job(tmp=None):
    """Joe 2026-10-14, "use the real cloth values": a design sheet's KB fabric gives ZOZO its own density (gsm) and
    flexural rigidity (B = w g c^3 from its bending length), not its solver preset's (cotton twill ran as 400 g/m2
    denim, a 300 g/m2 french terry as 180 g/m2 jersey with B 1e-6). A fabric without KB numbers keeps the preset's
    and says so; a garment's own fabric.physical still wins."""
    import json
    import tempfile
    from pathlib import Path
    from hifipushie import cloth_job, garment_design as gd
    g = gd.expand({"design": {"kind": "hoodie", "block": "knit", "fabric": "french_terry",
                              "details": {"pockets": "none"}}})
    fab = cloth.fabric(g)
    assert fab["physical_source"] == "kb" and abs(fab["physical"]["density"] - 0.315) < 1e-9
    assert abs(fab["physical"]["bend"] - 0.315 * 9.81 * 0.014 ** 3) < 1e-8
    d = Path(tempfile.mkdtemp())
    cloth_job.write(d, {"fabric": fab}, {"x": np.zeros(1)})
    ph = json.loads((d / "job.json").read_text())["fabric"]["physical"]
    assert abs(ph["density"] - 0.315) < 1e-9 and abs(ph["bend"] - fab["physical"]["bend"]) < 1e-12
    assert ph["stretch"] == cloth_job.PHYSICAL["jersey"]["stretch"]  # (no membrane numbers in the KB: the preset's)
    tw = cloth.fabric(gd.expand({"design": {"kind": "coat", "block": "bodice", "fabric": "cotton_twill"}}))
    assert abs(tw["physical"]["density"] - 0.24) < 1e-9  # (was denim's 0.40)
    assert cloth.fabric({"fabric": "shirting"})["physical_source"] == "preset"
    own = cloth.fabric({"fabric": {"preset": "denim", "kb": "denim", "physical": {"bend": 1e-4}}})
    assert own["physical"]["bend"] == 1e-4 and abs(own["physical"]["density"] - 0.395) < 1e-9


def test_a_knit_is_held_to_its_own_strain_limit():
    """dress-tess: ZOZO held every fabric to 5%, so a knit sweater couldn't stretch onto the arm or take its rib bands;
    a knit's limit is its fabric's (french terry 20%, rib 40%), a woven keeps ZOZO's 5%, the garment's own wins."""
    from hifipushie import garment_design as gd
    sweater = gd.expand({"design": {"kind": "hoodie", "block": "knit", "fabric": "french_terry", "details": {"pockets": "none"}}})
    assert abs(cloth.strain_limit_of(sweater) - 0.2) < 1e-9
    assert cloth.strain_limit_of({"fabric": "denim"}) == 0.05 and cloth.strain_limit_of({"fabric": "shirting"}) == 0.05
    assert cloth.strain_limit_of(dict(sweater, zozo={"strain_limit": 0.1})) == 0.1


def test_zozo_backend_keys():
    """A ZOZO result is keyed on its runner (cloth_zozo.py), never on blender_cloth.py, and not on where it ran: a
    pod's result is found locally (the tooling card: a 27-min result lost to an edit of the Blender script)."""
    import os
    from hifipushie import cloth_job
    assert cloth_job.backend_of({"backend": "zozo"}) == "zozo"
    assert cloth_job.solver_of("zozo") == "zozo"
    k = cloth_job.solver_code("zozo")
    old = os.environ.get("HIFIPUSHIE_ZOZO_REMOTE")
    os.environ["HIFIPUSHIE_ZOZO_REMOTE"] = "true"
    try:
        assert cloth_job.solver_code(cloth_job.solver_of("zozo")) == k
    finally:
        os.environ.pop("HIFIPUSHIE_ZOZO_REMOTE") if old is None else os.environ.__setitem__("HIFIPUSHIE_ZOZO_REMOTE", old)
    import hashlib
    assert k == hashlib.sha1(cloth_job.ZOZO_RUNNER.read_bytes() + b"zozo").hexdigest()
    assert cloth.placement_of({"backend": "zozo"}) == "smooth" and cloth.placement_of({}) == "fitted"
    base = {"base": {"body": {"source": "makehuman"}}}
    cloth.validate({**base, "cloth": {"s": {"pattern": {"from": "simon"}, "backend": "zozo", "zozo": {"dt": 0.01}}}})
    for bad, word in (({"backend": "zozo", "zozo": 3}, "zozo"), ({"placement": "smooth"}, "smooth"),
                      ({"backend": "bullet"}, "backend")):
        try:
            cloth.validate({**base, "cloth": {"s": {"pattern": {"from": "simon"}, **bad}}})
        except cloth.ClothError as e:
            assert word in str(e), (word, str(e))
        else:
            raise AssertionError(f"not rejected: {bad}")


def test_coincident_stitches_are_parted_not_dropped():
    """Two panels drafted edge to edge (a centre back seam): the stitches' ends start on one point. ZOZO has no
    direction for them; dropped, nothing sews the seam. The runner steps each end back into its own cloth."""
    from hifipushie.cloth_zozo import part_stitches
    h = 0.02
    gx, gy = np.meshgrid(np.arange(4) * h, np.arange(5) * h, indexing="ij")
    A = np.c_[gx.ravel() - 3 * h, gy.ravel(), np.zeros(gx.size)]  # x from -3h to 0
    B = np.c_[gx.ravel(), gy.ravel(), np.zeros(gx.size)]  # x from 0 to 3h
    quad = [(i * 5 + j, (i + 1) * 5 + j, (i + 1) * 5 + j + 1, i * 5 + j + 1) for i in range(3) for j in range(4)]
    Fa = np.array([t for q in quad for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))])
    X, F = np.r_[A, B], np.r_[Fa, Fa + 20]
    sew = np.c_[15 + np.arange(5), np.arange(5)] + [0, 20]  # A's x = 0 column to B's
    X2, sew2, info = part_stitches(X, F, sew)
    d = np.linalg.norm(X2[sew2[:, 0]] - X2[sew2[:, 1]], axis=1)
    assert len(sew2) == 5 and info["coincident"] == 5 and d.min() > 0.0012 and d.max() < 0.0025, (d, info)
    assert (X2[15:20, 0] < 0).all() and (X2[20:25, 0] > 0).all() and np.abs(X2 - X).max() < 0.0011
    # one side held as made: only the other steps back; both held: dropped
    held = np.zeros(len(X), bool)
    held[15:20] = True
    X3, sew3, _ = part_stitches(X, F, sew, held)
    assert np.allclose(X3[15:20], X[15:20]) and len(sew3) == 5
    assert np.linalg.norm(X3[sew3[:, 0]] - X3[sew3[:, 1]], axis=1).min() > 0.0008
    held[20:25] = True
    X3b, sew3b, info3b = part_stitches(X, F, sew, held)
    assert len(sew3b) == 0 and info3b["cleared"] == 5
    # (C126) both held: dropped, but their ends start HELD_CLEAR apart, each in its own cloth (ZOZO's f32 start scan)
    dd = X3b[15:20] - X3b[20:25]
    dn = np.linalg.norm(dd, axis=1)
    assert (dn > 6e-5).all() and (dn <= 1.01e-4).all() and (X3b[15:20, 0] < 0).all() and (X3b[20:25, 0] > 0).all(), dd
    # (C128) both held as MADE but solved (not prescribed: `fixed` none): the stitches stay, their ends parted the same
    X3c, sew3c, info3c = part_stitches(X, F, sew, held, fixed=np.zeros(len(X), bool))
    assert len(sew3c) == 5 and info3c["kept_held"] == 5 and info3c["cleared"] == 5 and np.allclose(X3c, X3b)
    # one end prescribed, the other made: kept; both prescribed: dropped
    fx = np.zeros(len(X), bool)
    fx[15:20] = True
    assert len(part_stitches(X, F, sew, held, fixed=fx)[1]) == 5
    fx[20:25] = True
    assert len(part_stitches(X, F, sew, held, fixed=fx)[1]) == 0
    # two layers on each other (a facing on its front): they part along the normal
    X4, sew4, info4 = part_stitches(np.r_[A, A], F, np.c_[np.arange(20), 20 + np.arange(20)])
    d4 = np.linalg.norm(X4[sew4[:, 0]] - X4[sew4[:, 1]], axis=1)
    assert len(sew4) == 20 and d4.min() > 0.0008 and info4["by_normal"] == 20, (d4.min(), info4)
    # stitches that start apart are left alone
    X5, sew5, info5 = part_stitches(X + np.r_[np.zeros((20, 3)), np.tile([0.01, 0, 0], (20, 1))], F, sew)
    assert info5["coincident"] == 0 and len(sew5) == 5 and np.allclose(X5[:20], X[:20])


def test_a_stopped_runs_solver_is_cleared():
    # a ZOZO solver whose cloth_zozo.py runner died (a stopped session) is a stray and is stopped; one whose runner is
    # alive, or one that isn't ours (no hp_job_ session), is left alone
    import os, subprocess, tempfile, time
    from pathlib import Path
    from hifipushie import cloth_job
    d = Path(tempfile.mkdtemp())
    solver = d / "ppf-contact-solver"
    solver.write_text("#!/bin/sh\nsleep 60\n")
    solver.chmod(0o755)
    mark = f"hp_job_t{os.getpid()}_"
    orphan_path = str(d / f"{mark}a_sim" / "session")
    live_path = str(d / f"{mark}b_sim" / "session")
    other = str(d / "someone_else" / "session")
    # orphan: started in the background by a shell that exits at once (reparented, no runner above it)
    subprocess.run(["sh", "-c", f"'{solver}' --path '{orphan_path}' >/dev/null 2>&1 &"], check=True)
    subprocess.run(["sh", "-c", f"'{solver}' --path '{other}' >/dev/null 2>&1 &"], check=True)
    # held: its parent's command line runs cloth_zozo.py and stays alive
    held = subprocess.Popen(["sh", "-c", f"'{solver}' --path '{live_path}'; true", "cloth_zozo.py"])
    try:
        time.sleep(0.5)
        strays = cloth_job.stray_solvers(mark)
        assert [s["session"] for s in strays] == [orphan_path], strays
        gone = cloth_job.clear_strays(log=lambda *_: None, mark=mark, wait=3)
        assert len(gone) == 1 and cloth_job._proc(gone[0]["pid"]) is None
        assert cloth_job.stray_solvers(mark) == []  # the held one stays
        assert any(live_path in " ".join(cloth_job._proc(int(p.name))[1]) for p in Path("/proc").iterdir()
                   if p.name.isdigit() and cloth_job._proc(int(p.name)))
    finally:
        held.kill()
        subprocess.run(["pkill", "-f", str(d)], check=False)
    try:  # ZOZO checks only its own run's solvers: the queue's GPU claim is the exclusion (needs the release)
        _, env = cloth_job.zozo_command(d)
    except FileNotFoundError:
        env = None
    if env is not None:
        assert env["PPF_SOLVER_SCAN_DESCENDANTS"] == "1"


def _ball(r=0.1, n=40):
    th, ph = np.meshgrid(np.linspace(0.05, np.pi - 0.05, n), np.linspace(0, 2 * np.pi, 2 * n, endpoint=False))
    V = np.c_[(r * np.sin(th) * np.cos(ph)).ravel(), (r * np.sin(th) * np.sin(ph)).ravel(), (r * np.cos(th)).ravel()]
    from scipy.spatial import ConvexHull
    T = ConvexHull(V).simplices
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    inward = np.sum(n * V[T].mean(1), 1) < 0
    T[inward] = T[inward][:, [0, 2, 1]]  # wound outward
    return V, T


def test_cleanup_clears_faces_off_a_convex_body():
    # a coarse triangle over a ball, its corners 3 mm off it: its middle dips inside (the specks on tr_11's seat)
    from hifipushie import closures
    V, T = _ball()
    body = cloth.Body({"V": V, "F": T, "J": {}})
    body._m = {"mm": {}, "at": {}}
    d = np.array([[1.0, 0, 0], [0.9, 0.44, 0], [0.9, 0, 0.44]])
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    X = d * 0.103
    M = {"F": np.array([[0, 1, 2]]), "uv": X[:, :2].copy(), "piece": np.zeros(3, int), "names": ["p"],
         "sew": np.zeros((0, 2), int), "stitch": np.zeros((0, 2), int), "folds": []}
    c = X.mean(0, keepdims=True)
    q, _, _ = closures._closest_on(c, V, T)
    assert np.linalg.norm(c) < 0.1 + 0.0005  # the middle starts at (or in) the ball
    W, _ = cloth.cleanup(X, M, body, {"smooth": 0, "weld": False, "clear": 0.003, "seams": False, "press": False})
    cw = W.mean(0)
    q, _, _ = closures._closest_on(cw[None], V, T)
    assert np.linalg.norm(cw - q[0]) > 0.0013 and np.linalg.norm(cw) > 0.1, np.linalg.norm(cw - q[0])


def test_collider_takes_worn_parts():
    # garment key "collide": the model's parts join the collider (carried with the body like an under garment)
    V, T = _ball()
    W, TW = _ball(0.05)
    W = W + [0, 0, -0.12]
    body = cloth.Body({"V": V, "F": T, "J": {}, "worn": {"V": W, "F": TW, "key": "k"}})
    body._m = {"mm": {}, "at": {}}
    out = cloth._collider(body, None, False)
    assert len(out["bodyV"]) == len(V) + len(W) and out["bodyT"].max() == len(V) + len(W) - 1
    assert np.allclose(out["bodyV"][len(V):], W)


def test_fine_start_check_fails_loudly():
    # the fine settle's start is checked before the GPU is spent: draped triangles the solver moves, stretched past
    # 1 + FINE_START_MAX from the flat pattern, are named (a carried or made triangle isn't the solver's to start)
    uv = np.array([[0, 0], [0.01, 0], [0, 0.01], [0.01, 0.01]], float)
    M = {"uv": uv, "F": np.array([[0, 1, 2], [1, 3, 2]]), "piece": np.zeros(4, int), "names": ["back.L"]}
    X = np.c_[uv, np.zeros(4)]
    plan = {"start": X.copy(), "idx": np.zeros(0, int), "rest_idx": np.zeros(0, int)}
    assert cloth.fine_start_check(M, plan) == ""
    plan["start"][3] = [0.05, 0.05, 0]  # the second triangle 5x
    msg = cloth.fine_start_check(M, plan)
    assert "1 triangles" in msg and "back.L" in msg, msg
    assert cloth.fine_start_check(M, dict(plan, idx=np.array([1, 2, 3]))) == ""  # all carried
    assert cloth.fine_start_check(M, dict(plan, rest_idx=np.array([3]))) == ""  # made


def test_mirror_mesh_meshes_a_mirrored_piece_as_the_mirror():
    """Garment key mirror_mesh (opt-in): a .R piece drafted as the mirror of its .L piece is meshed as the mirror of
    its mesh (the interior lattice anchored on x = 0). Off (the default), each piece's lattice starts at its own corner:
    Garrett's fronts came out 538 / 540 vertices and the right front hung 4-5 cm further open in every sim (cloth12)."""
    import numpy as np
    from scipy.spatial import cKDTree
    from hifipushie import pattern
    P = np.array([[0.02, 0], [0.23, 0], [0.25, 0.3], [0.12, 0.42], [0.03, 0.35]])
    L = {"P": P, "names": {"a": 0, "b": 1, "c": 2, "d": 3, "e": 4}, "marks": {}, "lines": {}}
    B = {"pieces": {"f.L": L, "f.R": pattern.mirror_x(L)}, "seams": [["f.L:a>b", "f.R:a>b"], ["f.L:c>d", "f.R:c>d"]],
         "stitches": []}
    res = {}
    for mm in (False, True):
        M = cloth.mesh(dict(B, mirror_mesh=mm), 0.02)
        pc, uv = np.asarray(M["piece"]), np.asarray(M["uv"])
        a, b = uv[pc == 0], uv[pc == 1]
        res[mm] = (len(a), len(b), float(cKDTree(a * [-1, 1]).query(b)[0].max()))
    assert res[True][0] == res[True][1] and res[True][2] < 1e-9, res
    assert res[False][2] > 1e-3, res  # (off: the old meshes, every cached sim's key unchanged)


def test_woven_surface_crush_moves_and_sub_texel_twill_is_left_out():
    """detail "surface": "twill": the crush relief scales with "crush" (0 = flat), is deterministic, and a twill whose
    pitch is under 2 texels adds nothing (it would alias); at 4+ texels the ribs are drawn."""
    T, mpt = 256, 0.00076
    f = lambda **w: cloth.woven_surface(None, None, T * mpt, T, mpt, {"surface": "twill", "woven": w})
    assert np.abs(f(crush=0.0)).max() == 0.0  # 0.8 mm pitch at 0.76 mm texels: no ribs
    a, b = f(crush=0.0002), f(crush=0.0004)
    assert np.allclose(a, f(crush=0.0002)) and 1.9 < b.std() / a.std() < 2.1, (a.std(), b.std())
    assert np.abs(f(crush=0.0, pitch=0.004)).max() > 1e-5  # resolvable: drawn


def test_cleanup_key_merges_over_the_default():
    """A garment's "cleanup" merges over the build's default (a coat-only {"press": ...} keeps the construct's
    smoothing; it used to replace it), false turns smoothing off, absent keeps the default."""
    d = {"smooth": 3, "keep": 0.002}
    assert cloth.cleanup_opts(None, d) == d
    assert cloth.cleanup_opts({"press": {"reach": 0.03}}, d) == {"smooth": 3, "keep": 0.002, "press": {"reach": 0.03}}
    assert cloth.cleanup_opts({"smooth": 5}, d) == {"smooth": 5, "keep": 0.002}
    assert cloth.cleanup_opts(False, d) == {"smooth": 0}
    assert cloth.cleanup_opts({"press": False}, {})["press"] is False


def test_push_under_clears_covered_crossings():
    """push_under: an under sheet's covered bump through the outer sheet is put under it; uncovered vertices stay."""
    n = 21
    xs = np.linspace(-0.1, 0.1, n)
    X, Z = np.meshgrid(xs, xs)
    F = []
    for i in range(n - 1):
        for j in range(n - 1):
            a = i * n + j
            F += [[a, a + 1, a + n + 1], [a, a + n + 1, a + n]]
    F = np.array(F)
    out_V = np.c_[X.ravel() + 0.0037, np.full(n * n, -0.010), Z.ravel() + 0.0041]  # the outer sheet, 1 cm in front (-Y)
    # of the under one (offset: no crossing on a shared edge)
    U = np.c_[X.ravel(), np.zeros(n * n), Z.ravel()]
    bump = np.hypot(X, Z).ravel() < 0.03
    U[bump, 1] -= 0.016 * (1 - np.hypot(X, Z).ravel()[bump] / 0.03)  # pokes out through the outer sheet
    M = {"F": F, "piece": np.zeros(n * n, np.int64), "names": ["p"], "sew": np.zeros((0, 2), np.int64)}
    outer = {"V": out_V, "mesh": {"F": F, "piece": np.zeros(n * n, np.int64), "names": ["p"], "sew": np.zeros((0, 2), np.int64)},
             "body": {"V": np.array([[0.0, 0.3, 0.0]]), "F": np.zeros((0, 3), np.int64)}}
    cross = lambda V: int(cloth._layer_crossing_verts(V, F, out_V, F).sum())
    assert cross(U) > 0
    V2 = cloth.push_under(U, M, outer, np.ones(n * n, bool))
    assert cross(V2) == 0, cross(V2)
    assert np.allclose(V2[~bump], U[~bump], atol=1e-3)
    assert np.allclose(cloth.push_under(U, M, outer, np.zeros(n * n, bool)), U)  # nothing covered: untouched


if __name__ == "__main__":
    for k, fn in list(globals().items()):
        if k.startswith("test_"):
            fn()
            print("ok", k)
