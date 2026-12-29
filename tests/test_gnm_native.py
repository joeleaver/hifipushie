"""GNM-native heads (gnmnative, 2026-10-12): GNM's OWN eyeball (its two-sphere eye at its joint; limbus / cornea
from the identity's eyes_* components, the pupil from the expression's pupils_000) and GNM's OWN mouth (teeth and
gums, tongue, mouth bag; one evaluation of GNM's bases for every component), the override that keeps old models
(base.head.eye_radius, base.head.interior), and the face shapes on it.

Run: uv run pytest tests/test_gnm_native.py   (needs the GNM asset pack; ~2 min: one MakeHuman body is built)."""
from __future__ import annotations

import copy
import os
import tempfile

import numpy as np
import pytest

_TMP = tempfile.mkdtemp(prefix="hp-gnmnative-")
os.environ.setdefault("HIFIPUSHIE_HOME", _TMP)

from hifipushie import assets, base, humans, lidrings, sdf  # noqa: E402
from hifipushie import sdf_shapes
from hifipushie import onemesh_head
from hifipushie import faceshapes_apply
from hifipushie import base_gnm_parts, base_identity, base_implied, base_measures
from hifipushie import spec as specmod  # noqa: E402
from hifipushie.spec import empty_spec  # noqa: E402


def _have_gnm() -> bool:
    try:
        assets.path("gnm", base.GNM)
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(not _have_gnm(), reason="no GNM asset pack ($HIFIPUSHIE_ASSETS)")
_C: dict = {}


def _spec(**head) -> dict:
    """A one-mesh man of 30 (clay: no skin), GNM's mean identity unless the head says otherwise."""
    key = repr(sorted(head.items()))
    if key not in _C:
        sp = {**empty_spec(), **humans.spec(age=30, sex=1.0, source="human", skin=False, outfit_kind="none")}
        sp["base"]["head"].update(head)
        sp["base"]["head"].pop("lip_seal", None)
        sp["base"]["head"].setdefault("lip_close", True)
        _C[key] = sp
    return copy.deepcopy(_C[key])


def _head(sp):
    return onemesh_head.head_rest(sp["base"])


# ---- GNM's eye as data -------------------------------------------------------------------------------------------


# ---- the built head ----------------------------------------------------------------------------------------------

def test_default_eyeball_is_gnms_and_the_lids_lie_on_it():
    sp = _spec()
    assert "eye_radius" not in sp["base"]["head"]                   # the human tool no longer writes our 12 mm ball
    ht = _head(sp)
    eg = ht["eye_gnm"]
    assert eg is not None and base_implied.eye_native(sp) is not None
    s = float(ht["carry"]["s"])
    assert 0.9 * 0.01458 * s < ht["eye_r"] < 1.1 * 0.01458 * s      # GNM's sphere x the head's scale (x the lids' own)
    assert 0.38 < eg["limbus"] / ht["eye_r"] < 0.45 and abs(eg["pupil"] - 0.5) < 0.02
    assert abs(base_implied.drawn_iris(sp) - eg["limbus"]) < 1e-9
    # the lids: GNM's contact rings (the socket lining just behind the margin) lie ON the ball, its margin a lid's
    # thickness off it; with the 12 mm override the same rings stand off
    t, mir = lidrings.topo(), lidrings.mirror()
    W = np.asarray(ht["gnm_world"], float)

    def off(h, k):
        ids = t["loops"][k]
        return float(np.mean([(np.linalg.norm(W[i] - c, axis=1) - h["eye_r"]).mean() for c, i in ((h["eyes"][0], ids), (h["eyes"][1], mir[ids]))]))
    assert abs(off(ht, -2)) < 0.0006 and 0.0002 < off(ht, 0) < 0.0016
    old = _spec(eye_radius=0.012)
    ho = _head(old)
    assert ho["eye_gnm"] is None and base_implied.eye_native(old) is None and abs(ho["eye_r"] - 0.012) < 1e-9
    assert off(ho, -2) > off(ht, -2) + 0.0002                        # our smaller ball left the lids off it
    assert abs(base_implied.drawn_iris(old, ho["eye_r"]) - 0.51 * 0.985 * 0.012) < 1e-9
    # the eye joints, the cornea and the gaze: the injected blobs
    inj = base_implied.inject(sp)
    c, f = np.array(inj["joints"]["eye.L"]["pos"]), np.array(inj["joints"]["eye_front.L"]["pos"])
    assert np.linalg.norm(c - ht["eyes"][0]) < 1e-4 and abs(np.linalg.norm(f - c) - ht["eye_r"]) < 1e-4
    co = inj["blobs"]["cornea.L"]
    assert abs(co["size"][0] - eg["cornea_r"]) < 2e-5               # GNM's corneal sphere, on by default
    apex = np.linalg.norm(np.array(co["at"]) - c) + co["size"][0]
    assert abs(apex - eg["apex"]) < 5e-5
    assert "cornea.L" not in base_implied.inject({**sp, "base": {**sp["base"], "cornea": False}})["blobs"]
    # a look-at turns the gaze about GNM's centre
    look = base_implied.inject({**sp, "base": {**sp["base"], "look_at": [0.5, -1.0, 1.6]}})
    f2 = np.array(look["joints"]["eye_front.L"]["pos"])
    assert np.linalg.norm(f2 - f) > 0.002 and abs(np.linalg.norm(f2 - c) - ht["eye_r"]) < 1e-4


# ---- the mouth ---------------------------------------------------------------------------------------------------

def test_mouth_mode():
    sp = _spec()
    b = sp["base"]
    ht = _head(sp)
    assert base_gnm_parts.mouth_mode(b) == "gnm" and base_gnm_parts.mouth_mode(b, ht) == "gnm" and ht["mouth_off"] < 1e-6
    assert set(base_implied.implied_parts(sp)) >= {"teeth", "teeth_lower", "tongue"}
    kit = {**b, "head": {**b["head"], "interior": {"teeth": True, "tongue": True}}}
    assert base_gnm_parts.mouth_mode(kit) == "kit"                             # an old spec's interior keeps its meaning
    assert base_gnm_parts.mouth_mode({**b, "head": {**kit["head"], "mouth": "gnm"}}) == "gnm"
    assert base_gnm_parts.mouth_mode({**b, "head": {**b["head"], "mouth": "none"}}) == "none"
    with pytest.raises(ValueError):
        base_gnm_parts.mouth_mode({**b, "head": {**b["head"], "mouth": "ours"}})


def test_gnm_mouth_pieces_in_the_field():
    sp = _spec()
    prims = {p.name: p for p in specmod.compile_prims(sp)}
    assert {"gnm_teeth_upper", "gnm_teeth_lower", "gnm_tongue"} <= set(prims)
    assert prims["gnm_teeth_upper"].part == "teeth" and prims["gnm_tongue"].part == "tongue"
    assert prims["gnm_teeth_lower"].part == "teeth_lower"  # (one part: the rows met at the bite and jawOpen tore them)
    assert "mouth_fill" in specmod.expand_mirror(sp)["blobs"]        # closed lips: the fill behind them, as before
    ht = base_measures.head_of({"joints": specmod.expand_mirror(sp)["joints"]}, sp["base"])
    mp = base_gnm_parts.gnm_mouth(ht)
    for k in ("teeth_upper", "teeth_lower", "tongue"):
        p = prims[f"gnm_{k}"]
        V = mp[k]["verts"]
        d = sdf_shapes.SDF[p.kind](V, p.params)
        assert np.abs(d).max() < 0.0015                              # the solid's surface is GNM's own
        # a closed solid: a few cm away in every direction it is outside (the plain IMLS of these open shells was not)
        far = V.mean(0) + 0.06 * np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1.0]])
        assert (sdf_shapes.SDF[p.kind](far, p.params) > 0.005).all()
    # the teeth sit behind the lips: none outside the head's skin
    body = [p for p in prims.values() if p.part == "body"]
    T_ = np.r_[mp["teeth_upper"]["verts"], mp["teeth_lower"]["verts"]]
    assert (sdf.field_at(body, T_, clip=False) < 0).all()


def test_face_shapes_on_gnms_own_mouth():
    sp = _spec()
    face = faceshapes_apply.face_of(sp)
    mp = base_gnm_parts.gnm_mouth(face.head)
    names = ["jawOpen", "mouthSmileLeft", "tongueOut", "eyeBlinkLeft", "mouthClose"]
    lowv, upv, tgv = mp["teeth_lower"]["verts"], mp["teeth_upper"]["verts"], mp["tongue"]["verts"]
    Dl = face.displacements(lowv, lowv, np.zeros_like(lowv), "teeth", names)
    Du = face.displacements(upv, upv, np.zeros_like(upv), "teeth", names)
    Dt = face.displacements(tgv, tgv, np.zeros_like(tgv), "tongue", names)
    assert (Dl["jawOpen"] @ face.up).min() < -0.006 and np.abs(Du["jawOpen"]).max() < 0.0006
    # near-rigid: GNM's jaw turns the lower row ~22 deg (GNM_OPEN), through a LINEAR basis: off a true rotation by
    # r (1 - cos) ~ 2.6 mm (1.6 at the old 14 deg)
    X0, X1 = lowv, lowv + Dl["jawOpen"]
    a, b = X0.mean(0), X1.mean(0)
    U, _, Vt = np.linalg.svd((X0 - a).T @ (X1 - b))
    Rr = (U @ Vt).T
    assert np.abs((X0 - a) @ Rr.T + b - X1).max() < 0.0032
    assert np.abs(Dl["eyeBlinkLeft"]).max() < 1e-6 and np.abs(Dt["eyeBlinkLeft"]).max() < 1e-6
    assert np.abs(Du["mouthSmileLeft"]).max() < 0.0006               # a smile does not move the upper teeth
    # the tongue: out past the lips' front with GNM's own tongue components (not a stretched blob)
    # (its most forward vertex at rest is the floor's attachment under the blade, which no tongue component moves)
    lips = max(float(face.head["lm68"][i] @ face.out) for i in (51, 57))
    assert float(((tgv + Dt["tongueOut"]) @ face.out).max()) > lips + 0.003
    assert float(((tgv + Dt["jawOpen"]) @ face.out).max()) < lips
    cf = face.shape_coeffs("tongueOut")
    assert any(k.startswith("tongue_") for k in cf) and max(abs(v) for k, v in cf.items() if k.startswith("tongue_")) < 4.5
    assert face.shape_coeffs("eyeLookUpLeft") == {} and face.shape_coeffs("cheekPuff") == {}
    # the parts the export will find, and how fine it meshes the teeth
    assert face.parts_teeth == {"teeth", "teeth_lower"} and face.parts_tongue == {"tongue"}
    assert face.voxels()["teeth"] <= 0.0005 and face.voxels()["teeth_lower"] <= 0.0005
    # a row's part says which row it is: the lower row's vertices nearest the UPPER row's (at the bite) still ride
    # the jaw, the upper row's nearest the lower row stay
    D2 = face.displacements(upv, upv, np.zeros_like(upv), "teeth", ["jawOpen"], np.ones(len(upv), bool))
    assert (D2["jawOpen"] @ face.up).min() < -0.006
    D3 = face.displacements(lowv, lowv, np.zeros_like(lowv), "teeth", ["jawOpen"], np.zeros(len(lowv), bool))
    assert np.abs(D3["jawOpen"]).max() < 0.0006
    # a blink's lid clears GNM's corneal bulge too
    assert face.eyes["Left"].get("cornea") is not None


def test_block_in_keeps_the_whole_identity():
    from hifipushie import blockin as bi
    sp = _spec(identity={"eyes_000": -1.2, "teeth_003": 0.7, "head_000": 0.5})
    c = bi.identity(sp)
    assert c[0] == 0.5 and len(c) == 170
    bi.set_identity(sp, c + 0.1)
    idn = sp["base"]["head"]["identity"]
    assert idn["eyes_000"] == -1.2 and idn["teeth_003"] == 0.7 and abs(idn["head_000"] - 0.6) < 1e-9
    assert bi.identity_extra(sp) == {"eyes_000": -1.2, "teeth_003": 0.7}
    # every GNM identity name is a valid key of the spec's identity (one vector: 170 + 3 + 80)
    g = base_identity._gnm_data()
    assert len(base_identity._gnm_coeffs(g["identity_names"], idn)) == 253


def test_size_is_held_and_the_iris_is_its_weak_ruler():
    """No picture reads the head's overall size (every camera's scale is free), so the joint solve holds it at the
    start head's by default (Joe, 2026-10-12: "I'd trust the model more"); the iris may pull it, weakly."""
    from hifipushie import solve_report as sr
    from hifipushie import face_ruler
    assert face_ruler.SIZE_HOLD is True
    g = sr.size_gain()
    psd = sr.size_prior_sd()
    assert g.shape == (170,) and 0.015 < psd < 0.08                 # GNM's own spread of head size: a few per cent
    d = np.zeros(170)
    d[0] = 1.0
    r0, r1 = sr.size_row(done=d), sr.size_row(done=d, target=0.04)
    assert abs(r0["o"] + g[0]) < 1e-12 and abs(r1["o"] - (0.04 - g[0])) < 1e-12 and r0["sig"] == sr.SIZE_SIG
    # the iris' say at +- 7 % against the prior's spread: a weak pull, and a combined sigma under either
    w = psd ** 2 / (psd ** 2 + sr.SIZE_IRIS_SIG ** 2)
    comb = 1 / np.sqrt(1 / psd ** 2 + 1 / sr.SIZE_IRIS_SIG ** 2)
    assert 0.03 < w < 0.6 and comb < min(psd, sr.SIZE_IRIS_SIG)
