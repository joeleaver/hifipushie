"""Artist retopo: faults that used to pass in silence: a group's name the tools use themselves."""
import numpy as np
import pytest

from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_mesh import read_ply
from hifipushie.artretopo_sculpt import Sculpt
from test_artretopo_mouth_lids import _ball


def _rings(at, r=lambda z: (0.25 - z * z) ** 0.5, n=16):
    """a cage of rings at the heights `at` on a round body of radius r(z), capped"""
    b = Sculpt(_ball(0.5, n=96)); c = Cage(b); a = np.arange(n) * 2 * np.pi / n; prev = None
    for z in at:
        ring = [c.add([r(z) * np.cos(t), r(z) * np.sin(t), z]) for t in a]
        if prev:
            c.bridge(prev, ring)
        prev, first = ring, (first if prev else ring)
    on = lambda p: 0.5 * p / np.linalg.norm(p)
    for r_ in (first, prev):
        c.fill(c.cap_grid(r_, 4, 4, lambda i, j, p: on(p)), 4, 4)
    return c


EVEN = 0.5 * np.sin(np.radians(np.arange(-60, 61, 15)))


# ---- a group's name
@pytest.mark.parametrize("name", ["press", "press: drawn", "press: bag", "m", "place", "diffused", "material_index", "sharp_face", "uv_seam", ".select_poly", "x", "red", "", "a\nb", "a\n", "n" * 64])
def test_a_group_with_a_name_the_tools_use_is_refused_before_anything_is_written(tmp_path, name):
    c = _rings(EVEN); c.groups[name] = {0: 1.0}
    with pytest.raises(ValueError, match="a group can't be called that"):
        c.save(tmp_path / "cage.ply")
    assert not list(tmp_path.iterdir())


def test_groups_with_spaces_in_their_names_can_be_read_back(tmp_path):
    """the press writes every group into low.ply: two that began with the same word were one property twice, and the file could not be read"""
    c = _rings(EVEN); c.groups.update({"left horn": {0: 1.0}, "left  horn": {1: 1.0}, "x ray": [2], "ö": [3], "ü": [4], "Press": [5], "n" * 63: [6], "green": [7]}); c.save(tmp_path / "cage.ply")
    head = "ply\nformat binary_little_endian 1.0\nelement vertex 1\n" + "".join(f"property float {n}\n" for n in ["x", "y", "z", *c.groups]) + "end_header\n"
    (tmp_path / "low.ply").write_bytes(head.encode() + np.arange(11, dtype="<f4").tobytes()); assert read_ply(tmp_path / "low.ply")[0].tolist() == [[0, 1, 2]]
