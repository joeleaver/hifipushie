"""settle_band: a stiff piece that closes round a limb starts as the smooth band it is, at its pattern's lengths (C557)."""
import json
import re
import types
from importlib.resources import files

import numpy as np
import pytest

from hifipushie import closures, cloth, dress_answer, dress_facts, pattern_gate_start as pg, settle_band as sb, settle_open as so, settle_start as ss

GAP = 0.0035
AXIS = np.array([0.6, 0.0, -0.8])     # the limb hangs out to the side, as an arm does; the band is sewn at its upper edge


def _grid(nu, nv):
    q = np.arange(nu * nv).reshape(nv, nu)
    a, b, c, d = q[:-1, :-1].ravel(), q[:-1, 1:].ravel(), q[1:, 1:].ravel(), q[1:, :-1].ravel()
    return np.r_[np.c_[a, b, c], np.c_[a, c, d]]


def _frame():
    x = np.array([0.0, 1.0, 0.0])
    return x, np.cross(AXIS, x)


def _limb(r0=0.025, taper=0.0, n=64):
    """An oval limb along AXIS, r0 its mean radius at the band's sewn edge, `taper` lost per metre."""
    x, y = _frame()
    h, f = np.linspace(-0.3, 0.3, 61), np.arange(n) * 2 * np.pi / n
    r = r0 - taper * h
    V = np.concatenate([k * a + r[i] * (1.12 * np.cos(f)[:, None] * x + 0.88 * np.sin(f)[:, None] * y)
                        for i, (k, a) in enumerate(zip(h, np.tile(AXIS, (61, 1))))])
    q = np.arange(61 * n).reshape(61, n)
    a, b, c, d = q[:-1].ravel(), np.roll(q, -1, 1)[:-1].ravel(), np.roll(q, -1, 1)[1:].ravel(), q[1:].ravel()
    T = np.r_[np.c_[a, b, c], np.c_[a, c, d]]
    if np.einsum("ij,ij->i", V[T[:, 0]], np.cross(V[T[:, 1]], V[T[:, 2]])).sum() < 0:
        T = T[:, ::-1]
    return types.SimpleNamespace(V=V, T=T)


def _case(long=0.21, lap=0.02, tall=0.05, radius=None, zipped=False):
    """A strip (straight, or cut on a curve of `radius`) and the sleeve sewn to its upper edge, both as a poor fit leaves
    them: the band rippled and stretched round the limb."""
    nu, nv, ns = 22, 6, 16
    s, t = np.meshgrid(np.linspace(-long / 2, long / 2, nu), np.linspace(0, tall, nv))
    s, t = s.ravel(), t.ravel()
    uv = np.c_[s, t] if radius is None else np.c_[(radius - t) * np.sin(s / radius), radius - (radius - t) * np.cos(s / radius)]
    u, w = np.meshgrid(np.linspace(0, long - lap, nu), np.linspace(0, 0.16, ns))
    uv2 = np.c_[u.ravel(), -w.ravel()]
    x, y = _frame()

    def wrap(f, h, r):
        return h[:, None] * AXIS + r[:, None] * (np.cos(f)[:, None] * x + np.sin(f)[:, None] * y)
    f = s / long * 1.96 * np.pi
    band = wrap(f, t, 0.036 + 0.004 * np.sin(9 * f) * np.cos(80 * t))
    f2 = (u.ravel() / (long - lap) - 0.5) * 1.96 * np.pi
    cloth = wrap(f2, -w.ravel(), 0.036 - 0.004 * f2 / (2 * np.pi))      # (its slit's edges one outside the other, as the band laps)
    n = nu * nv
    F = np.r_[_grid(nu, nv), _grid(nu, ns) + n]
    sew = np.c_[np.arange(nu), n + np.arange(nu)]
    if zipped:
        sew = np.r_[sew, np.c_[n + np.arange(ns) * nu, n + np.arange(ns) * nu + nu - 1]]
    step = long / (nu - 1)
    k = int(round(lap / 2 / step)) or 1
    row = 2 * nu
    M = {"F": F, "uv": np.r_[uv, uv2 + [0.5, 0]], "piece": np.r_[np.zeros(n, int), np.ones(len(uv2), int)], "names": ["cuff.L", "sleeve.L"],
         "sew": sew, "stitch": np.zeros((0, 2), int), "sew_seam": np.zeros(len(sew), int),
         "closures": [{"name": "cuff", "kind": "button", "over": "cuff.L", "under": "cuff.L", "v": [(row + k, row + nu - 1 - k)], "closed": [True]}]}
    X = np.r_[band, cloth]
    X[sew[:nu, 1]] = X[sew[:nu, 0]]
    return M, X


def _fine(r):
    return r["built"] and r["fold_p95_deg"] <= 30 and r["length_off_pct"] <= 5


@pytest.mark.parametrize("radius, taper", [(None, 0.0), (None, 0.06), (0.5, 0.06), (-0.5, -0.06)])
def test_a_crumpled_band_starts_smooth_at_its_patterns_lengths(radius, taper):
    """Straight strips and strips cut on a curve, on limbs that narrow and widen: one route, no piece named in it."""
    M, X = _case(radius=radius)
    body = _limb(taper=taper)
    b = sb.bands(M, ["cuff.L"])[0]
    before = sb.reads(M, X, b)
    assert before["fold_p95_deg"] > 30 and before["length_off_pct"] > 10     # (the case is a crumpled one)
    out, rep = sb.place(M, X, body, GAP, ["cuff.L"])
    r = rep["cuff.L"]
    assert _fine(r) and r == {**r, **sb.reads(M, out, b)}, r
    assert sb._clear_by(out, b["faces"], body) >= GAP - 1e-9
    assert 1.0 < r["button_gap_mm"] < 3.0                                                  # lapped, one end over the other
    assert not len(so.crossings(out, M)[0])


def test_the_sleeve_end_stays_sewn_and_keeps_its_lengths():
    M, X = _case()
    out, _ = sb.place(M, X, _limb(), GAP, ["cuff.L"])
    assert np.linalg.norm(out[M["sew"][:, 0]] - out[M["sew"][:, 1]], axis=1).max() < 1e-6
    f, uv = M["F"][M["piece"][M["F"][:, 0]] == 1], M["uv"]
    e = np.r_[f[:, :2], f[:, 1:]]
    e = e[~np.isin(e, M["sew"]).all(1)]
    l = np.linalg.norm(out[e[:, 0]] - out[e[:, 1]], axis=1) / np.linalg.norm(uv[e[:, 0]] - uv[e[:, 1]], axis=1)
    assert np.percentile(l, 5) > so.SHORT - 0.05 and np.percentile(l, 95) < so.LONG + 0.05


def test_a_band_too_short_for_the_limb_is_refused_with_both_numbers():
    M, X = _case(long=0.17)
    out, rep = sb.place(M, X, _limb(), GAP, ["cuff.L"])
    assert not rep["cuff.L"]["built"] and "it is " in rep["cuff.L"]["why"] and "to go round" in rep["cuff.L"]["why"]
    assert (out == X).all()


def test_the_room_a_band_is_told_to_have_is_enough():
    """On a limb that flares: it once read "190 mm round, it needs 184"."""
    limb = _limb(taper=-0.3)
    M, X = _case()
    has, needs = (int(w) for w in re.findall(r"(\d+) mm", sb.place(M, X, limb, GAP, ["cuff.L"])[1]["cuff.L"]["why"]))
    assert has == 190 and needs > has
    M, X = _case(long=0.21 * (needs + 1) / has)
    assert _fine(sb.place(M, X, limb, GAP, ["cuff.L"])[1]["cuff.L"])


def test_a_band_long_enough_that_cannot_stand_clear_is_told_so():
    M, X = _case(long=0.205, tall=0.10)
    _, rep = sb.place(M, X, _limb(taper=0.5), GAP, ["cuff.L"])
    assert "long enough" in rep["cuff.L"]["why"] and "needs" not in rep["cuff.L"]["why"]
    assert "cuffLength" in pg.band_row("cuff.L", rep["cuff.L"])["why"]


def test_of_the_near_places_that_pass_the_truest_is_taken(monkeypatch):
    M, X = _case(radius=0.5)
    body, b = _limb(taper=0.06), sb.bands(M, ["cuff.L"])[0]
    offs, real = [], sb.reads
    monkeypatch.setattr(sb, "TRUE_PCT", 0.0)      # (none is true enough to end the search at)
    monkeypatch.setattr(sb, "reads", lambda *a: offs.append(real(*a)) or offs[-1])
    r = sb.ring(M, X, body, GAP, b)[1]
    tried = [o["length_off_pct"] for o in offs[:-1] if sb.smooth(o)]
    assert len(tried) > 2 and min(tried) < tried[0] and r["length_off_pct"] == pytest.approx(min(tried), abs=0.05)
    assert abs(r["slid_mm"]) <= 1000 * sb.NEAR + 1e-6


# ------------------------------------------------------------------ the wiring: what the solver is handed, what the gate reads


def test_the_cleared_start_has_its_bands_built():
    M, X = _case()
    b = sb.bands(M, ["cuff.L"])[0]
    out, _, opened = ss.clear(M, X, _limb(), {}, ["cuff.L"])
    assert _fine(opened["bands"]["cuff.L"]) and sb.smooth(sb.reads(M, out, b))
    assert not sb.smooth(sb.reads(M, ss.clear(M, X, _limb(), {})[0], b))        # (a soft one is left as the fit has it)


def _gate_rows(monkeypatch, **kw):
    M, X = _case(**kw)
    monkeypatch.setattr(cloth, "made_pieces", lambda *a, **k: ["cuff.L"])
    res = {"mesh": M, "A": X, "body": _limb(), "pieces": {"pieces": dict.fromkeys(M["names"], {}), "interfaced": [],
                                                       "seams": [("cuff.L:a>b", "sleeve.L:a>b")]}}
    return {r["id"]: r for r in pg.start_rows(res, {"fabric": "jersey"})}


def test_the_gate_of_a_start_has_a_row_for_its_band(monkeypatch):
    assert _gate_rows(monkeypatch)["start_band_cuff.L"]["status"] == "PASS"
    r = _gate_rows(monkeypatch, long=0.17)["start_band_cuff.L"]
    assert r["status"] == "FAIL" and "to go round" in r["why"]
    assert "cuffEase" in dress_answer.change(r, {"kind": "shirt"}, {})


def test_the_gate_of_a_start_refuses_a_band_that_came_out_crumpled(monkeypatch):
    monkeypatch.setattr(sb, "place", lambda M, X, *a: (X, {"cuff.L": dict(sb.reads(M, X, sb.bands(M, ["cuff.L"])[0]), built=True)}))
    assert _gate_rows(monkeypatch)["start_band_cuff.L"]["status"] == "FAIL"


def test_a_settled_bands_creases_are_facts():
    M, X = _case()
    start = {"fold_p95_deg": 18.0, "fold_max_deg": 25.0}
    d = dict(M, X=X, made=["cuff.L"], rows=[{"id": "start_band_cuff.L", "ours": start}])
    v = dress_facts.bands(d)["cuff.L"]
    assert v["start"] == {"p95_deg": 18.0, "max_deg": 25.0} and v["max_deg"] >= v["p95_deg"] > sb.FOLD_DEG
    f = {"asked": {}, "girths": {}, "stretch_pct": {"cuff.L": 1.2}, "made": ["cuff.L"], "bands": {"cuff.L": v}, "seams": {}, "neckline_mm": {},
         "width_mm": {}, "past_wrist_mm": None, "moving_mm": None}
    said = "\n".join(dress_facts.lines(f))
    assert f"cuff.L bends {v['p95_deg']} degrees" in said and "started at 18.0 and 25.0" in said
    assert "creased" in dress_facts.readings(f)[0]
    assert not dress_facts.readings(dict(f, bands={"cuff.L": dict(v, p95_deg=19.0)}))
    assert dress_facts.bands(dict(d, closures=[])) == {}


def test_a_slit_sewn_shut_above_a_lapped_band_is_refused():
    """(what crumpled the shirt's cuffs: its slit's seam held the ends together, its button held them 2 cm past each other)"""
    M, X = _case(zipped=True)
    _, rep = sb.place(M, X, _limb(), GAP, ["cuff.L"])
    assert not rep["cuff.L"]["built"] and '"lap"' in rep["cuff.L"]["why"]


def test_a_soft_piece_or_an_open_one_is_no_band():
    M, X = _case()
    assert sb.bands(M, []) == [] and sb.bands(dict(M, closures=[]), ["cuff.L"]) == []
    assert sb.bands(dict(M, closures=[dict(M["closures"][0], closed=[False])]), ["cuff.L"]) == []


def test_opening_cloth_leaves_the_seam_to_a_held_band():
    M, X = _case()
    body = _limb()
    X, _ = sb.place(M, X, body, GAP, ["cuff.L"])
    n = int((M["piece"] == 0).sum())
    X[n + 22 + 5] = X[n + 22 + 6] + 1e-5          # sleeve cloth squeezed on itself one row off the seam
    assert len(so.crushed(X, M))
    out, rep = so.relax(M, X, body, GAP, made=["cuff.L"])
    assert rep["moved"] and np.allclose(out[:n], X[:n])
    assert np.linalg.norm(out[M["sew"][:, 0]] - out[M["sew"][:, 1]], axis=1).max() < 1e-6


@pytest.mark.parametrize("taper, opens", [(0.0, True), (-0.15, False)])
def test_cloth_squeezed_at_a_held_band_is_opened_or_soon_left(taper, opens):
    """(a vertex by the band went to and fro between two faces for all 16 rounds; where nothing gives, it stops early)"""
    M, X = _case()
    body = _limb(taper=taper)
    X, _ = sb.place(M, X, body, GAP, ["cuff.L"])
    _, rep = so.relax(M, X, body, GAP, made=["cuff.L"])
    assert rep["spots"] and rep["rounds"] < so.ROUNDS / 2 and (rep["left"] == 0) == opens, rep


def test_the_gate_refuses_a_band_left_crumpled():
    """The start gate reads what the start says of each band: smooth passes, crumpled or stretched fails with the way out."""
    good = {"built": True, "fold_p95_deg": 19.0, "fold_max_deg": 31.0, "length_off_pct": 2.0, "button_gap_mm": 2.0}
    tight = dict(good, built=False, why="it is 177 mm round when fastened; to go round the limb there it needs 188 mm at least")
    for b, status in ((good, "PASS"), (dict(good, fold_p95_deg=48.0), "FAIL"), (dict(good, length_off_pct=30.0), "FAIL"), (tight, "FAIL")):
        r = pg.band_row("cuff.L", b)
        assert (r["id"], r["status"]) == ("start_band_cuff.L", status)
    assert "cuffEase" in r["why"] and "188 mm" in r["why"]


def test_simons_slit_laps_and_its_cuff_has_room():
    t = json.loads((files("hifipushie") / "cloth_designs.json").read_text())
    simon = t["simon"]
    slits = [c for c in simon["closures"] if c["name"].startswith("placket")]
    assert len(slits) == 2 and all(c["kind"] == "lap" and c["kind"] in closures.UNFASTENED for c in slits)
    wrist, ease = 144.2, simon["options"]["cuffEase"]
    assert wrist * (1 + ease) >= 187             # what a smooth cuff needs round that arm, clear of the skin
