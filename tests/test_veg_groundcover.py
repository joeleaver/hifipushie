"""Groundcover grade (veg_groundcover): cards, maps and files, from synthetic bakes (no Blender)."""
import json
import os
import struct

import numpy as np
import pytest

from hifipushie import veg_export, veg_groundcover as g


def _fake_bake(R=0.3, H=0.5, seasons=("summer", "winter")):
    """Renders as Blender would hand them: a few vertical 'blades' (opaque strips) per card, normals facing the camera."""
    frames = g.plane_frames(R, H)
    out = {}
    for si, se in enumerate(seasons):
        fr = []
        for fi, f in enumerate(frames):
            w, h = f["px"]
            al = np.zeros((h, w, 4), np.float32)
            for k in range(3):
                x = int(w * (0.3 + 0.2 * k)) + fi % 3
                top = int(h * (0.2 + 0.25 * si))  # (winter lower: lying)
                al[top:, x:x + 1, 3] = 1.0
            al[..., :3] = np.where(al[..., 3:] > 0, [0.3, 0.6, 0.2], 0)
            nb = np.zeros((h, w, 4), np.float32)
            nb[..., :3] = (np.asarray(f["back"]) * 0.5 + 0.5)
            nb[..., 3] = al[..., 3]
            sh = np.ones((h, w, 4), np.float32)
            u8 = lambda a_: (a_ * 255 + 0.5).astype(np.uint8)
            fr.append({"albedo": u8(al), "normal": u8(nb), "shade": u8(sh)})
        out[se] = fr
    return {"R": R, "H": H, "frames": frames, "renders": out}


def _glb(path):
    raw = open(path, "rb").read()
    jl = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20:20 + jl]), raw[20 + jl + 8:]


def _acc(G, binp, i):
    a = G["accessors"][i]
    bv = G["bufferViews"][a["bufferView"]]
    n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    dt = np.float32 if a["componentType"] == 5126 else np.uint32
    return np.frombuffer(binp, dt, a["count"] * n, bv.get("byteOffset", 0)).reshape(a["count"], n)


@pytest.fixture(scope="module")
def B():
    return g.build({"clump": True, "spec": {}}, baked=_fake_bake())


def test_tiers_are_scatter_cheap(B):
    tris = [len(t["F"]) for t in B["tiers"]]
    assert 200 <= tris[0] <= 800, tris
    assert 30 <= tris[-1] <= 80, tris
    assert tris[0] > tris[1] > tris[2]


def test_front_and_back_mirror_the_normal_map(B):
    C = B["tiers"][0]
    w = C["TAN"][:, 3]
    assert set(np.unique(w)) == {-1.0, 1.0} and (w > 0).sum() == (w < 0).sum()
    # normals lean up, each face's toward its own side (mirror images through the card); tangents square to them
    assert (C["N"][:, 2] > 0.6).all()
    fr0 = [f for f in g.plane_frames(0.3, 0.5) if f["tier"] == 0 and not f["top"]][0]
    n_v = (C["V"].shape[0] // 2) // len([f for f in g.plane_frames(0.3, 0.5) if f["tier"] == 0 and not f["top"]])
    nf, nb_ = C["N"][:n_v], C["N"][n_v:2 * n_v]
    b = fr0["back"]
    assert np.allclose(nb_, nf - 2 * (nf @ b)[:, None] * b[None], atol=1e-6)
    assert np.abs((C["N"] * C["TAN"][:, :3]).sum(1)).max() < 1e-6
    # front faces wind counter-clockwise about +back: their geometric normal agrees with the card's front
    V, F = C["V"], C["F"]
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    front = w[F[:, 0]] > 0
    nb = np.cross(fn[front][0], fn[~front][0])
    assert np.linalg.norm(nb) < 1e-9  # (back faces are the front's reversed)
    assert np.dot(fn[front][0], fn[~front][0]) < 0


def test_export_files_contract_and_seasons(tmp_path, B):
    T = {"clump": True, "spec": {"species": "meadow_grass"}}
    c = g.export(T, str(tmp_path), "gc", built=B)
    names = sorted(os.path.basename(f) for f in c["files"])
    assert names == ["gc.glb", "gc_LOD0.glb", "gc_LOD1.glb", "gc_LOD2.glb", "gc_seasons.json"]
    sj = json.load(open(tmp_path / "gc_seasons.json"))
    assert sj["contract"]["version"] == veg_export.CONTRACT >= 10
    assert [e["slot"] for e in sj["slot_list"]] == ["foliage"]
    assert "TANGENT" in sj["slot_list"][0]["channels"] and "TEXCOORD_1" in sj["slot_list"][0]["channels"]
    assert sj["variants"] == ["summer", "winter"]
    for se in ("summer", "winter"):
        f = sj["seasons"][se]["foliage"]
        assert f["alphaMode"] == "MASK" and not f["doubleSided"] and "file" in f["baseColorTexture"] and "file" in f["normalTexture"]
    assert sj["seasons"]["summer"]["foliage"]["baseColorTexture"]["file"] != sj["seasons"]["winter"]["foliage"]["baseColorTexture"]["file"]
    G, binp = _glb(tmp_path / "gc_LOD2.glb")
    p = G["meshes"][0]["primitives"][0]
    uv = _acc(G, binp, p["attributes"]["TEXCOORD_0"])
    assert (uv >= 0).all() and (uv <= 1).all()
    assert len(_acc(G, binp, p["indices"])) // 3 == c["lods"][2]["triangles"]
    G, _ = _glb(tmp_path / "gc.glb")
    assert "MSFT_lod" in G["extensionsUsed"] and G["extras"]["hifipushie_plant"]["grade"] == "groundcover"


def test_fern_is_refused():
    from hifipushie import vegetation_grow
    T = vegetation_grow.grow({"species": "fern"})
    with pytest.raises(ValueError, match="no groundcover grade for fern"):
        g.build(T, ["summer"])
