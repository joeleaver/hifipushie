"""Clutter kit (clutter.py): rocks, driftwood, bushes and litter as small game assets in a style.
Sound LODs within budget that keep the outline, the pivot on the ground line,
deterministic, backs of cards on their own vertices, style and preset keys checked, files and json as the contract says."""
import json
import struct

import numpy as np
import pytest

from hifipushie import clutter
from hifipushie import clutter_build, clutter_export, clutter_kit, clutter_mesh

SMALL = {"variants": 2, "atlas": 256}


@pytest.fixture(scope="module")
def boulder():
    return clutter_build.build({"kind": "boulder", "style": "realistic", **SMALL})


def test_presets_and_styles_resolve():
    assert {"boulder", "river_rock", "cobbles", "slab", "driftwood", "bush", "litter"} <= set(clutter.presets())
    assert clutter.styles()[0] == "realistic" and {"blobby", "anime", "cartoon", "pixar"} <= set(clutter.styles())
    for k in clutter.presets():
        for st in clutter.styles():
            c = clutter.resolve({"kind": k, "style": st})
            assert c["lods"] and len(c["color"]) == 3


def test_unknown_keys_refused():
    with pytest.raises(ValueError, match="unknown"):
        clutter.resolve({"kind": "boulder", "form": {"bevvel": 0.1}})
    with pytest.raises(ValueError, match="unknown"):
        clutter.resolve({"kind": "boulder", "paint": {"mosss": 0.1}})
    with pytest.raises(ValueError, match="unknown"):
        clutter.resolve({"kind": "pebble"})
    with pytest.raises(ValueError, match="unknown"):
        clutter.resolve({"kind": "boulder", "colour": [1, 0, 0]})


def test_lods_sound_within_budget_and_keep_the_outline(boulder):
    cfg = boulder["cfg"]
    for v in boulder["variants"]:
        for j, (L, tgt) in enumerate(zip(v["lods"], cfg["lods"])):
            chk = clutter_mesh.mesh_check(L["V"], L["F"])
            assert chk["open_edges"] == 0 and chk["nonmanifold_edges"] == 0 and chk["degenerate"] == 0, (v["name"], j, chk)
            assert L["triangles"] <= 1.12 * tgt, (v["name"], j, L["triangles"], tgt)
            assert L["iou"] >= (0.9 if j == 1 else 0.82 if j == 2 else 1.0), (v["name"], j, L["iou"])
            assert np.allclose(np.linalg.norm(L["N"], axis=1), 1, atol=1e-3)
            assert np.allclose(np.linalg.norm(L["T"][:, :3], axis=1), 1, atol=1e-3)
            assert (np.abs((L["N"] * L["T"][:, :3]).sum(1)) < 0.02).all()  # tangent square to the normal
            assert L["UV"].min() >= 0 and L["UV"].max() <= 1


def test_one_metre_across_pivot_on_the_ground_line(boulder):
    for v in boulder["variants"]:
        V = v["lods"][0]["V"]
        plan = max(np.ptp(V[:, 0]), np.ptp(V[:, 1]))
        assert abs(plan - 1.0) < 0.03
        assert abs(V[:, 2].min() + v["sink"]) < 0.02 and v["sink"] > 0.1  # the mass sits IN the ground
        assert abs(V[:, :2].min(0) + V[:, :2].max(0)).max() < 0.02  # centred in plan


def test_deterministic():
    a = clutter_build.build({"kind": "slab", "style": "anime", "variants": 1, "atlas": 128, "lods": [120]})
    b = clutter_build.build({"kind": "slab", "style": "anime", "variants": 1, "atlas": 128, "lods": [120]})
    assert np.array_equal(a["variants"][0]["lods"][0]["V"], b["variants"][0]["lods"][0]["V"])
    assert np.array_equal(a["albedo"]["summer"], b["albedo"]["summer"])


def _glb_json(path):
    d = open(path, "rb").read()
    assert d[:4] == b"glTF"
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def test_export_files_and_json(tmp_path):
    J = clutter_export.export({"kind": "boulder", "style": "cartoon", **SMALL}, tmp_path, stem="t")
    assert J["grade"] == "clutter" and J["kind"] == "boulder" and J["style"]["name"] == "cartoon"
    assert J["contract"]["version"] >= 12 and J["slot_list"][0]["slot"] == "rock"
    c = J["clutter"]
    assert c["size_m"] == 1.0 and c["sink_m"] > 0 and c["lod_switch_m"]["lod1"] < c["lod_switch_m"]["lod2"] < c["lod_switch_m"]["cull"]
    for v in c["variants"]:
        for l in v["lods"]:
            G = _glb_json(tmp_path / l["file"])
            at = G["meshes"][0]["primitives"][0]["attributes"]
            assert {"POSITION", "NORMAL", "TANGENT", "TEXCOORD_0"} <= set(at)
            assert all((tmp_path / im["uri"]).exists() for im in G["images"])
        G = _glb_json(tmp_path / v["collision"])
        assert G["nodes"][0]["name"].endswith("-convcolonly") and v["collision_triangles"] <= 26
    for se in ("spring", "summer", "autumn", "winter", "snow"):
        assert (tmp_path / J["seasons"][se]["rock"]["baseColorTexture"]["file"]).exists()
    assert "boulder" in clutter_export.report(J)


def test_bush_has_wind_cards_and_seasons(tmp_path):
    J = clutter_export.export({"kind": "bush", "style": "realistic", "variants": 1, "atlas": 512}, tmp_path, stem="b")
    v = J["clutter"]["variants"][0]
    t = [l["triangles"] for l in v["lods"]]
    assert t[0] <= 290 and t[1] <= 110 and t[2] <= 24, t  # sprays + stems / a share of the same sprays + stems / two crossed cards
    assert v["lods"][0]["cards"] >= 20 and 12 <= v["lods"][1]["cards"] <= 0.5 * v["lods"][0]["cards"] and v["lods"][2]["cards"] == 2
    G = _glb_json(tmp_path / v["lods"][0]["file"])
    assert {"TEXCOORD_1", "TEXCOORD_2", "_WIND"} <= set(G["meshes"][0]["primitives"][0]["attributes"])
    assert G["materials"][0]["alphaMode"] == "MASK"
    files = {J["seasons"][se]["foliage"]["baseColorTexture"]["file"] for se in ("spring", "summer", "autumn", "winter")}
    assert len(files) == 4 and all((tmp_path / f).exists() for f in files)
    from PIL import Image
    a = np.asarray(Image.open(tmp_path / J["slots"]["foliage"]["baseColorTexture"]["file"]))
    assert a.shape[2] == 4 and 0.1 < (a[..., 3] > 128).mean() < 0.7  # pictures of sprays, boughs and the whole bush, cut out


def test_bush_cards_have_backs_of_their_own_and_repeat():
    """Every card has its back on vertices of its own (two faces on the same three vertices are one to some importers);
    the same shrub every time."""
    from hifipushie import clutter_bush
    spec = {"kind": "bush", "style": "realistic", "variants": 1, "atlas": 256}
    B, B2 = clutter_bush.build(spec), clutter_bush.build(spec)
    for L in B["variants"][0]["lods"]:
        f = np.sort(L["F"], axis=1)
        assert len(np.unique(f, axis=0)) == len(f)
    assert np.array_equal(B["variants"][0]["lods"][0]["V"], B2["variants"][0]["lods"][0]["V"])


def test_manifest(tmp_path):
    clutter_export.export({"kind": "litter", "style": "realistic", "variants": 1, "atlas": 128}, tmp_path / "real_litter", stem="l")
    M = clutter_kit.manifest(tmp_path)
    assert M["kinds"]["litter"]["styles"]["realistic"]["folder"] == "real_litter"
    assert "blobby" in M["kinds"]["litter"]["missing"] and set(M["kinds"]) >= {"bush", "boulder", "reeds", "tussock"}
    assert (tmp_path / "clutter.json").exists()


@pytest.mark.parametrize("kind,more", [("cobbles", {"variants": 1}), ("driftwood", {})])
def test_patches_and_wood_hold_their_budgets(kind, more):
    # a patch of stones (a hull per stone) and driftwood (built tubes at LOD 1 / 2, a jam always): never over budget, sound
    B = clutter_build.build({"kind": kind, "style": "realistic", "atlas": 128, **more})
    cfg = B["cfg"]
    vf = cfg.get("variant_forms") or [{}]
    for k, v in enumerate(B["variants"]):
        x = float(vf[k % len(vf)].get("lods_x", 1.0))
        for j, (L, tgt) in enumerate(zip(v["lods"], cfg["lods"])):
            chk = clutter_mesh.mesh_check(L["V"], L["F"])
            assert L["triangles"] <= 1.15 * tgt * x, (kind, v["name"], j, L["triangles"], tgt * x)
            assert chk["open_edges"] == 0 and chk["degenerate"] == 0, (kind, v["name"], j, chk)


@pytest.mark.parametrize("kind", ["litter", "river_rock"])
def test_no_state_is_null(tmp_path, kind):
    """A first loader crashed on "snow": null (a plant always has an object there). A state or block that does not
    apply is {} or says so; a list is []; only an absent text / file / single number may be null (contract log 13)."""
    J = clutter_export.export({"kind": kind, "style": "realistic", "variants": 1, "atlas": 256}, tmp_path, stem="k")
    assert isinstance(J["snow"], dict) and "coverage" in J["snow"]
    assert isinstance(J["clutter"]["wet"], dict)
    assert isinstance(J["clutter"]["instance_tints"], list)
    assert isinstance(J["seasons"], dict) and all(isinstance(v, dict) for v in J["seasons"].values())
    assert isinstance(J["slots"], dict) and isinstance(J["slot_list"], list) and isinstance(J["variants"], list)
    if kind == "litter":
        assert J["snow"]["hidden"] is True and J["snow"]["coverage"] == 0.0
    if kind == "river_rock":
        assert J["clutter"]["wet"]["row"] == "water" and J["clutter"]["wet"]["band"] > 0 and "water" in J["clutter"]["wet"]["recipe"]
    assert "ABSENT VALUES" in J["contract"]["changes"][13] or "ABSENT VALUES" in J["contract"]["changes"]["13"]


def test_rock_pictures_hold_a_cliffs_tone_range():
    """A boulder is tinted per instance to its cliff's rock colour: that only lands it there if its pictures' mean IS the
    stated colour and their tones lie in a cliff's range (cartoon was 0.15 .. 2.9 of a mean 40% under: charcoal)."""
    from hifipushie.terrain_style import _srgb_lin
    B = clutter_build.build({"kind": "boulder", "style": "cartoon", "variants": 2, "atlas": 384})
    cfg = B["cfg"]
    lo, hi = cfg["paint"]["tone_range"]
    w = np.array([0.2126, 0.7152, 0.0722])
    a = _srgb_lin(B["albedo"]["summer"][..., :3])
    L = (a @ w).ravel()
    L = L[L > 1e-4]
    want = float(_srgb_lin(np.asarray(cfg["color"], float)) @ w)
    assert abs(L.mean() / want - 1) < 0.08, (L.mean(), want)
    p5, p95 = np.percentile(L / L.mean(), [5, 95])
    assert p95 / p5 <= hi / lo * 1.12, (p5, p95, lo, hi)
