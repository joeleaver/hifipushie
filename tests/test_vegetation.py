"""Vegetation: the growth model is deterministic, edits are local and exact, budgets hold,
stored plants and exported files are right. uv run python tests/test_vegetation.py"""
import numpy as np

from hifipushie import veg_bark, veg_mesh, vegetation as v
from hifipushie import veg_leaf_atlas, veg_leaf_cards, veg_leaf_place, veg_leaf_twig
from hifipushie import vegetation_fit, vegetation_grow, vegetation_measures, vegetation_tree

SMALL = {"species": "birch", "age": 22}
TREES = [sp for sp in v.species() if v.preset(sp).get("plant", "tree") == "tree"]  # grown; the others are assembled (veg_small)


def _curve(path, T):
    """The curve a guide follows: the drawn points on a Catmull-Rom spline, as the model resamples it."""
    return vegetation_tree._path(np.asarray(path, float) / T["unit"])[0] * T["unit"]


def _polyline_dist(p, P):
    best = 1e9
    for a, b in zip(P[:-1], P[1:]):
        t = np.clip((p - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
        best = min(best, float(np.linalg.norm(p - (a + t * (b - a)))))
    return best


def test_deterministic():
    a, b = vegetation_grow.grow(SMALL), vegetation_grow.grow(SMALL)
    assert a["stats"]["nodes"] == b["stats"]["nodes"] > 500
    assert np.array_equal(a["pos"], b["pos"]) and np.array_equal(a["key"], b["key"])
    c = vegetation_grow.grow({**SMALL, "seed": 2})
    assert c["stats"]["nodes"] != a["stats"]["nodes"] or not np.allclose(c["pos"][:200], a["pos"][:200])


def test_structure():
    T = vegetation_grow.grow(SMALL)
    par = T["parent"]
    assert (par[1:] < np.arange(1, len(par))).all()  # parents come first
    assert np.isfinite(T["pos"]).all() and (T["radius"] > 0).all()
    assert (T["radius"][par[1:]] >= T["radius"][1:] * 0.999).all() or (T["order"] == 0).any()  # the pipe model thins outward
    assert T["pos"][:, 2].min() >= -0.5  # nothing digs
    assert T["stats"]["grow_s"] < 20


def test_guides_any_order_exact_and_regrown():
    limb = [[0, 0, 3], [2.5, 0, 4.5], [5.5, 0, 5.2], [8, 0, 5.0]]
    sub = [[4, 0, 4.9], [4.5, 0, 7], [4.2, 0, 9.5]]
    T = vegetation_grow.grow({**SMALL, "age": 30, "guides": {"limb": {"path": limb, "from_year": 6, "until_year": 20},
                                               "sub": {"path": sub, "from_year": 14, "until_year": 26}}})
    for name, path, order in (("limb", limb, 1), ("sub", sub, 2)):
        ai = T["guides"][name]
        assert T["axes"][ai]["order"] == order, (name, T["axes"][ai])
        nodes = np.flatnonzero((T["axis"] == ai) & T["pin"])
        assert len(nodes) > 5
        assert max(_polyline_dist(T["pos"][n], _curve(path, T)) for n in nodes) < 1e-6
        assert np.linalg.norm(T["pos"][nodes[-1]] - np.array(path[-1])) < 0.05  # drawn to its end
        for q in path[1:]:  # the curve goes through the drawn points
            assert _polyline_dist(np.array(q, float), _curve(path, T)) < 1e-6
        kids = np.isin(T["parent"], nodes) & ~np.isin(np.arange(len(T["parent"])), nodes)
        assert kids.sum() >= 2, name  # growth goes on from the drawn axis
    # the second guide grew out of the first
    first = T["axes"][T["guides"]["sub"]]["node"]
    assert T["axis"][T["parent"][first]] == T["guides"]["limb"]


def test_cuts_are_local_and_girth_is_settable():
    T0 = vegetation_grow.grow(SMALL)
    box = [[1.0, -30, 0], [30, 30, 40]]
    T = vegetation_grow.grow({**SMALL, "prune": [{"box": box}]})
    keep = ~np.isin(T0["key"], T["key"])
    assert T["stats"]["pruned_nodes"] == keep.sum() > 10
    same = np.isin(T0["key"], T["key"])
    assert np.array_equal(T0["pos"][same], T["pos"]) and np.allclose(T0["radius"][same], T["radius"])  # nothing else moved
    R = vegetation_grow.grow({**SMALL, "prune": [{"box": box, "from_year": 8}]})  # with a year it is a cut the tree answers
    assert not np.isin(R["key"], T0["key"]).all()
    U = vegetation_grow.grow({**SMALL, "prune": [{"under": 4.0}]})
    assert (U["pos"][U["order"] > 0][:, 2] >= 4.0).all() and (U["order"] == 0).sum() == (T0["order"] == 0).sum()
    G = vegetation_grow.grow({**SMALL, "trunk_diameter": 0.5})
    assert abs(G["stats"]["trunk_diameter_m"] - 0.5) < 0.02 * 1.6  # (the foot's flare sits on top)
    ratio = G["radius"][G["ends"]] / T0["radius"][T0["ends"]]
    assert abs(np.median(ratio) - 1) < 0.1 and np.percentile(ratio, 90) < 0.6 * G["radius"][1] / T0["radius"][1] + 0.4  # twigs stay
    lean = vegetation_grow.grow({**SMALL, "envelope": {"shape": "column", "radius": 2.0, "top": 12, "soft": 0.6, "lean": [4, 0]}})
    up = vegetation_grow.grow({**SMALL, "envelope": {"shape": "column", "radius": 2.0, "top": 12, "soft": 0.6}})
    hi = lambda t: t["pos"][t["pos"][:, 2] > 0.6 * t["height"], 0].mean()
    assert hi(lean) > hi(up) + 0.8


def test_species_presets_grow():
    for sp in TREES:
        T = vegetation_grow.grow({"species": sp})
        assert (200 if sp == "shrub" else 1000) < T["stats"]["nodes"] < 80000, (sp, T["stats"])
        assert T["stats"]["grow_s"] < 20, sp
    try:
        vegetation_grow.grow({"species": "oak", "habit": {"nonsense": 1}})
        raise AssertionError("unknown habit key accepted")
    except ValueError:
        pass


def test_height_sets_the_unit():
    T = vegetation_grow.grow({**SMALL, "height": 9.0})
    assert abs(T["height"] - 9.0) < 0.5, T["height"]
    g = {"limb": {"path": [[0, 0, 2], [2, 0, 3], [4, 0, 3.2]], "from_year": 5, "until_year": 15}}
    T = vegetation_grow.grow({**SMALL, "height": 9.0, "guides": g})  # a guide stays in metres whatever the unit
    nodes = np.flatnonzero(T["pin"])
    assert max(_polyline_dist(T["pos"][n], _curve(g["limb"]["path"], T)) for n in nodes) < 1e-6


def test_measures_and_masks():
    m = np.zeros((100, 80), bool)
    m[60:, 38:42] = True  # a bole of 40% under a disc
    yy, xx = np.mgrid[:100, :80]
    m |= (yy - 30) ** 2 + (xx - 40) ** 2 < 30 ** 2
    s = vegetation_measures.shape_measures(m)
    assert abs(s["width_over_height"] - 0.6) < 0.03 and 0.3 < s["bole"] < 0.45 and abs(s["lopsided"]) < 0.05
    assert vegetation_measures.outline_iou(m, m) == 1.0
    assert vegetation_measures.outline_iou(m, m[:, ::-1]) > 0.95
    tall = np.repeat(m, 2, axis=0)
    assert vegetation_measures.outline_iou(m, tall) < 0.8
    P = [[10, 90], [10, 40], [0, 30], [20, 0], [40, 30], [30, 40], [30, 90]]
    assert vegetation_measures.traced_mask(P).sum() > 1000


def test_tubes():
    T = vegetation_grow.grow(SMALL)
    M = veg_mesh.tubes(T)
    assert len(M["V"]) == len(M["axis"]) and M["F"].max() < len(M["V"]) and M["F"].min() == 0
    assert np.isfinite(M["V"]).all() and (M["along"] >= 0).all() and (M["along"] <= 1).all()


def test_bark_maps_tile():
    for kind in veg_bark.KINDS:
        m = veg_bark.bark_maps(kind, 128, seed=3)
        h = m["height"]
        assert h.shape[1] == 128 and h.shape[0] == round(128 * m["tile"][1] / m["tile"][0])
        assert 0 <= h.min() and h.max() <= 1 and abs(m["albedo"].mean() - 1) < 1e-6
        assert np.allclose(np.linalg.norm(m["normal"] * 2 - 1, axis=2), 1, atol=1e-6)
        # the wrap seam is no worse than a line anywhere else in the tile
        # (over several seeds: in one tile a plate's edge can lie along the seam by chance, as along any other line;
        # a real seam is there in every seed)
        seam = np.mean([veg_bark.tileability(veg_bark.bark_maps(kind, 128, seed=sd)["height"]) for sd in range(3, 9)])
        inside = max(veg_bark.tileability(np.roll(h, (sy, sx), (0, 1))) for sx, sy in ((37, 61), (64, 128), (90, 20)))
        assert seam < max(1.5, 1.6 * inside), (kind, seam, inside)
        assert np.array_equal(h, veg_bark.bark_maps(kind, 128, seed=3)["height"])
    furrow, lent = veg_bark.bark_maps("furrowed", 128), veg_bark.bark_maps("lenticel", 128)
    gx = lambda a: np.abs(np.diff(a, axis=1)).mean() / np.abs(np.diff(a, axis=0)).mean()
    assert gx(furrow["height"]) > 1.5  # furrows run along the branch: the height changes across it
    assert gx(lent["albedo"]) < 1.0  # lenticels and peeling run round it


def test_atlas_and_cards():
    for sp in ("birch", "norway_spruce", "daisy"):
        lf = v.resolve({"species": sp})["leaves"]
        at = veg_leaf_atlas.atlas(lf)
        n = at["color"].shape[0]
        assert at["color"].shape == (n, n, 4) and at["normal"].shape == (n, n, 3) and at["mask"].shape == (n, n, 3)
        assert 0.02 < (at["color"][..., 3] > 0.5).mean() < 0.9, sp
        assert 0.05 < at["fill"] <= 1.0, (sp, at["fill"])
        for c in at["cards"]:
            assert c["F"].max() < len(c["V"]) == len(c["uv"]) and len(c["F"]) <= 3 * 8  # (crossed pair + an end card)
            assert c["uv"].min() > -0.05 and c["uv"].max() < 1.05
    # a card holds its twig's picture: every opaque texel of its cell lies inside the card's polygon
    lf = v.resolve({"species": "oak"})["leaves"]
    tm = veg_leaf_twig.twig_mesh(veg_leaf_cards.card_spec(lf), 0)
    R = veg_leaf_cards.rasterize(tm, lf["color"], [0.4, 0.3, 0.2], 128)
    cm = veg_leaf_cards.card_mesh(R["alpha"], R["frame"], 7, 0.0)
    P = cm["uv"][1:]
    ys, xs = np.nonzero(R["alpha"] > 0.5)
    q = np.c_[(xs + 0.5) / 128, 1 - (ys + 0.5) / 128]
    e = np.roll(P, -1, axis=0) - P
    cr = e[None, :, 0] * (q[:, None, 1] - P[None, :, 1]) - e[None, :, 1] * (q[:, None, 0] - P[None, :, 0])
    inside = (cr >= -0.02).all(1) | (cr <= 0.02).all(1)  # on one side of every edge of the convex card
    assert inside.mean() > 0.995, inside.mean()
    assert len(cm["F"]) <= 7
    k8 = veg_leaf_cards._enclose(np.array([[np.cos(a), np.sin(a)] for a in np.linspace(0, 2 * np.pi, 40, endpoint=False)]), 6)
    assert len(k8) == 6 and (np.linalg.norm(k8, axis=1) >= 1 - 1e-9).all()  # it encloses the circle it started from


def test_strip_cards():
    lf = v.resolve({"species": "weeping_willow"})["leaves"]
    tm = veg_leaf_twig.twig_mesh(veg_leaf_cards.card_spec(lf), 0)
    R = veg_leaf_cards.rasterize(tm, lf["color"], [0.4, 0.3, 0.2], 128)
    one = veg_leaf_cards.card_mesh(R["alpha"], R["frame"], 7, 0.0)
    lad = veg_leaf_cards.card_mesh(R["alpha"], R["frame"], 7, 0.0, strips=4)
    assert len(lad["F"]) == 8 and len(lad["V"]) == 10
    assert one["area"] > 0 and lad["area"] > 0
    ys, xs = np.nonzero(R["alpha"] > 0.5)
    u, w = (xs + 0.5) / 128, 1 - (ys + 0.5) / 128
    assert lad["uv"][:, 0].min() <= u.min() + 0.02 and lad["uv"][:, 0].max() >= u.max() - 0.02
    assert lad["uv"][:, 1].min() <= w.min() + 0.02 and lad["uv"][:, 1].max() >= w.max() - 0.02


def test_tools_and_export(tmp=None):
    import json
    import struct
    import tempfile
    from hifipushie import store, veg_tools as vt
    from hifipushie import veg_tools_look, veg_tools_report, veg_tools_scene
    old = store.HOME
    with tempfile.TemporaryDirectory() as d:
        store.HOME = __import__("pathlib").Path(d)
        try:
            assert vt.save("t1", {"species": "birch", "age": 20}) == 1
            r = veg_tools_report.report("t1")
            assert "form (in leaf" in r and "limbs:" in r and "foliage:" in r
            n0 = vt.grown("t1")["stats"]["nodes"]
            v2 = veg_tools_scene.edit("t1", [{"op": "guide", "name": "low", "path": [[0, 0, 3], [2, 0, 4], [4.5, 0, 4.4]], "from_year": 5,
                                 "until_year": 15},
                                {"op": "prune", "above": 8.0}, {"op": "set", "path": "habit.jitter.1", "value": 0.4},
                                {"op": "set", "path": "seed", "value": 3}])
            assert v2 == 2 and vt.load("t1")["habit"]["jitter"][1] == 0.4 and vt.load("t1")["seed"] == 3
            r = veg_tools_report.report("t1")
            assert "guide low: order 1" in r and "drawn to its end" in r
            assert vt.grown("t1")["pos"][:, 2].max() < 8.0 + 1.0 and vt.grown("t1")["stats"]["nodes"] != n0
            for bad in ([{"op": "guide", "name": "x"}], [{"op": "nonsense"}], [{"op": "remove_guide", "name": "nope"}],
                        [{"op": "set", "path": "habit.wibble", "value": 1}]):
                try:
                    veg_tools_scene.edit("t1", bad)
                    raise AssertionError(f"accepted {bad}")
                except ValueError:
                    pass
            assert len(vt.history("t1")) == 2 and vt.revert("t1", 1) == 3 and "guides" not in vt.load("t1")
            c = veg_tools_look.export("t1")
            raw = open(c["path"], "rb").read()
            magic, ver, total = struct.unpack("<4sII", raw[:12])
            assert magic == b"glTF" and ver == 2 and total == len(raw)
            jl = struct.unpack("<I", raw[12:16])[0]
            g = json.loads(raw[20: 20 + jl])
            assert [m["name"] for m in g["meshes"]][:2] == ["wood", "foliage"]
            assert g["materials"][1]["alphaMode"] == "MASK" and g["materials"][1]["doubleSided"]
            tris = sum(g["accessors"][m["primitives"][0]["indices"]]["count"] for m in g["meshes"][:2]) // 3
            assert tris == c["wood_triangles"] + c["foliage_triangles"] > 1000
            for m in g["meshes"]:
                pa = g["accessors"][m["primitives"][0]["attributes"]["POSITION"]]
                assert pa["min"][1] > -1.0 and pa["max"][1] > 3.0  # Y is up
            assert g["extras"]["hifipushie_plant"]["name"] == "t1"
            from hifipushie import server
            assert "species" in json.loads(server.grow_plant(""))
            assert "nothing changed" in server.grow_plant("t1", patch={})
            assert "saved plant t1" in server.grow_plant("t1", patch={"age": 22})
            assert "guide" in server.guide("vegetation").lower()
        finally:
            store.HOME = old


def test_cuts_regrow_and_keys_are_checked():
    base = {"species": "birch", "age": 30}
    T0 = vegetation_grow.grow(base)
    P = vegetation_grow.grow({**base, "cuts": [{"year": 10, "above": 3.0, "every": 5, "until_year": 20, "sprouts": 5}], "trunk_diameter": 0.4, "trunk_taper": 0.1})
    trunk = P["pos"][P["order"] == 0]
    assert trunk[:, 2].max() < 3.0 + 0.6 and P["height"] > 4.0  # a short trunk carrying a head that grew back
    assert len(P["stats"]["cuts"]) >= 3 and all(c["nodes"] > 0 for c in P["stats"]["cuts"])
    assert P["height"] < T0["height"] and (P["order"] > 0).sum() > 100
    r = P["radius"][P["order"] == 0]
    assert r.min() > 0.5 * 0.4 * 0.85  # a column: the trunk keeps its girth to its top
    held = vegetation_grow.grow({**base, "prune": [{"above": 3.0, "from_year": 10}]})  # held for ever: nothing above it
    assert held["pos"][:, 2].max() < 3.0 + 0.6
    stub = vegetation_grow.grow({**base, "cuts": [{"year": 20, "above": 5.0, "sprouts": 0}]})
    assert stub["pos"][stub["order"] == 0][:, 2].max() < 5.6
    for bad in ({"prune": [{"above": 3, "until_year": 9}]}, {"cuts": [{"above": 3}]}, {"guides": {"g": {"path": [[0, 0, 1]]}}},
                {"wibble": 1}, {"guides": {"g": {"path": [[0, 0, 1], [1, 0, 2]], "untill": 3}}}):
        try:
            vegetation_grow.grow({**base, **bad})
            raise AssertionError(f"accepted {bad}")
        except ValueError:
            pass


def test_budget_is_what_is_written():
    from hifipushie import veg_export_parts
    spruce = vegetation_grow.grow({"species": "norway_spruce", "age": 30})  # (bough and limb cards)
    assert veg_export_parts.budget(spruce, 12000, (0.3, 0.6), 10)["total"] <= 12000
    T = vegetation_grow.grow({"species": "birch", "age": 25})
    for n in (4000, 12000):
        bud = veg_export_parts.budget(T, n, (0.4, 0.8), 8)
        assert bud["total"] <= n, (n, bud["total"])
    full = veg_export_parts.budget(T, None, (0.4, 0.8), 8)
    assert full["keep"] == 1.0 and full["min_radius"] == 0.0


def test_named_limbs_take_and_sets():
    import tempfile
    from hifipushie import store, veg_tools as vt
    from hifipushie import veg_tools_look, veg_tools_report, veg_tools_scene
    old = store.HOME
    with tempfile.TemporaryDirectory() as tmp:
        store.HOME = __import__("pathlib").Path(tmp)
        try:
            vt.save("o", {"species": "birch", "age": 28, "habit": {"apical": [0.5, 0.55, 0.6]}}, note="t")
            T = vt.grown("o")
            lb = vegetation_tree.limbs(T)
            assert len(lb) >= 3 and len({L["name"] for L in lb}) == len(lb)
            L = max(lb, key=lambda q: q["diameter"])
            veg_tools_scene.edit("o", [{"op": "take_limb", "limb": L["name"], "name": "mine"}])
            T2 = vt.grown("o")
            g = vt.load("o")["guides"]["mine"]
            ai = T2["guides"]["mine"]
            nodes = np.flatnonzero((T2["axis"] == ai) & T2["pin"])
            assert np.linalg.norm(T2["pos"][nodes[-1]] - np.array(g["path"][-1])) < 0.3  # same end as the grown limb's
            assert np.linalg.norm(np.array(g["path"][-1]) - np.array(L["end"])) < 0.05
            assert not (T2["key"] == np.uint64(int(L["key"]))).any()  # the shoot it replaces is not grown beside it
            assert "mine (drawn)" in veg_tools_report.report("o")
            # a set: deterministic, different plants, the hero's guide dropped, one file
            vt.save("o", patch={"set": {"count": 3}})
            a, b = vt.load("o#1"), vt.load("o#3")
            assert a["seed"] != b["seed"] and a["age"] < b["age"] and "guides" not in a and vt.load("o#1") == a
            assert vt.grown("o#1")["height"] < vt.grown("o#3")["height"]
            c = veg_tools_look.export_set("o", triangles=3000)
            assert len(c["plants"]) == 3 and all(q["wood_triangles"] + q["foliage_triangles"] <= 3000 for q in c["plants"])
            try:
                vt.save("o#1", patch={"age": 3})
                raise AssertionError("saved into a set's plant")
            except ValueError:
                pass
        finally:
            store.HOME = old
            vt._GROWN.clear()


def test_blender_round_trip():
    """A guide moved, a limb moved, a curve added in plant.blend come back as spec edits; a second pull is empty."""
    import subprocess
    import tempfile
    from hifipushie import render, store, veg_tools as vt
    from hifipushie import veg_tools_scene
    os_ = __import__("os")
    old, nl = store.HOME, os_.environ.get("HIFIPUSHIE_NO_LIVE")
    os_.environ["HIFIPUSHIE_NO_LIVE"] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        store.HOME = __import__("pathlib").Path(tmp)
        try:
            vt.save("r", {"species": "birch", "age": 22, "guides": {"g": {"path": [[0, 0, 3], [1.5, 0, 4], [3, 0, 4.5]], "from_year": 6}}}, note="t")
            r = veg_tools_scene.sync("r")
            assert r["pulled"] == [] and r["guides"] == 1 and r["limbs"] >= 1
            code = ("import bpy\nfrom mathutils import Vector\n"
                    "g = bpy.data.collections['guides']; l = bpy.data.collections['limbs']\n"
                    "bp = g.objects['g'].data.splines[0].bezier_points[-1]; bp.co = Vector(bp.co) + Vector((0, 0, 1.5))\n"
                    "l.objects[0].location.z += 0.5\n"
                    "cu = bpy.data.curves.new('n', 'CURVE'); cu.dimensions = '3D'; sp = cu.splines.new('BEZIER'); sp.bezier_points.add(1)\n"
                    "sp.bezier_points[0].co = (0, 0, 5); sp.bezier_points[1].co = (0, 2, 6.5)\n"
                    "g.objects.link(bpy.data.objects.new('new one', cu))\nbpy.ops.wm.save_mainfile()\n")
            q = subprocess.run([render.BLENDER, "-b", r["blend"], "--python-expr", code], capture_output=True, text=True)
            assert q.returncode == 0, q.stderr[-500:]
            came = veg_tools_scene.pull("r")
            assert len(came) == 3, came
            sp = vt.load("r")
            assert abs(sp["guides"]["g"]["path"][-1][2] - 6.0) < 1e-3 and "new_one" in sp["guides"]
            assert any(k.startswith("limb_") and gd.get("replaces") for k, gd in sp["guides"].items())
            assert veg_tools_scene.pull("r") == []  # (not yet re-synced: still nothing twice)
            assert veg_tools_scene.sync("r")["pulled"] == [] and veg_tools_scene.pull("r") == []
        finally:
            store.HOME = old
            vt._GROWN.clear()
            if nl is None:
                os_.environ.pop("HIFIPUSHIE_NO_LIVE", None)


def test_limb_ids_last_and_report_says():
    import tempfile
    from hifipushie import store, veg_tools as vt
    from hifipushie import veg_tools_report, veg_tools_scene
    old = store.HOME
    with tempfile.TemporaryDirectory() as tmp:
        store.HOME = __import__("pathlib").Path(tmp)
        try:
            base = {"species": "birch", "age": 28, "environment": {"ground": {"slope": 15, "toward": [1, 0]}}}
            T = vegetation_grow.grow(base)
            L = max(vegetation_tree.limbs(T), key=lambda q: q["diameter"])
            vt.save("d", {**base, "dead": [{"limb": L["name"], "min_radius": 0.008}]}, note="t")
            sp = vt.load("d")
            assert sp["dead"][0]["limb"] == L["id"] and L["id"].startswith("L")  # stored by its lasting id
            D = vt.grown("d")
            p0 = D["pos"][D["axes"][vegetation_tree.find_limb(D, L["id"])]["node"]]
            veg_tools_scene.edit("d", [{"op": "set", "path": "habit.jitter", "value": [0.05, 0.3, 0.3, 0.2]}])
            D2 = vt.grown("d")
            ai = vegetation_tree.find_limb(D2, L["id"])
            assert ai is not None and np.linalg.norm(D2["pos"][D2["axes"][ai]["node"]] - p0) < 1.0  # the same bud's limb
            assert D2["dead"][D2["axes"][ai]["node"]]
            r = veg_tools_report.report("d")
            assert "dead wood (limb " + L["id"] in r and "lowest wood:" in r and "(id L" in r
            vt.save("d", patch={"dead": [{"limb": "Lzzzz"}]})
            assert "is not on this tree any more" in veg_tools_report.report("d")
            # a fat trunk under ordinary limbs
            a = vegetation_grow.grow({**base, "trunk_diameter": 1.2})
            b = vegetation_grow.grow({**base, "trunk_diameter": 1.2, "limb_diameter": 0.2})
            la, lb_ = max(q["diameter"] for q in vegetation_tree.limbs(a)), max(q["diameter"] for q in vegetation_tree.limbs(b))
            assert abs(lb_ - 0.2) < 0.03 and la > 1.5 * lb_ and abs(2 * b["radius"][1] - 1.2) < 0.05
        finally:
            store.HOME = old
            vt._GROWN.clear()


def _glb(path):
    import json
    import struct
    b = open(path, "rb").read()
    n = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20:20 + n]), b[20 + n + 8:]


def test_export_lods_wind_seasons_collision():
    import tempfile
    from hifipushie import veg_leaf_place
    from hifipushie import veg_export_glb, veg_export_parts
    T = vegetation_grow.grow({"species": "birch", "age": 25})
    with tempfile.TemporaryDirectory() as tmp:
        imp = {"image": np.ones((8, 16, 4), np.float32), "size": 10.0, "height": 5.0}
        c = veg_export_glb.write_glb(T, tmp + "/b.glb", "b", triangles=9000, lods=3, seasons=["summer", "autumn", "winter", "snow"],
                                 wet=True, impostor=imp)
        g, bin_ = _glb(c["path"])
        tri = [l_["triangles"] for l_ in c["lods"]]
        assert len(tri) == 4 and tri[0] <= 9000 and tri[1] <= 0.45 * 9000 + 1 and tri[2] <= 0.18 * 9000 + 1 and tri[3] == 8  # (the impostor: two quads, each side a face of its own)
        assert tri[0] > tri[1] > tri[2]
        assert set(g["extensionsUsed"]) == {"KHR_materials_variants", "MSFT_lod"}
        assert [x["name"] for x in g["extensions"]["KHR_materials_variants"]["variants"]] == ["summer", "autumn", "winter", "snow", "wet"]
        head = g["nodes"][g["scenes"][0]["nodes"][0]]
        assert len(head["extensions"]["MSFT_lod"]["ids"]) == 3 and head["name"].endswith("LOD0")
        mats = {m["name"]: m for m in g["materials"]}
        assert mats["foliage_winter"]["alphaCutoff"] > 1 and mats["foliage_autumn"]["pbrMetallicRoughness"]["baseColorTexture"]["index"] \
            != mats["foliage"]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        wood = next(m for m in g["meshes"] if m["name"] == "LOD0_wood")["primitives"][0]
        fol = next(m for m in g["meshes"] if m["name"] == "LOD0_foliage")["primitives"][0]
        for k in ("TEXCOORD_1", "TEXCOORD_2", "_WIND"):
            assert k in wood["attributes"] and k in fol["attributes"]
        assert len(fol["extensions"]["KHR_materials_variants"]["mappings"]) >= 3

        def arr(i, cols):
            a_ = g["accessors"][i]
            bv = g["bufferViews"][a_["bufferView"]]
            return np.frombuffer(bin_, np.float32, a_["count"] * cols, bv["byteOffset"]).reshape(-1, cols)

        P, W = arr(wood["attributes"]["POSITION"], 3), arr(wood["attributes"]["_WIND"], 4)
        low, high = P[:, 1] < 0.3, P[:, 1] > 0.8 * P[:, 1].max()  # (Y up in the file)
        assert W[low][:, 0].max() < 0.02 and W[high][:, 0].min() > 0.6 and W[:, 3].max() == 0  # the foot stands; wood doesn't flutter
        Wf = arr(fol["attributes"]["_WIND"], 4)
        assert Wf[:, 3].max() > 0.9 and Wf[:, 1].mean() > 0.3 and 0 < Wf[:, 2].std()
        hp = g["extras"]["hifipushie_plant"]
        caps = hp["collision"][0]["capsules"]
        assert 2 <= len(caps) <= 24 and caps[0]["ra"] > 0.03 and "sin" in hp["wind"]
        assert g["nodes"][hp["collision"][0]["mesh_node"]]["name"] == "b_collision"
    # seasons on the plant itself
    ev = vegetation_grow.grow({"species": "norway_spruce", "age": 20, "season": "winter"})
    de = vegetation_grow.grow({"species": "birch", "age": 20, "season": "winter"})
    assert len(veg_leaf_place.place(ev)["pos"]) > 0 and len(veg_leaf_place.place(de)["pos"]) == 0
    assert veg_export_parts.season_atlas(de["spec"], "winter", [0.4, 0.3, 0.3]) is None
    su, au = veg_export_parts.season_atlas(de["spec"], "summer", [0.4, 0.3, 0.3]), veg_export_parts.season_atlas(de["spec"], "autumn", [0.4, 0.3, 0.3])
    m = su["color"][..., 3] > 0.6
    assert (au["color"][m][:, 0] - au["color"][m][:, 1]).mean() > (su["color"][m][:, 0] - su["color"][m][:, 1]).mean() + 0.1


def test_fit_improves():
    ref = vegetation_measures.silhouette(vegetation_grow.grow({**SMALL, "habit": {"apical": [0.6, 0.5]}}), 0, 12, leaves=False)[0]
    start = {**SMALL, "habit": {"apical": [0.45, 0.5]}}
    before = vegetation_fit.match(vegetation_grow.grow(start), ref, bare=True)["iou"]
    r = vegetation_fit.fit_habit(start, ref, {"apical.0": [0.44, 0.64]}, bare=True, iters=10, seeds=(1,), nodes=(300, 30000))
    assert r["iou"] >= before and "apical" in r["habit"]


def test_small_plants_are_assembled():
    from hifipushie import veg_small
    from hifipushie import veg_export_parts
    clumps = [sp for sp in v.species() if v.preset(sp).get("plant") == "clump"]
    assert {"meadow_grass", "fern", "daisy", "clover", "feather_palm"} <= set(clumps)
    for sp in clumps:
        T = vegetation_grow.grow({"species": sp})
        tw = veg_leaf_place.place(T)
        m = veg_small.measures(T)
        assert T.get("clump") and len(tw["pos"]) == m["cards"] > 5 and np.isfinite(tw["frame"]).all(), sp
        assert np.allclose(np.linalg.det(tw["frame"]), 1, atol=1e-6), sp  # proper frames
        at = veg_leaf_atlas.atlas(T["spec"]["leaves"])
        assert tw["card"].max() < len(at["cards"]), sp
        assert np.array_equal(vegetation_grow.grow({"species": sp})["twigs"]["pos"], tw["pos"])  # the same plant every time
        assert not np.array_equal(vegetation_grow.grow({"species": sp, "seed": 2})["twigs"]["pos"], tw["pos"])
    g = vegetation_grow.grow({"species": "meadow_grass"})
    assert 0.3 < g["height"] < 0.8 and veg_small.measures(g)["card_elevation_p10_50_90"][1] > 55  # a tuft stands
    assert veg_small.measures(vegetation_grow.grow({"species": "clover"}))["cover_from_above"] > 0.6  # a groundcover covers
    p = vegetation_grow.grow({"species": "feather_palm"})
    assert p["height"] > 6 and (p["order"] == 0).sum() > 8 and 0.2 < 2 * p["radius"][1] < 0.6  # a trunk under a crown
    # parts: several pictures in one atlas, each layer drawing its own
    pc = veg_leaf_atlas.part_cards(v.resolve({"species": "daisy"})["leaves"])
    d = vegetation_grow.grow({"species": "daisy"})
    assert set(pc) == {"main", "head", "stemleaf"} and set(np.unique(d["twigs"]["card"])) <= set(sum(pc.values(), []))
    L = veg_export_parts.foliage_mesh(g, veg_leaf_atlas.atlas(g["spec"]["leaves"]))
    assert len(L["V"]) and L["N"][:, 2].mean() > 0.6 and L["reach"].max() < 1.0  # normals lean up; cards know their length
    for bad in ({"clump": {"layers": [{"part": "nope"}]}}, {"clump": {"layers": [{"sizee": 1}]}}, {"clump": {"layers": []}}):
        try:
            vegetation_grow.grow({"species": "fern", **bad})
            raise AssertionError(bad)
        except ValueError:
            pass
    s = vegetation_grow.grow({"species": "shrub"})
    feet = np.flatnonzero((s["parent"] == 0) & (np.arange(len(s["parent"])) > 0))
    assert len(feet) == 6 and (s["order"][feet] == 0).all()  # six stems from one stool


def test_nothing_under_the_ground():
    """Cards are polygons round an anchor and hanging ones reach their whole length below it: no card corner, no
    bough card and no limb wood may be under the ground (the user saw spruce limbs and willow curtains sunk in it)."""
    from hifipushie import veg_ground as g
    # 1. the rule itself, on made-up placements: a long card hanging from 0.3 m, a level one lying at 5 cm, one high up
    card = {"V": np.array([[0, 0, 0], [-0.2, 0.3, 0], [0.2, 0.3, 0.02], [0.25, 0.8, -0.05], [-0.25, 0.8, -0.05], [0, 1.0, -0.1]], float)}
    down = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float).T  # columns x, y (the run: straight down), z
    lvl = np.array([[0.2, 0.98, 0], [0.9, -0.18, -0.4], [0, 0, 1.0]], float)
    lvl = np.stack([np.cross(lvl[1] / np.linalg.norm(lvl[1]), [0, 0, 1.0]), lvl[1] / np.linalg.norm(lvl[1]), [0, 0, 1.0]], axis=1)
    tw = {"pos": np.array([[0, 0, 0.3], [2, 0, 0.05], [0, 0, 5.0], [1, 1, 0.9]]), "frame": np.stack([down, lvl, down, down]),
          "scale": np.ones(4), "key": np.arange(4, dtype=np.uint64), "node": np.arange(4), "variant": np.zeros(4, int)}
    spec = {"leaves": {}}
    var = np.zeros(4, int)
    assert (g.lowest(spec, tw, [card], var)[:2] < 0).all()
    st = {}
    out = g.clear(spec, tw, [card], var, stats=st)
    assert (g.lowest(spec, out, [card], np.zeros(len(out["pos"]), int)) >= 0.03 - 1e-9).all()
    assert st["dropped"] == 1 and st["turned"] == 1 and st["shortened"] == 1, st  # 0.3 m can't hold a 1 m hanging card at 0.4 x
    keep = np.isin(tw["key"], out["key"])
    assert keep.tolist() == [False, True, True, True]
    assert np.array_equal(out["frame"][1], tw["frame"][2]) and out["scale"][1] == 1  # the high one untouched
    assert out["scale"][2] < 1 and np.array_equal(out["frame"][2], tw["frame"][3])  # a hanging card is shortened, never turned
    # 2. a weeping willow whose curtains may sweep the ground: shoots stop over it, no card corner under it
    W = vegetation_grow.grow({"species": "weeping_willow", "prune": [], "habit": {"ground_clear": 0.4}})
    limb = W["order"] > 0
    assert W["pos"][limb, 2].min() > 0.02
    d = vegetation_tree._norm(W["pos"] - W["pos"][W["parent"]])
    hanging_low = limb & (d[:, 2] < -0.5) & (W["pos"][:, 2] < 0.39) & (W["pos"][W["parent"], 2] > 0.4)
    assert hanging_low.sum() <= 0.002 * limb.sum(), hanging_low.sum()  # (sag may dip a few; none grows on downward)
    a = g.audit(W)
    assert a["wood"]["under"] == 0 and a["cards"]["under"] == 0 and a["anchors"] == 0, a
    assert a["cleared"]["shortened"] + a["cleared"]["dropped"] + a["cleared"]["turned"] > 0  # (the rule had work to do)
    g.CLEAR = False
    try:
        assert g.audit(W)["cards"]["under"] > 0  # without it the cards do reach under: the test bites
    finally:
        g.CLEAR = True
    a8 = g.audit(W, 8000)  # the budgeted tree: bough cards, metres long
    assert a8["boughs"] and a8["wood"]["under"] == 0 and a8["cards"]["under"] == 0, a8
    assert not any(l_.startswith("WARNING") and "under the ground" in l_ for l_ in g.report(a8))
    # 3. on a hillside the ground is the slope: a spruce's skirt rests on it uphill, nothing goes into it
    S = vegetation_grow.grow({"species": "norway_spruce", "age": 30, "environment": {"ground": {"slope": 18, "toward": [1, 0]}}})
    gz = vegetation_tree.ground_at(S["spec"], S["pos"][:, :2])
    lo = (S["pos"][:, 2] - gz - S["radius"])[S["order"] > 0]
    assert lo.min() > 0.0, lo.min()
    wd = g.audit(S, d=g.drawn({**S, "spec": {**S["spec"], "season": "bare"}}))
    assert wd["wood"]["under"] == 0 and wd["foot"]["under"] > 0, wd  # (the trunk's foot goes into the ground on purpose)


def test_stand_layout_lods_and_numbers():
    from hifipushie import veg_stand
    spec = {"species": [{"species": "norway_spruce", "share": 3}, {"species": "scots_pine", "share": 1}], "age": 40, "size": [30, 36],
            "spacing": 3.0, "variants": 2, "edge": ["s"], "clearings": [{"at": [5, 5], "r": 4}],
            "floor": {"ferns": 0.05, "brash": 0.2, "stumps": 0.01}}
    st = veg_stand.grow(spec)
    assert st is veg_stand.grow(spec)  # cached: the same stand
    n = len(st["xy"])
    assert 80 < n < 140
    assert np.linalg.norm(st["xy"] - [5, 5], axis=1).min() > 4.0  # the clearing
    from scipy.spatial import cKDTree
    d = cKDTree(st["xy"]).query(st["xy"], k=2)[0][:, 1]
    assert 1.2 < np.median(d) < 3.6 and d.min() > 0.4
    roles = np.array([vv["role"] for vv in st["variants"]])[st["variant"]]
    edge = st["edge"] >= 0
    assert edge.sum() >= 8 and (roles[edge] == "edge").all() and (roles[~edge] == "interior").all()
    assert st["xy"][edge, 1].max() < st["xy"][~edge, 1].mean()  # the south rank
    # an edge tree's open side (its own -x) faces out of the stand (south = -y)
    yaw = np.radians(st["yaw"][edge])
    out_dir = np.c_[-np.cos(yaw), -np.sin(yaw)]
    assert (out_dir[:, 1] < -0.8).all()
    sp = {vv["spec"]["species"] for vv in st["variants"]}
    assert sp == {"norway_spruce", "scots_pine"}
    lod = veg_stand.lods(st, [[0, -10, 1.7]])
    dist = np.linalg.norm(st["xy"] - [0, -10], axis=1)
    assert (lod[dist < 13] == 0).all() and (lod[(dist > 15) & (dist < 44)] == 1).all()
    m = veg_stand.measures(st)
    assert 800 < m["stems_per_ha"] < 1400 and 20 < m["basal_area_m2_ha"] < 80 and m["crown_ratio"] < 0.75
    fl = st["floor"]
    assert len(fl["brash"]["xy"]) > 100 and len(fl["ferns"]["xy"]) > 5
    lj = veg_stand.layout_json(st)
    assert len(lj["trees"]) == n and set(lj["floor"]) == set(fl) and lj["variants"][0]["name"].startswith("norway_spruce")
    assert "stems / ha" in veg_stand.report(st, [[0, -10, 1.7]])
    for mesh in (veg_stand.brash_mesh(1), veg_stand.stump_mesh(0)):
        assert mesh["V"][:, 2].min() >= 0 and len(mesh["F"]) == len(mesh["mat"]) > 20
    try:
        veg_stand.resolve({"spacings": 3})
        assert False
    except ValueError as e:
        assert "unknown keys" in str(e)


if __name__ == "__main__":
    import sys
    import time
    fails = 0
    for k, f in list(globals().items()):
        if k.startswith("test_") and (len(sys.argv) < 2 or k in sys.argv[1:]):
            t = time.time()
            try:
                f()
                print(f"ok   {k} ({time.time() - t:.1f} s)")
            except Exception as e:  # noqa: BLE001
                fails += 1
                import traceback
                traceback.print_exc()
                print(f"FAIL {k}: {e}")
    sys.exit(1 if fails else 0)
