"""The orbit's moves (eye depth) each move their own measure; the whole-lid solve on GNM. Needs the GNM pack."""
import numpy as np
import pytest

from hifipushie import assets

try:
    assets.pack("gnm")
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False
pytestmark = pytest.mark.skipif(not HAVE, reason="GNM asset pack not installed")


def test_orbit_moves_move_their_measure_alone():
    """Every orbit move: its measure 1 mm, the 26 others, the lid's seat on the ball, the opening, the corners and the
    profile line held."""
    from hifipushie import gnm_mm
    sp = gnm_mm._space()
    r0 = gnm_mm.readers(sp["T"])
    assert set(gnm_mm.ORBIT) <= set(gnm_mm.NAMES) and len(gnm_mm.NAMES) == 27
    for n in gnm_mm.ORBIT:
        d = gnm_mm.direction("mm:" + n)
        r = gnm_mm.readers(sp["T"] + np.tensordot(d * 2.0, sp["IB"], 1))
        assert abs((r[n] - r0[n]) - 2.0) < 0.1, n
        assert max(abs(r[k] - r0[k]) for k in gnm_mm.HELD if k != n) < 0.1, n
        assert np.linalg.norm(d) < 2.0, (n, np.linalg.norm(d))


def test_whole_lid_solve_on_gnm():
    """blockin_lid.solve from GNM's template (a wedge: no platform, a 14 deg turn) toward donor s376: the platform comes
    onto the ball and the turn sharpens, the margins and the mm measures stay; `clear` lifts the designed platform."""
    from hifipushie import blockin_lid as bl
    c0 = np.zeros(170)
    s = bl.solve(c0, bl.donor("s376"))
    a, b = bl.mean_structure(c0), bl.mean_structure(s["c"])
    assert b["platform_s"] < a["platform_s"] - 0.5 and b["tuck"] > a["tuck"] + 4, (a, b)
    assert s["margins"] < 0.2 and s["mm"] < 0.6 and s["miss"] < s["miss0"] and s["dc"] < 12, s
    s2 = bl.solve(c0, bl.donor("s376"), clear=0.6)
    assert bl.mean_structure(s2["c"])["platform_s"] > b["platform_s"] + 0.2
    with pytest.raises(ValueError):
        bl.donor("no_such_donor_model")
