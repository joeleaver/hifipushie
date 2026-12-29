"""Strand grooms (hair_strands.py): the strand cache's key, stacks unchanged unless asked, hair age through the tie; and the
cards' atlas edge padding. No Blender. `uv run python tests/test_hair_strands.py`."""


import numpy as np

from hifipushie import hair_cards as hc
from hifipushie import hair_cards_atlas
from hifipushie import hair_strands_guides, hair_strands_job


def _lock(name, P, width=0.03, free=1.0, core=None):
    return {"name": name, "pts": np.asarray(P, float).tolist(), "handles": None, "radius": None, "tilt": None,
            "inputs": {"Width": width, "Thickness": 0.005, "Cup": 0.0, "Taper": 0.3, "Belly": 0.3, "Root": 0.8,
                       "Twist": 0.0, "Flip": 0.0}, "free": free, "core": core}


def test_strands_key_is_the_content():
    """The same strands job written twice (its npz files carry the time they were zipped) has ONE key: the groom is
    evaluated once for a look and every tier of an export, not once each."""
    import tempfile, time
    from pathlib import Path
    keys = []
    for i in range(2):
        d = Path(tempfile.mkdtemp())
        for nm in ("g", "s", "c"):
            np.savez(d / f"{nm}.npz", pts=np.arange(30, dtype=np.float32).reshape(10, 3), n=np.arange(4))
        sd = {"scalp": str(d / "s.npz"), "collide": str(d / "c.npz"), "look": {"lit": "#%06x" % i}, "physical": {"count": 5},
              "groups": [{"name": "hair_guides", "guides": str(d / "g.npz"), "stack": [["x", {"a": 1.0}]]}], "e0": -70.0}
        keys.append(hair_strands_job.key(sd))
        time.sleep(2.1)
    assert keys[0] == keys[1], keys


def test_atlas_edges_are_padded_not_black():
    """Transparent and anti-aliased texels carry the strands' own colour (edge padding): black or dark RGB under
    the alpha bleeds in through filtering and mips as a dark fringe round every card (Godot)."""
    S = {**hc.strands_of({}), "atlas": 512, "short": True}
    lk = {"lit": "#54463c", "gap": "#3a312b", "grey": "#cfc7bd"}
    at = hair_cards_atlas.atlas(S, lk, key="edges")
    c = at["color"]
    a = c[..., 3]
    lum = c[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    core, rim, clear = a > 0.8, (a > 0.03) & (a < 0.5), a < 0.03
    assert core.any() and rim.any() and clear.any()
    assert np.median(lum[clear]) > 0.5 * np.median(lum[core]), (np.median(lum[clear]), np.median(lum[core]))
    assert np.median(lum[rim]) > 0.85 * np.median(lum[core]), (np.median(lum[rim]), np.median(lum[core]))


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)


def test_hair_age_runs_on_through_the_tie():
    """tesshair7 (the colour model): the look's `sun` / `highlights` go by the hair's AGE, m from the scalp (guide
    arrays a0 / a1). A tail's lock starts where the gathered hair ended, not at a new dark root; head locks and
    wisps start at 0. And the look's defaults VARY (natural hair is never one colour), flat is asked for."""
    from hifipushie import hair
    S = {**hc.STRANDS, "wave": 0.0}
    P = [[0.0, -0.09, 0.05], [0.0, -0.06, 0.08], [0.0, -0.02, 0.1], [0.0, 0.03, 0.1]]
    Q = [[0.0, 0.03, 0.1], [0.0, 0.06, 0.05], [0.0, 0.07, 0.0], [0.0, 0.07, -0.08]]
    g = _lock("tg1_0", P, free=0.0)
    t = _lock("tt0", Q, free=1.0)
    G = hair_strands_guides.lock_guides([g, t], np.zeros(3), S)
    gl = float(np.linalg.norm(np.diff(np.asarray(P), axis=0), axis=1).sum())
    assert G["head"]["a0"].tolist() == [0.0] and abs(float(G["head"]["a1"][0]) - gl) < 0.01
    assert abs(float(G["free"]["a0"][0]) - gl) < 1e-6 and float(G["free"]["a1"][0]) > gl + 0.15
    G2 = hair_strands_guides.lock_guides([dict(_lock("loose3", Q, free=1.0))], np.zeros(3), S)  # loose hair: its own root
    assert G2["free"]["a0"].tolist() == [0.0]
    lk = hair.full_look({})
    assert lk["variation"] > 0 and lk["sun"] > 0 and lk["highlights"] == 0 and lk["fly_light"] > 0
    flat = hair.full_look({"variation": 0, "sun": 0, "fly_light": 0, "vary": 0})
    assert flat["variation"] == 0 and flat["sun"] == 0


def test_halo_and_free_dials_only_when_asked():
    """halo = 0 and no strands.free: the stacks are the old ones exactly (the strand cache's key); halo adds the lens
    inputs, less of it on hair that left the head; strands.free overrides dials for that hair alone."""
    S = {**hc.STRANDS}
    st = hair_strands_job.stacks(S, 8.0, 8.0, 0.0, 0.05)
    assert not any(k in st["hair_guides"][0][1] for k in ("Halo", "Fine"))
    sh = hair_strands_job.stacks({**S, "halo": 0.5}, 8.0, 8.0, 0.0, 0.05)
    assert abs(sh["hair_guides"][0][1]["Halo"] - 0.05) < 1e-9
    assert sh["hair_guides_free"][0][1]["Halo"] < 0.5 * sh["hair_guides"][0][1]["Halo"]
    sf = hair_strands_job.stacks({**S, "free": {"loose": 0.0}}, 8.0, 8.0, 0.0, 0.05)
    assert sf["hair_guides"] == st["hair_guides"]
    assert [g for g, _ in sf["hair_guides_free"]].count("Hair Curves Noise") == 0
    assert [g for g, _ in st["hair_guides_free"]].count("Hair Curves Noise") == 1
