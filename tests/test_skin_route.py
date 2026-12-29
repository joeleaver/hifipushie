"""The skin route's refusals, defaults and reply lines (skin_route.py). No renders."""

import pytest

from hifipushie import server, skin_route as sr


def _spec(**sk):
    return {"skin": sk, "base": {"head": {"source": "gnm"}}}


ATLAS = {"albedo": "a", "confidence": "c", "delight": True}


def test_stale_atlas_is_remade_and_said(monkeypatch):
    monkeypatch.setattr("hifipushie.skin_project.stale", lambda s: True)
    do, line = sr.plan_read(_spec(tone={"fitzpatrick": 2}, projection=ATLAS), None, False, False)
    assert do is True and "STALE" in line


def test_refusals_of_the_read():
    with pytest.raises(ValueError, match="read_only"):
        sr.plan_read(_spec(), True, False, True)
    with pytest.raises(ValueError, match="painting"):
        sr.plan_read(_spec(), True, True, False)
    with pytest.raises(ValueError, match="painting=True"):
        sr.plan_read(_spec(tone={}, ), False, False, False)
    with pytest.raises(ValueError, match="skin.tone"):
        sr.plan_read(_spec(), None, False, False)


def test_decals_refused_on_a_stack():
    with pytest.raises(ValueError, match="stack"):
        sr.refuse_decals(_spec(stack={"layers": []}))
    sr.refuse_decals(_spec())


def test_export_refuses_the_photo_overlay():
    with pytest.raises(ValueError, match="never ship"):
        sr.refuse_photo_skin(_spec(projection={"opacity": 1.0}))
    sr.refuse_photo_skin(_spec(projection={"opacity": 0.0}))


def test_look_skin_has_no_cycles_and_gates_beside():
    import inspect
    assert "engine" not in inspect.signature(server.look_skin).parameters
    from hifipushie import skin_look
    with pytest.raises(ValueError, match="one region"):
        skin_look.beside("x", "eye", flat=True)
    with pytest.raises(ValueError, match="light"):
        skin_look.beside("x", "eye", light="rake")
    with pytest.raises(ValueError, match="beside is one of"):
        skin_look.beside("x", "ear")
