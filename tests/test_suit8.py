"""A front worn open starts without its lap's layers (garment key open_lap; Tess's coat).
Run: uv run python tests/test_suit8.py"""

from hifipushie import cloth


def test_open_front_lap_offset():
    """Suit 9: the over front of a closure worn open can start without its lap's layers (garment key open_lap)."""
    torso = ["front.L", "front.R", "back"]
    cl = [{"name": "front", "state": "open", "over": "front.L", "under": "front.R"}]
    assert not cloth.OPEN_LAP  # the default: a front worn open is not lapped as if buttoned
    assert cloth.open_unlapped({"closures": cl}, torso) == {"front.L"}
    assert cloth.open_unlapped({"closures": cl, "open_lap": False}, torso) == {"front.L"}
    assert cloth.open_unlapped({"closures": cl, "open_lap": True}, torso) == set()
    shut = [dict(cl[0], state="closed")]
    assert cloth.open_unlapped({"closures": shut, "open_lap": False}, torso) == set()  # a buttoned front keeps its lap
    cuff = [{"name": "cuff", "state": "open", "over": "cuff.L", "under": "cuff.L"}]
    assert cloth.open_unlapped({"closures": cuff, "open_lap": False}, torso) == set()


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
