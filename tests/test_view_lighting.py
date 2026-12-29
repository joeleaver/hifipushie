"""Per-view lighting in ONE Blender (2026-10-16): a render job's views may each carry their own "lighting"
(blender_scene._light_rig rebuilds the rig between frames), so a job of several photo-lit views pays the scene load,
groom build and shader compile once instead of per view. Run: uv run python tests/test_view_lighting.py"""
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hifipushie import scene  # noqa: E402

L1 = {"lights": [{"dir": [-0.6, -0.6, 0.5], "energy": 4.0, "color": [1.0, 0.6, 0.4], "angle": 5}],
      "world": {"color": [0.2, 0.3, 0.6], "strength": 0.3}, "view": "Standard", "exposure": 0.0}
L2 = {"lights": [{"dir": [0.7, -0.3, 0.6], "energy": 2.5, "color": [0.5, 0.7, 1.0], "angle": 20},
                 {"dir": [0.0, -1.0, 0.1], "energy": 0.4, "angle": 40, "shadow": False}],
      "world": {"color": [0.9, 0.85, 0.7], "strength": 0.8}, "view": "Khronos PBR Neutral", "exposure": -0.5}


def _cube(path):
    v = np.array([[x, y, z] for x in (-.3, .3) for y in (-.3, .3) for z in (-.3, .3)], np.float32)
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int32)
    np.savez(path, verts=v, faces=f, colors=np.full((8, 4), 0.8, np.float32))


def _view(tmp, name, d):
    return {"dir": d, "up": [0, 0, 1], "center": [0, 0, 0], "scale": 1.6, "out": str(Path(tmp) / f"{name}.png")}


def test_blender_per_view_lighting():
    """Two views in one job, each under its own rig == each view alone under that rig as the job's lighting (Cycles
    on the CPU, tiny: no GPU)."""
    with tempfile.TemporaryDirectory() as tmp:
        _cube(Path(tmp) / "cube.npz")
        base = {"mode": "render", "blend": str(Path(tmp) / "none.blend"), "caps": str(Path(tmp) / "cube.npz"),
                "engine": "cycles", "samples": 4, "denoise": False, "size": 24, "threads": 2}
        a, b = _view(tmp, "a", [-0.5, -1, 0.4]), _view(tmp, "b", [0.6, -1, 0.3])
        scene._blender({**base, "lighting": L1, "views": [{**a, "lighting": L1}, {**b, "lighting": L2}]})
        one = [np.asarray(Image.open(v["out"]), float) for v in (a, b)]
        a2, b2 = _view(tmp, "a2", a["dir"]), _view(tmp, "b2", b["dir"])
        scene._blender({**base, "lighting": L1, "views": [a2]})
        scene._blender({**base, "lighting": L2, "views": [b2]})
        sep = [np.asarray(Image.open(v["out"]), float) for v in (a2, b2)]
        for x, y in zip(one, sep):
            assert np.abs(x - y).mean() < 0.5, np.abs(x - y).mean()
        # (and the rigs really differ: B under L1 would be another picture)
        b3 = _view(tmp, "b3", b["dir"])
        scene._blender({**base, "lighting": L1, "views": [b3]})
        assert np.abs(np.asarray(Image.open(b3["out"]), float) - sep[1]).mean() > 5


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
