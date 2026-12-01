"""Pictures drawn into the image store (images.DRAWN) are stored once: read in place, pixels and keys as before."""
import hashlib
import json
import os
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from hifipushie import images, paintnodes, scene_sync, skin, skin_build, skin_marks_map, skin_swatch, skin_zones, store
from hifipushie.spec import SpecError

BASE = "mk_base_0123456789abcdef.png"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path / "ws")
    return store.HOME


def noise(h=8, w=16, ch=3):
    return np.random.default_rng(1).integers(0, 256, (h, w, ch), np.uint8)


def drawn(home, name=BASE):
    skin_marks_map._save(home / "_images" / name, noise() / 255.0)
    return home / "_images" / name


def board(img):
    return {"symmetry": False, "blend": 0.0, "joints": {"c": {"pos": [0, 0, 0], "r": 0.01}}, "parts": {"board": {"color": "#808080"}},
            "blobs": {"board": {"shape": "box", "at": [0, 0, 0], "size": [0.2, 0.01, 0.1], "part": "board"}},
            "paint": {"pic": {"part": "board", "color": "image", "image": {"at": "board", "size": [0.2, None], **img}},
                      "tint": {"part": "board", "color": "#ff0000",
                               "mask": [{"image": {"at": "board", "size": [0.2, None], "channel": "r", **img}}]}}}


def files(home):
    return sorted(f.name for f in (home / "_images").iterdir())


def test_a_drawn_map_is_read_in_place_and_marked_used(home):
    f = drawn(home)
    os.utime(f, (1e9, 1e9))
    assert images.source_path({"file": str(f)}) == f and files(home) == [BASE]
    assert f.stat().st_mtime > 1e9
    paintnodes.compile(board({"file": str(f)}))
    assert files(home) == [BASE]
    f.unlink()
    with pytest.raises(SpecError, match="not found"):
        images.source_path({"file": str(f)})


def test_only_the_stores_own_pictures_are(home, tmp_path):
    f = drawn(home)
    other = tmp_path / BASE
    other.write_bytes(f.read_bytes())
    mine = home / "_images" / "mine.png"
    mine.write_bytes(f.read_bytes())
    for p in (other, mine):
        assert images.source_path({"file": str(p)}).stem == hashlib.sha1(f.read_bytes()).hexdigest()[:16]
    assert images.drawn_path(Path("_images") / BASE) is None  # (a spec's own relative path: a person's, copied)
    (tmp_path / "ln").symlink_to(home)  # the home under another name is the same store
    assert images.drawn_path(tmp_path / "ln" / "_images" / BASE) == f


def test_a_saved_spec_still_keeps_its_own_copy(home):
    f = drawn(home)
    img = images.ingest_spec(board({"file": str(f)}))["paint"]["pic"]["image"]
    assert "file" not in img and images.id_path(img["id"]).exists() and img["name"] == BASE


def test_the_program_differs_only_in_the_path(home, monkeypatch):
    f = drawn(home)
    spec = board({"file": str(f)})
    new = paintnodes.compile(spec)
    monkeypatch.setattr(images, "drawn_path", lambda p: None)
    old = paintnodes.compile(spec)
    c = str(images.id_path(images.ingest(f)))
    text = [json.dumps(p, sort_keys=True, default=str) for p in (old, new)]
    assert c in text[0] and c not in text[1] and text[0].replace(c, str(f)) == text[1]
    assert (images.pixels(Path(c)) == images.pixels(f)).all()


def test_maps_are_written_without_alpha_and_read_the_same(home):
    f = drawn(home)
    with Image.open(f) as im:
        assert im.mode == "RGB"
    assert (images.pixels(f)[..., :3] == noise().astype(np.float32) / 255.0).all() and (images.pixels(f)[..., 3] == 1).all()
    assert files(home) == [BASE]  # (no .tmp left)


@pytest.mark.parametrize("alpha, mode", [(255, "RGB"), (254, "RGBA")])
def test_ingest_drops_only_an_alpha_that_is_255_throughout(home, tmp_path, alpha, mode):
    a = noise(ch=4)
    a[..., 3] = 255
    a[0, 0, 3] = alpha
    p = tmp_path / "a.png"
    Image.fromarray(a).save(p)
    out = images.id_path(images.ingest(p))
    assert out.stem == hashlib.sha1(p.read_bytes()).hexdigest()[:16]  # (the id is the given file's, not the stored one's)
    with Image.open(out) as im:
        assert im.mode == mode and (np.asarray(im.convert("RGBA")) == a).all()


@pytest.mark.parametrize("make", [
    lambda: skin_swatch.brow_image(0.3, 0.6)[0],
    lambda: skin_swatch.blurred(skin_swatch.brow_image(0.3, 0.6)[0], 12.0),
    lambda: skin_swatch.brow_image(0.3, 0.6, strands=0.5, feather=1.0)[0],
    lambda: skin_swatch.crease_image([[-8, 2], [0, 4], [8, 1]], 0.5),
    lambda: skin_swatch.eye_image((0.3, 0.2, 0.1)),
], ids=["brow", "brow_blurred", "brow_strands", "crease", "eye"])
def test_every_drawn_picture_is_one_bleed_leaves_as_it_is(home, make):
    f = make()
    assert images.drawn_path(f) == f
    a = np.asarray(Image.open(f).convert("RGBA"))
    assert (images._bleed(a) == a).all()
    assert images.source_path({"file": str(f)}) == f


def test_a_map_evicted_between_two_uses_is_drawn_again(home, monkeypatch):
    made = []

    def build(spec, J):
        made.append(1)
        return {"skin:a": {"mask": [{"mask": [{"image": {"file": str(drawn(home))}}]}]}}
    monkeypatch.setattr(skin_build, "_build", build)
    monkeypatch.setattr(skin_zones, "_joints", lambda spec: {})
    monkeypatch.setattr(skin, "_LAYERS", {})
    spec = {"skin": {"tone": 3}}
    skin_build.layers(spec)
    skin_build.layers(spec)
    assert len(made) == 1
    (home / "_images" / BASE).unlink()
    skin_build.layers(spec)
    assert len(made) == 2 and (home / "_images" / BASE).exists()
    monkeypatch.setattr(store, "HOME", home.parent / "other")  # (another home has its own pictures)
    skin_build.layers(spec)
    assert len(made) == 3 and images.drawn_path(home / "_images" / BASE) is None


def test_a_map_drawn_again_is_read_again(home):
    f = drawn(home)
    old = images.pixels(f)
    skin_marks_map._save(f, np.zeros((8, 16, 3)))
    assert old[..., :3].any() and not images.pixels(f)[..., :3].any()


def test_a_persons_own_picture_in_a_skin_layer_does_not_rebuild_it(home, tmp_path, monkeypatch):
    layers = {"skin:a": {"mask": [{"image": {"file": str(tmp_path / "pic.png")}}]}}
    assert skin_build._drawn_there(layers)
    f = drawn(home)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(store, "HOME", Path("ws"))  # (HIFIPUSHIE_HOME may be relative)
    layers["skin:b"] = {"image": {"file": f"ws/_images/{BASE}"}}
    assert skin_build._drawn_there(layers)
    f.unlink()
    assert not skin_build._drawn_there(layers)


def test_the_generators_names_are_drawn(home):
    src = Path(images.__file__).parent
    got = {m for f in src.glob("skin_*.py") for m in re.findall(r'f"(mk_\w+?_)\{key\}\.png"', f.read_text())}
    assert got == {"mk_base_", "mk_stubble_", "mk_freckles_", "mk_folds_"}
    for n in got:
        assert images.drawn_path(home / "_images" / f"{n}0123456789abcdef.png")


def test_a_scene_loads_the_drawn_map_and_keeps_it_on_a_second_sync(home):
    f = drawn(home)
    store.save("b", board({"id": images.ingest(f)}))  # a scene of before: it loads the content-id copy
    scene_sync.sync("b", resolution=24)
    store.save("b", {**board({"at": "board"}), "paint": {}})
    d = home / "b" / "spec.json"
    sp = json.loads(d.read_text())
    sp["paint"] = board({"file": str(f)})["paint"]  # (as the skin's layers give it at compile time: no save between)
    d.write_text(json.dumps(sp))
    for _ in range(2):
        scene_sync.sync("b", resolution=24)
    assert files(home) == sorted([BASE, f"{images.ingest(f)}.png"])  # (the copy is the older spec's own)
    from hifipushie import disk_refs
    names = set(disk_refs.file_names(str(home / "b" / "scene.blend")))
    assert any(Path(n).name == BASE for n in names), names  # the saved scene names it: the disk policy keeps it
