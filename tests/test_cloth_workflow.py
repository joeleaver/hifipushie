"""The staged clothing workflow: design sheet, knowledge base, compile, the pattern sheet, a rib band's stretch.
No body, no draft pack, no sim needed. Run: uv run python tests/test_cloth_workflow.py"""

from hifipushie import cloth, cloth_check, garment_design as gd, pattern_sheet

MEAS = {"waist": 776.0, "seat": 972.0, "hips": 920.0, "waistToSeat": 245.0, "waistToKnee": 585.0, "wrist": 150.0}


def test_kb_is_consistent():
    K = gd.kb()
    for kind, kd in K["kinds"].items():
        if kind.startswith("_"):
            continue
        for d, c in kd.get("details", {}).items():
            assert c in K["details"][d], (kind, d, c)
        for d in kd.get("required", []):
            assert d in K["details"], (kind, d)
    for d, choices in K["details"].items():
        if d.startswith("_"):
            continue
        for c, e in choices.items():
            if c.startswith("_"):
                continue
            for need in e.get("needs", []):
                assert need in K["details"], (d, c, need)
            for ev in e.get("evidence", []):
                assert set(ev) & {"piece", "no_piece", "seam", "fold", "not_made", "interfaced", "closed", "stitches",
                                  "lap", "darts", "dim", "closure", "trim"}, (d, c, ev)
                if "dim" in ev:
                    assert ev["dim"] in e.get("dims", {}), (d, c, ev)
    for src, rec in K["designs"].items():
        if src.startswith("_"):
            continue
        for d, can in rec["can"].items():
            for c in can:
                assert c in K["details"][d], (src, d, c)
        for key in rec.get("cannot", {}):
            d, c = key.split(".")
            assert c in K["details"][d], (src, key)
    for f, e in K["fabrics"].items():
        if not f.startswith("_"):
            assert e["preset"] in cloth.FABRICS, f


def test_sheet_defaults_and_failures():
    r = gd.resolve({"kind": "shirt", "from": "simon"})
    assert r["details"]["collar"]["choice"] == "shirt_collar" and r["details"]["collar"]["source"] == "kind default"
    assert not r["problems"], r["problems"]  # (C240: every kind default drafts; the shirt's placket is the slit)
    r = gd.resolve({"kind": "shirt", "from": "simon", "details": {"sleeve_placket": "tower"}})
    assert any("sleeve_placket" in p and "can't make" in p for p in r["problems"]), r["problems"]  # simon has no tower
    r = gd.resolve({"kind": "shirt", "from": "simon", "details": {"sleeve_placket": "none"}})
    assert any("needs a sleeve_placket" in p for p in r["problems"]), r["problems"]  # a barrel cuff needs one
    r = gd.resolve({"kind": "skirt", "from": "skirt_block", "fit": "a_line"})
    assert not r["problems"], r["problems"]
    try:
        gd.validate({"kind": "shirt", "details": {"collar": "ruff"}})
    except cloth.ClothError as e:
        assert "ruff" in str(e)
    else:
        raise AssertionError("an unknown choice must be refused")


def test_compile_and_expand():
    g = cloth.expanded({"design": {"kind": "skirt", "from": "skirt_block", "fit": "a_line", "fabric": "cotton_twill"},
                        "color": "#445566"})
    assert g["pattern"]["from"] == "skirt_block" and g["pattern"]["flare"] == 0.07
    assert g["fabric"]["preset"] == "denim" and g["detail"]["hem"] == 0.04 and g["color"] == "#445566"
    s = cloth.expanded({"design": {"kind": "shirt", "from": "simon", "details": {"collar": "band"}}})
    assert s["drop"] == ["collar"] and "folds" not in s
    s = cloth.expanded({"design": {"kind": "shirt", "from": "simon"}})
    assert s["folds"][0]["piece"] == "collar" and s["folds"][0]["kind"] == "roll"
    cloth.validate({"base": {"body": {}}, "cloth": {"skirt": {"design": {"kind": "skirt", "from": "skirt_block"}}}})


def _skirt(**sheet):
    g = cloth.expanded({"design": dict({"kind": "skirt", "from": "skirt_block", "fit": "a_line"}, **sheet)})
    return g, cloth.pieces(g, MEAS)


def test_pattern_sheet_renders():
    g, Bp = _skirt()
    im = pattern_sheet.render(Bp, "skirt", seam_rows=cloth_check.seams(Bp, "skirt"))
    assert im.size[0] > 800 and im.size[1] > 400
    assert len(set(im.resize((64, 64)).getdata())) > 20  # not blank


def test_a_rib_band_is_simulated_with_room_to_stretch_on():
    """The sims get a band's declared stretch (job "declared"), and the runner raises that piece's strain limit above it:
    under the garment's 5% Tess's cuffs (cut 0.85 of the sleeve's wrist) stayed at their cut length, their closing seams
    20-47 mm open and the neckband 62 mm off the back (tess_b2); carried onto the fine mesh, 5x at the cuff."""
    import json as _j
    import numpy as np
    from hifipushie import cloth, cloth_zozo
    seam = ["cuff.L:a>b", ["sleeve.L:wrist"]]
    Bp = {"seam_notes": {_j.dumps(seam): {"ease": [-0.15, -0.15], "why": "rib"}}}
    dec = cloth.declared_pieces(Bp, ["sleeve.L", "cuff.L"])
    assert set(dec) == {"cuff.L"} and abs(dec["cuff.L"] - (1 / 0.85 - 1)) < 1e-9
    assert cloth.declared_pieces(Bp, ["front"]) == {}
    lim = 0.05
    assert cloth_zozo.declared_limit(dec["cuff.L"], lim) > lim + dec["cuff.L"] + 0.05  # the ring at the offset too
    assert cloth_zozo.declared_limit(0.0, lim) == lim and cloth_zozo.declared_limit(5.0, lim) == 1.0
    pid = np.array([0, 0, 1, 1, 2])
    pieces = ["sleeve.L", "cuff.L", "collar"]
    lifted = np.array([False, False, False, False, True])
    zone = np.array([True, False, False, False, False])
    lv = cloth_zozo.vertex_limits(pid, pieces, lim, lifted, 0.4, zone, 0.15, dec)
    assert lv[1] == lim and lv[0] == 0.15 and lv[4] == 0.4
    assert np.allclose(lv[2:4], cloth_zozo.declared_limit(dec["cuff.L"], lim))
    # (nothing declared, nothing lifted: the garment's limit everywhere, as before)
    assert (cloth_zozo.vertex_limits(pid, pieces, lim, lifted, None, np.zeros(5, bool), lim, None) == lim).all()


if __name__ == "__main__":  # (at the END: tests defined after it never ran as a script, until dress-tess)
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
