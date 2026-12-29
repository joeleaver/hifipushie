"""Fitting the one human mesh (humanfit.py): a nudge moves its landmark, a broken solve is refused.
uv run pytest tests/test_humanfit.py (needs the gnm and makehuman packs)."""

import numpy as np

from hifipushie import assets, humanfit as hf
from hifipushie import humanfit_integrity, humanfit_sheet, humanfit_solve


def have():
    try:
        assets.path("gnm", "gnm/shape/data/versions/v3_0/gnm_head.npz")
        from hifipushie import makehuman
        makehuman.body({"age": 25, "sex": 0.5})
        return True
    except Exception as err:
        print("skipped:", str(err)[:80])
        return False


def base(seed=3, **body):
    return {"body": {"source": "human", "age": 34, "sex": 1.0, **body}, "head": {"seed": seed, "spread": 0.5}}


def test_nudge_moves_one_landmark():
    b = base()
    L0 = hf.state(b)["L"]
    nb, rep = humanfit_solve.nudge(b, "nose_tip", move=[0.0, -0.003, 0.002])
    assert np.abs(np.array(rep["got_mm"]) - [0, -3, 2]).max() < 0.4
    L1 = hf.state(nb)["L"]
    far = np.linalg.norm(L0[:68] - L0[30], axis=1) > 0.05
    assert np.linalg.norm(L1[:68] - L0[:68], axis=1)[far].max() < 0.0015
    assert rep["integrity"]["ok"]
    # past what the sliders can do: the rest is a correction layer, said so, and it survives a later change
    # (3 cm squeezes the face's edges past the limit: refused, the input handed back, unless forced)
    nb2, rep2 = humanfit_solve.nudge(b, "chin", move=[0.0, 0.0, -0.03])
    # (its refusal used to rest on sub-millimetre lid edges read as "x3.3": slivers no longer count (hf.SLIVER, the
    # reference-modelling study), so within the plausible range it may pass; forced past it, it is still BROKEN)
    # and the correction layer has a size guard of its own (hf.NUDGE_CORR x radius): 3 cm is refused, unforced
    assert nb2 is b and "refused" in rep2, rep2.get("by_correction_mm")
    assert not humanfit_solve.nudge(b, "chin", move=[0.0, 0.0, -0.03], force=True)[1]["integrity"]["ok"]
    nb2, rep2 = humanfit_solve.nudge(b, "chin", move=[0.0, 0.0, -0.03], force=True)
    assert rep2["by_correction_mm"] > 1.0 and abs(rep2["got_mm"][2] + 30) < 1.5
    assert nb2["head"]["shape"]["push_more"]
    nb3, _ = humanfit_solve.solve(nb2, {"nose_width": "+1"})
    assert nb3["head"]["shape"]["push_more"] == nb2["head"]["shape"]["push_more"]


def test_a_broken_solve_is_refused():
    """A mouth widened until lip faces fold: solve hands back the base it was given (rep["refused"] says why, the
    broken result's integrity is reported), and returns the broken one only with force=True."""
    b = base()
    m0 = hf.state(b)["measures"]["mouth_width"]
    nb, rep = humanfit_solve.solve(b, {"mouth_width": m0 * 1.35})
    if rep["integrity"]["ok"]:  # (if this face can take it, nothing to refuse: the guard is tested below directly)
        nb2, rep2 = humanfit_integrity._guarded(b, {"x": 1}, {"integrity": {"ok": False, "broken": ["test"], "warnings": []}}, False)
        assert nb2 is b and "refused" in rep2
        return
    assert nb is b and "refused" in rep and "BROKEN" in humanfit_sheet.report_text(rep)
    nbf, repf = humanfit_solve.solve(b, {"mouth_width": m0 * 1.35}, force=True)
    assert nbf is not b and "refused" not in repf


if __name__ == "__main__":
    if have():
        for fn in (test_nudge_moves_one_landmark, test_a_broken_solve_is_refused):
            fn()
            print("ok", fn.__name__)
