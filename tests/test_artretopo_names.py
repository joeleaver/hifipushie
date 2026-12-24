"""Artist retopo: faults that used to pass in silence: a group's name the tools use themselves."""
import json

import numpy as np
import pytest

from hifipushie import artretopo_made as made
from hifipushie import artretopo_run as R
from hifipushie.artretopo_cage import Cage
from hifipushie.artretopo_mesh import read_ply, write_ply
from hifipushie.artretopo_sculpt import Sculpt
from hifipushie.artretopo_state import work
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


def test_a_cage_refused_for_a_name_or_a_point_that_is_none_leaves_the_last_good_one(tmp_path):
    """refused only as it was saved, the good cage already stood marked as unfinished and had to be run again"""
    write_ply(tmp_path / "b.ply", *(lambda m: (m.V, m.F))(_ball(0.15, n=60))); d = str(tmp_path / "c"); R.start(d, str(tmp_path / "b.ply"), align=False)
    code = """
T = []
for z in np.linspace(-0.09, 0.09, 7):
    T.append([c.add([np.sqrt(0.0225 - z * z) * np.cos(a), np.sqrt(0.0225 - z * z) * np.sin(a), z]) for a in np.arange(16) * np.pi / 8])
for a, b in zip(T, T[1:]):
    c.bridge(a, b)
for r in (T[0][::-1], T[-1]):
    c.fill(c.cap_grid(r, 4, 4, lambda i, j, p: p), 4, 4)
c.groups["left horn"] = {0: np.float32(0.5)}          # numpy's own number, which json can't write
"""
    rep = R.cage(d, code); assert not rep["faults"], rep["faults"]
    w = work(d); held = {p.name: p.read_bytes() for p in w.iterdir() if p.is_file()}; assert not made.fault(w, "cage")
    for extra, said in (("c.groups['press'] = {0: 1.0}", "can't be called that"), ("c.V[3] = np.array([np.nan, 0, 0])", "vertex 3 is no point"),
                        ("c.V[3] = np.array([0.1, 0])", "vertex 3 is no point"),
                        *((f"c.groups['tail'] = {{2: 1, 3: {w}}}", rf"c.groups\['tail'\]: vertex 3 has the weight .*{said}.* no finite number")
                          for w, said in (("None", "None"), ("'x'", "'x'"), ("np.ones(2)", "array"), ("[[1], [1, 2]]", "1, 2"), ("np.nan", "nan"), ("np.float32('inf')", "inf"))),
                        ("c.lines['x'] = {'loop': [0, 40], 'closed': False}", "no edge of the cage joins")):
        with pytest.raises(ValueError, match=said):
            R.cage(d, code + extra)
        assert not made.fault(w, "cage") and all((w / n).read_bytes() == b for n, b in held.items() if n.startswith("cage"))


def test_weights_of_every_kind_of_number_and_groups_without_any_are_saved(tmp_path):
    c = _rings(EVEN); loose = c.add([9.0, 9, 9])
    c.groups.update({"tail": {0: 1, 1: np.float32(0.5), 2: np.int64(1), 3: True, 4: np.array(0.25), loose: None}, "ear": {5, 6}, "jaw": [7]}); c.save(tmp_path / "cage.ply")
    got = json.loads((tmp_path / "cage_groups.json").read_text()); assert list(got["tail"].values()) == [1, 0.5, 1, 1, 0.25] and got["ear"] == [5, 6] and got["jaw"] == [7]
