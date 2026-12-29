"""Face shapes (faceshapes.py, kits.face.mouth.interior, export_asset(face_shapes=...)): the mouth interior the kit
builds, the shapes on a meshed goblin (which parts move, where, the closed neutral) and the GLB round trip (target
names and counts per part, vertex counts equal to the neutral, deltas zero where nothing moves, sparse accessors
decoded back to what was written). Meshes with our own mesher only: no Blender.

Run: uv run python tests/test_face_shapes.py   (or pytest)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="hp-faceshapes-")
os.environ["HIFIPUSHIE_HOME"] = _TMP  # before hifipushie.store reads it

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from hifipushie import asset, faceshapes, store  # noqa: E402
from hifipushie import asset_glb, asset_split
from hifipushie import faceshapes_apply, faceshapes_face, faceshapes_gnm
from hifipushie.spec import SpecError, compile_prims  # noqa: E402

store.HOME = Path(_TMP)
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "goblin_talk.json"
_PARTS: dict = {}


def _spec() -> dict:
    return json.loads(EXAMPLE.read_text())


def _parts() -> dict:
    """The goblin's export parts as the low poly would carry them, but straight from our mesher (the slit's part at
    the face shapes' voxel): verts, corner_vert, per-corner normal/tangent/uv/sign, atlas 0."""
    if _PARTS:
        return _PARTS
    spec = _spec()
    fine = faceshapes_face.Face(spec).voxels()
    ctx = asset_split.split(spec, 96, True, [], min_share=1, voxels=fine)
    path = asset_split.mesh_parts(ctx, Path(_TMP) / "high.npz")
    with np.load(path) as z:
        V, F, P, names = z["verts"], z["faces"], z["part"], [str(n) for n in z["part_names"]]
    for i, pn in enumerate(names):
        keep = np.flatnonzero(P == i)
        remap = np.full(len(V), -1)
        remap[keep] = np.arange(len(keep))
        tri = remap[F[np.all(P[F] == i, axis=1)]]
        v = V[keep].astype(np.float64)
        n = faceshapes.vertex_normals(v, tri)
        cv = tri.ravel()
        t = np.cross(n[cv], [0.0, 0.0, 1.0])
        t[np.linalg.norm(t, axis=1) < 1e-6] = [1.0, 0.0, 0.0]
        _PARTS[pn] = {"verts": v, "corner_vert": cv, "normal": n[cv].astype(np.float32),
                      "tangent": (t / np.linalg.norm(t, axis=1, keepdims=True)).astype(np.float32),
                      "uv": np.zeros((len(cv), 2), np.float32), "sign": np.ones(len(cv), np.float32), "atlas": 0}
    return _PARTS


def test_needs_interior():
    spec = _spec()
    del spec["kits"]["face"]["mouth"]["interior"]
    try:
        faceshapes_face.Face(spec)
    except SpecError as e:
        assert "interior" in str(e)
    else:
        raise AssertionError("a face without a mouth interior can't take face shapes")
    try:
        faceshapes_apply.names_of(["jawOpen", "visemeAA"])
    except SpecError as e:
        assert "visemeAA" in str(e)
    else:
        raise AssertionError("unknown names are refused")


def test_shapes_on_the_goblin():
    parts = {pn: dict(p) for pn, p in _parts().items()}
    before = {pn: p["verts"].copy() for pn, p in parts.items()}
    log = []
    got = faceshapes_apply.apply(_spec(), parts, True, log)
    names = faceshapes_apply.names_of(True)
    assert len(names) == 54 and names[-2:] == ["jawOpen_mouthClose", "jawOpen_mouthSmile"]  # all 52 ARKit names + the correctives
    assert set(got) == {"body", "teeth", "tongue", "eyes"}, got  # the eyeballs: only eyeLook*
    assert all(got[pn] == names for pn in got)
    E = parts["eyes"]["shapes"]
    assert all(np.abs(E[nm][0]).max() == 0 for nm in names if not nm.startswith("eyeLook"))
    assert all(np.abs(E[nm][0]).max() > 1e-3 for nm in names if nm.startswith("eyeLook"))
    face = faceshapes_face.Face(_spec())
    body = parts["body"]
    S = body["shapes"]
    assert list(S) == names
    # nothing moves away from the face: hands, feet, the back of the head
    far = np.linalg.norm(before["body"] - face.M, axis=1) > 3 * face.width + 2 * face.R
    for nm, (d, n0, n1) in S.items():
        assert d.shape == before["body"].shape and n0.shape == n1.shape == d.shape
        assert np.abs(d[far]).max() == 0.0, nm
        assert nm.startswith("eyeLook") or nm == "jawOpen_mouthSmile" or np.abs(d).max() > 1e-4, f"{nm} moves nothing"  # (jawOpen_mouthSmile: the GNM path only)
    _no_shared_offset(S)
    # mouthClose alone barely moves (A2F drives it with the jaw shut); the corrective does the closing
    assert np.linalg.norm(S["mouthClose"][0], axis=1).max() < 0.2 * np.linalg.norm(S["jawOpen_mouthClose"][0], axis=1).max()
    # the neutral closed the slit: lip vertices moved toward the parting line (half the slit, then the seal: what
    # was left open, at most a lip radius each), nothing else
    moved = np.linalg.norm(body["verts"] - before["body"], axis=1)
    assert 0.3 * face.slit < moved.max() <= 0.51 * face.slit + face.lip + 1e-6, moved.max()
    assert moved[far].max() == 0.0
    L = face.local(before["body"])
    up_lip = (moved > 0.2 * face.slit) & (L["h0"] > 0)
    lo_lip = (moved > 0.2 * face.slit) & (L["h0"] < 0)
    assert up_lip.sum() > 10 and lo_lip.sum() > 10
    assert ((body["verts"][up_lip] - before["body"][up_lip]) @ face.up < 0).all()
    assert ((body["verts"][lo_lip] - before["body"][lo_lip]) @ face.up > 0).all()
    # jawOpen: the chin goes down, the forehead stays
    d = S["jawOpen"][0]
    chin = (L["u"] < 0.3) & (L["h0"] < -2 * face.lip) & (L["back"] < face.thick)
    brow = (L["u"] < 0.3) & (L["h0"] > 0.5 * face.R)
    assert (d[chin] @ face.up).mean() < -0.3 * face.width * np.sin(face.open), (d[chin] @ face.up).mean()
    assert np.abs(d[brow]).max() < 1e-9
    # left is the creature's left (+X here)
    sl = S["mouthSmileLeft"][0]
    xs = (before["body"] - face.M) @ face.side
    assert np.abs(sl[xs < -0.3 * face.W2]).max() < 1e-9 and np.abs(sl[xs > 0.5 * face.W2]).max() > 1e-3
    # teeth: the lower row rides the jaw, the upper row never moves
    t = parts["teeth"]
    dj = t["shapes"]["jawOpen"][0]
    up_row = face.local(before["teeth"])["h0"] > 0.5 * face.bag[2]
    assert np.abs(dj[up_row]).max() == 0.0 and np.abs(dj).max() > 1e-3
    assert np.abs(t["shapes"]["mouthSmileLeft"][0]).max() == 0.0
    # the tongue comes out past the lips
    to = parts["tongue"]["shapes"]["tongueOut"][0]
    tip = (parts["tongue"]["verts"] + to) @ face.out
    assert tip.max() > face.M @ face.out, (tip.max(), face.M @ face.out)


# ---- seeing the mouth from the front (numpy rays: the closed neutral, teeth, combos) ----------------------------

def _front_hits(geo: dict, face, xs, zs, yaw: float = 0.0):
    """Rays into the face from in front of the mouth (screen x across, z up; yaw deg turns the view about the up
    axis): per (z, x) the first hit's part ('' = none) and its triangle index in that part."""
    a = np.radians(yaw)
    d = np.cos(a) * -face.out + np.sin(a) * face.side
    sx = np.cross(d, face.up)
    P, names, tid = [], [], []
    for pn, (V, T) in geo.items():
        keep = np.flatnonzero(np.linalg.norm(V[T].mean(1) - face.M, axis=1) < 2 * face.width)
        P.append(V[T[keep]] - face.M)
        names += [pn] * len(keep)
        tid.append(keep)
    P = np.concatenate(P)
    P = np.stack([P @ sx, P @ face.up, P @ d], -1)
    names, tid = np.array(names), np.concatenate(tid)
    # only triangles over the ray grid (the goblin's body has ~240k near the mouth: rays x all of them ran out of memory)
    lo, hi = P[..., :2].min(1), P[..., :2].max(1)
    over = (hi[:, 0] >= xs.min()) & (lo[:, 0] <= xs.max()) & (hi[:, 1] >= zs.min()) & (lo[:, 1] <= zs.max())
    P, names, tid = P[over], np.r_[names[over], [""]], np.r_[tid[over], [-1]]
    best = np.full((len(zs), len(xs)), len(P))
    order = np.argsort(lo[over][:, 1])  # one row of rays at a time, against the triangles spanning its height
    los, his = lo[over][order, 1], hi[over][order, 1]
    px = xs[:, None]
    for r, z in enumerate(zs):
        cand = order[:np.searchsorted(los, z, "right")]
        cand = cand[his[:np.searchsorted(los, z, "right")] >= z]
        if not len(cand):
            continue
        Q = P[cand]

        def cr(p, q, z=z):
            return (q[None, :, 0] - p[None, :, 0]) * (z - p[None, :, 1]) - (q[None, :, 1] - p[None, :, 1]) * (px - p[None, :, 0])
        w0, w1, w2 = cr(Q[:, 1], Q[:, 2]), cr(Q[:, 2], Q[:, 0]), cr(Q[:, 0], Q[:, 1])
        inside = ((w0 >= 0) & (w1 >= 0) & (w2 >= 0)) | ((w0 <= 0) & (w1 <= 0) & (w2 <= 0))
        area = w0 + w1 + w2
        area = np.where(np.abs(area) < 1e-18, 1e-18, area)
        dep = np.where(inside, (w0 * Q[None, :, 0, 2] + w1 * Q[None, :, 1, 2] + w2 * Q[None, :, 2, 2]) / area, np.inf)
        j = dep.argmin(1)
        best[r] = np.where(np.isfinite(dep[np.arange(len(j)), j]), cand[j], len(P))
    return names[best], tid[best]


def _posed(parts: dict, weights: dict) -> dict:
    out = {}
    w = faceshapes.playback(weights)
    for pn, p in parts.items():
        V = np.asarray(p["verts"], float).copy()
        for k, a in w.items():
            if a and k in (p.get("shapes") or {}):
                V = V + a * p["shapes"][k][0]
        out[pn] = (V, p["corner_vert"].reshape(-1, 3))
    return out


def _interior_shown(geo: dict, face, inner, yaw: float = 0.0, dz: float = 5e-5) -> np.ndarray:
    """Per column across the mouth (to its corners), how much of the mouth's inside shows from the front (m): rays
    near the parting line that hit the teeth, tongue, nothing, or skin that was inside the mouth as meshed (`inner`:
    per body triangle, the slit's walls and the bag)."""
    # (turned, the mouth spans less of the screen: past it the rays miss the head's edge)
    xs = np.linspace(-face.W2, face.W2, 121) * (1.0 if not yaw else 0.92 * np.cos(np.radians(yaw)))
    zs = np.arange(-2 * face.lip, 2 * face.lip, dz)
    zl = np.interp(np.abs(xs) / face.W2, face.su, face.sz)
    who, tri = _front_hits(geo, face, xs, zs + 0.0, yaw)
    near = np.abs(zs[:, None] - zl[None]) < 2 * face.lip
    bad = (who != "body") | inner[np.where(who == "body", tri, 0)]
    return (bad & near).sum(0) * dz


def _inner(face, Xm, T) -> np.ndarray:
    L = face.local(Xm)
    return (L["back"][T].mean(1) > 0.5 * face.thick) & (L["u"][T].max(1) < 1.0)  # (past the corners: the cheek)


def test_neutral_sealed():
    """The neutral's lips meet along the whole line, corners too: from the front and from either side no inside of
    the mouth shows (<= 0.3 mm per column; Garrett's neutral showed a ~1 mm slit and 5-7 mm open corners), and the
    seal measured again on the result finds nothing left to close."""
    parts = {pn: dict(p) for pn, p in _parts().items()}
    Xm, T = parts["body"]["verts"].copy(), parts["body"]["corner_vert"].reshape(-1, 3)
    faceshapes_apply.apply(_spec(), parts, ["jawOpen", "mouthClose"], [])
    face = faceshapes_face.Face(_spec())
    inner = _inner(face, Xm, T)
    for yaw in (0.0, -30.0, 30.0):
        shown = _interior_shown(_posed(parts, {}), face, inner, yaw)
        assert shown.max() <= 0.0003, (yaw, shown.max(), np.flatnonzero(shown > 0.0003))
    # the open mouth still opens onto the inside
    assert _interior_shown(_posed(parts, {"jawOpen": 0.5}), face, inner).max() > 0.5 * face.lip
    # along the slit (to its end, 0.92 of the half width; past it the lips are one surface)
    face.seal(Xm, parts["body"]["verts"], T)
    mids, r = face.sealed
    assert r[np.abs(mids) <= 0.92].max() <= 0.0003, r.max()


def test_clothes_take_no_shapes():
    """Only the face's own skin (and parts listed in face_shapes.parts) takes the skin's shapes: a collar under the
    chin stays still (transferred by distance, Garrett's collar followed his jaw 31 mm)."""
    base = _parts()
    body = base["body"]
    face = faceshapes_face.Face(_spec())
    L = face.local(body["verts"])
    T = body["corner_vert"].reshape(-1, 3)
    chin = (L["h0"][T].mean(1) < -2 * face.lip) & (L["h0"][T].mean(1) > -0.8 * face.R) & (L["u"][T].mean(1) < 1.0)
    used = np.unique(T[chin])
    remap = np.full(len(body["verts"]), -1)
    remap[used] = np.arange(len(used))
    V = body["verts"][used] - face.out * 0.004  # a collar 4 mm in front of the chin
    cv = remap[T[chin]].ravel()
    n = faceshapes.vertex_normals(V, cv.reshape(-1, 3))[cv].astype(np.float32)
    collar = {"verts": V, "corner_vert": cv, "normal": n, "tangent": n.copy(), "uv": np.zeros((len(cv), 2), np.float32),
              "sign": np.ones(len(cv), np.float32), "atlas": 0}
    for opt_in in (False, True):
        spec = _spec()
        if opt_in:
            spec["face_shapes"] = {"parts": ["collar"]}
        parts = {pn: dict(p) for pn, p in base.items()} | {"collar": dict(collar)}
        got = faceshapes_apply.apply(spec, parts, ["jawOpen", "mouthSmileLeft", "tongueOut"], [])
        if not opt_in:
            assert "collar" not in got and not parts["collar"].get("shapes")
            assert np.array_equal(parts["collar"]["verts"], V)
            assert "body" in got
        else:
            assert "collar" in got and np.abs(parts["collar"]["shapes"]["jawOpen"][0]).max() > 1e-3


def test_glb_round_trip():
    parts = {pn: dict(p) for pn, p in _parts().items()}
    faceshapes_apply.apply(_spec(), parts, ["jawOpen", "mouthSmileLeft", "eyeBlinkLeft", "tongueOut"], [])
    png = Path(_TMP) / "flat.png"
    Image.new("RGBA", (4, 4), (128, 128, 255, 255)).save(png)
    glb = Path(_TMP) / "goblin.glb"
    asset_glb.write_glb(glb, "goblin", parts, [("0", {"basecolor": png, "orm": png, "normal": png, "specular": png})])
    got = faceshapes_apply.read_glb(glb)
    assert set(got) == set(parts)
    for pn, p in parts.items():
        g = got[pn]
        if not p.get("shapes"):  # parts that don't move carry no targets at all
            assert g["names"] == [] and g["targets"] == [], pn
            continue
        assert g["names"] == list(p["shapes"]) and g["weights"] == [0.0] * len(g["names"])
        assert len(g["targets"]) == len(g["names"])
        pos, nrm, tan, uv, idx, src = asset_glb._gltf_vertices(p)
        assert g["count"] == len(pos)
        for name, t in zip(g["names"], g["targets"]):
            assert t["POSITION"].shape == (len(pos), 3) and t["NORMAL"].shape == (len(pos), 3)
            want = p["shapes"][name][0][src] @ asset._Z_TO_Y.T
            assert np.abs(t["POSITION"] - want).max() < 1e-6, (pn, name)
            # where nothing round a vertex moves, neither does its normal
            tri = p["corner_vert"].reshape(-1, 3)
            mv = np.abs(p["shapes"][name][0]).max(1) > 0
            loud = np.zeros(len(mv), bool)
            loud[tri[mv[tri].any(1)].ravel()] = True
            quiet = ~loud[src]
            assert not quiet.any() or np.abs(t["NORMAL"][quiet]).max() < 1e-6, (pn, name)
            assert not mv.any() or np.abs(t["NORMAL"][~quiet]).max() > 0, (pn, name)
    assert np.abs(got["teeth"]["targets"][1]["POSITION"]).max() == 0.0  # mouthSmileLeft: teeth stay


def _no_shared_offset(S: dict):
    """No vertex moves by one identical offset in every mouth shape (a baked-in neutral mismatch: round 2's GNM
    lower lids took the eyeball push in all 23)."""
    mouth = [k for k in S if k.startswith("mouth")]
    stack = np.stack([S[k][0] for k in mouth])
    spread = np.linalg.norm(stack - stack[0], axis=2).max(0)
    mag = np.linalg.norm(stack[0], axis=1)
    shared = (mag > 1e-3) & (spread < 1e-4)
    assert shared.sum() == 0, f"{shared.sum()} vertices move identically in all {len(mouth)} mouth shapes"


def test_focus_warp():
    """The decimation's focus warp (focuswarp.py) is undone exactly, magnifies near a sphere and leaves far points."""
    from hifipushie import focuswarp
    S = [[0.0, 0.0, 0.0, 0.02, 2.0], [0.03, 0.0, 0.0, 0.02, 2.0], [0.0, 0.05, 0.0, 0.06, 1.5]]
    P = np.random.default_rng(0).uniform(-0.1, 0.1, (5000, 3))
    Q = focuswarp.warp(P, S)
    assert np.abs(focuswarp.unwarp(Q, S) - P).max() < 1e-9
    a = focuswarp.warp(np.array([[0.001, 0, 0], [0.002, 0, 0]]), S[:1])
    assert abs(np.linalg.norm(a[1] - a[0]) - 0.002) < 1e-4  # 2x at the centre
    far = np.array([[1.0, 1.0, 1.0]])
    assert np.abs(focuswarp.warp(far, S) - far).max() < 1e-12


def _lid_line(face, V, d, s, nb=10):
    """A blink's lid line on a mesh: (gap per bin across the middle 84% of the eye, m: the upper margin's lowest
    vertex minus the lower margin's highest, + = an open slit; the lower margin's roughness against a parabola)."""
    lm = np.asarray(face.head["lm68"], float)
    ev = face.eyes[s]
    c, r = np.asarray(ev["c"], float), float(ev["r"])
    ci, co = faceshapes._mirror_ids([42, 45], s)
    pairs = list(zip(faceshapes._mirror_ids([43, 44], s), faceshapes._mirror_ids([47, 46], s)))
    side = lm[co] - lm[ci]
    width = float(np.linalg.norm(side))
    side = side / width
    up = face.up - side * (face.up @ side)
    up /= np.linalg.norm(up)
    out = np.cross(side, up)
    out = out if out @ face.out > 0 else -out
    mid = 0.5 * (lm[ci] + lm[co])
    u, h0, f0 = (V - mid) @ side, (V - mid) @ up, (V - c) @ out
    ku = [-0.5 * width] + [float((0.5 * (lm[a] + lm[b]) - mid) @ side) for a, b in pairs] + [0.5 * width]
    kh = [0.0] + [float((0.5 * (lm[a] + lm[b]) - mid) @ up) for a, b in pairs] + [0.0]
    o = np.argsort(ku)
    upper = h0 > np.interp(u, np.array(ku)[o], np.array(kh)[o])
    rad = np.linalg.norm(V - c, axis=1)
    zone = (np.abs(u) < 0.42 * width) & (rad < 1.9 * r) & (f0 > 0.3 * r) & (rad > r + 2e-4)
    hp = h0 + d @ up
    edges = np.linspace(-0.42 * width, 0.42 * width, nb + 1)
    bi = np.clip(np.searchsorted(edges, u) - 1, 0, nb - 1)
    lo_u, hi_l = np.full(nb, np.nan), np.full(nb, np.nan)
    for k in range(nb):
        a, b = zone & upper & (bi == k), zone & ~upper & (bi == k)
        if a.any() and b.any():
            lo_u[k], hi_l[k] = hp[a].min(), hp[b].max()
    ok = np.isfinite(lo_u)
    bc = 0.5 * (edges[1:] + edges[:-1])
    rough = float(np.std(hi_l[ok] - np.polyval(np.polyfit(bc[ok], hi_l[ok], 2), bc[ok])))
    return (lo_u - hi_l)[ok], rough


def test_blink_lids_meet():
    """2026-10-05: a blink's lids must meet on one smooth line on a LOW POLY (GnmFace._lid_seal). Unsealed, each
    margin vertex lands at its own height (the lids overlap by up to 5 mm in one place and gape in the next: a ragged
    line with dark slots). The first seal then parked the margins ~0.5 mm either side of the line it had drawn: a
    1.2 mm slit along the whole eye (gap +0.4 .. +1.5 mm), which is what still showed. Measured on the head mesh and
    on it decimated to a third, the density of a 40k export's face. Slow (the head is built); skipped without GNM."""
    got = _gnm()
    if got is None:
        print("skip: no GNM asset pack ($HIFIPUSHIE_ASSETS)")
        return
    import pyfqmr
    spec, face = got
    h = face.head
    V = np.asarray(h["verts"], float)
    T = np.array([(f[0], f[j], f[j + 1]) for f in h["faces"] for j in range(1, len(f) - 1)])
    sp = pyfqmr.Simplify()
    sp.setMesh(V, T)
    sp.simplify_mesh(target_count=int(len(T) * 0.3), aggressiveness=5, preserve_border=True, verbose=False)
    v2, f2, _ = sp.getMesh()
    names = ["eyeBlinkLeft", "eyeBlinkRight"]
    keep = faceshapes.LID_SEAL
    try:
        for X, F in ((V, T), (np.asarray(v2, float), np.asarray(f2))):
            n0 = faceshapes.vertex_normals(X, F)
            faceshapes.LID_SEAL = False
            raw = face.displacements(X, X, n0, "skin", names)
            faceshapes.LID_SEAL = True
            D = face.displacements(X, X, n0, "skin", names)
            for s in ("Left", "Right"):
                g0, r0 = _lid_line(face, X, raw[f"eyeBlink{s}"], s)
                g1, r1 = _lid_line(face, X, D[f"eyeBlink{s}"], s)
                assert len(g1) >= 8, (s, len(g1))
                assert g1.max() < 0.0006, (s, "an open slit between the lids", g1.max())
                # the upper lid is MEANT to pass the lower lid's line by LID_OVER (a seal, no slit), and by LID_SAG
                # more mid-eye (the closed lid's line dips over the globe): more than half a millimetre past that is
                # a fault
                assert g1.min() > -(faceshapes.LID_OVER + faceshapes.LID_SAG + 0.0005), (s, "the lids cross", g1.min())
                assert np.ptp(g1) < 0.4 * np.ptp(g0), (s, "no tidier than unsealed", np.ptp(g1), np.ptp(g0))
                assert r1 < 0.00025 and r1 < r0, (s, "the lid line is ragged", r1, r0)
                # the seal only moves the lids: nothing past the eye's own neighbourhood
                far = np.linalg.norm(X - face.eyes[s]["c"], axis=1) > 2.2 * face.eyes[s]["r"]
                assert np.abs(D[f"eyeBlink{s}"][far] - raw[f"eyeBlink{s}"][far]).max() < 1e-9
    finally:
        faceshapes.LID_SEAL = keep


def test_blink_seal_leaves_the_cheek():
    """2026-10-07 (s0urc3's Garrett, 20k export): the lid seal sheared the skin UNDER each eye into a sawtooth:
    neighbouring cheek vertices 7-22 mm below the eye rose 0.25, -0.13, 2.40, 0.43, ... 5.24 mm. On a coarse low
    poly most of the seal's bins across the eye hold no margin vertex, so a bin's "highest lower-lid vertex" was a
    cheek vertex, lifted to the lid line; and every vertex's share was its blink travel over its margin's (~1 mm
    on a lower lid: noise). Now margins are found by their lid's edge and the share falls off with distance from
    the margin. On the head mesh decimated to a game face's density: nothing under the lower lid's reach moves,
    and the sealed blink is no more uneven (`faceshapes_apply.unevenness`) than the unsealed one. Also the spec switch."""
    got = _gnm()
    if got is None:
        print("skip: no GNM asset pack ($HIFIPUSHIE_ASSETS)")
        return
    import pyfqmr
    spec, face = got
    h = face.head
    V = np.asarray(h["verts"], float)
    T = np.array([(f[0], f[j], f[j + 1]) for f in h["faces"] for j in range(1, len(f) - 1)])
    names = ["eyeBlinkLeft", "eyeBlinkRight"]
    keep, opts = faceshapes.LID_SEAL, face.lid_seal
    try:
        for share in (0.3, 0.1, 0.05):
            sp = pyfqmr.Simplify()
            sp.setMesh(V, T)
            sp.simplify_mesh(target_count=int(len(T) * share), aggressiveness=5, preserve_border=True, verbose=False)
            v2, f2, _ = sp.getMesh()
            X, F = np.asarray(v2, float), np.asarray(f2)
            n0 = faceshapes.vertex_normals(X, F)
            faceshapes.LID_SEAL = False
            raw = face.displacements(X, X, n0, "skin", names)
            faceshapes.LID_SEAL = True
            D = face.displacements(X, X, n0, "skin", names)
            first, Fw, _ = faceshapes_apply.weld(X, F)
            for s in ("Left", "Right"):
                nm = f"eyeBlink{s}"
                ev = face.eyes[s]
                # (12 mm under the eye's centre on the 24.4 mm ball this stylised head had; with GNM's own ball, 4 %
                # larger and not seated back, the lower lid's margin lies that much lower: half a radius)
                below = (X - ev["c"]) @ face.up < -max(0.012, 0.5 * ev["r"])
                ch = np.linalg.norm(D[nm] - raw[nm], axis=1)
                assert ch.max() > 2e-4, (share, s, "the seal did nothing")
                assert ch[below].max() < 1e-4, (share, s, "the seal moved the cheek", ch[below].max())
                # (at the margins themselves the seal is steep on purpose: the band drawn onto the line; s0urc3's
                # region is the skin from 6.5 mm under the eye's centre)
                under = (((X - ev["c"]) @ face.up < -0.0065) & (np.linalg.norm(X - ev["c"], axis=1) < 0.045))[first]
                u0 = faceshapes_apply.unevenness(X[first], Fw, raw[nm][first], under)
                u1 = faceshapes_apply.unevenness(X[first], Fw, D[nm][first], under)
                assert u1[0] < max(u0[0] + 0.06, 0.12), (share, s, "the sealed blink is jagged under the eye", u1, u0)
                if share < 0.3:  # (a game face's density: the whole shape under the export log's limit)
                    off = face.off_margins(nm, X[first])
                    assert faceshapes_apply.unevenness(X[first], Fw, D[nm][first], off)[0] < 0.75 * faceshapes.UNEVEN_LIMIT, (share, s)
        # a spike reads as one: one vertex moved 3 mm alone
        d = np.zeros_like(X)
        d[np.argmin(np.linalg.norm(X - face.eyes["Left"]["c"] + 0.02 * face.up, axis=1))] = 0.003 * face.up
        assert faceshapes_apply.unevenness(X[first], Fw, d[first])[0] > faceshapes.UNEVEN_LIMIT
        # spec.face_shapes.lid_seal: false = the basis's own blink; a wrong key is refused
        face.lid_seal = faceshapes.lid_seal_options(False)
        off = face.displacements(X, X, n0, "skin", names)
        assert np.abs(off["eyeBlinkLeft"] - raw["eyeBlinkLeft"]).max() < 1e-12
        face.lid_seal = faceshapes.lid_seal_options(0.5)
        half = face.displacements(X, X, n0, "skin", names)
        a = np.linalg.norm(half["eyeBlinkLeft"] - raw["eyeBlinkLeft"], axis=1).max()
        assert 0 < a < np.linalg.norm(D["eyeBlinkLeft"] - raw["eyeBlinkLeft"], axis=1).max()
        try:
            faceshapes.lid_seal_options({"amont": 1})
            raise AssertionError("a misspelt lid_seal key passed")
        except SpecError:
            pass
    finally:
        faceshapes.LID_SEAL, face.lid_seal = keep, opts


GNM_EXAMPLE = EXAMPLE.with_name("gnm_talk.json")


def _gnm():
    """The gnm_talk head (MakeHuman body, GNM head) and its anatomy; None without the GNM asset pack."""
    from hifipushie import assets, base
    try:
        assets.path("gnm", base.GNM)
    except Exception:
        return None
    spec = json.loads(GNM_EXAMPLE.read_text())
    return spec, faceshapes_apply.face_of(spec)


def test_gnm_head_shapes():
    """On a GNM head the shapes are GNM's expression basis carried onto the mesh: tried on the head mesh itself
    (as the low poly), its jaw's interior by the jaw's rigid motion. Slow (~3 min: the MakeHuman body and the GNM
    head are built); skipped without the GNM pack."""
    got = _gnm()
    if got is None:
        print("skip: no GNM asset pack ($HIFIPUSHIE_ASSETS)")
        return
    spec, face = got
    assert isinstance(face, faceshapes_gnm.GnmFace)
    h = face.head
    V = np.asarray(h["verts"], float)
    T = np.array([(f[0], f[j], f[j + 1]) for f in h["faces"] for j in range(1, len(f) - 1)])
    # the neutral closes the parted lips: inner lip landmarks meet
    lm = h["lm68"]
    face.neutral(V, "skin")
    close, _ = face._onto(lm, face._gnm["close"])
    gap0 = np.linalg.norm(lm[62] - lm[66])
    gap1 = np.linalg.norm(lm[62] + close[62] - lm[66] - close[66])
    assert gap0 > 0.002 and gap1 < 0.35 * gap0, (gap0, gap1)
    n0 = faceshapes.vertex_normals(V, T)
    names = faceshapes_apply.names_of(True)
    D = face.displacements(V, V, n0, "skin", names)
    assert list(D) == names
    _no_shared_offset({k: (d,) for k, d in D.items()})
    # mouth shapes stay below the lower lids, lid/brow shapes above the nose's base (the basis's regions reach
    # further: jawOpen moved the forehead, mouth shapes the under-eye skin)
    h = (V - face.M) @ face.up
    hl = np.mean([(lm[i] - face.M) @ face.up for i in (40, 41, 46, 47)])
    hn = (lm[33] - face.M) @ face.up
    for nm, d in D.items():
        m = np.linalg.norm(d, axis=1)
        if faceshapes.family(nm) == "mouth":
            assert m[h > hl].max() < 1e-4, (nm, m[h > hl].max())
        elif faceshapes.family(nm) == "eye":
            assert m[h < hn].max() < 1e-4, (nm, m[h < hn].max())
    # A2F's stress combos keep the lips apart and the chin in (rig report 2026-10-02: 29 mm crossing, 17 mm bulge)
    lips_up = [51, 61, 62, 63]
    lips_lo = [57, 65, 66, 67]
    chin = [7, 8, 9]
    for combo in ("CL alone", "warm f31", "PK+CL+JO", "RL+SL", "PK+RL", "JO+RL"):
        w = faceshapes.playback(faceshapes.COMBOS[combo])
        dl = sum(v * face._onto(lm, face._gnm["dW"][k])[0] for k, v in w.items() if k in face._gnm["dW"])
        P = lm + dl
        cross = max(float((P[lo] - P[u]) @ face.up) for u, lo in zip(lips_up, lips_lo))
        assert cross < 0.0015, (combo, cross)
        no_jaw = dl - w.get("jawOpen", 0) * face._onto(lm, face._gnm["dW"]["jawOpen"])[0]
        assert max(float(no_jaw[i] @ face.out) for i in chin) < 0.004, (combo, no_jaw[chin])
    on, _ = face._onto(lm, face._gnm["dW"]["jawOpen"])
    assert on[8] @ face.up < -0.02 and abs(on[27] @ face.up) < 0.002  # the chin drops, the nose bridge stays
    # left is the head's own left (+X), and the right shape mirrors it
    sl, _ = face._onto(lm, face._gnm["dW"]["mouthSmileLeft"])
    sr, _ = face._onto(lm, face._gnm["dW"]["mouthSmileRight"])
    assert sl[54] @ face.up > 0.003 and sl[54] @ face.up > 2 * (sl[48] @ face.up)
    # (relative: the smile is GNM's expression prototype split per side on the head's own, slightly asymmetric
    # identity: the corners move ~25 mm and differ by ~5%, which an absolute 0.5 mm can't hold)
    assert np.allclose(sl[54] * [-1, 1, 1], sr[48], rtol=0.08, atol=5e-4), (sl[54], sr[48])
    # a blink never sinks the skin into the eyeball: no deeper than its clearance, or than the neutral already sits
    # (the neutral lower lids are a hair inside it; pushing them out to the clearance was round 2's under-eye leak)
    for s in ("Left", "Right"):
        ev = face.eyes[s]
        X = V + D[f"eyeBlink{s}"]
        r0 = np.linalg.norm(V - ev["c"], axis=1)
        near = r0 < 1.6 * ev["r"]
        floor = np.minimum(ev["r"] + 0.0005, r0[near]) - 1e-6
        assert (np.linalg.norm(X[near] - ev["c"], axis=1) >= floor).all()
    # far from the face (the back of the head, the neck) nothing moves (brows do pull the forehead a little)
    eyes = 0.5 * (face.eyes["Left"]["c"] + face.eyes["Right"]["c"])
    far = (np.linalg.norm(V - face.M, axis=1) > 0.16) & (np.linalg.norm(V - eyes, axis=1) > 0.12)
    worst = max(((float(np.abs(d[far]).max()), k) for k, d in D.items()))
    assert far.sum() > 100 and worst[0] < 2e-4, worst
    # the tongue rides the jaw and comes out past the lips
    tp = [p for p in compile_prims(spec) if p.name == "face_tongue"][0]
    tv = tp.params["c"] + np.array([[0, 0, 0], [0, -tp.params["size"][1], 0]])
    Dt = face.displacements(tv, tv, np.zeros_like(tv), "tongue", ["jawOpen", "tongueOut"])
    assert Dt["jawOpen"][0] @ face.up < -0.005
    assert (tv[1] + Dt["tongueOut"][1]) @ face.out > face.M @ face.out


def test_jaw_leaves_the_body_under_the_neck():
    """2026-10-12 (headbody; a regression of GNM's own mouth, 75a6a10): away from the face the jaw's rigid move was
    laid on x 1.0 instead of x the jaw weight. Meant for GNM's teeth and tongue, it ran on the SKIN too: every body
    vertex under the neck moved 25.9 mm with jawOpen, and the export's rigid_near (whatever a face shape moves is
    head) then weighted the whole trunk 1.0 to the Head bone: a head turn carried the chest, a neck bend tore it away.
    On a GNM-mouth head: no skin vertex under the neck moves with jawOpen (by index on the one mesh's own quads, and
    by projection as a decimated low poly gets them), and the trunk's Head weight after rigid_near is 0."""
    try:
        from hifipushie import assets
        assets.path("gnm", "gnm/shape/data/versions/v3_0/gnm_head.npz")
    except Exception as err:
        print("skipped:", str(err)[:80])
        return
    from hifipushie import humans
    from hifipushie import retopo_wrap
    from hifipushie import rig as rigmod
    from hifipushie import rig_head, rig_report
    sp = humans.spec(age=40, sex=1.0, seed=3, skin=False, source="human")  # (no interior key: GNM's own mouth)
    sp.setdefault("parts", {}).setdefault("body", {})["topology"] = "wrap"
    r = retopo_wrap.wrap(sp, log=[])
    V, L, S, gnm = r["verts"], r["loops"], r["sizes"], np.asarray(r["gnm"])
    st = np.r_[0, np.cumsum(S)[:-1]]
    T = np.array([(L[a], L[a + j], L[a + j + 1]) for a, k in zip(st, S) for j in range(1, k - 1)])
    face = faceshapes_apply.face_of(sp)
    assert face.gnm_mouth
    chin_z = float(face.head["lm68"][8][2])
    trunk = V[:, 2] < chin_z - 0.15
    assert trunk.sum() > 3000 and (gnm[trunk] < 0).all()
    moved = {}
    for how, idx in (("by index", gnm), ("projected", None)):
        Xn = V + face.neutral(V, "skin", idx)
        D = face.displacements(V, Xn, faceshapes.vertex_normals(Xn, T), "skin", ["jawOpen", "tongueOut", "eyeBlinkLeft"],
                               None, idx)
        if idx is not None:  # (2026-10-16, expr_r8..r12: the closed lips showed a flap of inner roll / a dark gap)
            # the lips' seam is closed at neutral and at eyeBlink: nothing inside the contact ring seen from the front
            for nm, X in (("neutral", Xn), ("eyeBlinkLeft", Xn + D["eyeBlinkLeft"])):
                a = face.seam_showing(X, T, idx)
                assert a is not None and a <= faceshapes.SEAM_SHOWING, (nm, a)
        D.pop("eyeBlinkLeft")
        mv = np.max([np.linalg.norm(d, axis=1) for d in D.values()], 0)
        assert mv[~trunk].max() > 0.015, how  # (the jaw does open)
        assert mv[trunk].max() < rigmod.MOVED[0], (how, float(mv[trunk].max()))
        moved[how] = mv
    assert moved["by index"][gnm < 0].max() == 0.0  # (the one mesh: nothing under the seam ring moves at all)
    bones = rig_report.rig_bones(sp)
    names = [b["name"] for b in bones]
    hi, sp2 = names.index(rigmod.PREFIX + "Head"), names.index(rigmod.PREFIX + "Spine2")
    J = np.full((len(V), 4), sp2)
    W = np.tile([1.0, 0.0, 0.0, 0.0], (len(V), 1))
    for how, mv in moved.items():
        Jr, Wr = rig_head.rigid_near(bones, {"body": (J, W)}, {"body": V}, {"body": mv}, band=0.08)["body"]
        head = np.where(np.asarray(Jr) == hi, np.asarray(Wr), 0.0).sum(1)
        assert head[~trunk].max() > 0.99 and head[trunk].max() == 0.0, (how, float(head[trunk].max()))


_FACE_REGIONS = ("upper_lip", "lower_lip", "upper_lip_region", "lower_lip_region", "nose_region", "chin_region",
                 "middle_brow_region", "left_brow_region", "left_orbital_region", "right_orbital_region")


def _face_items(X, grp):
    """Feature items on GNM-indexed vertices (mm): mouth width / corners, vermilion height and front per column,
    nose tip / width, philtrum depth, brow front (grp(name): the cage's exterior vertices of that GNM group)."""
    o = {}
    U, L = grp("upper_lip"), grp("lower_lip")
    lips = U | L
    xs = X[lips, 0]
    w, cx = np.ptp(xs), 0.5 * (xs.max() + xs.min())
    o["mouth width"] = w
    o["corner L z"] = X[lips & (X[:, 0] > cx + 0.45 * w), 2].mean()
    o["corner R z"] = X[lips & (X[:, 0] < cx - 0.45 * w), 2].mean()
    for c in (-0.3, -0.15, 0.0, 0.15, 0.3):
        band = np.abs(X[:, 0] - (cx + c * w)) < 0.0025
        for nm, sel in (("upper", U & band), ("lower", L & band)):
            o[f"{nm} vermilion height @{c:+.2f}"] = np.ptp(X[sel, 2])
            o[f"{nm} lip front @{c:+.2f}"] = X[sel, 1].min()
    nz = grp("nose_region")
    tip = np.argmin(np.where(nz, X[:, 1], 9))
    o["nose tip y"], o["nose tip z"] = X[tip, 1], X[tip, 2]
    o["nose width"] = np.ptp(X[nz & (np.abs(X[:, 2] - (X[tip, 2] - 0.008)) < 0.004), 0])
    ph = grp("upper_lip_region") & ~U
    mid = ph & (np.abs(X[:, 0] - cx) < 0.0015)
    zc = X[mid, 2].mean()
    mid &= np.abs(X[:, 2] - zc) < 0.004
    rid = ph & (np.abs(np.abs(X[:, 0] - cx) - 0.0045) < 0.0015) & (np.abs(X[:, 2] - zc) < 0.004)
    o["philtrum depth"] = X[mid, 1].mean() - X[rid, 1].mean()
    for r in ("middle_brow_region", "left_brow_region", "right_brow_region"):
        o[f"{r} front"] = X[grp(r), 1].mean()
    return {k: 1e3 * v for k, v in o.items()}


def test_face_keep_regions_match_source():
    """(r42) The export's head surface IS the approved GNM head on the whole face, not just at the lids: retopo_wrap.base_quads
    dropped the cage onto the SMOOTHED body field, which moved the lips' skin 1.2 mm on average (max 6.6), the lower
    vermilion 3.5 mm shorter, the nose tip 0.34 mm back ("neutral lips thin"). With retopo.FACE_KEEP every feature item
    (lips per column, corners, nose, philtrum, brows) and every region's vertices stay within 0.1 mm of the cage.
    On a one-mesh man of 30 with the native attach."""
    from hifipushie import assets, humans
    try:
        assets.path("gnm", "gnm/shape/data/versions/v3_0/gnm_head.npz")
    except Exception as err:  # noqa: BLE001
        print("skipped:", str(err)[:80])
        return
    from hifipushie import base as basemod, onemesh, gnmloops
    from hifipushie import retopo_wrap
    from hifipushie import base_identity, base_surface
    from hifipushie.spec import expand_mirror
    spec = humans.spec(age=30, sex=1.0, seed=3, source="human", skin=False, outfit_kind="none")
    spec["base"]["head"].update({"attach": "native", "lip_close": True})
    log = []
    r = retopo_wrap.base_quads(spec, log)
    sf = base_surface.surface(expand_mirror(spec), spec["base"])
    Vq = np.asarray(sf["quads"][0], float)
    tpl = basemod.source(spec["base"])
    gnm = np.asarray(onemesh.asset()["gnm_exact"], int)[np.asarray(tpl["fid"])]
    rid = np.maximum(gnmloops.raw_id(gnm), 0)
    g = base_identity._gnm_data()
    ext = (gnm >= 0) & (np.asarray(g["groups"]["skin_exterior"]) > 0.5)[rid]
    V = np.asarray(r["verts"], float)[:len(Vq)]

    def grp(k):
        return ext & (np.asarray(g["groups"][k]) > 0.5)[rid]
    for k in _FACE_REGIONS:
        d = 1e3 * np.linalg.norm(V[grp(k)] - Vq[grp(k)], axis=1)
        print(f"{k:22s} |d| mean {d.mean():.3f} max {d.max():.3f} mm")
        assert d.max() < 0.1, (k, d.max())
    a, b = _face_items(Vq, grp), _face_items(V, grp)
    for k in a:
        print(f"{k:32s} source {a[k]:9.2f} export {b[k] - a[k]:+.3f} mm")
        assert abs(b[k] - a[k]) < 0.1, (k, a[k], b[k])


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
