"""The likeness checklist's own consistency, and stored points files. uv run pytest tests/test_likeness.py"""
import numpy as np

from hifipushie import likeness as lk
from hifipushie import likeness_measure


def face(rot_deg=0.0, scale=1.0, tilt=5.0, arch=4.0, hump=3.0):
    """A synthetic 478-point face in picture pixels: nasion at (0, 0), menton at (0, 100) (the face frame's y down)."""
    P = np.zeros((478, 2))
    P[168] = [0, 0]
    P[152] = [0, 100]
    t = np.tan(np.radians(tilt))
    for inner, outer, s in ((133, 33, -1), (362, 263, 1)):        # image left = the subject's right
        P[inner] = [s * 15, 40]
        P[outer] = [s * 45, 40 - 30 * t]                            # the outer corner `tilt` degrees up
    P[159], P[145] = [-30, 36], [-30, 44]                          # lids: 8 px opening
    P[386], P[374] = [30, 36], [30, 44]
    P[468], P[473] = [-30, 40], [30, 40]
    th = np.linspace(0, 2 * np.pi, len(lk.OVAL), endpoint=False)  # the oval: a circle of radius 60 round (0, 50)
    P[lk.OVAL] = np.c_[60 * np.sin(th), 50 - 60 * np.cos(th)]
    P[168], P[152] = [0, 0], [0, 100]                              # (the oval holds 152: keep the frame's ends)
    for line, s in (([107, 66, 105, 63, 70], -1), ([336, 296, 334, 293, 300], 1)):
        x = np.linspace(10, 50, 5)
        P[line] = np.c_[s * x, 25 - arch * (1 - ((x - 30) / 20) ** 2)]
    # the dorsum seen from the side: nasion -> tip along x, a hump of `hump` px toward where the nose points (+x)
    line = [168, 6, 197, 195, 5, 4, 1]
    u = np.linspace(0, 1, len(line))
    P[line] = np.c_[30 * u, 60 * u]
    P[line, 0] += hump * np.sin(np.pi * u)
    P[129], P[358] = [-5, 55], [-5, 55]                            # wings behind the tip
    P[1], P[2], P[0] = [30, 60], [20, 66], [20, 80]               # tip, subnasale, upper lip
    c = np.radians(rot_deg)
    R = np.array([[np.cos(c), -np.sin(c)], [np.sin(c), np.cos(c)]])
    return (P @ R.T) * scale + [300, 200]


def test_checklist_is_consistent():
    stages = [s["name"] for s in lk.stage_names()]
    assert stages[:4] == ["proportions", "widths", "structure", "eyes"]  # big to small
    ids = set()
    s = likeness_measure.Side(face())
    for it in lk.checklist():
        assert it["id"] not in ids
        ids.add(it["id"])
        assert it["stage"] in stages and it["look"] and it["views"]
        assert set(it["views"]) <= {"front", "three_quarter", "profile"}
        if it["measure"]["kind"] == "judge":
            assert it["tol"] is None
            continue
        assert it["tol"] > 0
        if it["measure"]["kind"] in lk.SPECIAL:
            continue
        try:
            v = likeness_measure.value(s, it["measure"], 1.0)
            assert isinstance(v, float)          # (nan where the synthetic face has a zero-size feature)
        except likeness_measure.Unmeasurable:
            pass
    first = [stages.index(it["stage"]) for it in lk.checklist()]
    assert first == sorted(first)                                      # the file lists items in artists' order


def test_points_file_round_trip(tmp_path, monkeypatch):
    from hifipushie import likeness_shape as ls, store
    monkeypatch.setattr(store, "HOME", tmp_path)
    (tmp_path / "m").mkdir()
    ls.set_points("m", "/x/a.png", {"gonion.R": [1, 2]}, {"jaw.R": [[0, 0], [1, 1]]}, by="test")
    ls.set_points("m", "/x/a.png", {"ear_lobe.R": [3, 4], "gonion.R": None})
    v = ls.load_points("m")["/x/a.png"]
    assert v["points"] == {"ear_lobe.R": [3, 4]} and v["lines"]["jaw.R"] == [[0, 0], [1, 1]]
