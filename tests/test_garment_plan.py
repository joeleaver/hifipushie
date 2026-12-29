"""garment_plan (T4): steps 0-2 of the garment record for any garment. Refusals by name, record writes, the looks drawn
over the reference, the tool through the server. Cheap: a generated picture, no renders."""
import asyncio
import copy

import pytest
from PIL import Image

from hifipushie import garment_fit as gf, garment_plan as gp, garment_record as gr, server, store

# a synthetic body (mm): the fit's ratios are applied to it (garment_fit.DictBody)
BODY = {"chest": {"girth_mm": 1000.0, "width_mm": 330.0, "z_mm": 1300.0},
        "waist": {"girth_mm": 800.0, "width_mm": 280.0, "z_mm": 1100.0},
        "knee": {"girth_mm": 360.0, "width_mm": 100.0, "z_mm": 500.0},
        "floor": {"girth_mm": 0.0, "width_mm": 0.0, "z_mm": 0.0}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setenv("HIFIPUSHIE_APPROVED", str(tmp_path / "approved.json"))
    im = Image.new("RGB", (200, 300), (40, 40, 200))
    im.paste((200, 30, 30), (50, 50, 150, 250))
    im.save(tmp_path / "ref.png")
    monkeypatch.setattr(gf, "body_for", lambda model: gf.DictBody(BODY))
    return tmp_path


def _read(home):
    return {"kind": "a waistcoat", "views": [{"image": str(home / "ref.png"), "view": "front"}],
            "cloth": {"shell": {"fabric": "wool_suiting", "stiffness": "crisp", "colour": {"at": [[100, 150]], "view": 0},
                                "grain": "down CF"},
                      "trim": {"gsm": 300, "thickness_mm": 1.0, "stretch": "none", "stiffness": "stiff",
                               "colour": [210, 170, 60], "source": "braid convention", "grain": "along"}},
            "fit": {"view": "front", "landmarks": {"chest": 100, "waist": 150},
                    "widths": [{"at": "chest", "garment": [[50, 100], [150, 100]], "body": [[60, 100], [140, 100]],
                                "body_from": "inferred: the chest inside, from the shoulders"}],
                    "heights": [{"name": "hem", "at": 250}]}}


def _parts():
    return {"pieces": {"front.L": {"what": "front", "cloth": "shell", "seen": "seen", "build": "full", "stiff": False,
                                   "layer": 1, "edges": {"shoulder": [0, 1], "side": [1, 2], "hem": [2, 3], "cf": [3, 0]}, "free": ["hem"], "where": {"view": 0, "outline": [[100, 50], [150, 50], [150, 250], [100, 250]]}},
                       "front.R": {"what": "front", "cloth": "shell", "seen": "seen", "build": "full", "stiff": False,
                                   "layer": 1, "edges": {"shoulder": [0, 1], "side": [1, 2], "hem": [2, 3], "cf": [3, 0]}, "free": ["hem", "cf", "shoulder"], "where": {"view": 0, "outline": [[50, 50], [100, 50], [100, 250], [50, 250]]}},
                       "back": {"what": "back", "cloth": "shell", "seen": "occluded", "from": "a waistcoat back is one piece",
                                "build": "simplified", "why": "never seen", "stiff": False, "layer": 1,
                                "edges": ["side.L", "side.R", "shoulder.L", "shoulder.R", "hem", "neck"],
                                "free": ["shoulder.R", "hem", "neck"]}},
            "details": {"buttons": {"what": "buttons", "on": ["front.R"], "count": 5, "seen": "seen", "build": "full",
                                    "where": {"view": 0, "at": [[100, 80], [100, 120]]}},
                        "edge": {"what": "binding", "on": ["front.L"], "cloth": "trim", "follows": ["front.L:cf"],
                                 "seen": "seen", "build": "full", "where": {"view": 0, "outlines": [[[100, 50], [100, 250]]]}}},
            "closures": {"front": {"what": "buttons", "pieces": ["front.L", "front.R"], "details": ["buttons"]}},
            "seams": [{"a": "front.L:side", "b": "back:side.L", "length": {"body": ["armpit_to_waist"]}},
                      {"a": "front.R:side", "b": "back:side.R", "length": {"body": ["armpit_to_waist"]}},
                      {"a": "front.L:shoulder", "b": "back:shoulder.L", "length": {"style": {"ratio": 0.5, "of": "biceps",
                                                                                              "source": "front view"}}}],
            "define": {"armpit_to_waist": "length"}}


def _style():
    return {"ties": {"front": {"fastened": [1, 2, 3], "of": 3, "source": "front view"}},
            "bends": [{"id": "lie", "on": "front.L", "fold": "roll", "turn_deg": 0, "lies_on": "free",
                       "source": "front view"}],
            "pose": {"name": "arms down", "source": "front view"},
            "rows": [{"id": "width", "what": "trim_lines_apart", "note": "the two binding lines apart",
                      "target": {"value": 0.5, "unit": "ratio", "of": "shoulder_width"},
                      "source": "front view", "view": 0, "at": [[50, 150], [150, 150]]}],
            "traces": [{"id": "hem", "what": "hem", "view": 0, "points": [[50, 250], [80, 250], [120, 250], [150, 250]],
                        "corners": [1], "source": "front view: the hem"}]}


def _refused(fn, *names):
    with pytest.raises(gp.PlanRefused) as e:
        fn()
    for n in names:
        assert n in str(e.value), (n, str(e.value))
    return str(e.value)


def test_read_fills_fabric_samples_colour_and_writes_step0(home):
    r = gp.write("m", "w", "read", _read(home))
    c = r["plan"]["cloth"]["shell"]
    assert c["gsm"] and c["thickness_mm"] and "garment_kb" in c["source"]
    assert c["colour"] == [200, 30, 30]  # (sampled off the picture, garment_from_reference's colour reading)
    rec = gr.load("m", "w")
    assert rec["steps"]["0"]["status"] == "done" and rec["steps"]["0"]["reference"].endswith("ref.png")
    assert rec["steps"]["0"]["look"] and all(map(lambda p: Image.open(p).size[0] > 900, rec["steps"]["0"]["look"]))


def test_read_refusals_by_name(home):
    bad = _read(home)
    bad["cloth"]["shell"]["fabric"] = "unobtainium"
    bad["fit"]["widths"][0]["at"] = "elbw"
    bad["views"][0]["view"] = "top"
    msg = _refused(lambda: gp.check_read(bad), "cloth.shell.fabric 'unobtainium'", "fit.widths[0].at 'elbw'",
                   "views[0]: view 'top'")
    assert "wool_suiting" in msg and "medium" in msg  # (every step-0 refusal lists the fabrics and stiffness values)


def test_parts_before_read_is_refused(home):
    _refused(lambda: gp.write("m", "w", "parts", _parts()), "step 0 (read) has no reading")


def test_parts_refusals_by_name(home):
    gp.write("m", "w", "read", _read(home), look=False)
    p = _parts()
    p["seams"][0]["a"] = "yoke:front"                       # a seam on a piece the inventory lacks
    p["pieces"]["collar"] = {"what": "collar", "cloth": "shell", "seen": "inferred", "from": "x", "build": "full",
                             "stiff": True, "layer": 1}     # a built piece with no seam
    p["pieces"]["back"]["seen"] = "occluded"
    del p["pieces"]["back"]["from"]                         # occluded without its convention
    p["details"]["buttons"]["on"] = ["placket"]
    p["pieces"]["front.R"]["cloth"] = "silk"
    p["details"]["edge"]["follows"] = ["hem:edge"]
    _refused(lambda: gp.write("m", "w", "parts", p), "'yoke:front'", "pieces with no seam: collar",
             "pieces.back: occluded: from", "details.buttons.on", "pieces.front.R.cloth 'silk'", "details.edge.follows")
    assert gr.load("m", "w")["steps"]["1"]["status"] == "todo"  # (nothing written)


def test_style_refusals_by_name(home):
    gp.write("m", "w", "read", _read(home), look=False)
    gp.write("m", "w", "parts", _parts(), look=False)
    s = _style()
    s["ties"]["zip"] = {"fastened": [], "of": 1, "source": "x"}  # a closure the inventory doesn't have
    del s["rows"][0]["source"]                               # a target with no source
    s["rows"][0]["target"].pop("of")                         # a ratio with no base
    s["bends"][0]["on"] = "sleeve"
    _refused(lambda: gp.write("m", "w", "style", s), "ties.zip: no closure", "rows[0] width: no source",
             "is OF", "bends[0] lie.on 'sleeve'")
    s = _style()
    s["ties"] = {}
    _refused(lambda: gp.write("m", "w", "style", s), "ties.front: which of its fastenings are done up")
    s["ties"] = {"front": {"fastened": [0, 4], "of": 3, "source": "x"}}
    _refused(lambda: gp.write("m", "w", "style", s), "ties.front.fastened [0, 4]")
    s["ties"] = {"front": {"span": [0.6, 0.2], "source": "x"}}
    _refused(lambda: gp.write("m", "w", "style", s), "ties.front.span")
    s = _style()  # (C392: a bend in words only is refused; a fold's numbers checked)
    s["bends"] = [{"id": "flat", "on": "front.L", "target": {"is": "lies flat"}, "source": "x"},
                  {"id": "roll", "on": "front.L", "fold": "roll", "turn_deg": 200, "lies_on": "sky", "trace": "nope",
                   "source": "x"}]
    _refused(lambda: gp.write("m", "w", "style", s), "bends[0] flat: a bend in words only", "turn_deg 200",
             "lies_on 'sky'", "trace 'nope'")
    s = _style()  # (C391: a named state is refused, pointing at ties)
    s["state"] = {"front": {"state": "closed", "source": "front view"}}
    _refused(lambda: gp.write("m", "w", "style", s), "not a named state")


def test_style_written_and_the_record_points_at_the_tool(home):
    assert 'call_tool("garment_plan"' in gr.answer("m", "w") and '"step": "read"' in gr.answer("m", "w")
    gp.write("m", "w", "read", _read(home), look=False)
    gp.write("m", "w", "parts", _parts(), look=False)
    r = gp.write("m", "w", "style", _style())
    assert r["look"] and gr.states(gr.load("m", "w"))["2"]["ready"]
    # a changed reading the later steps still validate against carries them forward (F2); one they don't makes them stale
    rd = _read(home)
    rd["kind"] = "a long waistcoat"
    gp.write("m", "w", "read", rd, look=False)
    s = gr.states(gr.load("m", "w"))
    assert s["1"]["ready"] and s["2"]["ready"]
    rd["cloth"].pop("trim")  # step 1's binding is cut from it
    gp.write("m", "w", "read", rd, look=False)
    s = gr.states(gr.load("m", "w"))
    assert s["1"]["stale"] and s["2"]["stale"] and "trim" in s["1"]["why"]


def test_the_tool_through_call_tool(home):
    out = asyncio.run(server.call_tool("garment_plan", {"name": "m", "garment": "w", "step": "read", "plan": _read(home)}))
    out = out if isinstance(out, list) else [out]
    assert "step 0 (read) written" in str(out[-1]) and "next:" in str(out[-1])
    bad = copy.deepcopy(_read(home))
    bad["fit"] = {}
    with pytest.raises(Exception, match="PlanRefused: step 0 \\(read\\) refused:\\s+fit:"):
        asyncio.run(server.call_tool("garment_plan", {"name": "m", "garment": "w", "step": "read", "plan": bad}))


# ---------------------------------------------------------------- fix run F2 (t8 findings 4, 6, 7)


def test_a_parts_change_carries_a_still_valid_style_and_tape_forward(home):
    from hifipushie import garment_record as gr
    gp.write("m", "g", "read", _read(home), look=False)
    gp.write("m", "g", "parts", _parts(), look=False)
    gp.write("m", "g", "style", _style(), look=False)
    gr.write("m", "g", "3", "done", output={"measurements": [{"name": "armpit_to_waist", "mm": 200.0}, {"name": "biceps", "mm": 300.0}]})
    d2, d3 = (gr.load("m", "g")["steps"][k]["digest"] for k in ("2", "3"))
    p = _parts()
    p["pieces"]["back"]["why"] = "never seen, reworded"  # a parts change that leaves style + tape valid
    r = gp.write("m", "g", "parts", p, look=False)
    assert any("step 2 (style) carried forward" in x for x in r["carried"]), r["carried"]
    s = gr.states(gr.load("m", "g"))
    assert s["2"]["ready"] and s["3"]["ready"] and not s["2"]["stale"] and not s["3"]["stale"]
    assert [gr.load("m", "g")["steps"][k]["digest"] for k in ("2", "3")] == [d2, d3]  # (digests, approvals kept)
    p["seams"][1]["length"]["body"] = ["armpit_to_waist", "chest"]  # step 3 hasn't taken chest: stale, said why
    gp.write("m", "g", "parts", p, look=False)
    s = gr.states(gr.load("m", "g"))
    assert s["2"]["ready"] and s["3"]["stale"] and "hasn't taken: chest" in s["3"]["why"]
    assert "hasn't taken: chest" in gr.answer("m", "g")
    p["closures"] = {}  # step 2's state names a closure step 1 no longer has: style stale, with the refusal
    p["details"]["buttons"]["what"] = "buttons"
    gp.write("m", "g", "parts", p, look=False)
    s = gr.states(gr.load("m", "g"))
    assert s["2"]["stale"] and "step 2 (style) refused" in s["2"]["why"]


def test_fit_ratios_applied_to_the_body_and_heights_between_landmarks(home):
    r = gp.write("m", "w", "read", _read(home))
    f, h = r["plan"]["fit"]["chest"], r["plan"]["heights"]["hem"]
    assert f["ratio"] == 1.25 and f["ease_mm"] == 250.0 and f["garment_width_mm"] == 412.5 and f["body"] == "inferred"
    assert h["z_mm"] == 700.0 and h["extrapolated"] and set(h["between"]) == {"chest", "waist"}  # (250 px: 3 x the chest -> waist 50 px: 1300 - 3 x 200)
    assert r["plan"]["fit_read"]["view"] == 0 and any(p.endswith("step0_fit.png") for p in r["look"])
    txt = gp.text("m", "w", r)
    assert "fit chest: ratio 1.25" in txt and "height hem: 700 mm" in txt and "wool_suiting" in txt
