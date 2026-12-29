"""Vegetation styles: the same grown plant dressed another way. uv run python tests/test_veg_style.py"""
import json
import struct
import tempfile
from pathlib import Path

import numpy as np

from hifipushie import veg_export, veg_style as vs
from hifipushie import veg_export_files, veg_export_glb, veg_export_parts
from hifipushie import veg_style_crown, veg_style_dress, veg_style_small, veg_style_wood
from hifipushie import vegetation_grow

BASE = {"species": "birch", "age": 22}


def _glb(path):
    raw = open(path, "rb").read()
    jl = struct.unpack("<I", raw[12:16])[0]
    G = json.loads(raw[20:20 + jl])
    binp = raw[20 + jl + 8:]

    def arr(i):
        a = G["accessors"][i]
        bv = G["bufferViews"][a["bufferView"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        dt = {5126: np.float32, 5125: np.uint32}[a["componentType"]]
        return np.frombuffer(binp, dt, a["count"] * n, bv.get("byteOffset", 0)).reshape(-1, n)
    return G, arr


def test_same_individual():
    """A style never touches the growth: the skeleton is the realistic tree's, node for node."""
    a, b = vegetation_grow.grow(BASE), vegetation_grow.grow({**BASE, "style": "blobby"})
    assert np.array_equal(a["pos"], b["pos"]) and np.array_equal(a["radius"], b["radius"]) and a["height"] == b["height"]
    assert vs.sheet(a["spec"]) is None and vs.sheet(b["spec"])["name"] == "blobby"
    assert vs.sheet({"style": "realistic"}) is None


def test_sheet_overrides_and_unknowns():
    st = vs.sheet({"style": {"sheet": "blobby", "crown": {"masses": 4}, "budget": 3000}})
    assert st["crown"]["masses"] == 4 and st["budget"] == 3000 and st["wood"]["radius"] == vs.describe("blobby")["wood"]["radius"]
    for bad in ({"style": "nosuch"}, {"style": {"sheet": "blobby", "krown": {}}}, {"style": {"sheet": "blobby", "crown": {"mases": 3}}}):
        try:
            vs.sheet(bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def test_deterministic():
    a = veg_style_dress.dress(vegetation_grow.grow({**BASE, "style": "blobby"}), vs.sheet({"style": "blobby"}))
    vs._FIT.clear()
    b = veg_style_dress.dress(vegetation_grow.grow({**BASE, "style": "blobby"}), vs.sheet({"style": "blobby"}))
    assert np.array_equal(a["crown"]["V"], b["crown"]["V"]) and np.array_equal(a["wood"]["V"], b["wood"]["V"])


def test_export_contract():
    """The styled GLB keeps the realistic one's contract: node / mesh / material names, LODs, wind channels, variants,
    collision; its foliage is untextured geometry with COLOR_0."""
    T = vegetation_grow.grow({**BASE, "style": "blobby"})
    R = vegetation_grow.grow(BASE)
    with tempfile.TemporaryDirectory() as tmp:
        seasons = ("summer", "spring", "autumn", "winter", "snow")
        c = veg_export_glb.write_glb(T, str(Path(tmp) / "b.glb"), "b", lods=3, seasons=seasons)
        veg_export_glb.write_glb(R, str(Path(tmp) / "r.glb"), "b", triangles=6000, lods=3, seasons=("summer", "autumn", "winter"))
        G, arr = _glb(c["path"])
        Gr, _ = _glb(str(Path(tmp) / "r.glb"))
        names = lambda g: sorted(n["name"] for n in g["nodes"])
        assert names(G) == names(Gr)
        assert [m["name"] for m in G["materials"]][:2] == ["bark", "foliage"] == [m["name"] for m in Gr["materials"]][:2]
        assert "textures" not in G and [x["name"] for x in G["extensions"]["KHR_materials_variants"]["variants"]] == list(seasons)
        assert len(c["lods"]) == 3 and c["lods"][0]["triangles"] <= 5100 and c["lods"][2]["triangles"] < c["lods"][1]["triangles"] < c["lods"][0]["triangles"]
        fol = [m for m in G["meshes"] if m["name"].endswith("foliage")]
        assert len(fol) == 3
        for m in G["meshes"]:
            a = m["primitives"][0]["attributes"]
            assert {"POSITION", "NORMAL", "TEXCOORD_0", "TEXCOORD_1", "TEXCOORD_2", "_WIND"} <= set(a), m["name"]
        p = fol[0]["primitives"][0]
        col = arr(p["attributes"]["COLOR_0"])
        assert col.min() >= 0 and col.max() <= 1 and len(np.unique(col.round(4), axis=0)) <= 3
        maps = {v_: mp["material"] for mp in p["extensions"]["KHR_materials_variants"]["mappings"] for v_ in mp["variants"]}
        assert len(set(maps.values())) == 5 and G["materials"][maps[seasons.index("snow")]]["extras"]["hidden"]  # (snow = winter: hidden crown)
        winter = G["materials"][maps[seasons.index("winter")]]
        assert winter.get("alphaMode") == "MASK" and winter["alphaCutoff"] > 1  # a deciduous winter: bare
        ex = G["extras"]["hifipushie_plant"]
        assert ex["style"]["name"] == "blobby" and ex["style"]["simplified"] and ex["collision"][0]["capsules"]
        assert any(n.get("extras", {}).get("collision") for n in G["nodes"])
        # collision is the grown tree's, whatever the style
        assert ex["collision"] == Gr["extras"]["hifipushie_plant"]["collision"]
        assert winter["extras"]["hidden"] is True
        # for engines without variants / out-of-scene nodes: a seasons json and a collision file
        sj = veg_export_files.seasons_json(c["path"])
        assert sj["variants"] == list(seasons) and set(sj["slots"]) == {"bark", "foliage", "bark_forks"}
        # the forks: a second wood primitive, hidden except in the bare season
        assert sj["seasons"]["summer"]["bark_forks"]["hidden"] and not sj["seasons"]["winter"]["bark_forks"]["hidden"]
        assert len(G["meshes"][0]["primitives"]) == 2
        assert sj["seasons"]["winter"]["foliage"]["hidden"] and not sj["seasons"]["autumn"]["foliage"]["hidden"]
        assert sj["seasons"]["autumn"]["foliage"]["baseColorFactor"] != sj["seasons"]["summer"]["foliage"]["baseColorFactor"]
        assert json.loads(Path(sj["path"]).read_text())["default"] == "summer"
        sr = veg_export_files.seasons_json(str(Path(tmp) / "r.glb"))
        fs = [k for k in sr["slots"] if k.startswith("foliage")]  # (a budgeted tree's LODs may each have their own bough picture)
        assert fs and all(Path(tmp, sr["seasons"]["autumn"][k]["baseColorTexture"]["file"]).exists() for k in fs)
        assert all(sr["seasons"]["winter"][k]["hidden"] for k in fs)
        Gc, _ = _glb(veg_export_files.write_collision(T, str(Path(tmp) / "c.glb"), "b"))
        assert Gc["nodes"][Gc["scenes"][0]["nodes"][0]]["name"] == "b_collision-colonly" and Gc["extras"]["hifipushie_collision"]["capsules"]
        # contract version and the full slot list lead the seasons json (an engine can refuse what it doesn't know)
        raw = json.loads(Path(sj["path"]).read_text())
        assert list(raw)[:2] == ["contract", "slot_list"] and raw["contract"]["version"] == veg_export.CONTRACT == max(veg_export.CONTRACT_LOG)
        sl = {e["slot"]: e for e in raw["slot_list"]}
        assert set(sl) == set(sj["slots"]) and sl["bark_forks"]["hidden_in"] == ["summer", "spring", "autumn"]
        assert sl["bark_forks"]["on"][0]["primitive"] == 1 and sl["foliage"]["hidden_in"] == ["winter", "snow"] and "COLOR_0" in sl["foliage"]["channels"]
        # the impostor: single sided; front and back of each quad are faces of their own with opposite normals and
        # their own tangent (w = -1 behind), so one normal map lights both; pictures face the cameras that made them
        img = {"image": np.ones((8, 16, 4), np.float32), "normal": np.full((8, 16, 3), 0.5, np.float32), "size": 6.0, "height": 3.0,
               "seasons": {"winter": {"image": np.zeros((8, 16, 4), np.float32), "normal": np.full((8, 16, 3), 0.5, np.float32)}}}
        Gi, arr_i = _glb(veg_export_glb.write_impostor(T, str(Path(tmp) / "i.glb"), "b", img, ("summer", "winter")))
        pi = Gi["meshes"][0]["primitives"][0]
        mi = Gi["materials"][pi["material"]]
        assert not mi.get("doubleSided") and len(arr_i(pi["indices"])) == 24 and "normalTexture" in mi and mi["extras"]["receive_shadows"] is False
        assert len(Gi["images"]) == 3  # (two pictures, one normal map shared by both seasons)
        P, N, Tg, I = arr_i(pi["attributes"]["POSITION"]), arr_i(pi["attributes"]["NORMAL"]), arr_i(pi["attributes"]["TANGENT"]), arr_i(pi["indices"]).reshape(-1, 3)
        fn = np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]])
        fn /= np.linalg.norm(fn, axis=1, keepdims=True)
        assert np.allclose(fn, N[I[:, 0]], atol=1e-5) and len(P) == 16
        assert np.allclose(np.cross(N, Tg[:, :3]) * Tg[:, 3:], [0, 1, 0], atol=1e-6)  # bitangent = up (glTF is Y up) on every face
        assert np.allclose(N[:4], [0, 0, 1]) and np.allclose(N[8:12], [-1, 0, 0])  # picture 1 faces Blender -y, picture 2 Blender -x
        si = veg_export_files.seasons_json(str(Path(tmp) / "i.glb"))
        assert si["slots"]["impostor"]["receive_shadows"] is False and Path(tmp, si["slots"]["impostor"]["normalTexture"]["file"]).exists()


def test_impostor_maps():
    """World normals from each view land in that quad's tangent frame; albedo is shaded and bled under the alpha."""
    h = 6
    A = np.zeros((h, h, 4), np.float32)
    A[2:4, 2:4] = [0.5, 0.5, 0.5, 1]
    sh = np.ones((h, h, 4), np.float32)
    sh[2:4, 2:4, 0] = 0.0
    out = []
    for right, front in veg_export_parts.impostor_frames():
        n = 0.6 * front + 0.8 * np.array([0, 0, 1.0])  # facing the camera and up
        Nw = np.zeros((h, h, 4), np.float32)
        Nw[2:4, 2:4] = [*(n * 0.5 + 0.5), 1]
        out.append(Nw)
    m = veg_export_parts.impostor_maps([A, A], out, [sh, sh], shade_amount=0.5, depth=1.0)
    assert m["image"].shape == (h, 2 * h, 4) and m["normal"].shape == (h, 2 * h, 3)
    for j in (0, 1):
        ts = m["normal"][2, 2 + h * j] * 2 - 1
        assert np.allclose(ts, [0, 0.8, 0.6], atol=0.02), ts
    assert np.allclose(m["normal"][0, 0] * 2 - 1, [0, 0.8, 0.6], atol=0.02)  # bled: no flat normal under the alpha
    assert m["image"][0, 0, 3] == 0 and 0.2 < m["image"][0, 0, 0] < 0.5 and m["image"][2, 2, 0] < 0.5  # albedo darkened by the shade, bled


def test_lod_normals_are_the_fields():
    """Every LOD's NORMAL is the field's gradient at its vertex (mixed `normals` toward out of the crown), never the
    low mesh's own face normals: a low LOD shades as smooth as the full one (the consumer once saw faceted creases)."""
    for sp in ({**BASE, "style": "blobby"},):
        T = vegetation_grow.grow(sp)
        st = vs.sheet(T["spec"])
        ft = veg_style_dress.fit(T, st)
        ells, bl = ft["ells"], ft["blend"]
        cfn = lambda q: veg_style_crown.field(ells, q, bl, floor=ft["floor"])
        wfn = lambda q: np.maximum(veg_style_wood.wood_field(ft["wood"]["segs"], q, ft["wood"]["blend"]), -0.3 - q[:, 2])
        for share in (1.0, 0.45, 0.18):
            D = veg_style_dress.dress(T, st, int(st["budget"] * share))
            C, W = D["crown"], D["wood"]
            g = veg_style_wood.grad(cfn, C["V"])
            g /= np.linalg.norm(g, axis=1, keepdims=True)
            o = C["V"] - np.mean([e["c"] for e in ells], axis=0)
            o /= np.linalg.norm(o, axis=1, keepdims=True)
            w = float(st["crown"].get("normals", 0.0))
            n = (1 - w) * g + w * o
            n /= np.linalg.norm(n, axis=1, keepdims=True)
            assert (np.einsum("ij,ij->i", n, C["N"]) > 0.9999).all() and np.percentile(np.abs(cfn(C["V"])), 95) < 0.02, share
            gw = veg_style_wood.grad(wfn, W["V"])
            gw /= np.linalg.norm(gw, axis=1, keepdims=True)
            assert (np.einsum("ij,ij->i", gw, W["N"]) > 0.9999).all(), share
        # and that is what the file holds
        with tempfile.TemporaryDirectory() as tmp:
            c = veg_export_glb.write_glb(T, str(Path(tmp) / "b.glb"), "b", lods=3)
            G, arr = _glb(c["path"])
            for m in G["meshes"]:
                if not m["name"].endswith("foliage"):
                    continue
                at = m["primitives"][0]["attributes"]
                P, N = arr(at["POSITION"]).astype(float), arr(at["NORMAL"]).astype(float)
                Pb, Nb = np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1), np.stack([N[:, 0], -N[:, 2], N[:, 1]], 1)  # back to Z up
                g = veg_style_wood.grad(cfn, Pb)
                g /= np.linalg.norm(g, axis=1, keepdims=True)
                o = Pb - np.mean([e["c"] for e in ells], axis=0)
                o /= np.linalg.norm(o, axis=1, keepdims=True)
                n = (1 - w) * g + w * o
                n /= np.linalg.norm(n, axis=1, keepdims=True)
                assert (np.einsum("ij,ij->i", n, Nb) > 0.999).all(), m["name"]


def test_blobby_clump():
    """Meadow grass in the blobby style: a few fat closed blades and balls on stalks from the same cards; slot `heads`."""
    T = vegetation_grow.grow({"species": "meadow_grass", "style": "blobby"})
    R = vegetation_grow.grow({"species": "meadow_grass"})
    assert np.array_equal(T["twigs"]["pos"], R["twigs"]["pos"])  # the same individual
    st = vs.sheet(T["spec"])
    D = veg_style_dress.dress(T, st)
    i = D["info"]
    lo, hi = st["clump"]["blades"]
    assert lo <= i["blades"] <= hi and i["heads"] == 3 and i["triangles"] <= st["clump"]["budget"] * 1.05
    assert abs(i["match"]["height_m"][1] - i["match"]["height_m"][0]) < 0.1 * i["match"]["height_m"][0]
    assert abs(i["match"]["spread_m"][1] - i["match"]["spread_m"][0]) < 0.35 * i["match"]["spread_m"][0]
    C = D["crown"]
    e = np.sort(np.vstack([C["F"][:, [0, 1]], C["F"][:, [1, 2]], C["F"][:, [2, 0]]]), axis=1)
    assert (np.unique(e, axis=0, return_counts=True)[1] == 2).all()  # closed
    fn = np.cross(C["V"][C["F"][:, 1]] - C["V"][C["F"][:, 0]], C["V"][C["F"][:, 2]] - C["V"][C["F"][:, 0]])
    assert (np.einsum("ij,ij->i", fn, C["N"][C["F"]].mean(1)) > 0).mean() > 0.95  # faces outward (an engine culls the back)
    assert C["col"].max() <= 1 and len(np.unique(C["col"].round(4), axis=0)) <= st["clump"]["tones"]
    assert C["wind"][1].max() > 0.05 and C["wind"][1][C["uv"][:, 0] == 0].max() == 0  # bends from the foot
    assert D["heads"]["seasons"] == ["summer", "autumn"]
    low = veg_style_dress.dress(T, st, 150)
    assert low["info"]["blades"] == i["blades"] and low["info"]["triangles"] < 0.5 * i["triangles"]
    assert veg_style_dress.dress(vegetation_grow.grow({"species": "meadow_grass", "style": "blobby", "season": "winter"}), st, season="winter")["heads"] is None
    with tempfile.TemporaryDirectory() as tmp:
        seasons = ("summer", "spring", "autumn", "winter", "snow")
        c = veg_export_glb.write_glb(T, str(Path(tmp) / "g.glb"), "g", lods=3, seasons=seasons)
        G, arr = _glb(c["path"])
        assert "textures" not in G and [l["triangles"] for l in c["lods"]] == sorted([l["triangles"] for l in c["lods"]], reverse=True)
        sj = veg_export_files.seasons_json(c["path"])
        sl = {e_["slot"]: e_ for e_ in sj["slot_list"]}
        # contract 6: the blades lying down in winter are their own slot (foliage_winter), the upright ones hidden then
        assert set(sl) == {"bark", "foliage", "heads", "foliage_winter"} and sl["heads"]["hidden_in"] == ["spring", "winter", "snow"]
        assert sl["heads"]["on"][0]["primitive"] == 1 and sl["foliage"]["hidden_in"] == ["winter", "snow"]
        assert sl["foliage_winter"]["on"][0]["primitive"] == 2 and sl["foliage_winter"]["hidden_in"] == ["summer", "spring", "autumn"]
        cols = [sj["seasons"][se]["foliage"]["baseColorFactor"] for se in ("summer", "spring", "autumn")]
        cols += [sj["seasons"][se]["foliage_winter"]["baseColorFactor"] for se in ("winter", "snow")]
        assert len({tuple(np.round(c_, 3)) for c_ in cols}) == 5

def test_anime_clouds():
    """Leaf clouds: the same tree, its masses dressed in layered alpha cards with a dab atlas; the export's contract."""
    from hifipushie import veg_cloud
    T = vegetation_grow.grow({**BASE, "style": "anime"})
    R = vegetation_grow.grow(BASE)
    assert np.array_equal(T["pos"], R["pos"])
    st = vs.sheet(T["spec"])
    D = veg_style_dress.dress(T, st)
    i, C = D["info"], D["crown"]
    assert i["kind"] == "clouds" and i["match"]["iou"] >= 0.8 and not veg_style_small.warnings(i), i["match"]
    assert i["triangles"] <= st["budget"] and i["cards"] > 200 and D["forks"] is None  # (the forks are in the wood: seen through the gaps)
    at = C["atlas"]
    assert at["color"].shape[2] == 4 and 0.4 < at["fill"] <= 1.0
    a = at["color"][..., 3]
    assert (a > 250).mean() > 0.15 and (a < 5).mean() > 0.2  # a cut-out, not a wash
    assert len(np.unique(at["color"][..., 0])) > 3 and np.array_equal(at["color"][..., 0], at["color"][..., 1])  # grey tone only: no season, no light
    assert (C["uv"] >= -1e-6).all() and (C["uv"] <= 1 + 1e-6).all() and C["col"].max() <= 1 + 1e-9
    # clump-centre normals: out of the card's own clump, whichever way the card faces
    cen = np.array([m["center"] for m in i["mass_list"]])[C["mass"]]
    out_ = C["V"] - cen
    out_ /= np.linalg.norm(out_, axis=1, keepdims=True)
    assert (np.einsum("ij,ij->i", out_, C["N"]) > 0.7).mean() > 0.97
    # the gradient coordinate rises with height inside a clump; the painted steps are one per card, darker low
    g = C["grad"][:, 0]
    assert g.min() >= 0 and g.max() <= 1 and np.corrcoef(g, C["V"][:, 2] - cen[:, 2])[0, 1] > 0.8
    steps = len(st["crown"]["tone"])
    assert len(np.unique(C["col"].round(4), axis=0)) == steps
    for c_ in np.unique(C["card_of"])[:50]:
        assert len(np.unique(C["col"][C["card_of"] == c_].round(5), axis=0)) == 1
    lum = C["col"].sum(1)
    assert g[lum == lum.max()].mean() > g[lum == lum.min()].mean() + 0.2
    # wind: the rims flutter, the middles don't
    assert C["wind"][3][C["rim"] < 0.01].max() == 0 and C["wind"][3].max() > 0.2
    # lower LODs: fewer, larger cards on the same clumps
    low = veg_style_dress.dress(T, st, int(0.18 * st["budget"]))
    assert low["info"]["cards"] < 0.3 * i["cards"] and low["info"]["card_m"] > 1.3 * i["card_m"] and low["info"]["masses"] == i["masses"]
    assert veg_style_dress.dress(vegetation_grow.grow({**BASE, "style": "anime", "season": "winter"}), st, season="winter")["crown"] is None
    assert veg_cloud.dab_atlas(T["spec"], st) is at
    with tempfile.TemporaryDirectory() as tmp:
        seasons = ("summer", "spring", "autumn", "winter", "snow")
        c = veg_export_glb.write_glb(T, str(Path(tmp) / "a.glb"), "a", lods=3, seasons=seasons)
        G, arr = _glb(c["path"])
        fol = next(m for m in G["meshes"] if m["name"] == "LOD0_foliage")["primitives"][0]
        assert {"TEXCOORD_0", "TEXCOORD_1", "TEXCOORD_2", "TEXCOORD_3", "COLOR_0", "_WIND", "NORMAL"} <= set(fol["attributes"])
        m = G["materials"][fol["material"]]
        assert m["name"] == "foliage" and m["alphaMode"] == "MASK" and m["doubleSided"] and "baseColorTexture" in m["pbrMetallicRoughness"]
        assert len(G["images"]) == 1  # one atlas for every season: seasons change the colour factor
        from PIL import Image
        import io
        bv = G["bufferViews"][G["images"][0]["bufferView"]]
        raw = open(c["path"], "rb").read()
        jl = struct.unpack("<I", raw[12:16])[0]
        png = raw[20 + jl + 8:][bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]]
        A = np.asarray(Image.open(io.BytesIO(png)))
        assert np.abs(A.astype(int) - at["color"].astype(int)).max() <= 1  # the atlas as made (uint8 x 255 once wrapped it into noise)
        sj = veg_export_files.seasons_json(c["path"])
        assert sj["contract"]["version"] == veg_export.CONTRACT >= 4 and sj["style"] == {"name": "anime", "foliage": "clouds"}
        sl = {e_["slot"]: e_ for e_ in sj["slot_list"]}
        assert set(sl) == {"bark", "foliage"} and sl["foliage"]["hidden_in"] == ["winter", "snow"] and "TEXCOORD_3" in sl["foliage"]["channels"]
        assert len({tuple(np.round(sj["seasons"][se]["foliage"]["baseColorFactor"], 3)) for se in seasons if se not in ("winter", "snow")}) == 3
        sn = sj["snow"]
        assert sn["by_normal"]["from"] < sn["by_normal"]["to"] and len(sn["color_linear"]) == 3 and 0 < sn["coverage"] <= 1


def test_snow_is_winter_under_snow():
    """A leaf-dropping plant under snow is its WINTER state (same slots hidden and shown) with snow on it, realistic and
    styled; an evergreen keeps its crown (consumer note 52: the blobby oak's snow variant was the tree in full leaf)."""
    seasons = ("summer", "winter", "snow")
    with tempfile.TemporaryDirectory() as tmp:
        for name, spec, tri in (("b", {**BASE, "style": "blobby"}, None), ("r", BASE, 6000), ("g", {"species": "meadow_grass", "style": "blobby"}, None)):
            c = veg_export_glb.write_glb(vegetation_grow.grow(spec), str(Path(tmp) / f"{name}.glb"), name, triangles=tri, lods=1, seasons=seasons)
            sj = veg_export_files.seasons_json(c["path"])
            hid = lambda se: sorted(k for k, d in sj["seasons"][se].items() if d["hidden"])
            assert hid("snow") == hid("winter"), (name, hid("snow"), hid("winter"))
            assert sj["snow"]["by_normal"]["from"] < sj["snow"]["by_normal"]["to"] and len(sj["snow"]["color_linear"]) == 3
        b = veg_export_files.seasons_json(str(Path(tmp) / "b.glb"))
        assert b["seasons"]["snow"]["foliage"]["hidden"] and not b["seasons"]["snow"]["bark_forks"]["hidden"]
        c = veg_export_glb.write_glb(vegetation_grow.grow({"species": "norway_spruce", "age": 20, "style": "blobby"}), str(Path(tmp) / "s.glb"), "s", lods=1, seasons=seasons)
        s_ = veg_export_files.seasons_json(c["path"])
        assert not s_["seasons"]["snow"]["foliage"]["hidden"]  # an evergreen keeps its crown under snow
        assert s_["seasons"]["snow"]["foliage"]["baseColorFactor"] != s_["seasons"]["winter"]["foliage"]["baseColorFactor"]


def test_winter_blades_lie_in_the_export():
    """A styled small plant's winter is its own primitive (slot foliage_winter: the blades lying down), shown only in
    winter and snow while the upright blades are hidden; its blades stand lower than the summer ones."""
    T = vegetation_grow.grow({"species": "meadow_grass", "style": "blobby"})
    with tempfile.TemporaryDirectory() as tmp:
        c = veg_export_glb.write_glb(T, str(Path(tmp) / "g.glb"), "g", lods=1, seasons=["summer", "winter", "snow"])
        sj = veg_export_files.seasons_json(c["path"])
        sl = {e["slot"]: e for e in sj["slot_list"]}
        assert sl["foliage_winter"]["hidden_in"] == ["summer"] and sl["foliage"]["hidden_in"] == ["winter", "snow"]
        G, arr = _glb(c["path"])
        prims = G["meshes"][[m["name"] for m in G["meshes"]].index("foliage")]["primitives"]
        tops = {G["materials"][p_["material"]]["name"]: float(arr(p_["attributes"]["POSITION"])[:, 1].max()) for p_ in prims}
        assert tops["foliage_winter"] < 0.8 * tops["foliage"], tops
        hp = next(p_ for p_ in prims if G["materials"][p_["material"]]["name"] == "heads")
        assert "COLOR_0" in hp["attributes"] and G["materials"][hp["material"]]["pbrMetallicRoughness"]["baseColorFactor"][:3] == [1.0, 1.0, 1.0]
    # the realistic small plant the same way (its cards lying in slot foliage_winter)
    R = vegetation_grow.grow({"species": "meadow_grass"})
    with tempfile.TemporaryDirectory() as tmp:
        c = veg_export_glb.write_glb(R, str(Path(tmp) / "r.glb"), "r", lods=1, seasons=["summer", "winter", "snow"])
        sj = veg_export_files.seasons_json(c["path"])
        sl = {e["slot"]: e for e in sj["slot_list"]}
        assert sl["foliage_winter"]["hidden_in"] == ["summer"] and sl["foliage"]["hidden_in"] == ["winter", "snow"], sl
        G, arr = _glb(c["path"])
        prims = G["meshes"][[m["name"] for m in G["meshes"]].index("foliage")]["primitives"]
        tops = {G["materials"][p_["material"]]["name"]: float(arr(p_["attributes"]["POSITION"])[:, 1].max()) for p_ in prims}
        assert tops["foliage_winter"] < 0.8 * tops["foliage"], tops


def test_slab_faces_out():
    """Petals, dabs and big leaves are closed plates whose faces look outward whichever way the outline was drawn
    (a clockwise petal outline showed its underside from above: culled in an engine)."""
    for poly in (np.array([[0, 0], [1, 0.3], [2, 0], [1, -0.3]], float), np.array([[0, 0], [1, -0.3], [2, 0], [1, 0.3]], float)):
        V, F, N = veg_style_small._slab(poly, np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0]), 0.1)
        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        top = V[F].mean(1)[:, 2] > 0.04
        assert (fn[top, 2] > 0).all() and (fn[V[F].mean(1)[:, 2] < -0.04, 2] < 0).all()


def test_head_kinds():
    """Flower heads as balls, colour dabs or petals (cartoon daisies: by the realistic flower's form)."""
    for sp, style, kind in (("meadow_grass", "anime", "dab"), ("daisy", "cartoon", "petals"), ("meadow_grass", "cartoon", "ball")):
        T = vegetation_grow.grow({"species": sp, "style": style, "season": "summer"})
        H = veg_style_dress.dress(T, vs.sheet(T["spec"]))["heads"]
        assert H is not None and H["kind"] == kind and len(H["part_colors"]) == 3 and H["part"].max() <= 2, (sp, style, H and H["kind"])
        if kind == "petals":
            assert (H["part"] == 1).any()  # (a centre)


def test_pixar():
    """Pixar: a closed canopy shell + a layer of real leaf cards on its outside (slot foliage_cards), within the budget,
    the same individual; TEXCOORD_3 = (gradient, thickness m); lower LODs fewer, larger cards."""
    T = vegetation_grow.grow({**BASE, "style": "pixar"})
    st = vs.sheet(T["spec"])
    D = veg_style_dress.dress(T, st)
    i, C, K = D["info"], D["crown"], D["cards"]
    assert K is not None and i["cards"] > 50 and i["triangles"] <= st["budget"] * 1.05 and i["match"]["iou"] > 0.75, i
    assert C["grad"].shape[1] == 2 and (C["grad"][:, 1] > 0).all() and 0 <= C["grad"][:, 0].min() and C["grad"][:, 0].max() <= 1
    d_out = np.einsum("ij,ij->i", K["V"] - C["V"].mean(0), K["N"])  # (cards stand outside, facing out)
    assert np.median(d_out) > 0
    D2 = veg_style_dress.dress(T, st, int(0.18 * st["budget"]))
    assert D2["cards"]["cards"] < K["cards"] and D2["cards"]["card_m"] > K["card_m"]
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "p.glb"
        veg_export_glb.write_glb(T, str(p), "p", seasons=["summer", "winter"])
        sj = veg_export_files.seasons_json(str(p))
        slots = {s_["slot"]: s_ for s_ in sj["slot_list"]}
        assert "foliage_cards" in slots and "TEXCOORD_3" in slots["foliage_cards"]["channels"] and "winter" in slots["foliage_cards"]["hidden_in"]
        assert sj["seasons"]["summer"]["foliage_cards"]["alphaMode"] == "MASK"


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
