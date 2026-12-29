"""The hair route (hair_route.py): a blind agent is walked down one path; wrong paths refuse or warn. No Blender."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_hair_loose import _ball_head  # noqa: E402

from hifipushie import hair, hair_route as hr, server, store  # noqa: E402
from hifipushie import hair_head, hair_spec


@pytest.fixture
def model(monkeypatch):
    """One in-memory model on a ball head: a saved spec, no disk, no meshing."""
    sc, _ = _ball_head()
    box = {"spec": {"base": {"head": {}}}, "sc": sc}

    def load(name):
        return store.copy.deepcopy(box["spec"])

    def save(name, spec, note="", checked=True):
        box["spec"] = store.copy.deepcopy(spec)
        return 1

    monkeypatch.setattr(store, "load", load)
    monkeypatch.setattr(store, "save", save)
    monkeypatch.setattr(hair_head, "scalp", lambda name, spec=None: box["sc"])
    return box


GROOM = {"seed": 1}


def _last(text):
    return text.strip().splitlines()[-1]


def test_a_first_groom_on_a_base_is_strands(model):
    r = server.groom_hair("m", groom=GROOM)
    assert model["spec"]["hair"]["style"] == "strands"
    assert _last(r).startswith("next: ")


def test_a_grown_solid_groom_is_not_flipped():
    sp = {"base": {"head": {}}, "hair": {"locks": {"a": {}}}}
    hr.default_style(sp)
    assert "style" not in sp["hair"] and hr.style_warning(sp)


def test_cards_refused_from_groom_hair(model):
    with pytest.raises(Exception, match="look_hair"):
        server.groom_hair("m", style="cards")


@pytest.mark.parametrize("export, word", [({"styel": "shells"}, "styel"), ({"style": "shell"}, "style"),
                                          ({"shells": {"height": [1]}}, "height")])
def test_export_mistakes_refused(export, word):
    with pytest.raises(hair.HairError, match=word):
        hair_spec.validate({"hair": {"export": export}})


def test_every_export_key_the_code_reads_passes():
    hair_spec.validate({"hair": {"export": {k: None for k in hr.EXPORT_KEYS if k not in ("style",)}}})
    hair_spec.validate({"hair": {"export": {"style": "shells", "shells": {"heights": [0.6], "tiers": {"far": 0}}}}})


def test_head_change_warns(model):
    server.groom_hair("m", groom=GROOM)
    assert model["spec"]["hair"]["head"] and not hr.head_warning("m", model["spec"])
    r0 = model["sc"].R
    model["sc"].R = r0 + 0.002
    assert "head changed" in hr.head_warning("m", model["spec"])
    assert "head changed" in hr.look_next("m", model["spec"], None)
    assert "head changed" in hr.export_next("m", "/x", ["main"])
    model["sc"].R = r0
