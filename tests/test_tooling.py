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
