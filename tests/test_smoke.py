"""The smoke run: the tools start, the saved examples open, a character is saved, built and exported, and no save loses the one
before. It says the tools run, nothing about how a model looks: that is its picture beside the reference, and Joe's word."""
import asyncio
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

from hifipushie import cloth, server, spec as specmod, store

EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path / "ws")
    return store.HOME


def example(name: str) -> dict:
    return json.loads((EXAMPLES / f"{name}.json").read_text())


def test_the_tools_start():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "hifipushie.server"], env=dict(os.environ))
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            return (await s.list_tools()).tools, await s.call_tool("call_tool", {"name": "heavy_queue", "args": {}})
    tools, res = asyncio.run(go())
    assert {t.name for t in tools} == set(server.CORE)
    assert not res.is_error and "heavy jobs" in res.content[0].text, res


def test_saved_examples_open():
    for p in sorted(EXAMPLES.glob("*.json")):
        s = json.loads(p.read_text())
        if isinstance(s, dict) and "blobs" in s and not s.get("base"):  # (a base body compiles for a minute)
            assert specmod.compile_prims({**specmod.empty_spec(), **s}), p.name


def test_a_character_builds_and_exports(home, tmp_path):
    store.save("goblin", {**specmod.empty_spec(), **example("goblin")}, "smoke")
    assert len(np.load(store.build("goblin", resolution=64)["mesh"])["verts"]) > 1000
    server.export_asset("goblin", str(tmp_path / "out"), triangles=3000, texture=256, resolution=96, preview=False)
    glbs = list((tmp_path / "out").rglob("*.glb"))
    assert glbs and all(g.read_bytes()[:4] == b"glTF" and g.stat().st_size > 20_000 for g in glbs), glbs


def test_every_save_is_kept_and_comes_back(home):
    first = {**specmod.empty_spec(), **example("goblin")}
    store.save("g", first, "one")
    one = store.load("g")
    changed = json.loads(json.dumps(one))
    changed["joints"][next(iter(changed["joints"]))]["r"] = 0.123
    store.save("g", changed, "two")
    assert [h["note"] for h in store.history("g")] == ["one", "two"]
    assert store.version_spec("g", 1) == one and store.load("g") != one
    server.revert("g", 1)
    assert store.load("g") == one and len(store.history("g")) == 3
    assert store.version_spec("g", 2)["joints"] == changed["joints"]


def test_a_pinned_garment_file_keeps_its_content(home, tmp_path):
    src = tmp_path / "a.npz"
    np.savez(src, offset=np.ones((3, 3)))
    ref = cloth.pin_file("m", src)
    src.write_bytes(b"other")
    pin = cloth.pin_path(ref, "m")
    assert np.load(pin)["offset"].sum() == 9
    os.chmod(pin, 0o644)
    pin.write_bytes(b"tampered")
    with pytest.raises(cloth.ClothError, match="no longer matches"):
        cloth.pin_path(ref, "m")
