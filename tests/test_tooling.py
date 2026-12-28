"""Reproductions of the tooling cards' incidents (Overboard project hifipushie, tag "tooling").

Run: uv run python tests/test_tooling.py   (or pytest, if installed). Uses a throwaway HIFIPUSHIE_HOME.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile

os.environ["HIFIPUSHIE_HOME"] = tempfile.mkdtemp(prefix="hp_tooling_")

from hifipushie import server, store  # noqa: E402
from hifipushie import mcp_app  # noqa: E402
from hifipushie.spec import SpecError  # noqa: E402


def small_spec() -> dict:
    return {
        "joints": {"pelvis": {"pos": [0, 0, 0.5], "r": 0.1}, "chest": {"pos": [0, 0, 0.8], "r": 0.12},
                   "head": {"pos": [0, 0, 1.0], "r": 0.1},
                   "shoulder.L": {"pos": [0.15, 0, 0.8], "r": 0.05}, "hand.L": {"pos": [0.4, 0, 0.6], "r": 0.04}},
        "bones": {"spine": {"a": "pelvis", "b": "chest"}, "neck": {"a": "chest", "b": "head"},
                  "arm.L": {"a": "shoulder.L", "b": "hand.L"}},
        "blobs": {"skull": {"at": "head", "size": [0.1, 0.11, 0.12]}},
    }


def _raises(fn, *a, **k) -> str:
    try:
        fn(*a, **k)
    except Exception as e:
        return str(e)
    raise AssertionError("expected an error")


def _call(tool: str, args: dict) -> str:
    """Call a tool the way the MCP client does; return the error text the caller sees."""
    from mcp.server.mcpserver.exceptions import ToolError
    try:
        asyncio.run(server.mcp.call_tool(tool, args))
    except ToolError as e:
        return str(e)
    raise AssertionError("expected a tool error")


# Card "MCP tool errors arrive empty: surface the SpecError text"
def test_tool_errors_carry_the_message():
    server.put_model("errs", small_spec())
    text = _call("edit_model", {"name": "errs", "ops": [
        {"op": "set", "kind": "joints", "name": "tail", "value": {"pos": [0, 0.2, 0.5], "r": 0.03}},
        {"op": "set", "kind": "blobs", "name": "tooth.L", "value": {"at": "face_mouth_upper_0", "size": [0.01] * 3}},
        {"op": "set", "kind": "joints", "name": "tail2", "value": {"pos": [0, 0.3, 0.5], "r": 0.03}}]})
    assert "face_mouth_upper_0" in text, text
    assert "op 1 (set blobs tooth.L)" in text, text
    # a crash that isn't a ValueError still says what and where
    text = _call("measure", {"name": "no_such_model", "along": "spine"})
    assert "no model" in text, text


# Card "edit_model can't touch top-level keys; put_model silently drops the plan"
def test_top_level_keys_and_plan_kept():
    server.put_model("keys", small_spec())
    server.set_plan("keys", {"views": {"front": {"shapes": {"torso": {"ellipse": [0, 0.75, 0.2, 0.35]}}}}})
    out = server.put_model("keys", small_spec())
    assert "kept the stored plan" in out and "plan" in store.load("keys")
    server.put_model("keys", {**small_spec(), "plan": None})
    assert "plan" not in store.load("keys")
    server.edit_model("keys", [{"op": "set", "kind": "anatomy", "name": "shoulder.L", "value": {"back": 0}},
                               {"op": "set_key", "key": "story", "value": {"age": "new"}}])
    s = store.load("keys")
    assert s["anatomy"] == {"shoulder.L": {"back": 0}}
    assert s["story"]["age"] == "new"
    server.edit_model("keys", [{"op": "set_key", "key": "story", "value": None}])
    assert "story" not in store.load("keys")
    msg = _raises(store.apply_ops, store.load("keys"), [{"op": "set", "kind": "blend", "name": "x", "value": {}}])
    assert "set_key" in msg and "op 0" in msg, msg
    assert isinstance(_exc(store.apply_ops, {}, [{"op": "nope"}]), SpecError)


# Card "Warn when a centre-named paint layer's near names only .L elements (paints one side)"
def test_one_sided_paint_warns():
    spec = {**small_spec(), "paint": {
        "paws": {"color": [0.9, 0.8, 0.7], "near": ["arm.L"]},           # the gopher's mistake
        "paws2.L": {"color": [0.9, 0.8, 0.7], "near": ["arm.L"]},        # mirrored layer: fine
        "belly": {"color": [0.9, 0.8, 0.7], "near": ["arm.L", "spine"]}}}  # mixed: fine
    out = server.put_model("sides", spec)
    assert "WARNING: paint 'paws'" in out and "'paws.L'" in out, out
    assert "paws2" not in out.split("WARNING")[-1].split("\n")[0] and out.count("WARNING") == 1, out


# Card "Paint/stroke paths: "at" misses when the point is further than the part's size from its surface"
def basket_spec(path) -> dict:
    """The disc basket's hole-number plate: a 150 mm plate 0.34 m in front of the pole, a path addressed on the
    pole's axis (x, 0, z) with the default view direction."""
    return {
        "joints": {"foot": {"pos": [0, 0, 0], "r": 0.02}, "top": {"pos": [0, 0, 1.5], "r": 0.02}},
        "bones": {"pole": {"a": "foot", "b": "top"}},
        "blobs": {"plate": {"at": [0, -0.338, 1.3], "shape": "box", "size": [0.075, 0.075, 0.004],
                            "rot": [90, 0, 0], "part": "plate"}},
        "parts": {"plate": {"color": [0.9, 0.9, 0.2]}},
        "paint": {"number": {"part": "plate", "color": [0.1, 0.1, 0.1], "width": 0.006, "path": path}},
    }


def test_path_at_any_point_on_the_line():
    out = server.put_model("basket", basket_spec([{"at": [-0.022, 0, 1.316]}, {"at": [0.02, 0, 1.28]}]))
    assert out.startswith("saved basket"), out
    # a line that never meets the plate fails at save, naming the part and its bounds
    text = _call("put_model", {"name": "basket", "spec": basket_spec([{"at": [0.5, 0, 1.316]}, {"at": [0.02, 0, 1.28]}])})
    assert "never meets part 'plate'" in text and "y -0.3" in text, text


# Card "check/fit: choose which parts the silhouette counts (props, held items)"
def _iou(text: str, view: str) -> float:
    import re
    return float(re.search(r"IoU[ =:]*([0-9.]+)", text.split(f"[{view}]")[1]).group(1))


def test_check_counts_chosen_parts():
    spec = small_spec()
    spec["joints"]["disk"] = {"pos": [0, -0.25, 0.65], "r": 0.02}
    spec["blobs"]["disk"] = {"at": "disk", "shape": "box", "size": [0.1, 0.04, 0.1], "part": "disk"}
    spec["parts"] = {"disk": {"color": [0.2, 0.2, 0.2]}}
    server.put_model("holder", spec)
    plan = {"views": {"side": {"shapes": {"torso": {"capsule": [0, 0.5, 0, 0.8], "r": 0.11},
                                          "head": {"ellipse": [0, 1.0, 0.11, 0.12]}}}}}
    server.set_plan("holder", plan)
    all_parts = server.check("holder", resolution=96)[1]
    body = server.check("holder", resolution=96, only_parts=["body"])[1]
    assert "silhouettes count parts: body" in body, body
    assert _iou(body, "side") > _iou(all_parts, "side") + 0.02, (all_parts, body)
    same = server.check("holder", resolution=96, hide_parts=["disk"])[1]
    assert _iou(same, "side") == _iou(body, "side")
    server.set_plan("holder", {**plan, "parts": ["body"]})
    assert _iou(server.check("holder", resolution=96)[1], "side") == _iou(body, "side")
    out = server.fit("holder", resolution=64, iterations=2)[-1]
    assert "silhouettes count parts: body" in out and "disk" not in out.split("changes:")[1], out
    assert "no part 'hat'" in _raises(server.check, "holder", only_parts=["hat"])


# Card "Let blobs/bones hang on kit-generated joints (teeth, claws, accessories)"
def test_elements_on_kit_joints():
    import json
    from pathlib import Path
    from hifipushie.spec import compile_prims, expand_mirror
    spec = json.loads((Path(__file__).parents[1] / "examples" / "gopher.json").read_text())
    spec.pop("plan", None)
    spec["blobs"]["tooth"] = {"at": "face_nose_tip", "offset": [0, -0.004, -0.02], "size": [0.006, 0.003, 0.009]}
    spec["bones"]["claw.L"] = {"a": "hand_f1_3.L", "b": "claw_tip.L", "r_a": 0.004, "r_b": 0.001}
    spec["blobs"]["claw_nub.L"] = {"at": {"bone": "claw.L", "t": 0.5}, "size": [0.002] * 3}  # hangs on the claw
    spec["joints"]["claw_tip.L"] = {"pos": [0.2, -0.05, 0.3], "r": 0.002}
    out = server.put_model("gopher_kitjoints", spec)
    assert out.startswith("saved"), out
    s = expand_mirror(spec)
    assert {"tooth", "claw.R", "claw_nub.R"} <= set(s["bones"]) | set(s["blobs"])
    names = {p.name for p in compile_prims(spec)}
    assert "tooth" in names and "claw.L" in names and "claw.R" in names, sorted(names)[:20]
    # the tooth follows the face kit: moving the head moves it
    moved = json.loads(json.dumps(spec))
    moved["joints"]["head"]["pos"][2] += 0.01
    z0 = next(p for p in compile_prims(spec) if p.name == "tooth").lo[2]
    z1 = next(p for p in compile_prims(moved) if p.name == "tooth").lo[2]
    assert abs(z1 - z0 - 0.01) < 0.004, (z0, z1)
    # a real typo still fails, by name
    spec["blobs"]["tooth"]["at"] = "face_nose_tipp"
    assert "face_nose_tipp" in _raises(server.put_model, "gopher_kitjoints", spec)


# Card "Durable home for pipeline assets (templates, patched builds)"
def test_assets_fetch_by_checksum():
    """fetch/verify on a fake pack served from file:// URLs (no network): a missing pack says how to fetch it;
    fetch places files only when their sha256 matches, repairs a corrupt one, extracts a zip member."""
    import hashlib
    import json
    import zipfile
    from pathlib import Path
    from hifipushie import assets
    src = Path(tempfile.mkdtemp(prefix="hp_src_"))
    (src / "a.txt").write_text("alpha\n")
    with zipfile.ZipFile(src / "b.zip", "w") as z:
        z.writestr("bundle-v1/b.bin", b"beta" * 100)
    sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    man = {"demo": {"needed_by": "the test", "source": "here", "licence": "CC0", "files": [
        {"path": "a.txt", "url": (src / "a.txt").as_uri(), "sha256": sha(b"alpha\n")},
        {"path": "deep/b.bin", "url": (src / "b.zip").as_uri(), "member": "bundle-v1/b.bin", "sha256": sha(b"beta" * 100)}]}}
    mp = src / "assets.json"
    mp.write_text(json.dumps(man))
    old, old_env = assets.MANIFEST, os.environ.get("HIFIPUSHIE_ASSETS")
    assets.MANIFEST = mp
    os.environ["HIFIPUSHIE_ASSETS"] = str(src / "assets")
    try:
        msg = _raises(assets.pack, "demo")
        assert "hifipushie-assets fetch demo" in msg, msg
        assets.fetch(["demo"], log=lambda *_: None)
        assert assets.verify(["demo"]) == {"demo": []}
        assert (assets.pack("demo") / "deep" / "b.bin").read_bytes() == b"beta" * 100
        assert "Licence: CC0" in (src / "assets" / "demo" / "SOURCE.txt").read_text()
        (src / "assets" / "demo" / "a.txt").write_text("corrupt")
        assert assets.verify(["demo"])["demo"] == ["checksum mismatch a.txt"]
        assets.fetch(["demo"], log=lambda *_: None)
        assert assets.verify(["demo"]) == {"demo": []}
        (src / "a.txt").write_text("changed upstream\n")  # the source moved: refuse, leave nothing half-written
        (src / "assets" / "demo" / "a.txt").unlink()
        assert "sha256" in _raises(assets.fetch, ["demo"], log=lambda *_: None)
        assert sorted(p.name for p in (src / "assets" / "demo").iterdir()) == ["SOURCE.txt", "deep"]
    finally:
        assets.MANIFEST = old
        if old_env is None:
            os.environ.pop("HIFIPUSHIE_ASSETS", None)
        else:
            os.environ["HIFIPUSHIE_ASSETS"] = old_env
    # the real manifest: every file has a URL and a checksum, packs say what needs them
    for name, p in assets.manifest().items():
        assert p["needed_by"] and p["licence"] and all(f["url"].startswith("https://") and len(f["sha256"]) == 64
                                                      for f in p["files"]), name


# Card "Plan/check for props: dimension targets and part envelopes instead of silhouette IoU"
def test_prop_dimensions_and_part_envelopes():
    import math
    import re
    joints = {"foot": {"pos": [0, 0, 0], "r": 0.02}, "top": {"pos": [0, 0, 1.37], "r": 0.02}}
    bones = {"pole": {"a": "foot", "b": "top", "r_a": 0.02, "r_b": 0.02}}
    for i in range(12):  # a curtain of chains, 4 mm wide, hanging from 1.3 m to 0.9 m (too short: the rim is 0.8)
        a = 2 * math.pi * i / 12
        x, y = 0.25 * math.cos(a), 0.25 * math.sin(a)
        joints[f"c{i}a"] = {"pos": [x, y, 1.3], "r": 0.004}
        joints[f"c{i}b"] = {"pos": [x, y, 0.9], "r": 0.004}
        bones[f"chain{i}"] = {"a": f"c{i}a", "b": f"c{i}b", "part": "chains", "tags": ["chain"]}
    spec = {"joints": joints, "bones": bones, "parts": {"chains": {"color": [0.7, 0.7, 0.7]}}}
    server.put_model("basket2", spec)
    plan = {"views": {"front": {"shapes": {
                "pole": {"capsule": [0, 0, 0, 1.37], "r": 0.02},
                "curtain": {"poly": [[-0.254, 0.8], [0.254, 0.8], [0.254, 1.3], [-0.254, 1.3]], "part": "chains"}}}},
            "close": 0.06,
            "dimensions": {"pole_top": {"of": "pole", "measure": "top", "value": 1.37},
                           "chain_bottoms": {"of": "chain", "measure": "bottom", "min": 0.78, "max": 0.82},
                           "curtain_d": {"part": "chains", "measure": "diameter", "value": 0.508, "tol": 0.005}}}
    server.set_plan("basket2", plan)
    img, text = server.check("basket2", resolution=160)
    top = re.search(r"pole_top\s+top of pole: ([0-9.]+)", text)
    assert top and abs(float(top.group(1)) - 1.39) < 0.003, text  # 1.37 + the joint's radius, measured exactly
    assert re.search(r"chain_bottoms .*: 0\.89\d .*<-- above", text), text  # the chains end 10 cm short
    assert re.search(r"curtain_d .*: 0\.50\d vs 0\.508", text) and "curtain_d" in text, text
    assert "[front: part chains, gaps closed 0.06 m]" in text and "[front] (parts body)" in text, text
    chains = float(re.search(r"part chains, gaps closed 0.06 m\] IoU ([0-9.]+)", text).group(1))
    assert 0.6 < chains < 0.9, text  # the curtain envelope, 10 cm short: not the 0.1 of bare wires
    assert "needs \"of\"" in _raises(server.set_plan, "basket2", {**plan, "dimensions": {"x": {"value": 1}}})


# Card "Views: say what blocks the line of sight before rendering, and offer the nearest eye that sees the target"
def test_camera_sight():
    from hifipushie import measure
    from hifipushie.spec import compile_prims
    spec = {"joints": {}, "bones": {}, "blobs": {
        "wall": {"at": [0, 0, 1], "shape": "box", "size": [0.6, 0.05, 1.0]},
        "statue": {"at": [0, 2, 0.5], "shape": "box", "size": [0.2, 0.2, 0.5], "part": "stone"}},
        "parts": {"stone": {"color": [0.6, 0.6, 0.6]}}}
    server.put_model("sight", spec)
    prims = compile_prims(spec)
    why = measure.sight(prims, [0, -2, 1.5], [0, 2, 0.5])  # the wall stands between
    assert "hidden by wall" in why and "nearest clear eye" in why, why
    assert measure.sight(prims, [2, -2, 1.5], [0, 2, 0.5]) == ""  # round the wall's end: seen (target inside)
    assert measure.sight(prims, [0, 4, 1.5], [0, 2.2, 0.5]) == ""  # a target on the statue's surface
    assert "eye is inside wall" in measure.sight(prims, [0, 0, 1.0], [0, 2, 0.5])
    info = server.look("sight", camera={"eye": [0, -2, 1.5], "target": [0, 2, 0.5]}, hide_parts=["body"], size=64)[1]
    assert "NOT SEEN" not in info, info  # the hidden part doesn't block
    info = server.look("sight", camera={"eye": [0, -2, 1.5], "target": [0, 2, 0.5]}, size=64)[1]
    assert "NOT SEEN: target hidden by wall" in info, info


# Card "Export: many-instance prefabs (chains) eat the budget..." (the budget floor; cards not done)
def test_min_triangles_lets_chains_go_below_the_floor():
    import ast
    from pathlib import Path
    from hifipushie import asset
    from hifipushie import asset_budget, asset_parts
    # blender_asset imports bpy: take its pure budgets() alone
    src = (Path(asset.__file__).with_name("blender_asset.py")).read_text()
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "budgets")
    ns: dict = {}
    exec(compile(ast.Module([fn], []), "budgets", "exec"), ns)
    budgets = ns["budgets"]
    # the disc basket: 30 chain copies, a tray, a pole; 8000 drawn triangles; chains weighted down to 0.4
    counts, faces = {"chain": 900, "tray": 2000, "pole": 800}, {"chain": 20000, "tray": 60000, "pole": 20000}
    weights, copies = {"chain": 0.4, "tray": 4, "pole": 4}, {"chain": 30}
    old = budgets(counts, faces, weights, 8000, {p: asset_budget.min_part(8000) for p in faces}, copies)
    assert old["chain"] * 30 >= 9000  # the incident: chains pinned at 300 a copy, whatever the weight
    floor = {"chain": asset_parts._min_triangles({"chain": {"min_triangles": 40}}, "chain"), "tray": 300, "pole": 300}
    new = budgets(counts, faces, weights, 8000, floor, copies)
    assert new["chain"] * 30 < 4000 and new["tray"] > old["tray"], (old, new)
    assert asset_parts._min_triangles({}, "chain") is None
    assert "min_triangles" in _raises(asset_parts._min_triangles, {"chain": {"min_triangles": -1}}, "chain")


# Card "Mesh exports report their own quality" (export_asset's part)
def test_mesh_quality():
    import numpy as np
    from skimage import measure as skm
    from hifipushie import asset, sdf
    from hifipushie import asset_quality
    from hifipushie.spec import compile_prims
    prims = compile_prims({"joints": {}, "bones": {}, "blobs": {"ball": {"at": [0, 0, 0], "size": [0.1, 0.1, 0.1]}}})
    g = sdf.evaluate(prims, 40)
    v, f, _, _ = skm.marching_cubes(g.field, 0.0)
    v = g.origin + v * g.voxel
    q = asset_quality.mesh_quality(v, f, prims)
    assert q["non_manifold_edges"] == 0 and q["open_edges"] == 0 and q["folds"] == 0, q
    assert q["err_mm_p99"] < g.voxel * 1000, q
    folded = np.concatenate([f, f[:1, ::-1]])  # one face doubled back on itself: a fin
    q2 = asset_quality.mesh_quality(v, folded)
    assert q2["non_manifold_edges"] == 3, q2
    fold = asset_quality.mesh_quality(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0.5, 0.3, 0]], float), np.array([[0, 1, 2], [1, 0, 3]]))
    assert fold["folds"] == 1 and fold["open_edges"] == 4, fold  # the second face lies back over the first
    assert asset_quality.mesh_quality(v, f[1:])["open_edges"] == 3
    # A torn / tangled patch can't ship silently (the golfer's hands, torn at the webs at rest, went out with "217
    # folded edges" in a log line nobody could place): faces turned against the field are counted, and clusters of
    # them and of folded edges are named by the model's nearest joint.
    if asset_quality.mesh_quality(v, f, prims)["turned"] > len(f) // 2:
        f = f[:, ::-1].copy()  # (skimage's winding against ours)
    q = asset_quality.mesh_quality(v, f, prims)
    assert q["turned"] == 0 and len(q["spots"]) == 0, q["turned"]
    spec = {"joints": {"palm": {"pos": [0.1, 0, 0], "r": 0.01}, "heel": {"pos": [-0.1, 0, 0], "r": 0.01}}}
    torn = f.copy()
    patch = np.flatnonzero(np.linalg.norm(v[f].mean(1) - [0.1, 0, 0], axis=1) < 0.03)
    assert len(patch) >= asset.DEFECT_CLUSTER
    torn[patch] = torn[patch][:, ::-1]
    q = asset_quality.mesh_quality(v, torn, prims)
    assert q["turned"] == len(patch) and q["folds"] > 0, (q["turned"], len(patch), q["folds"])
    where = asset_quality.defect_regions(q["spots"], spec)
    assert where and where[0][0] == "palm" and all(j != "heel" for j, _ in where), where
    assert asset_quality.defect_regions(q["spots"][:asset.DEFECT_CLUSTER - 1], spec) == []



# The lid fold's crease is designed, not a tear (2026-10-18 r12): after the wrap clamp the slit's roll still undercuts
# the slit (~50 / ~37 folded edges on Garrett / Tess, all on rings ring+1 / ring+2); mesh_quality must leave them out
def test_lid_fold_slit_designed():
    import numpy as np
    from hifipushie import gnm_fold
    from hifipushie import gnm_fold_mesh
    from hifipushie import asset_quality
    from hifipushie.base_identity import _gnm_data
    n = len(_gnm_data()["groups"]["skin_exterior"])
    cfg = {"amount": 1.0}
    ids = set(gnm_fold_mesh.slit_ids(cfg))
    m = asset_quality._slit_mask(cfg, n)
    assert len(ids) > 20 and set(np.flatnonzero(m).tolist()) == ids, (len(ids), int(m.sum()))
    t = gnm_fold.topo()
    ka = 5
    ch, ang = gnm_fold_mesh.chains_wrap(15.5, 12, gnm_fold.WRAP_MAX)
    roll = ch[ang <= 90.0][:, [ka + 1, ka + 2]].reshape(-1)
    assert m[roll].all() and m[t["mir"][roll]].all()   # the folding rings, both sides
    assert not asset_quality._slit_mask(None, n).any()
    assert asset_quality._designed_interior(None, np.zeros((3, 3)), lid_fold=cfg) is None


# Hand-shaping hair in Blender (2026-09-30): edits, deletions and Shift+D copies come back, and a regrow keeps them
def test_hair_pull_hand_locks():
    import numpy as np
    from hifipushie import hair_head, hair_look, hair_spec
    sc = hair_head.Scalp([0, 0, 1.7], np.full((180, 81), 0.1), {})
    old = hair_head.scalp
    hair_head.scalp = lambda name, spec=None: sc
    try:
        lk = {"tier": "drawn", "pts": [[0, 30, 0.0], [-40, 30, 0.01]], "width": 0.05, "thickness": 0.006}
        spec = {"hair": {"locks": {"sweep1": dict(lk), "sweep2": dict(lk), "g01": dict(lk, tier="gap")}}}
        moved = sc.point(np.array([0, -45.0]), np.array([30, 28.0]), np.array([0.0, 0.012]))
        got = {"sweep1": {"pts": moved.tolist(), "radius": [1, 1], "tilt": [0, 0.3], "inputs": {"Width": 0.07},
                          "hash": hair_spec.lock_hash(spec["hair"]["locks"]["sweep1"], sc)},
               "__deleted__": ["g01"],
               "__new__": {"sweep1_001": {"pts": moved.tolist(), "radius": [1, 1], "tilt": [0, 0],
                                          "inputs": {"Width": 0.04, "Thickness": 0.005}}}}
        log = []
        ch = hair_look.pull_locks(spec, "x", got, log)
        L = spec["hair"]["locks"]
        assert set(ch) == {"hair.sweep1", "hair.g01", "hair.sweep1_001"}, ch
        assert L["sweep1"]["hand"] and L["sweep1"]["width"] == 0.07 and L["sweep1"]["tilt"] == [0, 0.3]
        assert L["sweep1_001"]["tier"] == "hand" and L["sweep1_001"]["width"] == 0.04
        assert "g01" not in L and spec["hair"]["removed"] == ["g01"]
        assert "sweep2" in L and not L["sweep2"].get("hand")
        hair_spec.validate(spec)
    finally:
        hair_head.scalp = old


_LOCK_SCRIPT = r'''
import sys, json, bpy, numpy as np
sys.path.insert(0, SRC)
from hifipushie import blender_hair as bh
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob)
bh.material({})
cu = bpy.data.curves.new("k", "CURVE")
cu.dimensions = "3D"
sp = cu.splines.new("BEZIER")
sp.bezier_points.add(2)
for i, bp in enumerate(sp.bezier_points):
    bp.co = (0.0, -0.05 * i, 1.7 + 0.1 - 0.02 * i * i)
    bp.handle_left_type = bp.handle_right_type = "AUTO"
ob = bpy.data.objects.new("k", cu)
bpy.context.scene.collection.objects.link(ob)
mod = ob.modifiers.new("hp_lock", "NODES")
mod.node_group = bh.node_group()
bh._set_inputs(mod, {"Width": 0.05, "Thickness": 0.006, "Centre": (0.0, 0.0, 1.7)})
mod.node_group["hp_version"] = -1  # a scene built by an older version: the next sync rebuilds the group
bh.node_group()
width = bh.get_inputs(mod)["Width"]
dg = bpy.context.evaluated_depsgraph_get()
me = ob.evaluated_get(dg).to_mesh()
me.calc_loop_triangles()
P = np.array([[me.vertices[i].co[:] for i in t.vertices] for t in me.loop_triangles])
vol = float(np.einsum("ij,ij->i", P[:, 0], np.cross(P[:, 1], P[:, 2])).sum() / 6)
print("@@" + json.dumps({"width": width, "volume": vol}))
'''


def test_hair_lock_rebuild_keeps_inputs_and_winds_outward():
    """A node-group rebuild (VERSION bump) kept every lock's modifier values (it zeroed them: the next pull wrote
    width 0 into the spec), and the locks' faces wind outward (they wound inward: the glTF importer and engines
    cull back faces on a single-sided material, so the exported hair showed each lens's dark underside, near-black
    in EEVEE)."""
    import json as _json
    import subprocess
    from pathlib import Path
    import tempfile
    from hifipushie import render
    src = str(Path(__file__).resolve().parents[1] / "src")
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(f"SRC = {src!r}\n" + _LOCK_SCRIPT)
    r = subprocess.run([render.BLENDER, "-b", "--factory-startup", "--python", f.name], capture_output=True,
                       text=True, timeout=300)
    line = next((x for x in r.stdout.splitlines() if x.startswith("@@")), None)
    assert line, r.stdout[-1500:] + r.stderr[-1500:]
    got = _json.loads(line[2:])
    assert abs(got["width"] - 0.05) < 1e-6, got
    assert got["volume"] > 0, got


def test_hair_under_clumps_across_the_back():
    """2026-10-01: under clumps between back locks either side of az 180 were averaged across the front (a lock
    over the face), and a clump crossing 180 within itself too."""
    from hifipushie import hair_drawn
    c = [{"name": "bk1", "azel": [[175, 58], [179, 38], [181, 10], [181, -18]], "width": 0.08},
         {"name": "bk2", "azel": [[-140, 54], [-155, 34], [-163, 8], [-168, -20]], "width": 0.06},
         {"name": "sw1", "azel": [[30, 30], [0, 30]], "width": 0.05}, {"name": "sw2", "azel": [[40, 40], [0, 40]]}]
    u = hair_drawn._under_clumps(c, None, {"sw": False})
    assert [x["name"] for x in u] == ["bk1_bk2_under"], u
    az = (u[0]["azel"][0][0] + 360) % 360
    assert 150 < az < 220, u[0]["azel"]
    assert hair_drawn._under_clumps(c, None, 1.0)[0]["sink"] == 1.0


def test_hair_through_the_tools():
    """2026-10-01: hair was reachable only from Python. The tools exist, edit_model edits one lock's fields through a
    dotted kind ("hair.locks"), the validation names the bad key, the export/look keys the pipeline reads validate,
    and a stale scene copy that reads back as the spec's own lock is not reported."""
    from hifipushie import hair_head, hair_look, hair_spec
    for t in ("groom_hair", "look_hair", "hair_reference"):
        assert callable(getattr(server, t)), t
    assert "silhouette" in server.guide("hair").lower()
    lk = {"tier": "drawn", "pts": [[0, 30, 0.0], [-40, 30, 0.01]], "width": 0.05, "thickness": 0.006}
    spec = {"hair": {"locks": {"sweep1": dict(lk)}, "look": {"edge": 0.7, "root": 0.2}, "export": {"segments": 12}}}
    out = store.apply_ops(spec, [{"op": "set", "kind": "hair.locks", "name": "sweep1", "value": {"width": 0.07}},
                                 {"op": "set", "kind": "hair.groom", "name": "volume", "value": {"top": 0.04}}])
    assert out["hair"]["locks"]["sweep1"]["width"] == 0.07 and out["hair"]["locks"]["sweep1"]["pts"] == lk["pts"]
    assert out["hair"]["groom"]["volume"] == {"top": 0.04}
    hair_spec.validate(out)
    bad = store.apply_ops(spec, [{"op": "set", "kind": "hair.locks", "name": "sweep1", "value": {"wdth": 0.07}}])
    assert "wdth" in str(_exc(hair_spec.validate, bad))
    assert "stage" in str(_exc(hair_spec.validate, {"hair": {"stage": "clumps"}}))
    assert hair_spec.merge_patch({"a": {"b": 1, "c": 2}}, {"a": {"b": None, "d": 3}}) == {"a": {"c": 2, "d": 3}}
    import numpy as np
    sc = hair_head.Scalp([0, 0, 1.7], np.full((180, 81), 0.1), {})
    old = hair_head.scalp
    hair_head.scalp = lambda name, spec=None: sc
    try:
        s2 = {"hair": {"locks": {"sweep1": dict(lk, pts=[[0, 30, 0.0], [320, 30, 0.01]])}}}  # (azimuths read back 0..360)
        P = sc.point(np.array([0.0, -40.0]), np.array([30.0, 30.0]), np.array([0.0, 0.01]))
        got = {"sweep1": {"pts": P.tolist(), "radius": [1, 1], "tilt": [0, 0], "inputs": {}, "hash": "stale"}}
        log = []
        assert hair_look.pull_locks(s2, "x", got, log) == {} and not log, log
        got["sweep1"]["pts"] = sc.point(np.array([0.0, -50.0]), np.array([30.0, 30.0]), np.array([0.0, 0.01])).tolist()
        assert hair_look.pull_locks(s2, "x", got, log) == {} and "another version" in log[0], log
    finally:
        hair_head.scalp = old


def _exc(fn, *a):
    try:
        fn(*a)
    except Exception as e:
        return e
    return None


def test_hair_folds_regions_and_shared_lens():
    """2026-10-02 (hair silhouette round): a wide lock bent round a corner tighter than its half width crumpled into
    flakes along the part: `folds` must see it and `ease_bends` must take it out; outline rays are labelled by head
    region; a second figure in the same picture keeps the first's focal length (free, it ran off to infinity)."""
    import numpy as np
    from hifipushie import hair_drawn, hair_head, hair_spec, hair_trace
    from hifipushie import hair
    A, E = np.arange(0.0, 360.0, 2.0), np.arange(-70.0, 90.01, 2.0)
    sc = hair_head.Scalp([0.0, 0.0, 0.0], np.full((len(A), len(E)), 0.09), {})
    # an L on the top of a ball: 6 cm along, a right angle, 6 cm on; 3 cm wide (drawn paths are 40 points)
    xy = np.r_[np.c_[np.linspace(0.06, 0.0, 20), np.zeros(20)], np.c_[np.zeros(19), np.linspace(0.003, 0.06, 19)]]
    a, e = hair_drawn.top_to_azel(sc, xy)
    Q = hair_spec._catmull(sc.point(a, e, 0.0), 40)
    half = np.full(len(Q), 0.015)
    assert hair_drawn.bend_ratio(sc, Q, half).max() > 1.0
    lk = {"name": "L", "pts": Q[::10].tolist(), "inputs": {"Width": 0.03, "Root": 1.0, "Belly": 0.05, "Taper": 0.0}}
    assert "L" in hair_spec.folds(sc, [lk])
    assert hair_drawn.bend_ratio(sc, hair_drawn.ease_bends(sc, Q, half), half).max() < hair.BEND_EASE + 0.05
    assert list(hair_trace.region_of([0, 60, -60, 130, -130, 180, 10], [0, 0, 0, 0, 0, 0, 70])) == \
        ["front", "side.L", "side.R", "back.L", "back.R", "back", "top"]


def test_hair_hairline_edge_round3():
    """2026-10-02 (hair round 3, workspace/hair_r3): the hairline read as jagged and torn. The underlayer's rim was a
    staircase of grid cells across the line (its rows now follow the hairline); a clump laid with `to_hairline` keeps
    its edge on the line; the rendered edge is measured (`front_edge`: a sawtooth is rough, a clean line isn't); one
    drawn clump is patched by name without resending the list."""
    import numpy as np
    from hifipushie import hair
    from hifipushie import hair_drawn, hair_groom, hair_head, hair_lockmesh, hair_spec, hair_trace
    A, E = np.arange(0.0, 360.0, 2.0), np.arange(-70.0, 90.01, 2.0)
    sc = hair_head.Scalp([0.0, 0.0, 0.0], np.full((len(A), len(E)), 0.09), {})
    g = hair_groom._merge(hair.GROOM, {})
    line = hair_groom.hairline(sc, g)
    V, F = hair_lockmesh.cap_mesh(sc, g, 0.002)
    a, e, _ = sc.coords(V)
    on = np.abs(e - hair_groom._line_at(line, a)) < 1e-3  # a row of vertices exactly on the line, every column
    assert len(np.unique(np.round(a[on]))) >= 359
    # a clump laid on the hairline: its edge (half width 15 mm) 2 mm inside, all along
    q = np.c_[np.linspace(40, -40, 40), np.full(40, hair_groom._line_at(line, 0.0) + 15.0)]
    Q = hair_spec._catmull(sc.point(q[:, 0], q[:, 1], 0.0), 40)
    Q2 = hair_drawn._to_hairline(sc, line, Q, np.full(len(Q), 0.015), 0.002)
    a2, e2 = hair.az_el(Q2 - sc.C)
    d = hair_groom.inside(sc, line, a2, e2)
    assert np.abs(d - 0.017).max() < 0.001, d
    # front_edge: a straight traced line over a mask whose edge is clean, then sawtoothed
    W = 400
    cam = {"crop": [0, 0, W, W]}
    tr = {"hairline": [[50, 200], [350, 200]], "landmarks": {"x": [200, 300]}}
    yy, xx = np.mgrid[0:W, 0:W]
    clean = yy < 200
    saw = yy < 200 + 6 * (((xx // 10) % 2) * 2 - 1)
    fc, fs = hair_trace.front_edge(cam, tr, clean, 0.5), hair_trace.front_edge(cam, tr, saw, 0.5)
    assert fc["rough_mm"] < 0.3 and fs["rough_mm"] > 1.0 and fs["tooth_mm"] > 2.0, (fc, fs)
    out = hair_spec.merge_patch([{"name": "a1", "width": 1}, {"name": "a2", "width": 2}, {"name": "b", "width": 3}],
                           {"a*": {"root": 0.1}, "b": None, "c": {"width": 4}})
    assert out == [{"name": "a1", "width": 1, "root": 0.1}, {"name": "a2", "width": 2, "root": 0.1},
                   {"name": "c", "width": 4}], out


def test_older_makehuman_pack_still_opens_a_male_body():
    """2026-10-05 (s0urc3 BLOCKER): the makehuman pack grew (female targets, rigs/default_weights.mhw) and every
    runner still holding the older pack failed to open ANY MakeHuman model: `assets.pack` wanted all 99 files. A
    male body needs none of the new ones; a female one says which file and how to fetch it; a rig without the
    hand-made weights falls back to distance weights with a WARNING; the text reaches a tool's caller."""
    import os
    import tempfile
    from pathlib import Path
    from hifipushie import assets, makehuman, rig_template
    try:
        full = assets.pack("makehuman")
    except FileNotFoundError as e:
        print("skipped:", str(e)[:60])
        return
    keep_env, keep_cache = os.environ.get("HIFIPUSHIE_ASSETS"), dict(makehuman._CACHE)
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp) / "makehuman"
        for f in assets.manifest()["makehuman"]["files"]:  # the pack as it was before fba835a
            if "-female-" in f["path"] or f["path"] == makehuman.WEIGHTS:
                continue
            (old / f["path"]).parent.mkdir(parents=True, exist_ok=True)
            os.symlink(full / f["path"], old / f["path"])
        try:
            os.environ["HIFIPUSHIE_ASSETS"] = tmp
            makehuman._CACHE.clear()
            b = makehuman.body({"age": 45, "weight": 0.6, "height": 1.8})  # male (the default): loads
            assert b is not None
            try:
                assets.pack("makehuman")  # the whole pack is still reported incomplete when asked for whole
                raise AssertionError("an incomplete pack passed the full check")
            except FileNotFoundError:
                pass
            for params in ({"age": 30, "sex": 0.0}, {"age": 30, "sex": 0.5}):
                try:
                    makehuman.body(params)
                    raise AssertionError("a female body loaded without its targets")
                except FileNotFoundError as e:
                    text = mcp_app._error_text(e)
                    assert "hifipushie-assets fetch makehuman" in text and "sex" in text and "-female-" in text, text
            assert makehuman.weights() is None
            spec = {"base": {"body": {"source": "makehuman", "age": 45}}}
            note = rig_template.weights_note(spec)
            assert note and note.startswith("WARNING") and "fetch makehuman" in note and "DISTANCE" in note, note
            assert rig_template.weights_note({**spec, "rig": {"weights": "distance"}}) is None  # asked for: no warning
            assert rig_template.weights_note({"joints": {}}) is None
        finally:
            makehuman._CACHE.clear()
            makehuman._CACHE.update(keep_cache)
            if keep_env is None:
                os.environ.pop("HIFIPUSHIE_ASSETS", None)
            else:
                os.environ["HIFIPUSHIE_ASSETS"] = keep_env
    assert rig_template.weights_note({"base": {"body": {"source": "makehuman"}}}) is None  # the full pack: no warning


def test_hidden_faces_are_cut_inside_the_rim():
    """Faces buried in another part are dropped only a rim's width in from what shows (asset_hidden._deep_hidden): cut right
    at the line where a shirt goes under, its hem was a ragged edge a triangle deep."""
    import numpy as np
    from hifipushie import asset_hidden
    x = np.linspace(0, 0.1, 101)
    V = np.stack([x, 0 * x, 0 * x], 1)
    hidden = x > 0.05
    deep = asset_hidden._deep_hidden(V, hidden, np.zeros(len(V), int), rim=0.012)
    assert not deep[x < 0.0615].any() and deep[x > 0.0625].all(), x[deep].min()
    # per part: another part's visible vertices next to it keep nothing
    part = (np.arange(len(V)) % 2).astype(int)
    hid2 = hidden | (part == 1)
    deep2 = asset_hidden._deep_hidden(V, hid2, part, rim=0.012)
    assert deep2[part == 1].all() and not deep2[(part == 0) & (x < 0.061)].any()


def test_rented_sims_need_an_explicit_opt_in():
    """dress-garrett 2026-10-15: model_body(simulate=True) in a measuring script built a layered garment's under garment
    and submitted it to the rented fleet, twice. A rented submit now needs cloth_job.submitting() or HP_SUBMIT_SIMS=1;
    free remotes (have.sh: the broker's pulled results) are never gated."""
    import os, tempfile
    from pathlib import Path
    from hifipushie import cloth_job
    sent = []
    real = cloth_job.run_external
    cloth_job.run_external = lambda jd, b, p, t, cmd=None, **kw: sent.append(cmd) or ({}, [])
    old = {k: os.environ.get(k) for k in ("HIFIPUSHIE_ZOZO_REMOTE", "HIFIPUSHIE_GPU", "HP_SUBMIT_SIMS")}
    try:
        os.environ.pop("HP_SUBMIT_SIMS", None)
        jd = Path(tempfile.mkdtemp()) / "sim"
        jd.mkdir()  # (a job with no pattern, so the pattern gate (eacfe6c4) lets it through: this tests the opt-in)
        (jd / cloth_job.GATE_FILE).write_text('{"pattern": null}')
        for remote, gpu in (("/x/spikes/gpu_cloth/bundle.sh", ""), ("", "bundle"), ("/x/remote.sh --box a", "")):
            os.environ["HIFIPUSHIE_ZOZO_REMOTE"] = remote
            os.environ["HIFIPUSHIE_GPU"] = gpu
            try:
                cloth_job.run_zozo(jd, lambda *_: None)
                raise AssertionError(f"{remote or gpu}: submitted without an opt-in")
            except cloth_job.SimNotSubmitted:
                pass
            with cloth_job.submitting():
                cloth_job.run_zozo(jd, lambda *_: None)
        assert len(sent) == 3, sent
        assert not cloth_job.may_submit()  # the opt-in ends with its block
        os.environ["HP_SUBMIT_SIMS"] = "1"
        cloth_job.run_zozo(jd, lambda *_: None)
        os.environ.pop("HP_SUBMIT_SIMS")
        os.environ["HIFIPUSHIE_ZOZO_REMOTE"] = "/mnt/data/x/have.sh"  # the broker's results: free, never gated
        cloth_job.run_zozo(jd, lambda *_: None)
        assert len(sent) == 5, sent
    finally:
        cloth_job.run_external = real
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_start_self_check_catches_a_crushed_sheet_not_a_fold():
    """dress-garrett 2026-10-15, shirt s7 (frame 0, "ccd failed (toi 0)"): the back's armhole started CRUSHED, a vertex
    0.22 mm off its own sheet, facing the same way; the body preflight passed it. A crease (lapel roll: the sheet back on
    itself, facing the other way, 0.04 mm in dg_j8, which ran) and fold rows are not faults."""
    import numpy as np
    from hifipushie import cloth_job
    n = 6  # a flat 6 x 6 grid of 10 mm squares, one piece
    g = np.stack(np.meshgrid(np.arange(n), np.arange(n), indexing="ij"), -1).reshape(-1, 2) * 0.01
    F = []
    for i in range(n - 1):
        for j in range(n - 1):
            a, b, c, d = i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1
            F += [(a, b, c), (a, c, d)]
    F = np.array(F)
    uv = g.copy()
    X = np.c_[g, np.zeros(len(g))]
    base = dict(X=X, F=F, piece=np.zeros(len(X), int), uv=uv, fold=np.zeros(len(X)))
    assert cloth_job.start_self_check(base)["ok"]
    # crushed in plane: vertex (2, 2) pushed 0.3 mm short of the far side of a triangle it doesn't belong to
    Xc = X.copy()
    Xc[2 * n + 2, :2] = [0.0297, 0.0297]  # next to the triangle (3,3)-(3,4)... diagonal: inside its neighbour's cell
    r = cloth_job.start_self_check(dict(base, X=Xc))
    assert not r["ok"] and r["pairs"][0][0] < 1.0, r
    # a crease: the grid folded back onto itself along row 3 (facing the other way), 0.3 mm apart: not a fault
    Xf = X.copy()
    top = g[:, 0] > 0.0305
    Xf[top, 0] = 0.06 - g[top, 0]
    Xf[top, 2] = 0.0003
    r = cloth_job.start_self_check(dict(base, X=Xf))
    assert r["ok"], r["pairs"][:3]
    # the same crush ON a fold row's ring is a designed fold's business: not counted
    fo = np.zeros(len(X)); fo[2 * n + 2] = 0.8
    assert cloth_job.start_self_check(dict(base, X=Xc, fold=fo))["ok"]
    # the real starts, when this machine has them (workspace caches are not in the repo): s7 refused, j8 / j12 passed
    import os
    c = os.path.expanduser("~/dev/hifipushie/workspace/_cache/cloth/")
    # + dress-tess's knit sweater starts s30 / s31 that ran (186 / 194 pairs at 0.0 mm before the seam exemption: a
    # one-piece sleeve tube's underarm seam placed closed)
    for job, ok in (("job_59811cc701ce1e71", False), ("job_b02017380c494b19", True), ("job_f16cb8554d8a4585", True),
                    ("job_36691414a12d4957", True), ("job_de98b675f1d137fa", True)):
        if os.path.exists(c + job + "/sim/in.npz"):
            assert cloth_job.start_self_check(dict(np.load(c + job + "/sim/in.npz")))["ok"] == ok, job



def test_start_self_check_knows_a_pleat_sewn_through_its_cuff():
    """A pleat's two sides are sewn to the same cuff vertex, not to each other: they meet at 0 mm and that is the
    pleat, not a crush (October's shirt ran from such pairs). Without the cuff the same meeting is a crush."""
    import numpy as np
    from hifipushie import cloth_job
    n = 7  # a strip of 7 columns x 3 rows, 10 mm apart; columns 4.. slid back so column 4 lands on column 2
    g = np.stack(np.meshgrid(np.arange(n), np.arange(3), indexing="ij"), -1).reshape(-1, 2) * 0.01
    F = [t for i in range(n - 1) for j in range(2)
         for t in ((i * 3 + j, i * 3 + 3 + j, i * 3 + 4 + j), (i * 3 + j, i * 3 + 4 + j, i * 3 + 1 + j))]
    X = np.c_[g, np.zeros(len(g))]
    far = g[:, 0] > 0.035
    X[far, 0] -= 0.02
    X[far, 2] = 0.002 * g[far, 1] / 0.01  # touching along the sewn row only
    X[9:12, 2] = 0.01  # the pleat's own fold stands up between
    cuff = np.array([[0.02, -0.01, 0], [0.03, -0.01, 0], [0.02, 0.0, 0.0]])
    a = dict(X=np.r_[X, cuff], F=np.array(F + [(21, 22, 23)]), piece=np.r_[np.zeros(21, int), np.ones(3, int)],
             uv=np.r_[g, cuff[:, :2]], fold=np.zeros(24))
    sewn = np.array([[6, 23], [12, 23]])  # column 2 and column 4, row 0, both to the cuff's vertex
    loose = {(p[1]) for p in cloth_job.start_self_check(a)["pairs"]}
    assert 12 in loose or 6 in loose
    held = {(p[1]) for p in cloth_job.start_self_check(dict(a, sew=sewn))["pairs"]}
    assert not held & {6, 12}, held


def test_start_self_check_lets_a_tube_close_on_its_own_seam():
    """A one-piece tube (a knit sleeve) placed with its seam closed: each sewn edge vertex sits ON the faces at its
    partner's side, 0 mm off, facing the same way. The seam closing is not a crush (dress-tess s30 / s31 ran with
    186 / 194 such pairs); the same vertex on a face NOT next to its partner is still caught."""
    import numpy as np
    from hifipushie import cloth_job
    n = 12
    th = np.linspace(0, 2 * np.pi, n + 1)  # the last column lands on the first: the seam
    X, uv = [], []
    for j in range(3):
        for i in range(n + 1):
            X.append([0.05 * np.cos(th[i]), 0.05 * np.sin(th[i]), 0.03 * j])
            uv.append([0.05 * th[i], 0.03 * j])
    X, uv = np.array(X), np.array(uv)
    idx = lambda i, j: j * (n + 1) + i
    F = []
    for j in range(2):
        for i in range(n):
            F += [[idx(i, j), idx(i + 1, j), idx(i + 1, j + 1)], [idx(i, j), idx(i + 1, j + 1), idx(i, j + 1)]]
    F = np.array(F)
    sew = np.array([[idx(0, j), idx(n, j)] for j in range(3)])
    base = {"X": X, "F": F, "piece": np.zeros(len(X), int), "uv": uv, "sew": sew}
    assert not cloth_job.start_self_check(dict(base, sew=np.zeros((0, 2), int)))["ok"]  # unexempted: seam pairs
    assert cloth_job.start_self_check(base)["ok"]


def test_preflight_skips_the_self_check_on_fine_settles():
    """dress-garrett 2026-10-15 (j14): a fine settle starts from a sim's REST, cloth folded on itself at the contact
    gap (the fine settles that ran read 39-55 crushed pairs), so the preflight's self check is for first sims only; the
    body clearance floor is 2 mm for a first sim, 1 mm for a fine settle."""
    import numpy as np
    from hifipushie import cloth_job
    n = 6
    g = np.stack(np.meshgrid(np.arange(n), np.arange(n), indexing="ij"), -1).reshape(-1, 2) * 0.01
    F = []
    for i in range(n - 1):
        for j in range(n - 1):
            a, b, c, d = i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1
            F += [(a, b, c), (a, c, d)]
    F = np.array(F)
    X = np.c_[g, np.zeros(len(g))]
    X[2 * n + 2, :2] = [0.0297, 0.0297]  # the crushed vertex of test_start_self_check_catches_a_crushed_sheet_not_a_fold
    bV = np.array([[0, 0, -0.0015], [0.05, 0, -0.0015], [0, 0.05, -0.0015]])  # a body triangle 1.5 mm under the cloth
    arr = dict(X=X, F=F, piece=np.zeros(len(X), int), uv=g.copy(), fold=np.zeros(len(X)), bodyV=bV,
               bodyT=np.array([[0, 1, 2]]))
    r = cloth_job.preflight(arr, {"mode": "sim"})
    assert not r["ok"] and r["body_pairs"] > 0 and not r["self"]["ok"], r
    r = cloth_job.preflight(arr, {"mode": "fine_settle"})
    assert r["ok"] and r["self"] is None and r["body_pairs"] == 0 and abs(r["body_mm"] - 1.5) < 0.01, r
    r = cloth_job.preflight(dict(arr, bodyV=bV - [0, 0, 0.0035]), {"mode": "sim"})  # body 5 mm away: only the crush
    assert not r["ok"] and r["body_pairs"] == 0 and not r["self"]["ok"], r

def test_set_in_sleeve_is_set_by_its_underarm_notch():
    """dress-garrett j15: a jacket cap lower than its armhole was laid from the crown, its underarm above the armhole
    bottom, through the bodice; the crossing loop then sent it 10 cm down the arm (the aligned under sleeve twice that).
    cloth._sleeve_notches moves the anchor sleeve down so its underarm point is level with the bodice point it is sewn
    to, never up (a high cap keeps its crown at the shoulder point)."""
    import types
    import numpy as np
    from hifipushie import cloth
    names = ["front", "top", "under"]
    pcs = {"front": {"wrap": {"to": "torso"}}, "top": {"wrap": {"to": "arm.L"}},
           "under": {"wrap": {"to": "arm.L", "align": ["a", "top", "b"]}}}
    uv = np.array([[0.0, 0.0], [0.0, 0.20], [0.0, 0.05]])  # front's armhole bottom; top's crown; under's underarm
    M = {"piece": np.array([0, 1, 2]), "uv": uv, "points": {"under:underarm": 2, "top:capTop": 1}, "sew": np.array([[2, 0]])}
    body = types.SimpleNamespace(J={"shoulder.L": np.array([0.2, 0, 1.4]), "elbow.L": np.array([0.2, 0, 1.1])})
    for t_bottom, want in ((0.20, 0.05), (0.10, 0.0)):
        X = np.array([[0.25, 0.0, 1.4 - t_bottom], [0, 0, 0], [0, 0, 0]])
        placed = {"top": {"t": lambda Q: 0.0 + (0.20 - Q[..., 1])}, "under": {"t": lambda Q: 0.0 + (0.20 - Q[..., 1])}}
        got = cloth._sleeve_notches(M, body, X, names, pcs, placed, uv)
        assert set(got) == {"top"} and abs(got["top"] - want) < 1e-9, (t_bottom, got)


def test_aligned_under_sleeve_is_not_pushed_out_alone():
    """dress-garrett j15: a two-piece sleeve's under sleeve (wrap "align" to its top sleeve) was pushed out round the
    arm by its corner at the armpit, 59 -> 121 mm, while the top stayed at 88: both sleeve seams started 120 mm open.
    The push-out rounds move only the sleeve pieces that own their cylinder."""
    import numpy as np
    from hifipushie import cloth
    names = ["front", "top", "under"]
    pcs = {"front": {"wrap": {"to": "torso"}}, "top": {"wrap": {"to": "arm.L"}},
           "under": {"wrap": {"to": "arm.L", "align": ["usF", "top", "tsF"]}}}
    M = {"names": names, "piece": np.array([0, 1, 2]), "uv": np.zeros((3, 2)), "stitch": np.zeros((0, 2), int)}
    pid = M["piece"]
    got = cloth._sleeve_push_out(M, names, pcs, np.array([0.05, 0.0, 0.02]), pid, 0.0015)
    assert got == {}, got  # the torso is never pushed out round an arm; the aligned under sleeve not alone
    got = cloth._sleeve_push_out(M, names, pcs, np.array([0.0, 0.004, 0.02]), pid, 0.0015)
    assert set(got) == {"top"} and abs(got["top"] - 0.005) < 1e-9, got


def test_preflight_fails_a_start_past_the_strain_limiter():
    """dress-garrett 2026-10-15: the base-hps jacket j15 failed at frame 0 ("ccd failed (toi 0)", strain limiting toi
    0): 3.47% of its triangles started over the 5% limit, above the runner's 3% start_over, so none got a local
    limit. The preflight replays cloth_zozo's limits: over 3% fails, under it passes (local limit)."""
    import numpy as np
    from hifipushie import cloth_job
    n = 20
    gx, gy = np.meshgrid(np.arange(n + 1) * 0.01, np.arange(n + 1) * 0.01)
    uv = np.c_[gx.ravel(), gy.ravel()]
    idx = lambda i, j: i * (n + 1) + j
    F = np.array([t for i in range(n) for j in range(n)
                  for t in ((idx(i, j), idx(i, j + 1), idx(i + 1, j + 1)), (idx(i, j), idx(i + 1, j + 1), idx(i + 1, j)))])
    cfg = {"placement": "smooth", "pieces": ["front"], "made": [], "strain_limit": 0.05}

    def start(rows):  # the first `rows` rows of cells stretched 20% across
        X = np.c_[uv, np.zeros(len(uv))]
        X[:, 0] *= np.where(uv[:, 1] < rows * 0.01 - 1e-9, 1.2, 1.0)
        return {"X": X, "F": F, "uv": uv, "piece": np.zeros(len(uv), int), "bodyV": np.zeros((3, 3)) + 9,
                "bodyT": np.array([[0, 1, 2]])}
    a = cloth_job.start_strain_check(start(0), cfg)
    assert a["ok"] and a["over"] == 0, a
    b = cloth_job.start_strain_check(start(1), cfg)  # one row of 20: ~2.5-5% of the faces? count says
    many = cloth_job.start_strain_check(start(4), cfg)  # 4 of 20 rows: far over 3%
    assert not many["ok"] and not many["local"] and many["past"] == many["over"] > 0, many
    assert b["over_frac"] <= 0.03 or not b["ok"], b
    few = dict(cfg, start_over=0.5)  # the same start under a looser rule: local limit, passes
    assert cloth_job.start_strain_check(start(4), few)["ok"]
    assert cloth_job.start_strain_check(start(4), dict(cfg, placement="placed"))["ok"]  # rest = start: n/a
    assert not cloth_job.preflight(start(4), cfg)["ok"]

def test_cloth_render_base_colour_prefers_the_basecolor_map():
    """dress-tess a35: the jeans' gold J-stitch rendered dark: blender_cloth._material used the greyscale shade map x the
    flat colour whenever a shade map existed, so the basecolor PNG (colour + coloured thread) never reached a render."""
    import ast
    from pathlib import Path
    src = (Path(__file__).parent.parent / "src/hifipushie/blender_cloth.py").read_text()
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "base_source")
    ns = {}
    exec(compile(ast.Module([fn], []), "blender_cloth", "exec"), ns)  # (blender_cloth imports bpy: the helper alone)
    bs = ns["base_source"]
    assert bs({"shade": "s.png", "basecolor": "b.png"}) == "basecolor"
    assert bs({"shade": "s.png"}) == "shade" and bs({}) is None and bs(None) is None
    print("ok base colour source")


def test_start_through_the_under_garment_is_refused():
    """dress-tess dc20 at straighten 0.5: the coat sleeve, laid on the half-bent arm, started INSIDE the sweater sleeve
    at the elbow crook; the clearing pass pushed under-garment hits away on the side they were on (further in, onto the
    arm: 0.43 -> 0.77 mm) and the standoff guard refused it only after that. cloth.start_through_under finds draped
    cloth on the body's side of the under garment's cloth before any clearing (the build refuses it with a message).
    Here: an arm (closed tube), a sweater sleeve 6 mm off it, a coat sleeve 12 mm off; the coat dipped to 3 mm over a
    patch is through, the coat as laid is not."""
    import numpy as np
    from hifipushie import cloth

    def tube(r, nz=24, nt=32, z0=0.0, z1=0.3, caps=False):
        th = np.linspace(0, 2 * np.pi, nt, endpoint=False)
        zs = np.linspace(z0, z1, nz)
        V = np.array([[r * np.cos(t), r * np.sin(t), z] for z in zs for t in th])
        F = []
        for i in range(nz - 1):
            for j in range(nt):
                a, b, c, d = i * nt + j, i * nt + (j + 1) % nt, (i + 1) * nt + j, (i + 1) * nt + (j + 1) % nt
                F += [[a, b, d], [a, d, c]]  # wound outward
        if caps:
            V = np.r_[V, [[0, 0, z0], [0, 0, z1]]]
            lo, hi = len(V) - 2, len(V) - 1
            for j in range(nt):
                F += [[lo, (j + 1) % nt, j], [hi, (nz - 1) * nt + j, (nz - 1) * nt + (j + 1) % nt]]
        return V, np.array(F)

    bV, bT = tube(0.04, caps=True, z0=-0.05, z1=0.35)
    uV, uT = tube(0.046)
    uT = uT[:, ::-1]  # (an under garment's cloth is wound as its pattern lies: either way)
    cV, cT = np.r_[bV, uV], np.r_[bT, uT + len(bV)]
    X, F = tube(0.052, z0=0.02, z1=0.28)
    th = np.arctan2(X[:, 1], X[:, 0])
    M = {"names": ["sleeve.L"], "piece": np.zeros(len(X), np.int64), "uv": X[:, :2] * 0 + np.c_[th, X[:, 2]], "F": F}
    free = np.ones(len(X), bool)
    assert cloth.start_through_under(X, M, free, cV, cT, len(bT)) == {}
    Xd = X.copy()
    patch = (np.abs(th) < 0.5) & (np.abs(X[:, 2] - 0.15) < 0.04)  # the elbow crook dips inside the sweater
    Xd[patch, :2] *= 0.043 / 0.052
    hit = cloth.start_through_under(Xd, M, free, cV, cT, len(bT))
    assert "sleeve.L" in hit and hit["sleeve.L"][0] >= patch.sum() * 0.8, (hit, patch.sum())
    assert 2.5 < hit["sleeve.L"][1] < 3.5, hit  # 3 mm inside the sweater's cloth
    # cloth just outside (0.5 mm off the sweater, the standoff guard's business) is not through
    Xn = X.copy()
    Xn[patch, :2] *= 0.0465 / 0.052
    assert cloth.start_through_under(Xn, M, free, cV, cT, len(bT)) == {}


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and (len(sys.argv) < 2 or any(a in name for a in sys.argv[1:])):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:  # noqa: BLE001
                fails += 1
                import traceback
                traceback.print_exc()
                print("FAIL", name, e)
    sys.exit(1 if fails else 0)
