"""The GNM driving manual (gnm_driving_guide.md, parsed by gnm_manual): every control it names is a real block-in move;
an mm: move moves its own measure; the ruler takes model names."""
import pytest

from hifipushie import gnm_controls as gcm, gnm_manual as gm

pytestmark = pytest.mark.skipif(not gcm.DATA.exists(), reason="gnm_controls.npz not built")


def test_entries_parse_and_name_real_moves():
    from hifipushie import blockin as bi
    es = gm.entries()
    assert len(es) >= 40
    seen = set()
    for e in es:
        assert e["see"] and e["use"] and e["section"]
        for m in e["moves"]:
            for part in m.replace(" + ", ",").split(","):
                p = part.strip().split(" ")[0]
                if p and p not in seen:
                    seen.add(p)
                    bi.direction(p)    # raises on an unknown move
    assert {"pc:upper_lip_region0", "head_size", "pc:nose_region0", "under_chin!"} <= seen
    assert len(gm.alike()) >= 6


def test_mm_moves_move_their_measure_alone():
    """mm:<measure> moves that measure 1 mm and holds the others (in mm) and the face's place."""
    import numpy as np
    from hifipushie import blockin as bi, gnm_mm
    sp = gnm_mm._space()
    r0 = gnm_mm.readers(sp["T"])
    for n in ("pupils_apart", "chin_forward", "forehead_forward", "philtrum_length", "tip_forward"):
        d = bi.direction("mm:" + n)
        r = gnm_mm.readers(sp["T"] + np.tensordot(d * 2.0, sp["IB"], 1))
        assert abs((r[n] - r0[n]) - 2.0) < 0.15, n
        others = [abs(r[k] - r0[k]) for k in gnm_mm.HELD if k != n]
        assert max(others) < 0.3, (n, max(others))
        assert np.linalg.norm(d) < 1.5, n


def test_ruler_takes_model_names(monkeypatch):
    """gnm_controls(ruler="a,b") gives ruler two model NAMES, and ruler loads them. It read `store` without importing
    it, so every ruler call by name was a NameError (found 2026-11-11 by the split's undefined-name check)."""
    import numpy as np
    from hifipushie import blockin as bi, store
    rng = np.random.default_rng(4)
    ids = {"m_a": rng.normal(0, 1, 170), "m_b": rng.normal(0, 1, 170)}

    def load(name):
        spec = {"base": {"head": {}}}
        bi.set_identity(spec, ids[name])
        return spec
    monkeypatch.setattr(store, "load", load)
    by_name = bi.ruler("m_a", "m_b")
    by_vec = bi.ruler(np.round(ids["m_a"], 5), np.round(ids["m_b"], 5))  # (set_identity keeps 5 decimals)
    assert [r["measure"] for r in by_name] == [r["measure"] for r in by_vec]
    assert all(abs(x["gap"] - y["gap"]) < 1e-9 for x, y in zip(by_name, by_vec))
