"""headfit.py: when it applies, and that a head without its keys is built as before. uv run pytest tests/test_headfit.py
(needs the gnm and makehuman packs)"""
import json
from pathlib import Path

import numpy as np

from hifipushie import headfit

ROOT = Path(__file__).resolve().parents[1]


def base(body=None, **head):
    h = {"source": "gnm", "seed": 5, "spread": 0.7, **head}
    b = {"head": {k: v for k, v in h.items() if v is not None}}
    if body is not None:
        b["body"] = {"source": "makehuman", **body}
    return b


def test_when_it_applies():
    assert not headfit.applies(base({"age": 8}))  # off unless asked: existing characters keep their heads
    assert headfit.applies(base({"age": 8}, follow_body=True)) and headfit.applies(base({"age": 8}, follow_body=0.5))
    assert not headfit.applies(base({"age": 8}, follow_body=False)) and not headfit.applies(base({"age": 8}, follow_body=0))
    assert not headfit.applies(base(None, follow_body=True))  # the template body has no age of its own to follow
    assert headfit.applies(base(None, like={"sex": 0.0})) and headfit.applies(base(None, features={"jaw": -1}))
    w = headfit.wanted(base({"age": 70, "sex": 0.0}, follow_body=True, like={"age": 30}))
    assert (w["age"], w["sex"], w["weight"]) == (30.0, 0.0, 0.5)  # like sets one control apart from the body
    w = headfit.wanted(base(None, like={"sex": 0.0}))
    assert (w["age"], w["sex"]) == (25.0, 0.0) and not w["follow"]
    for bad in ({"like": {"gender": 1}}, {"features": {"ears": 1}}):
        try:
            headfit.wanted(base(None, **bad))
            raise AssertionError("accepted " + str(bad))
        except ValueError:
            pass
    for f in ("examples/disc_golfer_mh.json", "examples/disc_golfer_style.json", "examples/gnm_talk.json"):
        assert not headfit.applies(json.loads((ROOT / f).read_text())["base"]), f  # the golfer keeps his face


def test_without_the_keys_nothing_changes():
    """A seed-only head on a MakeHuman body, as existing characters have: the head built is gnm_head of the head dict
    as given (no identity added, the default scale, the fixed graft plane), bit for bit."""
    from hifipushie import base as basemod
    from hifipushie import base_gnm_head, base_implied, base_measures
    b = {"body": {"source": "makehuman", "age": 60, "sex": 1.0, "weight": 0.6}, "eyes": "eyes",
         "head": {"source": "gnm", "seed": 5, "spread": 0.7, "mouth_gap": 0.0}}
    s = base_implied.inject({"base": b, "joints": {}})
    h = base_measures.head_of({"joints": s["joints"]}, b)
    assert not h.get("room")
    tpl, tj, J = basemod.source(b), basemod.template_joints(b), s["joints"]
    eb = np.array(tpl["face"]["landmarks"]["eye.L"]) * [0, 1, 1]
    mid = np.array(J["head"]["pos"], float) + eb - np.array(tj["head"]["pos"])
    ref = base_gnm_head.gnm_head(b["head"], mid, np.array([0, 0, 1.0]))
    assert h["verts"].shape == ref["verts"].shape and np.array_equal(h["verts"], ref["verts"])
    assert np.array_equal(h["plane"][0], ref["plane"][0])
    on = base_measures.head_of({"joints": s["joints"]}, {**b, "head": {**b["head"], "follow_body": True}})
    assert on.get("room") and not np.array_equal(on["verts"][:100], ref["verts"][:100])
