"""Which names a text holds (disk_match), end to end: what a sweep would take beside a file with that text."""
import io
import json
import os
import pickle

import pytest
from disk_helpers import home, mk, model, put, stage  # noqa: F401

from hifipushie import disk, disk_refs

K, K2 = "00aa00aa00aa00aa", "fedcba9876543210"
STAGES = [("stages", "_skin_tess"), ("stages", "_sr_tess"), ("retired_stages", "_g3_tess"), ("retired_stages", "_meb_tess"),
          ("retired_stages", "_lb_tess")]


def going(home, kind, budgets=None):
    """The stages / models / files a sweep of the kind would take from."""
    return {os.path.relpath(e.path, home).split("/")[0 if kind != "image_maps" else 1]
            for e in disk.plan(home, [kind], budgets=budgets)[0].go}


def note(home, raw: bytes, at="a"):
    put(home.parent / "data" / "run" / at).write_bytes(raw)


def saved(*items, dtype="S"):
    import numpy as np
    b = io.BytesIO()
    np.save(b, np.array(items, dtype=dtype))
    return b.getvalue()


def test_what_nothing_names_goes(home):
    for kind, n in STAGES:
        stage(home, n)
        assert n in going(home, kind)


# ---- 1: a stage's name, whatever precedes and follows it
@pytest.mark.parametrize("kind, n, proto", [*((*STAGES[0], p) for p in range(6)), *((*s, 4) for s in STAGES[1:])])
def test_a_stage_in_a_pickle(home, kind, n, proto):
    stage(home, n)
    note(home, pickle.dumps([n, {"stage": n}, (n, 1)], proto))
    assert n not in going(home, kind)


@pytest.mark.parametrize("kind, n, text", [*((*s, "x{}q") for s in STAGES[1:]), *((*STAGES[0], t) for t in ("see {}-based", "see {}_final.png", "{}q", "{}.", "{}2", "x{}", "my_{}_old", "{}mk_x", "{}_images/x",
                                  "{}Kopie", "{0}{0}", "/ws/{}/scene.blend", "-{}-", "_sr_a{}_sr_b"))])
def test_a_stage_with_anything_around_it(home, kind, n, text):
    stage(home, n)
    note(home, text.format(n).encode())
    assert n not in going(home, kind)


@pytest.mark.parametrize("kind, n", [STAGES[0], STAGES[2]])
def test_a_stage_in_text_arrays(home, kind, n):
    stage(home, n)
    note(home, saved(n, "x" * len(n), n))
    assert n not in going(home, kind)


def test_a_stage_with_a_very_long_name(home):
    n = "_skin_" + "abcdefghi_" * 24
    stage(home, n)
    note(home, f"{n}q".encode())
    assert n not in going(home, "stages")


def test_a_stage_that_appears_after_a_file_was_read(home):
    (home / "_cache").mkdir()
    note(home, pickle.dumps("_skin_late", 2))
    disk_refs.survey(home)
    was = json.loads((home / "_cache" / "disk_names.json").read_text())["files"][str(home.parent / "data" / "run" / "a")]
    stage(home, "_skin_late")
    assert "_skin_late" not in going(home, "stages")
    assert json.loads((home / "_cache" / "disk_names.json").read_text())["files"][str(home.parent / "data" / "run" / "a")] == was


def test_an_index_of_the_old_kind_is_not_believed(home):
    note(home, b"see _skin_tess-based ")
    stage(home, "_skin_tess")
    (home / "_cache").mkdir()
    disk_refs.survey(home)
    i = home / "_cache" / "disk_names.json"
    d = json.loads(i.read_text())
    d["version"] = 2
    d["files"] = {p: v[:4] for p, v in d["files"].items()}
    i.write_text(json.dumps(d))
    assert "_skin_tess" not in going(home, "stages")


# ---- 5: every end of a run of hex
@pytest.mark.parametrize("before", ["a", "0" * 7, "a" * 60, f"{K2}_hide_", f"{K2}:"])
def test_a_key_at_the_end_of_a_longer_run(home, before):
    m = model(home, "m")
    note(home, f"{before}{K}.npz".encode())
    assert f"{K}.npz" not in {f.name for e in disk.plan(home, ["scene_cache"])[0].go for f in e.files}
    assert (m / "scene_cache" / f"{K}.npz").exists()


@pytest.mark.parametrize("n", [f"{K}_hide_{K2}.npz", f"{K}:{K2}_in_{K}.npz", f"{K}_field_{K2[:12]}.npz"])
def test_a_compound_key_at_the_end_of_a_longer_run(home, n):
    model(home, "m")
    put(home / "m" / "scene_cache" / n)
    os.utime(home / "m" / "scene_cache", (1, 1))
    note(home, f"abc{n}abc".encode())
    assert n not in {f.name for e in disk.plan(home, ["scene_cache"])[0].go for f in e.files}


def test_a_key_in_a_structured_array(home):
    import numpy as np
    model(home, "m")
    b = io.BytesIO()
    np.save(b, np.array([("a", f"{K}.npz")], dtype=[("id", "S1"), ("f", "S20")]))
    note(home, b.getvalue())
    assert f"{K}.npz" not in {f.name for e in disk.plan(home, ["scene_cache"])[0].go for f in e.files}


# ---- 10: the words of approved.json
def approve(home, text, where="log"):
    (home.parent / "repo" / "workspace" / "approved.json").write_text(json.dumps({"approved": {}, where: [text]}))


@pytest.mark.parametrize("text, name", [("a-b-based", "a-b"), ("tess-v2-based", "tess-v2"), ("my-tess-v2", "tess-v2"), ("tess_v2_old", "tess_v2"),
                                        ("the a-b_c-d piece", "a-b_c"), ("tess2", "tess"), ("x-fox_y", "fox"), ("tess-v2", "tess"),
                                        ("new\ntess-v2\tx", "tess-v2"), ("téss_v2-", "téss_v2"), ("workspace/tess-v2.glb", "tess-v2")])
def test_a_model_anywhere_in_approved_json(home, text, name):
    model(home, name)
    approve(home, text)
    assert name not in going(home, "scene_cache")


@pytest.mark.parametrize("text, n", [("tess-v2-based", "_skin_tess-v2"), ("tess-v2-based", "_skin_tess-v2_low"), ("a-b-based", "_sr_a-b_x"),
                                     ("see _skin_tess-v2x", "_skin_tess-v2"), ("tess-v2", "_skin_tess-v2-low"), ("tess2", "_skin_tess")])
def test_a_stage_anywhere_in_approved_json(home, text, n):
    stage(home, n)
    approve(home, text)
    assert n not in going(home, "stages")


# ---- a text holds what it names, not everything
@pytest.mark.parametrize("text, n", [("_skin_tess", "_skin_tess2"), ("_skin_tes", "_skin_tess"), ("_sr_tess", "_skin_tess"), ("tess", "_skin_tess"),
                                     ("_skin_ tess", "_skin_tess"), ("_skin_", "_skin_tess"), ("_skin_tess_low", "_skin_tess_high"),
                                     ("a_skin_tess", "_skin_a_skin_tess")])
def test_another_stages_name_is_not_this_one(home, text, n):
    stage(home, n)
    note(home, text.encode())
    assert n in going(home, "stages")


@pytest.mark.parametrize("text", ["approved gargoyle", "sfoxy apps", "tess a1 g2"])
def test_a_short_models_name_inside_a_word_holds_nothing(home, text):
    ns = {"a", "g", "_s", "fox", "app"}
    for n in ns:
        model(home, n)
    approve(home, text)
    assert ns <= going(home, "scene_cache")


@pytest.mark.parametrize("text, n", [("tess", "tess2"), ("tess_v2", "tess-v2"), ("goblin", "troll"), ("ab", "a"), ("the fox", "foxy")])
def test_another_models_name_is_not_this_one(home, text, n):
    model(home, n)
    approve(home, text)
    assert n in going(home, "scene_cache")


@pytest.mark.parametrize("text", [f"{K2}.npz", f"{K[1:]}.npz", f"x{K[:15]}.npz", K, f"{K}.png"])
def test_another_key_holds_nothing_of_a_scene(home, text):
    model(home, "m")
    note(home, text.encode())
    assert "m" in going(home, "scene_cache")


def test_a_map_named_holds_that_one_only(home):
    a, b = mk(home, 0xABC), mk(home, 0xABD)
    note(home, f"x{a.stem}y".encode())
    assert going(home, "image_maps") == {b.name}


@pytest.mark.parametrize("text", ["_images/scene_old.png", "/ws/m/scene_cache/myscene.blend", "_cache/skin_look_x", "_images/my_scene.png"])
def test_a_common_word_holds_no_stages_scene(home, text):
    d = stage(home, "_skin_tess")
    note(home, text.encode())
    files = {f for e in disk.plan(home, ["stages"])[0].go for f in e.files}
    assert {d / "scene.blend", d / "skin_look.key", d / "scene_cache" / f"{K}.npz"} <= files


@pytest.mark.parametrize("text, stays", [("m/scene_cache/rt/body.npz", True), ("_cache/rt/body.npzq", True), ("_cache/rt/body", True),
                                         ("_cache/rt/headless", False), ("_images/body_front.png", False)])
def test_a_mesh_called_by_a_word(home, text, stays):
    model(home, "m")
    put(home / "m" / "scene_cache" / "rt" / "body.npz")
    os.utime(home / "m" / "scene_cache", (1, 1))
    note(home, text.encode())
    assert ("body.npz" not in {f.name for e in disk.plan(home, ["scene_cache"])[0].go for f in e.files}) is stays


def test_a_stages_own_files_do_not_hold_it(home):
    d = stage(home, "_skin_tess")
    put(d / "history" / "0002.json", text='{"a": "_skin_tess", "b": "_skin_tess_final.png", "c": "/ws/_skin_tess/x"}')
    put(d / "n.pkl").write_bytes(pickle.dumps("_skin_tess", 2))
    for f in d.rglob("*"):
        os.utime(f, (1, 1)) if f.name != "scene.blend" and f.name != disk.STAGES["_skin_"] else None
    os.utime(d, (1, 1))
    assert "_skin_tess" in going(home, "stages")


def test_a_stages_own_files_hold_the_others(home):
    d = stage(home, "_skin_tess")
    stage(home, "_skin_tess2"), stage(home, "_sr_x")
    put(d / "n.txt", text="beside _skin_tess2_final.png and x_sr_x-old")
    os.utime(d, (1, 1))
    assert going(home, "stages") == {"_skin_tess"}


def test_a_stages_own_name_does_not_hold_the_one_it_begins_with(home):
    stage(home, "_skin_tess"), stage(home, "_skin_tess2")
    assert going(home, "stages") == {"_skin_tess", "_skin_tess2"}


def test_a_name_in_its_own_and_in_another_stages_files():
    from hifipushie.disk_match import Refs
    r = Refs({"plain"})
    r.mine("_sr_a", {"_sr_a_1", "_sr_a_2"})
    r.mine("_sr_b", {"_sr_b_1"})
    r.mine("_sr_c", {"_sr_c_beside_sr_a_old"})
    assert r.hold("_sr_a") and not r.hold("_sr_b") and not r.hold("_sr_c")
    r.mine("_sr_d", {"_sr_d_after_sr_b_"})  # (added after a question: the next one sees it)
    assert r.hold("_sr_b") and not r.hold("_sr_d")
