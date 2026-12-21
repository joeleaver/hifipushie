"""Artist retopo, whose mesh is high.ply: new, cleaned or turned, whatever call died halfway; whose rig opened the cage
gate; and which skin a repose takes for the arm (loose bits, a small arm of its own, an ear beside the cut)."""
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from hifipushie import artretopo_clean as K
from hifipushie import artretopo_repose as RP
from hifipushie import artretopo_run as R
from hifipushie import artretopo_steps as S
from hifipushie.artretopo_mesh import Mesh, write_ply
from test_artretopo_attach import _CAGE, _capsule, _figure, _sdf_ply

NUM = dict(pivot=[0.25, 0, 0.3], gap=[0.2, 0.22], floor=0.0)


def _tetra(path, x):
    V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1.0]]) + [x, 0, 0]
    write_ply(path, V, np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]), np.full((4, 4), 200, np.uint8))
    return path


def _at(path):
    """(x, z) of a mesh's low corner to the metre (a clean moves it a little): x 0 the first sculpt, 10 the new one;
    z 0 unturned, 6 turned, 11 or more turned twice"""
    return tuple(int(v) for v in np.round(Mesh.load(path).V.min(0)[[0, 2]]))


@pytest.fixture
def fake_blender(monkeypatch):
    def turn(step, job, gb, **k):
        d = Path(job["dir"]); m = Mesh.load(d / job["src"])
        write_ply(d / job["dst"], m.V + [0, 0, 5 + job["theta"] / 100], m.F, m.C)
        (d / "repose_report.json").write_text(json.dumps({"parts": 3}))
    monkeypatch.setattr(S, "blender", turn)


class Killed(BaseException):
    pass


def _kill_after(mp, n):
    """the n-th change to a file is the last thing the call does"""
    done = [0]

    def wrap(owner, name):
        f = getattr(owner, name)

        def g(*a, **k):
            r = f(*a, **k); done[0] += 1
            if done[0] == n:
                raise Killed(name)
            return r
        mp.setattr(owner, name, g)
    for name in ("unlink", "replace", "write_text"):
        wrap(Path, name)
    wrap(shutil, "copy"); wrap(K, "write_ply"); wrap(R, "write_ply")


CALLS = {"first repose": (False, lambda d: RP.repose(str(d), **NUM)),
         "second repose": (True, lambda d: RP.repose(str(d), theta=50, **NUM)),
         "clean": (True, lambda d: K.clean(str(d), smooth=3)),
         "new sculpt": (True, lambda d: R.start(str(d), str(d / "new.ply"), align=False))}


@pytest.mark.parametrize("call", CALLS)
def test_a_call_killed_anywhere_never_passes_a_turned_mesh_for_the_sculpt(call, tmp_path, fake_blender):
    before, run = CALLS[call]
    for n in range(1, 60):
        d = tmp_path / str(n); d.mkdir(); _tetra(d / "orig.ply", 0); _tetra(d / "new.ply", 10)
        R.start(str(d), str(d / "orig.ply"), align=False)
        if before:
            RP.repose(str(d), **NUM)
        with pytest.MonkeyPatch.context() as mp:
            _kill_after(mp, n)
            try:
                run(d); died = False
            except Killed:
                died = True
        now = _at(d / "high.ply"); RP.repose(str(d), **NUM)
        assert _at(d / "high_rest.ply") == (now[0], 0), f"killed at change {n}, high.ply then {now}"
        assert _at(d / "high.ply") == (now[0], 6)
        K.clean(str(d), smooth=0); assert _at(d / "high.ply") == (now[0], 0)
        if not died:
            assert n > 2 and now[0] == (10 if call == "new sculpt" else 0)
            return
    raise AssertionError("the call never finished")


@pytest.mark.parametrize("made_by", ["clean", "repose"])
def test_a_new_sculpt_saved_over_high_ply_is_new(made_by, tmp_path, fake_blender):
    step = (lambda: K.clean(str(d), smooth=1)) if made_by == "clean" else (lambda: RP.repose(str(d), **NUM))
    d = tmp_path; _tetra(d / "orig.ply", 0); R.start(str(d), str(d / "orig.ply"), align=False); step()
    R.start(str(d), str(d / "high.ply"), align=False)            # its own mesh given back: nothing is forgotten
    assert (d / ("clean.json" if made_by == "clean" else "repose.json")).exists()
    _tetra(d / "high.ply", 10); R.start(str(d), str(d / "high.ply"), align=False); step()
    assert _at(d / "high.ply")[0] == 10
    assert _at(d / ("high_raw.ply" if made_by == "clean" else "high_rest.ply")) == (10, 0)


def test_start_from_the_folders_own_raw_sculpt(tmp_path):
    d = tmp_path; _tetra(d / "orig.ply", 0); R.start(str(d), str(d / "orig.ply"), align=False)
    K.clean(str(d), smooth=50); raw = (d / "high_raw.ply").read_bytes(); assert (d / "high.ply").read_bytes() != raw
    R.start(str(d), str(d / "high_raw.ply"), align=False)
    assert (d / "high.ply").read_bytes() == raw and not (d / "clean.json").exists()


def test_a_turned_mesh_given_back_is_not_aligned_into_a_new_sculpt(tmp_path, fake_blender):
    c, s = 0.9, 0.436                                            # the figure turned ~26 deg: start would align it
    src = _sdf_ply(tmp_path / "s.ply", lambda x, y, z: _figure(c * x - s * y, s * x + c * y, z), n=60)
    d = tmp_path / "m"; R.start(str(d), str(src), align=False); RP.repose(str(d), **NUM)
    turned = (d / "high.ply").read_bytes()
    assert "aligned" not in R.start(str(d), str(d / "high.ply")) and (d / "high.ply").read_bytes() == turned
    RP.repose(str(d), **NUM); assert Mesh.load(d / "high_rest.ply").V[:, 2].min() < 0        # not turned twice
    assert "aligned" in R.start(str(d), str(src))                # (a new one is)


def test_only_the_rig_of_a_cage_since_opens_the_gate(tmp_path, monkeypatch):
    d = tmp_path / "ch"; src = _sdf_ply(tmp_path / "s.ply", lambda x, y, z: _capsule(x, y, z, (0, 0, -0.5), (0, 0, 0.5), 0.3), L=0.85, n=64)
    R.start(str(d), str(src), align=False)
    for _ in range(2):
        assert R.cage(str(d), _CAGE)["faults"] == []
    t = (d / "cage_v1.py").stat().st_mtime; (d / "rig.json").write_text("{}")

    def rom(low, blend, poses=("arms_up_150", "knee_up_100")):
        for f, at in (("low.ply", low), ("rigged.blend", blend)):
            shutil.copy(src, d / f); os.utime(d / f, (t + at, t + at))
        monkeypatch.setattr(S, "blender", lambda *a, **k: (d / "rom.json").write_text(json.dumps({"poses": {p: {} for p in poses}})))
        S.rom(str(d), poses=["attach"])
    monkeypatch.setattr(S.sheets, "rom_sheet", lambda *a: None); monkeypatch.setattr(S.sheets, "close_sheet", lambda *a: None)
    for case in ((-20, -10), (10, 5), (10, 20, ("mouth_open_20",))):   # the last pose's cage; not rigged again; no limb moved
        rom(*case)
        with pytest.raises(ValueError, match="attach"):
            R.cage(str(d), _CAGE)
    rom(10, 20); rom(10, 20, ("mouth_open_20",))                 # a later rom of other poses keeps it open
    assert R.cage(str(d), _CAGE)["version"] == 3


# ---- which skin is the arm (Blender)
ARMS = dict(pivot=[0.28, 0, 0.28], gap=[0.255, 0.275], floor=-0.3, top=[0.40, 0.33], armpit=-0.06)


def _ball(x, y, z, c, r):
    return np.sqrt((x - c[0]) ** 2 + (y - c[1]) ** 2 + (z - c[2]) ** 2) - r


def _bits(x, y, z):
    """the figure with a void inside the left arm by the pivot, a loose button on that arm, ears hanging in front"""
    d = np.maximum(_figure(x, y, z), -_ball(x, y, z, (0.30, 0, 0.24), 0.02))
    d = np.minimum(d, _ball(x, y, z, (0.425, 0, -0.05), 0.016))
    for sd in (1, -1):
        d = np.minimum(d, _capsule(x, y, z, (0, -0.12, 0.47), (sd * 0.275, -0.12, 0.44), 0.03))
        d = np.minimum(d, _capsule(x, y, z, (sd * 0.275, -0.12, 0.44), (sd * 0.275, -0.10, 0.15), 0.028))
    return d


@pytest.mark.slow
def test_loose_bits_go_with_the_arm_and_a_pulled_ear_is_named(tmp_path):
    from scipy.spatial import cKDTree
    d = tmp_path; R.start(str(d), str(_sdf_ply(d / "s.ply", _bits, L=0.6, n=110)), align=False)
    rest = Mesh.load(d / "high.ply").V; rep = RP.repose(str(d), **ARMS); now = Mesh.load(d / "high.ply").V
    assert min(now[:, 0].max(), -now[:, 0].min()) > np.abs(rest[:, 0]).max() + 0.1            # both arms, not the void
    button = rest[np.abs(_ball(*rest.T, (0.425, 0, -0.05), 0.016)) < 0.003]
    assert len(button) > 5 and cKDTree(now).query(button)[0].min() > 0.05                     # it went along
    ear = rest[(rest[:, 1] < -0.09) & (np.abs(rest[:, 0]) > 0.245) & (rest[:, 2] < 0.3)]
    off = cKDTree(now).query(ear)[0].max() * 1000
    assert off > 1 and rep["pulled_vertices"] > 0 and rep["pulled_max_mm"] >= off - 0.2 and "ear" in rep["warning"]


@pytest.mark.slow
def test_a_small_arm_of_its_own_turns_and_a_plain_figure_warns_of_nothing(tmp_path):
    def doll(x, y, z):
        d = _capsule(x, y, z, (0, 0, -0.25), (0, 0, 0.25), 0.25)
        for sd in (1, -1):
            d = np.minimum(d, _capsule(x, y, z, (sd * 0.31, 0, 0.28), (sd * 0.33, 0, 0.0), 0.022))
        return d
    d = tmp_path / "doll"; R.start(str(d), str(_sdf_ply(tmp_path / "s.ply", doll, L=0.6, n=110)), align=False)
    m = Mesh.load(d / "high.ply"); assert np.bincount(m.components()).min() < 0.05 * len(m.F)      # smaller than a loose bit's limit
    rep = RP.repose(str(d), **{**ARMS, "armpit": None}); now = Mesh.load(d / "high.ply").V
    assert min(now[:, 0].max(), -now[:, 0].min()) > np.abs(m.V[:, 0]).max() + 0.1
    assert "warning" not in rep
    f = tmp_path / "fig"; R.start(str(f), str(_sdf_ply(tmp_path / "f.ply", _figure, L=0.6, n=110)), align=False)
    rep = RP.repose(str(f), **ARMS); assert rep["pulled_vertices"] == 0 and "warning" not in rep
