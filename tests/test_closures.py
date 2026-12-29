"""Closures (closures.py): a lap held by fastenings, from one design entry. No sim.
uv run python tests/test_closures.py"""
import numpy as np

from hifipushie import closures


def _pieces():
    sq = lambda x0: np.array([[x0, 0.0], [x0 + 0.2, 0.0], [x0 + 0.2, -0.6], [x0, -0.6]])
    mk = lambda x, pre: {f"{pre}{n}": np.array([x, -0.1 * n]) for n in (1, 2, 3)}
    over = {"P": sq(0.0), "names": {"top": 0, "tr": 1, "br": 2, "bottom": 3}, "marks": mk(0.015, "buttonhole")}
    under = {"P": sq(-0.2), "names": {"tl": 0, "top": 1, "bottom": 2, "bl": 3}, "marks": mk(-0.009, "button")}
    return {"front.L": over, "front.R": under}


ENTRY = {"name": "front", "kind": "buttons", "over": "front.L", "under": "front.R",
         "edge": {"over": "bottom>top", "under": "top>bottom"}, "band": {"over": 0.03, "under": 0.018}}


def test_one_entry_makes_stitches_and_band_rows():
    st, folds, seams, out = closures.expand([ENTRY], _pieces())
    assert st == [[f"front.L:buttonhole{n}", f"front.R:button{n}"] for n in (1, 2, 3)]
    assert [f["piece"] for f in folds] == ["front.L", "front.R"] and all(f["angle"] == 180 and f["in_wrap"] for f in folds)
    assert not seams and out[0]["pairs"][0] == ("buttonhole1", "button1") and out[0]["closed"] == [True] * 3


def test_states():
    st, _, _, out = closures.expand([dict(ENTRY, state="open")], _pieces())
    assert not st and out[0]["closed"] == [False] * 3  # open: nothing sewn, the buttons still exist
    st, _, _, out = closures.expand([dict(ENTRY, state={"open_above": "buttonhole2"})], _pieces())
    assert len(st) == 2 and out[0]["closed"] == [False, True, True]  # the top button undone
    st, _, _, out = closures.expand([dict(ENTRY, state={"open_top": 1})], _pieces())
    assert len(st) == 2 and out[0]["closed"] == [False, True, True]  # the highest fastening, by its mark


def test_a_chosen_closure_must_be_in_the_pattern():
    pcs = _pieces()
    pcs["front.R"]["marks"] = {}
    try:
        closures.expand([ENTRY], pcs)
    except closures.ClosureError as e:
        assert "no fastenings" in str(e)
    else:
        raise AssertionError("a closure with no buttons was accepted")
    try:
        closures.validate([dict(ENTRY, snaps=3)])
    except closures.ClosureError:
        pass
    else:
        raise AssertionError("unknown key accepted")
    assert closures.expand([dict(ENTRY, over="gone")], _pieces())[3] == []  # a dropped piece's closure leaves with it


def _grid(x0, x1, n=21, m=61):
    xs, ys = np.meshgrid(np.linspace(x0, x1, n), np.linspace(0, -0.6, m))
    uv = np.c_[xs.ravel(), ys.ravel()]
    i = np.arange(n * m).reshape(m, n)
    q = np.c_[i[:-1, :-1].ravel(), i[:-1, 1:].ravel(), i[1:, 1:].ravel(), i[1:, :-1].ravel()]
    return uv, np.r_[q[:, [0, 1, 2]], q[:, [0, 2, 3]]]


def test_a_closed_lap_is_laid_closed():
    """The solver leaves a lap its contact gap proud (5 mm here) and the buttons a few mm apart in the surface: seat
    lays the over band 1.2 mm off the under layer between the fastenings and brings each fastening's sides together;
    away from the band and beyond the last button the cloth stays where the sim left it."""
    pcs = _pieces()
    _, _, _, out = closures.expand([ENTRY], pcs)
    uo, Fo = _grid(0.0, 0.2)
    uu, Fu = _grid(-0.2, 0.0)
    uv = np.r_[uo, uu]
    F = np.r_[Fo, Fu + len(uo)]
    piece = np.r_[np.zeros(len(uo), int), np.ones(len(uu), int)]
    # world: x across, z down the front, y = depth (out = -y). The under front shifted 3 cm under the over front
    V = np.c_[uv[:, 0], np.zeros(len(uv)), uv[:, 1]]
    V[piece == 1, 0] += 0.03
    V[piece == 0, 1] -= 0.005
    near = lambda k, p: int(np.where(piece == k)[0][np.argmin(np.linalg.norm(uv[piece == k] - p, axis=1))])
    marks = {f"front.L:buttonhole{n}": near(0, pcs["front.L"]["marks"][f"buttonhole{n}"]) for n in (1, 2, 3)}
    marks.update({f"front.R:button{n}": near(1, pcs["front.R"]["marks"][f"button{n}"]) for n in (1, 2, 3)})
    M = {"closures": closures.resolve(out, marks, {}), "F": F, "piece": piece, "uv": uv, "names": ["front.L", "front.R"]}
    before = closures.measure(V, M)[0]
    X, rows = closures.seat(V, M, pcs, None)
    after = closures.measure(X, M)[0]
    assert before["gap_max_mm"] > 6 and after["gap_max_mm"] < 2.5 and after["ok"], (before, after)
    band = (piece == 0) & (uv[:, 0] < 0.028) & (uv[:, 1] < -0.1) & (uv[:, 1] > -0.3)
    assert np.abs(np.abs(X[band, 1]) - closures.LAY).max() < 4e-4  # the band lies 1.2 mm off the under front
    far = (piece == 0) & (uv[:, 0] > 0.12)
    below = (piece == 0) & (uv[:, 1] < -0.4)
    assert np.abs(X[far] - V[far]).max() < 1e-4 and np.abs(X[below] - V[below]).max() < 1e-4
    assert rows[0]["laid"] > 50 and rows[0]["fastenings_left_mm"] == [0.0, 0.0, 0.0]
    # fastenings apart IN the surface too (4 mm across, and the lap 3 mm under the over front at the bottom button):
    # bringing them together moves both layers round each button, so the band is laid on the under layer again after
    # (laid only before, it came out through the under front round su_garrett's 4th and 5th buttons)
    V2 = V.copy()
    V2[piece == 1, 0] -= 0.004
    V2[(piece == 1) & (uv[:, 1] < -0.25), 1] -= 0.003
    X2, rows2 = closures.seat(V2, M, pcs, None)
    band2 = band & (np.abs(uv[:, 1] - pcs["front.L"]["marks"]["buttonhole2"][1]) > 0.03)
    assert closures.measure(X2, M)[0]["ok"], closures.measure(X2, M)[0]
    under = X2[piece == 1]
    # every band vertex on one side of the under front, LAY off it: none through it (without a body seat takes the
    # under front's own normal: which side is the triangles' winding's)
    side = []
    for v in np.where(band2)[0]:
        q = under[np.argmin(np.linalg.norm(under[:, [0, 2]] - X2[v, [0, 2]], axis=1))]
        side.append(X2[v, 1] - q[1])
    side = np.asarray(side)
    assert (np.sign(side) == np.sign(np.median(side))).all() and np.abs(side).min() > 0.0005, side


def test_drafted_buttons_are_a_closure_with_a_wear_state():
    # the draft op `buttons` writes a closures entry (it wrote bare stitches: no state, no buttons, nothing measured);
    # a jacket worn open has its buttons and no stitches
    from hifipushie import cloth, pattern_draft as pd
    mm = {"neck": 370.5, "shoulderSlope": 29.0, "shoulderToShoulder": 463.9, "chest": 994.0, "waist": 776.3,
          "hips": 920.6, "seat": 972.2, "biceps": 340.2, "wrist": 148.6, "shoulderToElbow": 300.3,
          "shoulderToWrist": 570.0, "hpsToWaistBack": 545.0, "hpsToBust": 331.1, "highBust": 994.0,
          "waistToArmpit": 230.7, "waistToHips": 145.2, "waistToSeat": 245.2, "waistToFloor": 1109.3,
          "waistToKnee": 585.4, "head": 560.0, "waistToUpperLeg": 251.1, "inseam": 858.2}
    for state, n_st in (("closed", 2), ("open", 0), ({"open_above": "button2"}, 1)):
        ops = [{"op": "style_line", "piece": "front", "name": "pf", "from": {"edge": "hps>shoulder", "t": 0.5},
                "to": {"edge": "hem>cfHem", "t": 0.45}, "via": ["bust"], "names": ["front", "side_front"]},
               {"op": "lapel", "break_y": 0.4}, {"op": "buttons", "piece": "front", "n": 2, "state": state, "size": 0.02}]
        blk = pd.build(mm, {"block": "bodice", "block_options": {"fitted": True}, "ops": ops})
        cl = blk["closures"]
        assert len(cl) == 1 and cl[0]["over"] == "front.L" and cl[0]["under"] == "front.R" and cl[0]["state"] == state
        assert not any("button" in a for a, b in blk["stitches"])
        st, _, _, out = closures.expand(cl, blk["pieces"])
        assert len(st) == n_st and len(out[0]["pairs"]) == 2 and out[0]["size"] == 0.02, (state, st)
        Bp = cloth.pieces({"pattern": {"from": "draft", "block": "bodice", "block_options": {"fitted": True}, "ops": ops}}, mm)
        assert Bp["closures"] and Bp["closures"][0]["state"] == state
        assert sum("button" in a for a, b in Bp["stitches"]) == n_st
    # the finish comes from the garment's KIND (garment_kb kinds.<k>.closure): a jacket's front is a faced edge with
    # its buttonholes across and no topstitching, not a shirt's box placket; the closure's own keys still win
    g = {"design": {"kind": "jacket"}, "pattern": {"from": "draft", "block": "bodice", "block_options": {"fitted": True}, "ops": ops}}
    c = cloth.pieces(g, mm)["closures"][0]
    assert c["finish"] == {"over": "facing", "under": "facing"} and c["hole"] == "across" and c["topstitch"] == 0
    c = cloth.pieces(dict(g, closures=[{"name": c["name"], "finish": "plain"}]), mm)["closures"][0]
    assert c["finish"] == {"over": "plain", "under": "plain"}
    assert cloth.pieces({"pattern": g["pattern"]}, mm)["closures"][0]["finish"]["over"] == "box"  # no kind: the default


def _placket(finish=None):
    """Two rectangular fronts lapped by a buttoned closure, meshed (cloth.pieces / cloth.mesh): the over front's edge
    on x = -0.1 with its holes 15 mm in, the under front's on x = 0.1 with its buttons 9 mm in."""
    from hifipushie import cloth
    ys = (0.2, 0.0, -0.2)
    c = dict(ENTRY, edge={"over": "nw>w>sw", "under": "se>e>ne"}, **({"finish": finish} if finish else {}))
    g = {"pieces": {"front.L": {"rect": [0.2, 0.6], "wrap": {"to": "flat", "at": [0, 0, 1.0]},
                                "marks": {f"buttonhole{n + 1}": [-0.085, y] for n, y in enumerate(ys)}},
                    "front.R": {"rect": [0.2, 0.6], "wrap": {"to": "flat", "at": [0, 0, 1.0]},
                                "marks": {f"button{n + 1}": [0.091, y] for n, y in enumerate(ys)}}},
         "seams": [], "closures": [c]}
    Bp = cloth.pieces(g, {})
    M = cloth.mesh(Bp, 0.01)
    return g, Bp, M


def test_flat_sew_through_buttons():
    """Buttons are flat 4-hole discs (a dome on a rim read as a rivet): `size` across, ~2 mm thick, sitting on the
    cloth at the closed buttonhole, their holes squared with the band (along it)."""
    g, Bp, M = _placket()
    V = np.c_[M["uv"][:, 0], np.zeros(len(M["uv"])), M["uv"][:, 1]]  # flat, facing -y
    k = M["names"].index("front.R")
    V[M["piece"] == k, 1] += 0.001  # the under front behind
    b = closures.buttons_mesh(V, M, None)
    assert len(set(b["at"])) == 3 and set(b["mark"]) != set(b["at"])
    c = next(c for c in M["closures"] if c["name"] == "front")
    for va, _vb in c["v"]:
        P = b["V"][b["at"] == va]
        d = P - V[va]
        h = np.abs(d[:, 1])
        assert h.max() < 0.0025 and np.ptp(d[:, 1]) < 0.0025  # flat, ~2 mm
        r = np.hypot(d[:, 0], d[:, 2]).max()
        assert abs(r - 0.0055) < 3e-4
    # the thread's bars (the vertices standing highest) run along the band: z
    P = b["V"][b["at"] == c["v"][0][0]]
    top = P[np.abs(P[:, 1] - V[c["v"][0][0], 1]) > np.abs(P[:, 1] - V[c["v"][0][0], 1]).max() - 2e-4]
    assert np.ptp(top[:, 2]) > np.ptp(top[:, 0])
    assert abs(closures.hole_axis(c, M, *c["v"][0]) @ np.array([0, 1.0])) > 0.99  # along the edge
    # the maps draw no button under a closed lap (it peeked out beside the real one where the sides ended apart)
    from hifipushie import cloth
    assert closures.covered_buttons(M) == {int(vb) for _va, vb in c["v"]}
    uv, side = cloth.atlas_uv(M)
    assert cloth.detail_maps(M, uv, side, dict(g, detail={"texture": 1024}))["button"].max() == 0


def test_a_worn_state_entry_without_over_validates():
    """The guide's own example (a garment's closures [{"name": "front", "state": "open"}] laid over the design's
    closure by name) was refused at save: 'each closure needs name and over' (dress-tess)."""
    from hifipushie import closures
    closures.validate([{"name": "front", "state": "open"}])
    try:
        closures.validate([{"state": "open"}])
    except closures.ClosureError:
        pass
    else:
        raise AssertionError("a closure with no name must fail")


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
