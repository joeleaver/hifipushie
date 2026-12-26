"""Artist retopo, which sculpt is current and what was made from what: nothing is overwritten, a pass or a file belongs to
the sculpt and the cage it came from, and a call killed between any two writes leaves the old state or the new one.
Blender is faked (each step's files are written, their content its inputs')."""
import json
import os
import resource
import shutil
import signal
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from hifipushie import artretopo_clean as K
from hifipushie import artretopo_made as made
from hifipushie import artretopo_repose as RP
from hifipushie import artretopo_report as REP
from hifipushie import artretopo_run as R
from hifipushie import artretopo_steps as S
from hifipushie.artretopo_mesh import Mesh, write_ply
from hifipushie.artretopo_state import Run, work
from test_artretopo_arm import NUM, _crease, _hands
from test_artretopo_attach import _CAGE, _figure, _sdf_ply

JOINTS = {j: [0.1, 0, 0] for j in S.JOINTS}
EYE = [{"c": [0, -0.25, 0.3], "R": 0.05}]


@pytest.fixture(scope="module")
def plys(tmp_path_factory):
    """a figure, another one, and the figure's marks"""
    t = tmp_path_factory.mktemp("s"); a = _sdf_ply(t / "a.ply", _figure, L=0.6, n=56)
    b = _sdf_ply(t / "b.ply", lambda x, y, z: _figure(x, y, z) - 0.01, L=0.6, n=56); m = Mesh.load(a)
    return a, b, {**NUM, "hands": _hands(m.V), "cut": _crease(m.V, k=10)}


@pytest.fixture
def ch(tmp_path, plys):
    d = str(tmp_path / "ch"); R.start(d, str(plys[0]), align=False); return d


def _maps(d, tag, grey):
    """a bake's maps of one tag: 8 x 8 texels of one grey, one of them missed by the rays"""
    im = np.full((8, 8, 3), grey, np.uint8); cover = np.full((8, 8), 255, np.uint8); cover[3, 3] = 0; im[3, 3] = 0
    pre = "" if tag == "low" else f"{tag}_"
    for f, a in ((f"{pre}color", im), (f"{pre}normal", im), (f"{tag}_cover", cover), (f"{tag}_island", np.full((8, 8), 255, np.uint8))):
        Image.fromarray(a).save(d / f"{f}.png")


@pytest.fixture
def steps(monkeypatch):
    """Blender's steps, faked: each writes its files from its inputs' content, so another input gives other files"""
    def run(step, job, gb, **k):
        d = Path(job["dir"]); w = lambda f, t: (d / f).write_text(t)
        rd = lambda f: (d / f).read_text(errors="replace") if (d / f).exists() else ""
        if step == "press":
            shutil.copyfile(d / f"{job['cage']}.ply", d / f"{job['out']}.ply")
            for e in ("seams", "groups", "invented"):
                w(f"{job['out']}_{e}.json", "[]" if e != "groups" else "{}")
            w("press.json" if job["out"] == "low" else f"{job['out']}_press.json", "{}")
        elif step == "bake":
            for tag in ["low"] + job["parts"]:
                _maps(d, tag, 1 + sum((rd("low.ply") + rd(f"part_{tag}_low.ply")).encode()) % 200 + (job["res"] == 512))
            w("low_uv.glb", "uv" + rd("low.ply")); w("bake.json", "{}")
        elif step == "assemble":
            w("final.glb", "final" + rd("low_uv.glb") + str((Path(job["maps"]) / "color.png").read_bytes()))
        elif step == "rig":
            for f in ("rigged.blend", "rigged.glb"):
                w(f, f + rd(job["source"]))
            w("rig.json", json.dumps({"info": {}, "early": job["source"].endswith(".ply"), "bind": job["bind"],
                                       "joints": job["joints"], "lods": ["lod1"]}))
        elif step == "posecheck" and job.get("mode") == "lod":
            w("lod1_rigged.glb", "lod" + rd("rigged.blend")); w("lod1.json", "{}")
        elif step == "posecheck":
            w("rom.json", json.dumps({"poses": {p: {"folds": 0, "squashed": 0, "stretched": 0, "min_ratio": 1, "max_ratio": 1}
                                                for p in job["poses"]}}))
    monkeypatch.setattr(S, "blender", run)
    monkeypatch.setattr(S.leftout, "left_out", lambda d, parts=(), **k: {"places": [], "uncaged": [], "reach_mm": [12, 18]})      # test_artretopo_leftout's; seconds each
    for f in ("grid", "rom_sheet", "close_sheet", "final_cmp"):
        monkeypatch.setattr(S.sheets, f, lambda *a, **k: None)


ATTACH = ["arms_up_150", "knee_up_100"]


def _early(d, poses=ATTACH):
    S.press(d); S.rig(d, JOINTS); S.rom(d, poses=poses)


def _shut(d):
    with pytest.raises(ValueError, match="attach"):
        R.cage(d, _CAGE)


# ---- sculpts
def test_every_step_makes_a_new_sculpt_and_keeps_the_others(ch, plys):
    seen = {}
    for step in (lambda: K.clean(ch, smooth=3), lambda: RP.repose(ch, **plys[2]), lambda: K.clean(ch, smooth=6),
                 lambda: R.start(ch, str(plys[1]), align=False)):
        seen[work(ch) / "high.ply"] = (work(ch) / "high.ply").read_bytes(); step()
        assert all(f.read_bytes() == b for f, b in seen.items()) and work(ch) / "high.ply" not in seen
    st = Run.open(ch).state
    assert [e["by"] for e in st["sculpts"].values()] == ["start", "clean", "repose", "clean", "start"]
    with pytest.raises(PermissionError):
        open(work(ch) / "high.ply", "wb")


def test_clean_then_a_new_sculpt_then_clean(ch, plys):
    a = Run.open(ch).cur; K.clean(ch, smooth=3); one = work(ch)
    R.start(ch, str(plys[1]), align=False); b = Run.open(ch).cur; K.clean(ch, smooth=3); r = Run.open(ch)
    assert r.entry["from"] == b != a and r.w != one                                     # the new one cleaned, not the first
    assert np.abs(Mesh.load(r.w / "high.ply").V).max() > np.abs(Mesh.load(one / "high.ply").V).max() + 0.005
    K.clean(ch, smooth=3); assert Run.open(ch).cur == r.cur                              # again: not smoothed twice


def test_a_new_sculpt_starts_bare_and_going_back_finds_everything(ch, plys, steps):
    R.props(ch, eyes=EYE); R.cage(ch, _CAGE); R.cage(ch, _CAGE); _early(ch); first = Run.open(ch).cur
    R.start(ch, str(plys[1]), align=False); w = work(ch)
    assert sorted(f.name for f in w.iterdir()) == ["high.ply"]                          # no props, no cage, no pass
    for back in (str(plys[0]), str(Path(ch) / first / "high.ply")):                     # its file, or the folder's own copy
        R.start(ch, str(plys[1]), align=False); R.start(ch, back)
        assert Run.open(ch).cur == first and made.props(work(ch))["eyes"] == EYE
        assert len(made.read(work(ch))["passed"]) == 2 and made.fault(work(ch), "rom") is None
    R.start(ch, str(work(ch) / "high.ply")); assert made.props(work(ch))["eyes"] == EYE  # and on the current one itself
    assert R.cage(ch, _CAGE)["version"] == 3                                             # the gate it had opened is open


def test_repose_twice_and_clean_after_repose(ch, plys):
    num = plys[2]; K.clean(ch, smooth=2); c = Run.open(ch).cur; RP.repose(ch, **num); one = Run.open(ch).cur
    RP.repose(ch, **num, theta=40); r = Run.open(ch); assert r.entry["from"] == c and r.entry["how"]["theta"] == 40
    RP.repose(ch, **num); assert Run.open(ch).cur == one                                 # never turned twice
    rep = K.clean(ch, smooth=2); assert Run.open(ch).cur == c and "theta=65" in rep["repose_undone"]
    assert np.abs(Mesh.load(work(ch) / "high.ply").V[:, 0]).max() < 0.45                 # the arms are down


def test_a_turned_mesh_given_back_is_not_aligned(tmp_path, plys):
    c, s = 0.9, 0.436                                                                    # the figure turned ~26 deg
    src = _sdf_ply(tmp_path / "s.ply", lambda x, y, z: _figure(c * x - s * y, s * x + c * y, z), n=60)
    d = str(tmp_path / "m"); assert "aligned" in R.start(d, str(src)); one = Run.open(d); assert one.entry["by"] == "align"
    R.start(d, str(src)); assert Run.open(d).cur == one.cur                              # the raw file again: the same aligned one
    R.start(d, str(src), align=False); m = Mesh.load(work(d) / "high.ply")               # turned skew, as it stands
    made_ = Run.open(d); new = made_.add(lambda f: write_ply(f, m.V + [0, 0, 1], m.F, m.C))
    made_.switch({new: {"by": "repose", "from": made_.cur, "how": {"theta": 65, "pivot": [0.2, 0, 0.3]}, "report": {}}}, new)
    assert "aligned" not in R.start(d, str(work(d) / "high.ply")) and Run.open(d).cur == new
    assert Run.open(d).entry["by"] == "repose"


def test_the_scope_and_the_rig_read_the_current_sculpts_turn(ch, plys, steps):
    see = "assert (repose is None) == {}\n" + _CAGE
    assert R.cage(ch, see.format(True))["faults"] == []; S.press(ch); S.rig(ch, JOINTS)
    assert json.loads((work(ch) / "rig.json").read_text())["bind"] is None
    RP.repose(ch, **plys[2]); R.cage(ch, see.format(False)); S.press(ch); S.rig(ch, JOINTS)
    assert json.loads((work(ch) / "rig.json").read_text())["bind"] == {"theta": 65.0, "pivot": plys[2]["pivot"]}


def test_a_sculpt_edited_in_place_is_refused(ch, plys):
    f = work(ch) / "high.ply"; os.chmod(f, 0o644); f.write_bytes(plys[1].read_bytes())
    for call in (lambda: R.props(ch, eyes=EYE), lambda: K.clean(ch, smooth=1), lambda: S.check_low(ch)):
        with pytest.raises(ValueError, match="changed by hand"):
            call()
    R.start(ch, str(plys[0]), align=False); Run.open(ch)                                 # the right file mends it


def test_an_old_run_is_refused_and_left_alone(tmp_path, plys, steps):
    d = tmp_path / "old"; d.mkdir(); shutil.copy(plys[0], d / "high.ply"); (d / "repose.json").write_text("{}")
    before = {f.name: f.read_bytes() for f in d.iterdir()}
    for call in (lambda: R.start(str(d), str(plys[0])), lambda: K.clean(str(d), smooth=1), lambda: RP.repose(str(d), **plys[2]),
                 lambda: R.cage(str(d), _CAGE), lambda: S.press(str(d)), lambda: S.rom(str(d)), lambda: REP.write(str(d), "x")):
        with pytest.raises(ValueError, match="before sculpts were recorded.*NEW name"):
            call()
    assert {f.name: f.read_bytes() for f in d.iterdir()} == before
    with pytest.raises(ValueError, match="retopo_start"):
        K.clean(str(tmp_path / "none"), smooth=1)


def test_a_switch_that_lost_the_race_changes_nothing(ch, plys, monkeypatch):
    real = Run.add

    def slow(self, write):
        i = real(self, write)
        if not other:
            other.append(1); R.start(ch, str(plys[1]), align=False)                      # another call lands meanwhile
        return i
    other = []; monkeypatch.setattr(Run, "add", slow)
    with pytest.raises(ValueError, match="another call"):
        K.clean(ch, smooth=2)
    assert Run.open(ch).entry["by"] == "start" and len(Run.open(ch).state["sculpts"]) == 2


# ---- killed between any two writes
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
    for name in ("unlink", "replace", "write_text", "write_bytes", "chmod", "mkdir"):
        wrap(Path, name)
    wrap(shutil, "copyfile"); wrap(os, "fsync"); wrap(Image.Image, "save"); wrap(shutil, "rmtree")
    for mod in (K, R, RP):
        wrap(mod, "write_ply")


def _state(d):
    """what the tools would read: the current sculpt, its content, everything recorded and marked"""
    r = Run.open(d)
    return r.state, Mesh.load(r.w / "high.ply").V.tobytes(), made.read(r.w), made.props(r.w)


CALLS = {"start": lambda d, p: R.start(d, str(p[1]), str(p[1]), align=False), "clean": lambda d, p: K.clean(d, smooth=2),
         "repose": lambda d, p: RP.repose(d, **p[2]), "repose again": lambda d, p: RP.repose(d, **p[2], theta=40)}


@pytest.mark.parametrize("call", CALLS)
def test_killed_between_any_two_writes_it_is_the_old_state_or_the_new(call, tmp_path, plys):
    base = tmp_path / "base"; R.start(str(base), str(plys[0]), align=False); R.props(str(base), eyes=EYE)
    if call == "repose again":
        RP.repose(str(base), **plys[2])
    old = _state(str(base)); whole = tmp_path / "whole"; shutil.copytree(base, whole); CALLS[call](str(whole), plys); new = _state(str(whole))
    assert old != new; seen = set()
    for n in range(1, 60):
        d = tmp_path / str(n); shutil.copytree(base, d)
        with pytest.MonkeyPatch.context() as mp:
            _kill_after(mp, n)
            try:
                CALLS[call](str(d), plys); died = False
            except Killed:
                died = True
        now = _state(str(d)); assert now in (old, new), f"killed at change {n}: a mix"
        seen.add("new" if now == new else "old"); CALLS[call](str(d), plys); assert _state(str(d)) == new      # and it goes on from there
        if not died:
            assert n > 4 and seen == {"old", "new"}
            return
    raise AssertionError("the call never finished")


@pytest.mark.parametrize("step", ["props", "cage", "press", "rig"])
def test_a_derived_step_killed_halfway_is_run_again_not_read(step, tmp_path, plys, steps, monkeypatch):
    """a second run of a step, over the first one's files, killed anywhere: what it left is the old, the new or refused"""
    monkeypatch.setattr(R, "UNTESTED_CAGES", 99)                                          # (the gate has its own tests)
    other = _CAGE.replace("(-0.4, 0.0, 0.4)", "(-0.3, 0.0, 0.3)")
    run = {"props": lambda d: R.props(d, eyes=[{"c": [0, -0.25, 0.2], "R": 0.04}]), "cage": lambda d: R.cage(d, other),
           "press": S.press, "rig": lambda d: S.rig(d, JOINTS)}[step]
    key = "low" if step == "press" else step; b = tmp_path / "base"
    R.start(str(b), str(plys[0]), align=False); R.cage(str(b), _CAGE); S.press(str(b)); S.rig(str(b), JOINTS)
    if step == "props":
        R.props(str(b), eyes=EYE)
    if step in ("press", "rig"):
        R.cage(str(b), other); S.press(str(b)) if step == "rig" else None
    whole = tmp_path / "whole"; shutil.copytree(b, whole); run(str(whole)); refused = 0
    good = [{f: (work(str(x)) / f).read_bytes() for f in made.files(key) if (work(str(x)) / f).exists()} for x in (b, whole)]
    assert good[0] != good[1]
    for n in range(1, 60):
        d = tmp_path / str(n); shutil.copytree(b, d)
        with pytest.MonkeyPatch.context() as mp:
            _kill_after(mp, n)
            try:
                run(str(d)); died = False
            except Killed:
                died = True
        w = work(str(d)); left = {f: (w / f).read_bytes() for f in good[0] if (w / f).exists()}
        if made.fault(w, key) is None:
            assert left in good, f"killed at change {n}: half-written files passed for finished ones"
        else:
            refused += 1
        run(str(d)); assert made.fault(work(str(d)), key) is None
        if not died:
            assert refused
            return
    raise AssertionError("the step never finished")


# ---- what was made from what, and the gate
def test_a_third_closed_cage_waits_for_the_attachment_test(ch, steps):
    assert R.cage(ch, _CAGE.replace("c.bridge(T[0], T[1]); ", ""))["faults"]              # a broken cage does not count
    with pytest.raises(ValueError, match="had faults"):
        S.press(ch)                                                                      # ... and is not pressed
    assert R.cage(ch, _CAGE)["faults"] == [] and R.cage(ch, _CAGE)["faults"] == []
    _shut(ch); _early(ch, ["mouth_open_20"]); _shut(ch)                                   # no limb moved
    S.rom(ch, poses=ATTACH); S.rom(ch, poses=["mouth_open_20"])                          # a later rom of other poses keeps it open
    assert R.cage(ch, _CAGE)["version"] == 4                                             # refused calls keep no version


def test_a_rom_of_an_old_rig_does_not_open_the_gate(ch, plys, steps):
    wide = _CAGE.replace("(-0.4, 0.0, 0.4)", "(-0.3, 0.0, 0.3)")
    R.cage(ch, _CAGE); S.press(ch); S.rig(ch, JOINTS); R.cage(ch, wide); S.press(ch)
    with pytest.raises(ValueError, match="retopo_armature again"):                       # the rig is of the cage before
        S.rom(ch, poses=ATTACH)
    os.utime(work(ch) / "rigged.blend"); _shut(ch)                                       # nor does a fresh date make it new
    with pytest.raises(ValueError, match="retopo_armature again"):
        S.rom(ch, poses=ATTACH)
    S.rig(ch, JOINTS); S.rom(ch, poses=ATTACH); R.cage(ch, _CAGE)
    # the same cage code on another sculpt has moved nothing
    RP.repose(ch, **plys[2]); R.cage(ch, _CAGE); R.cage(ch, _CAGE); _shut(ch)


def test_the_rig_takes_the_bake_only_when_it_is_of_this_press(ch, steps):
    R.cage(ch, _CAGE); S.press(ch); w = work(ch); assert S.rig_source(w) == "low"
    S.bake(ch); assert S.rig_source(w) == "bake"; S.fill(ch); S.assemble(ch); assert S.rig_source(w) == "final"
    R.cage(ch, _CAGE.replace("(-0.4, 0.0, 0.4)", "(-0.3, 0.0, 0.3)")); S.press(ch)
    os.utime(w / "final.glb"); assert S.rig_source(w) == "low"                           # a bake of an older cage is never rigged
    with pytest.raises(ValueError, match="retopo_bake again"):
        S.fill(ch)


def test_a_derived_file_changed_by_hand_is_not_used(ch, steps):
    R.cage(ch, _CAGE); _early(ch); f = work(ch) / "low.ply"; f.write_bytes(f.read_bytes() + b"\n")
    for call in (S.check_low, S.bake, lambda d: S.rom(d, poses=ATTACH)):
        with pytest.raises(ValueError, match="changed since retopo_press"):
            call(ch)


def test_props_cut_again_need_a_new_cage(ch, steps):
    R.props(ch, eyes=EYE); R.cage(ch, _CAGE); S.press(ch); R.props(ch, eyes=[{"c": [0, -0.25, 0.2], "R": 0.04}])
    for call, msg in ((S.press, "retopo_cage again"), (S.bake, "retopo_press again")):
        with pytest.raises(ValueError, match=msg):
            call(ch)


def test_only_one_whole_character_is_reported(ch, steps):
    R.cage(ch, _CAGE); _early(ch); log = "x" * 300
    with pytest.raises(ValueError, match="again after"):
        S.lod(ch)                                                                        # an early rig never ships
    S.bake(ch); assert "raw bake" in S.rig(ch, JOINTS)["warning"]
    with pytest.raises(ValueError, match="again after"):
        S.lod(ch)                                                                        # nor a rig of the raw maps
    S.fill(ch); S.assemble(ch)
    with pytest.raises(ValueError, match="again after"):
        S.lod(ch)                                                                        # nor one from before the assemble
    S.rig(ch, JOINTS); S.rom(ch, poses=ATTACH); S.lod(ch); w = work(ch)
    for f in ("rom_sheet.jpg", "final_cmp.jpg"):
        (w / f).write_text("x")
    assert "report written" in REP.write(ch, log); out = w / "report"
    assert json.loads((out / "sculpt.json").read_text())["id"] == Run.open(ch).cur and (out / "input_check.json").exists()
    R.cage(ch, _CAGE.replace("(-0.4, 0.0, 0.4)", "(-0.3, 0.0, 0.3)"))
    with pytest.raises(ValueError, match="another cage.ply"):
        REP.write(ch, log)                                                               # its cage is no longer the one here


CREST = [{"name": "crest", "cut": [{"type": "sphere", "c": [0, 0, 0.45], "R": 0.1}], "bone": "Head"}]
WIDE = _CAGE.replace("(-0.4, 0.0, 0.4)", "(-0.3, 0.0, 0.3)")


def test_the_early_rig_takes_only_parts_cut_now(ch, steps, monkeypatch):
    R.props(ch, parts=CREST); R.cage(ch, _CAGE); S.press(ch); R.cage(ch, _CAGE, part="crest"); S.press(ch, part="crest")
    jobs = []; real = S.blender; monkeypatch.setattr(S, "blender", lambda s, j, gb, **k: (jobs.append(j), real(s, j, gb, **k)))
    S.rig(ch, JOINTS); assert jobs[-1]["parts"] == ["part_crest_low.ply"]
    R.props(ch, eyes=EYE); R.cage(ch, _CAGE); S.press(ch); S.rig(ch, JOINTS)
    assert jobs[-1]["parts"] == [] and (work(ch) / "part_crest_low.ply").exists()        # the file stays, the rig leaves it


def test_a_part_clipped_to_another_body_is_refused(ch, steps, monkeypatch):
    monkeypatch.setattr(R, "UNTESTED_CAGES", 99); clip = "top = low.top(0, 0)\n" + _CAGE
    R.props(ch, parts=CREST); R.cage(ch, _CAGE); S.press(ch); R.cage(ch, clip, part="crest"); S.press(ch, part="crest"); S.bake(ch)
    R.cage(ch, WIDE); S.press(ch)
    for call in (S.bake, lambda d: S.rig(d, JOINTS), lambda d: S.press(d, part="crest")):
        with pytest.raises(ValueError, match=r"crest was clipped to another body.*retopo_cage\(part=.crest"):
            call(ch)
    R.cage(ch, clip, part="crest"); S.press(ch, part="crest"); S.bake(ch); S.rig(ch, JOINTS)
    R.cage(ch, _CAGE, part="crest"); S.press(ch, part="crest")                            # one that never looked at the body ...
    R.cage(ch, _CAGE); S.press(ch); S.bake(ch)                                           # ... fits any


def test_a_part_is_tied_to_the_body_when_its_code_reads_it_however_it_runs(ch, steps, tmp_path):
    f = tmp_path / "part.py"; f.write_text("def under(x, y):\n    return low.top(x, y)[2] - 0.008\nz = under(0, 0)\n")
    R.props(ch, parts=CREST); R.cage(ch, _CAGE); S.press(ch)
    for code, tied in ((f"exec(open({str(f)!r}).read())\n", True), ("z = eval('low.top(0, 0)[2]')\n", True),
                       ("z = globals()['low'].hi[2]\n", True), ("def f(b):\n    return b.top(0, 0)\nz = f(low)\n", True),
                       ("low = [0.1, 0.2]\nz = low[0]\n", False), ("low = s\nz = low.top(0, 0)\n", False), ("", False)):
        R.cage(ch, code + _CAGE, part="crest"); S.press(ch, part="crest"); m = made.read(work(ch))["steps"]
        assert ("low" in m["cage:crest"]["of"], "low" in m["low:crest"]["of"]) == (tied, tied), code


def test_a_part_waits_for_a_body_whose_press_was_killed(ch, steps, monkeypatch):
    clip = "top = low.top(0, 0)\n" + _CAGE; R.props(ch, parts=CREST); R.cage(ch, _CAGE); S.press(ch)
    R.cage(ch, clip, part="crest"); S.press(ch, part="crest")
    with monkeypatch.context() as mp:
        mp.setattr(S, "blender", lambda *a, **k: (_ for _ in ()).throw(Killed()))
        with pytest.raises(Killed):
            S.press(ch)
    with pytest.raises(ValueError, match="low.ply .*not finished.*: run retopo_press$"):
        S.press(ch, part="crest")                                                        # the body first; the part may still fit
    S.press(ch); S.press(ch, part="crest"); S.bake(ch)


def test_a_part_whose_press_was_killed_is_not_left_out(ch, steps, monkeypatch):
    R.props(ch, parts=CREST); R.cage(ch, _CAGE); S.press(ch)
    assert "crest" in S.bake(ch)["warning"]                                              # cut out, no cage yet: said
    R.cage(ch, _CAGE, part="crest"); S.press(ch, part="crest"); assert "warning" not in S.bake(ch)
    with monkeypatch.context() as mp:
        mp.setattr(S, "blender", lambda *a, **k: (_ for _ in ()).throw(Killed()))
        with pytest.raises(Killed):
            S.press(ch, part="crest")
    with pytest.raises(ValueError, match="part_crest_low.ply .*not finished"):
        S.bake(ch)


# ---- the maps
def test_a_fill_killed_anywhere_is_run_again_not_assembled(tmp_path, plys, steps):
    b = str(tmp_path / "base"); R.start(b, str(plys[0]), align=False); R.props(b, parts=CREST); R.cage(b, _CAGE); S.press(b)
    R.cage(b, _CAGE, part="crest"); S.press(b, part="crest"); S.bake(b)
    with pytest.raises(ValueError, match="run retopo_fill"):
        S.assemble(b)                                                                    # never the raw maps
    S.fill(b); S.assemble(b); raw = {f.name: f.read_bytes() for f in work(b).glob("*.png")}
    good = {f.name: f.read_bytes() for f in (work(b) / "filled").iterdir()}; glb = (work(b) / "final.glb").read_text()
    assert str(good["color.png"]) in glb and str(raw["color.png"]) not in glb            # the repaired maps went in
    assert set(good) == {"color.png", "normal.png", "crest_color.png", "crest_normal.png"} and good["color.png"] != raw["color.png"]
    for n in range(1, 60):
        d = str(tmp_path / str(n)); shutil.copytree(b, d)
        with pytest.MonkeyPatch.context() as mp:
            _kill_after(mp, n)
            try:
                S.fill(d); died = False
            except Killed:
                died = True
        w = work(d); assert {f.name: f.read_bytes() for f in w.glob("*.png")} == raw       # the bake's own maps stay
        if made.fault(w, "fill"):
            for call in (S.assemble, S.lod, lambda c: REP.write(c, "x" * 300)):
                with pytest.raises(ValueError):
                    call(d)
        else:
            assert {f.name: f.read_bytes() for f in (w / "filled").iterdir()} == good
        S.fill(d); S.assemble(d); assert {f.name: f.read_bytes() for f in (w / "filled").iterdir()} == good      # not repaired twice
        if not died:
            assert n > 6
            return
    raise AssertionError("the fill never finished")


def test_a_bake_killed_after_a_parts_map_is_not_filled(ch, steps, monkeypatch):
    """the maps of a part are not among the files the bake is known by: only its dropped mark tells"""
    R.props(ch, parts=CREST); R.cage(ch, _CAGE); S.press(ch); R.cage(ch, _CAGE, part="crest"); S.press(ch, part="crest"); S.bake(ch)
    monkeypatch.setattr(S, "_drop_maps", lambda d: None)

    def dies(step, job, gb, **k):
        _maps(Path(job["dir"]), "crest", 9); raise Killed()
    monkeypatch.setattr(S, "blender", dies)
    with pytest.raises(Killed):
        S.bake(ch, res=512)
    with pytest.raises(ValueError, match="run retopo_bake"):
        S.fill(ch)


def test_a_new_bake_leaves_no_map_of_the_last_one(ch, steps):
    R.cage(ch, _CAGE); S.press(ch); S.bake(ch); w = work(ch); (w / "close_mouth.png").write_text("a picture")
    for f in ("low_mouth.png", "eye_0_cover.png", "eye_0_color.png", "eye_0_island.png", "color_thinbake.png"):
        shutil.copy(w / "low_cover.png", w / f)
    S.bake(ch); S.fill(ch)
    assert {f.name for f in w.glob("*.png")} == {"color.png", "normal.png", "low_cover.png", "low_island.png", "close_mouth.png"}
    assert {f.name for f in (w / "filled").iterdir()} == {"color.png", "normal.png"}


# ---- the record
def test_cage_py_is_the_code_the_cage_is_from(ch, steps):
    R.cage(ch, _CAGE)
    with pytest.raises(ZeroDivisionError):
        R.cage(ch, _CAGE + "1 / 0\n")
    w = work(ch); assert (w / "cage.py").read_text() == _CAGE and "1 / 0" in (w / "cage_v2.py").read_text()
    assert made.fault(w, "cage") is None


def test_the_last_calls_numbers_count_when_the_mesh_is_the_same(ch, plys):
    RP.repose(ch, **plys[2]); one = Run.open(ch).cur; x, _, z = plys[2]["pivot"]
    RP.repose(ch, **{**plys[2], "pivot": [x, 0.05, z]}); r = Run.open(ch)
    assert r.cur == one and r.entry["how"]["pivot"] == [x, 0.05, z] and RP.scope(r.entry).pivot == (x, 0.05, z)


def test_a_sculpt_known_as_given_learns_its_history_but_never_a_circle(ch, plys, tmp_path):
    a = Run.open(ch).cur; K.clean(ch, smooth=2); c = Run.open(ch).cur; ply = Path(ch) / c / "high.ply"
    d = str(tmp_path / "other"); R.start(d, str(ply), align=False); assert Run.open(d).entry["by"] == "start"
    R.start(d, str(plys[0]), align=False); K.clean(d, smooth=2); r = Run.open(d)          # made here now: it has a history
    assert r.cur == c and (r.entry["by"], r.entry["from"], r.origin()) == ("clean", a, a)
    # a step on it that gives back the sculpt it began with must not make that one its own ancestor
    r.switch({a: {"by": "clean", "from": c, "how": {}, "report": {}}}, a); r = Run.open(d)
    assert r.entry["by"] == "start" and r.origin() == a


def test_a_record_torn_while_it_is_written_leaves_the_old_one(ch):
    """the disk stops taking the new record halfway"""
    r = Run.open(ch); old = (Path(ch) / "state.json").read_bytes(); lim = resource.getrlimit(resource.RLIMIT_FSIZE)
    was = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (len(old) // 2, lim[1]))
        with pytest.raises(OSError):
            r.switch({r.cur: r.entry}, r.cur)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, lim); signal.signal(signal.SIGXFSZ, was)
    assert (Path(ch) / "state.json").read_bytes() == old and Run.open(ch).cur == r.cur


def test_every_file_the_press_writes_for_later_steps_is_told_when_it_changes(tmp_path):
    from hifipushie import artretopo_made as made
    for f in made.files("low"):
        (tmp_path / f).write_text("{}")
    made.done(tmp_path, "low", {})
    for f in ("low_groups.json", "lod1_groups.json"):
        assert made.fault(tmp_path, "low") is None
        (tmp_path / f).write_text('{"lid": {}}'); assert made.fault(tmp_path, "low"), f
        (tmp_path / f).write_text("{}")
