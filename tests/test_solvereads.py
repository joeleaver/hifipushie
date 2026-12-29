"""The joint solve's guards (solve_report's hold, cmax) and blockin_steps.solve_step carrying its state across calls (needs
the workspace block-in tn_T00, skipped without it)."""
import shutil

import numpy as np
import pytest

from hifipushie import assets, face_ruler as fr, solve_report as sr, store
from hifipushie import face_ruler_solve

try:
    assets.pack("gnm")
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False
pytestmark = pytest.mark.skipif(not HAVE, reason="GNM asset pack not installed")
REF = "tn_T00"
need_ref = pytest.mark.skipif(not (store.HOME / REF / "human_refs.json").exists(), reason=f"workspace model {REF} not present")


def _obs(J, o, typ="outline", view="front", sig=0.3):
    return [{"type": typ, "view": view, "o": float(o[i]), "J": J[i], "sig": sig} for i in range(len(o))]


# ---- the measures and the model's own read -----------------------------------------------------------------------------


def test_hold_keeps_an_unread_measure_at_the_start():
    rw = sr.rows()
    head = fr.gnm_head(np.zeros(170))
    k = rw["names"].index("eyes_forward")
    rng = np.random.default_rng(1)
    J = rng.standard_normal((40, 170)) * 0.3               # 40 reads: 170 comps are not pinned, the prior fills the rest
    c = rng.standard_normal(170)
    c *= 6.0 / np.linalg.norm(c)
    obs = _obs(J, J @ c)
    free = face_ruler_solve.solve(obs, head)
    read = np.ones(len(rw["names"]))
    read[k] = 0.0
    held = face_ruler_solve.solve(obs + sr.hold_rows(read), head)
    assert abs(rw["R"][k] @ free["dc"]) > 0.5              # the correlations moved eye depth
    assert abs(rw["R"][k] @ held["dc"]) < 0.2 * abs(rw["R"][k] @ free["dc"])
    resid = lambda d: np.sqrt(np.mean((J @ (c - d)) ** 2))  # noqa: E731
    assert resid(held["dc"]) < resid(free["dc"]) + 0.15    # ... and holding it costs the reads next to nothing
    # across calls: the hold is on the WHOLE move since the start (done), not on this call's step
    done = 1.5 * rw["R"][k] / (rw["R"][k] @ rw["R"][k])
    h = sr.hold_rows(read, done=done)
    assert len(h) == 1 and abs(h[0]["o"] + 1.5) < 1e-9


# ---- the solve: continuous down-weighting, the expression columns --------------------------------------------------------

def _forced(n=300):
    rng = np.random.default_rng(1)
    J = rng.standard_normal((n, 170)) * 0.5
    c = np.zeros(170)
    c[40] = 6.0
    return _obs(J, J @ c + 0.3 * rng.standard_normal(n))


def test_cmax_is_a_bound_not_a_factor():
    """(solvecams, 2026-10-13) a component the reads push past cmax is HELD AT it, the others solved again; no sigma
    is raised and nothing is carried (the factor went x15 for a component at 3.11 sd and stuck)."""
    head = fr.gnm_head(np.zeros(170))
    obs = _forced()
    a = face_ruler_solve.solve(obs, head, cmax=3.0)
    assert a["relax"] == 1.0 and a["bound"] == [40]
    assert abs(np.abs(a["dc"]).max() - 3.0) < 1e-3
    b = face_ruler_solve.solve(obs, head, cmax=3.0, relax0=5.0)          # an old carried factor changes nothing
    assert np.allclose(a["dc"], b["dc"])
    free = face_ruler_solve.solve(_obs(*(lambda J: (J, J @ np.r_[2.0, np.zeros(169)]))(np.random.default_rng(2).standard_normal((200, 170)))), head, cmax=3.0)
    assert free["bound"] == []


# ---- the views' sanity ------------------------------------------------------------------------------------------------


# ---- on a block-in model -----------------------------------------------------------------------------------------------


@need_ref
def test_solve_step_reports_and_carries_its_state():
    from hifipushie import blockin as bi
    from hifipushie import blockin_models, blockin_steps
    root, a, b = "_t_solvereads_r", "_t_solvereads_a", "_t_solvereads_b"
    try:
        for n in (root, a, b):
            shutil.rmtree(store.HOME / n, ignore_errors=True)
        blockin_models.fork(REF, root)
        r1 = blockin_steps.solve_step(root, out=a, cameras="refit", rounds=2, hold="auto", expression="view")
        so = r1["solve"]
        assert so["report"]["rows"] and isinstance(so["report"]["text"], str)
        assert so["held"] and "skull_width" in so["held"]
        assert set(so["expression"]) and all(len(d) == len(fr.EXPR_SET) for d in so["expression"].values())
        assert so["kinds"] == ["front", "3q", "profile"] and all(x in ("plain", "parser", "points") for x in so["readers"])
        b1 = blockin_models._refs(a)["blockin"]
        assert b1["relax"] >= 1.0 and b1["kinds"] == so["kinds"] and b1["readers"] == so["readers"]
        rw = sr.rows()
        k = rw["names"].index("skull_width")
        moved = rw["R"][k] @ (bi.identity(store.load(a)) - bi.identity(store.load(root)))
        assert abs(moved) < 0.5 * rw["sd"][k]                    # held: under her hair nothing reads the skull's width
        r2 = blockin_steps.solve_step(a, out=b, cameras="free", rounds=2, hold="auto", expression="view")
        assert r2["solve"]["readers"] == so["readers"]           # ONE outline reader per view for the whole block-in
        assert r2["solve"]["relax"] >= 1.0 + bi.RELAX_KEEP * (so["relax"] - 1.0) - 1e-6
        assert r2["solve"]["dc"] < so["dc"]
    finally:
        for n in (root, a, b):
            shutil.rmtree(store.HOME / n, ignore_errors=True)
