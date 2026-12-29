"""Swept-back tied hair as a flow field, and its STYLE (hair_flow.py: groom.tied), the route of Tess's accepted hair
(th_W18). No Blender. `uv run pytest tests/test_hair_flow.py`.

What these hold: every way runs back to the tie and stays in the hair; the banks of a parting stay on their own side in
front; volume stands up from the root; escaped curls are fine separate locks near the face; a wrong style word is an error."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from test_hair_loose import _ball_head  # noqa: E402

from hifipushie import hair, hair_tied as ht  # noqa: E402
from hifipushie import hair_flow_style
from hifipushie import hair_groom, hair_spec


def _grow(tied, seed=2):
    sc, _ = _ball_head()
    spec = {"hair": {"style": "strands", "groom": {"tied": tied, "seed": seed}}}
    g = hair_groom.groom_params(spec)
    line = hair_groom.hairline(sc, g)
    return sc, g, line, ht.grow(sc, g, line, np.random.default_rng(seed))


def _world(sc, lk):
    return hair_spec.lock_world(sc, lk, lk["pts"])


def test_every_way_ends_in_the_tie_and_stays_in_the_hair():
    for tied in ({"tie": "low", "side": "left"}, {"tie": "high", "part": "none", "tightness": 0.9}, {"tie": "top"}):
        sc, g, line, locks = _grow(tied)
        tp = ht.params(g["tie"])[0]
        tie = hair.dirs(*tp["at"])
        for k, lk in locks.items():
            if not k.startswith("tg"):
                continue
            pts = np.asarray(lk["pts"], float)
            end = hair.dirs(pts[-1, 0], pts[-1, 1])
            assert float(end @ tie) > 0.999, (tied, k)
            assert pts[:, 2].min() >= 0.0 and pts[:, 2].max() < 0.06, (k, pts[:, 2])
            far = np.degrees(np.arccos(np.clip(hair.dirs(pts[:, 0], pts[:, 1]) @ tie, -1, 1))) > 25
            fa = np.abs(((pts[:, 0] + 180) % 360) - 180)
            over = tp["gather"]["overhang"] + 6.0  # (smoothing rounds the keep-in's corner by a few degrees)
            lim = hair_groom._line_at(line, pts[:, 0]) - over
            ok = (pts[:, 1] >= lim) | ~far | ((fa > 52) & (fa < 112))
            assert ok.all(), (tied, k, pts[~ok])


def test_sides_of_a_parting_stay_on_their_side_in_front():
    sc, g, line, locks = _grow({"tie": "low", "side": "left", "tightness": 0.4})
    n = 0
    for k, lk in locks.items():
        if not k.startswith("tg"):
            continue
        P = _world(sc, lk) - sc.C
        if P[0, 1] > -0.03 or abs(P[0, 0]) < 0.015:
            continue  # roots in the front, off the parting
        front = P[:, 1] < 0.0
        assert np.all(np.sign(P[front, 0]) == np.sign(P[0, 0])), (k, P[front, 0])
        n += 1
    assert n > 10
    # rows of roots on the parting's banks
    on = [k for k, lk in locks.items() if k.startswith("tg1_") and abs((_world(sc, lk) - sc.C)[0, 0]) < 0.006
          and (_world(sc, lk) - sc.C)[0, 2] > 0.04 and (_world(sc, lk) - sc.C)[0, 1] < 0.03]
    assert len(on) >= 6, on
    _, _, _, none = _grow({"tie": "low", "part": "none"})
    on0 = [k for k, lk in none.items() if k.startswith("tg1_") and abs((_world(sc, lk) - sc.C)[0, 0]) < 0.006
           and (_world(sc, lk) - sc.C)[0, 2] > 0.04 and (_world(sc, lk) - sc.C)[0, 1] < 0.03]
    assert len(on0) < len(on)


def test_volume_stands_up_from_the_root_and_arcs():
    """tesshair7 (Joe's red lines on Tess: hers RISES from the parting, arcs up and over, then out and down the side;
    ours ran "in nearly straight lines, laid flat along the skull like a combed cap"; "it's flat"). The style word
    `volume`: the hair stands up out of its root within a couple of cm (a rise, not a shell offset), carries a dome
    in layers, keeps it until just before the tie, and its way first FALLS sideways / down from the root before it
    turns to the tie (convex). volume 0 = the cap of before, exactly."""
    base = {"tie": "low", "tightness": 0.85, "neatness": 0.95, "wisps": 0}
    s0, s1 = hair_flow_style.style({**base, "volume": 0}), hair_flow_style.style({**base, "volume": 0.6})
    assert "volume" not in s0["tie"]["gather"]
    v = s1["tie"]["gather"]["volume"]
    assert 0.015 < v["crown"] < 0.03 and v["nape"] < v["side"] and 0 < v["rise"] < 0.03 and v["arc"] > 0.4
    # default: the style's lift (1 - tightness): a sleek head stays a cap, a loose one has body
    assert hair_flow_style.style({"tightness": 0.95})["tie"]["gather"].get("volume", {"crown": 0})["crown"] < 0.003
    assert hair_flow_style.style({"tightness": 0.2})["tie"]["gather"]["volume"]["crown"] > 0.02
    assert hair_flow_style.style({**base, "volume": {"amount": 0.6, "crown": 0.5}})["tie"]["gather"]["volume"]["crown"] < v["crown"] * 0.6
    assert hair_flow_style.style({**base, "volume": {"amount": 0.6, "root": 1.0}})["tie"]["gather"]["volume"]["rise"] < v["rise"]
    try:
        hair_flow_style.style({**base, "volume": {"amout": 1}})
        raise AssertionError("accepted a wrong key")
    except ValueError as e:
        assert "amount" in str(e)
    sc, g, line, L0 = _grow({**base, "volume": 0})
    _, _, _, L1 = _grow({**base, "volume": 0.6})
    _, _, _, L2 = _grow({**base, "volume": {"amount": 0.6, "layers": 0.0}})

    def top(locks, layer=95):
        hs, rise, lat = [], [], []
        for k, lk in locks.items():
            if not k.startswith("tg1_"):
                continue
            P = np.asarray(lk["pts"], float)
            fa = abs(((P[0, 0] + 180) % 360) - 180)
            if fa > 60 or P[0, 1] < 35:
                continue  # rooted on top, in front
            W = _world(sc, lk)
            s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(W, axis=0), axis=1))]
            hs.append(P[:int(0.7 * len(P)), 2].max())  # (not the last stretch: every way ends at the tie, off the scalp)
            rise.append(float(np.interp(0.03, s, P[:, 2])))  # m off the scalp 3 cm along the lock
            # how far the way leaves the straight line root -> end, sideways (m): the arc
            ch = W[-1] - W[0]
            d = W - W[0]
            off = d - np.outer(d @ ch / (ch @ ch), ch)
            lat.append(np.linalg.norm(off, axis=1).max())
        return float(np.percentile(hs, layer)), float(np.median(rise)), float(np.median(lat)), float(np.percentile(hs, 10))
    t0, r0, a0, _ = top(L0)
    t1, r1, a1, lo1 = top(L1)
    t2, _, _, lo2 = top(L2)
    assert t0 < 0.015 and t1 > t0 + 0.008, (t0, t1)  # a cap; a dome
    assert r1 > r0 + 0.004 and r1 > 0.007, (r0, r1)  # it stands up within 3 cm of the root
    assert a1 > a0 + 0.008, (a0, a1)  # the way bows out before it turns to the tie
    assert lo1 < 0.85 * t1 and lo2 > lo1 + 0.003, (lo1, t1, lo2)  # layers: locks at every height; layers 0 = one shell
    for locks in (L1,):  # every way still ends in the tie, on its own side of a centre part in front
        tp = ht.params(g["tie"])[0]
        td = hair.dirs(*tp["at"])
        for k, lk in locks.items():
            if k.startswith("tg"):
                P = _world(sc, lk) - sc.C
                assert np.degrees(np.arccos(np.clip(P[-1] @ td / np.linalg.norm(P[-1]), -1, 1))) < 4, k
                assert np.asarray(lk["pts"])[:, 2].min() >= 0.0, k


def test_escaped_curls_are_fine_separate_locks_near_the_face():
    """tesshair7 round two (Joe since round one: "front wispies", softer, curlier, separate): wisps.curls = fine
    separate locks (a few hairs, a few mm wide) that leave the hair at the forehead's corners, the temples and in
    front of the ears, each with its own length and curl, hanging close to the face and never over an eye. Under hair
    with volume the flat clumps on the skin are cut back (they were a grey veil)."""
    base = {"tie": "low", "tightness": 0.85, "neatness": 0.95, "volume": 0.5, "wisps": {"amount": 0.6}}
    st = hair_flow_style.style(base)
    assert st["tie"]["wisps"]["curls"] == 5
    assert st["tie"]["wisps"]["count"] < hair_flow_style.style({**base, "volume": 0})["tie"]["wisps"]["count"]
    assert hair_flow_style.style({**base, "wisps": {"amount": 0.6, "curls": 0}})["tie"]["wisps"]["curls"] == 0
    sc, g, line, L = _grow({**base, "wisps": {"amount": 0.6, "curls": 8}})
    cu = {k: lk for k, lk in L.items() if k.startswith("tk")}
    assert 10 <= len(cu) <= 16, len(cu)
    lens, sides, curl = [], [], []
    for k, lk in cu.items():
        P = _world(sc, lk) - sc.C
        assert 4 <= lk["hairs"] <= 16 and lk["width"] <= 0.005 and lk["free"] == 1.0, k
        az0 = abs(np.degrees(np.arctan2(P[0, 0], -P[0, 1])))
        assert 12 < az0 < 90, (k, az0)  # the forehead's corner .. in front of the ear
        assert P[-1, 2] < P[0, 2] - 0.01, k  # it falls
        assert np.linalg.norm(P - P[0], axis=1).max() < 0.2
        d = np.linalg.norm(P, axis=1) - np.linalg.norm(P[0])
        assert d.max() < 0.055, (k, d.max())  # close to the head, not out in the air
        s = np.linalg.norm(np.diff(P, axis=0), axis=1).sum()
        curl.append(s / np.linalg.norm(P[-1] - P[0]))  # curled: longer than its chord
        lens.append(s)
        sides.append(np.sign(P[0, 0]))
        assert np.sign(P[-1, 0]) == np.sign(P[0, 0]) or abs(P[-1, 0]) < 0.02, k  # on its own side of the face
    assert max(lens) > 1.6 * min(lens) and {-1.0, 1.0} <= set(sides)
    assert 1.0 < np.mean(curl) < 1.08 and min(curl) >= 1.0, (np.mean(curl), min(curl))
    _, _, _, L0 = _grow({**base, "wisps": {"amount": 0.6, "curls": 0}})
    assert not any(k.startswith("tk") for k in L0)
    assert [k for k in L0 if not k.startswith("tk")] == [k for k in L if not k.startswith("tk")]  # the others' draws stay


def test_style_words():
    s = hair_flow_style.style({})
    assert s["tie"]["at"] == [180.0, -6.0] and s["parting"]["side"] == "centre"
    assert hair_flow_style.style({"tie": "high", "side": "left"})["tie"]["at"] == [150.0, 40.0]
    assert hair_flow_style.style({"side": "right"})["tie"]["at"][0] == 210.0
    assert hair_flow_style.style({"part": "none"})["parting"] == {"side": "none"}
    assert hair_flow_style.style({"tail": "bun"})["tie"]["tail"]["coil"] > 0
    assert hair_flow_style.style({"tail": {"kind": "plait"}})["tie"]["tail"]["plait"]
    assert hair_flow_style.style({"tail": "none"})["tie"]["tail"] is False
    assert hair_flow_style.style({"ears": "covered"})["tie"]["gather"]["ears"] > 0
    assert hair_flow_style.style({"neatness": 0.1})["strands"]["halo"] > hair_flow_style.style({"neatness": 0.9})["strands"]["halo"]
    assert hair_flow_style.style({"detail": {"tie": {"gather": {"spacing": 0.03}}}})["tie"]["gather"]["spacing"] == 0.03
    half = hair_flow_style.style({"half": True, "length": 0.35})
    assert half["loose"]["length"] == 0.35 and half["tie"]["gather"]["above"] is not None
    for bad in ({"tie": "sideways"}, {"side": "up"}, {"part": "zigzag"}, {"tail": {"kind": "mullet"}}, {"hieght": 1}):
        try:
            hair_flow_style.style(bad)
            raise AssertionError(f"accepted {bad}")
        except ValueError:
            pass
    # the spec's own strand dials win over the style's
    from hifipushie import hair_cards as hc
    S = hc.strands_of({"hair": {"groom": {"tied": {"neatness": 0.0}}, "strands": {"halo": 0.05, "free": {"frizz": 0.9}}}})
    assert S["halo"] == 0.05 and S["free"]["frizz"] == 0.9 and "flyaway" in S["free"]
    try:
        hair_groom.groom_params({"hair": {"groom": {"tied": {}, "tie": {"at": [180, 20]}}}})
        raise AssertionError("tied + tie accepted")
    except hair.HairError as e:
        assert "detail" in str(e)
