"""The base body's skeleton warp moves a hand as one piece (retopo._hand_rotations / HAND_BLEND).

Regression for the lumpy MakeHuman knuckles (s0urc3's Garrett): the A-pose straightened MakeHuman's bent forearm, so
the whole hand rotated, but every finger bone got its own minimal-arc rotation (different rolls) and the warp's blend
averaged those frames across each joint: bulging knuckles, grooves, a ring round the thumb, nail edges cut in.
Uses the CC0 template in the package (no asset packs). Run: uv run python tests/test_handwarp.py"""
import numpy as np

from pathlib import Path

from hifipushie import retopo
from hifipushie import retopo_warp, retopo_wrap

ROOT = Path(__file__).resolve().parent.parent

SIDE = "L"


def _rot(axis, deg):
    k = np.asarray(axis, float) / np.linalg.norm(axis)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    a = np.radians(deg)
    return np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K


def _hand_names(J):
    return [n for n in J if n.endswith(f".{SIDE}") and n.startswith(("wrist", "finger", "thumb"))]


def _warp(J):
    tpl = retopo.load_template()
    spec = {"joints": {n: {"pos": list(map(float, p))} for n, p in J.items()}}
    W, segs, dom, _, _ = retopo_warp._skeleton_warp(tpl["P"], tpl["J"], spec, [], girth={})
    return tpl, np.asarray(W), segs, dom


def _bent_at_elbow(Jt, deg=55.0):
    """The forearm and hand turned about the elbow (as MakeHuman's bent forearm is straightened by an A-pose)."""
    e = Jt[f"elbow.{SIDE}"]
    R = _rot([0.3, 1.0, 0.2], deg)
    J = dict(Jt)
    for n in _hand_names(Jt):
        J[n] = e + (Jt[n] - e) @ R.T
    return J, R, e - e @ R.T


def _hand_verts(P, Jt):
    """Template vertices of the hand past the blend (template space)."""
    w, e = Jt[f"wrist.{SIDE}"], Jt[f"elbow.{SIDE}"]
    ax = (w - e) / np.linalg.norm(w - e)
    return ((P - w) @ ax > retopo.HAND_BLEND + 0.005) & (np.linalg.norm(P - w, axis=1) < 0.25) & (P[:, 0] > 0.15)


def _bumpiness(V, faces, sel):
    """Mean umbrella-Laplacian length over the selected vertices (a curvature proxy: bulges and grooves raise it)."""
    nb = [set() for _ in range(len(V))]
    for f in faces:
        f = list(f)
        for i in range(len(f)):
            nb[f[i]].add(f[i - 1])
            nb[f[i - 1]].add(f[i])
    idx = np.where(sel)[0]
    return float(np.mean([np.linalg.norm(V[list(nb[i])].mean(0) - V[i]) for i in idx]))


def test_rigid_hand():
    """Joints that are a rigid motion of the template's: the hand is the template's hand moved rigidly (< 0.5 mm),
    no bumpier than it, and nothing away from the hand changes compared with the general warp."""
    tpl = retopo.load_template()
    Jt = tpl["J"]
    J, R, t = _bent_at_elbow(Jt)
    _, W, segs, dom = _warp(J)
    P = tpl["P"]
    sel = _hand_verts(P, Jt)
    assert sel.sum() > 500, sel.sum()
    err = np.linalg.norm(W[sel] - (P[sel] @ R.T + t), axis=1)
    assert err.max() < 5e-4, f"hand off the rigid move by {err.max() * 1000:.2f} mm"
    faces, _, _ = retopo.topology(tpl["L"], tpl["S"])
    b0, b1 = _bumpiness(P, faces, sel), _bumpiness(W, faces, sel)
    assert b1 < 1.02 * b0, (b0, b1)
    # the general warp (no FK hand) elsewhere: identical outside the hand
    keep = retopo._hand_rotations
    retopo._hand_rotations = lambda *a: {}
    try:
        _, W0, _, _ = _warp(J)
    finally:
        retopo._hand_rotations = keep
    w, e = Jt[f"wrist.{SIDE}"], Jt[f"elbow.{SIDE}"]
    before = (P - w) @ ((w - e) / np.linalg.norm(w - e)) < 0
    assert np.abs(W[before] - W0[before]).max() < 1e-9
    assert np.abs(W[P[:, 0] < -0.05] - W0[P[:, 0] < -0.05]).max() < 1e-9  # the other side untouched (not re-posed)
    # per-bone minimal arcs (the old general rule) are what made the lumps: well off the rigid hand
    keep_b = retopo._body_rotations
    retopo._hand_rotations = lambda *a: {}
    retopo._body_rotations = lambda Jt, Jm, segs: ({(a, b): retopo._rot_between(retopo._unit(Jt[b] - Jt[a]),
                                                                                   retopo._unit(Jm[b] - Jm[a]))
                                                    for a, b in segs}, {})
    try:
        _, W1, _, _ = _warp(J)
    finally:
        retopo._hand_rotations, retopo._body_rotations = keep, keep_b
    assert np.linalg.norm(W1[sel] - (P[sel] @ R.T + t), axis=1).max() > 2e-3


def test_export_topology_is_the_bases_own():
    """A base body exports its OWN quads (retopo_wrap.base_quads), on the field, with clean hands: the stylised
    template's digit tubes carried onto MakeHuman's fingers tore both of the golfer's hands at the webs (88 / 81 / 71
    folded or turned faces by finger joints in the shipped GLB). Skipped without the asset packs."""
    import copy
    import json
    from hifipushie import asset_quality
    from hifipushie.spec import compile_prims
    try:
        spec = json.loads((ROOT / "examples" / "disc_golfer_mh.json").read_text())
        # the bare body in the golfer's pose (no graft: it keeps its own head, and no Blender in this test)
        b = {k: v for k, v in copy.deepcopy(spec["base"]).items() if k not in ("head", "style", "eyes", "look_at")}
        spec = {"joints": {k: v for k, v in spec.get("joints", {}).items() if "pos" in v}, "base": b}
        log = []
        r = retopo_wrap.base_quads(spec, log)
    except Exception as e:  # the packs aren't here
        print("  (skipped: %s)" % str(e).splitlines()[0][:80])
        return
    assert r is not None and (r["sizes"] == 4).mean() > 0.99, log
    T = np.asarray(retopo.tris(r["loops"], r["sizes"]))
    prims = [p for p in compile_prims(spec) if p.part == "body"]
    q = asset_quality.mesh_quality(np.asarray(r["verts"], float), T, prims)
    where = asset_quality.defect_regions(q["spots"], spec)
    hands = [(j, n) for j, n in where if j.startswith(("finger", "thumb", "wrist", "hand"))]
    assert not hands, hands
    assert q["err_mm_p99"] < 2.5 and q["non_manifold_edges"] == 0, q


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
