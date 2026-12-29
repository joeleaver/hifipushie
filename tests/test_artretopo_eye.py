"""Artist retopo: an eye that stands out as a ball (`c.eye`), on a made-up face that rises toward the ball and meets it in a circle."""
import json

import numpy as np
import pytest
from test_artretopo_face import sheet

from hifipushie import artretopo_land as land
from hifipushie import artretopo_lines as lines
from hifipushie.artretopo_cage import Cage

C, R, RHO = np.array([0.0, 0.06, 0.0]), 0.1, 0.08                       # the ball meets the face at y = 0, RHO from its middle


@pytest.fixture(scope="module")
def face():
    """hollow, as cheek and brow run up to an eye: about 28 degrees where it meets the ball, more here and less there, as a sculpt's is"""
    def f(x, z):
        d = np.hypot(x, z) - RHO; return 0.02 * (1 - np.exp(-d / 0.038)) + 0.0015 * np.sin(d / 0.006) * np.cos(5 * np.arctan2(z, x))
    return sheet(f, h=0.003, w=0.2)


def _seen(V, F, free, skin):
    """where the pressed, smoothed skin goes into the ball: how far from the eye's middle, all the way round"""
    P, G, _ = land.pressed(V, land._wound(F), free, skin.m); P, G = lines.smoothed(P, G, 1); r = np.linalg.norm(P - C, axis=1) - R; out = []
    for q in G:
        for a, b in zip(q, np.roll(q, -1)):
            if (r[a] > 0) != (r[b] > 0):
                p = P[a] + (P[b] - P[a]) * r[a] / (r[a] - r[b]); out.append(np.hypot(p[0], p[2]))
    return np.array(out)


def test_the_ball_shows_up_to_where_it_meets_the_skin(face, tmp_path):
    """the skin comes in at a shallow angle: with the rim deep inside the ball, the edge an eye sees lies on the free skin before it, further off and in waves"""
    c = Cage(face); hole = [c.add(c.closest([0.13 * np.cos(a), 0, 0.13 * np.sin(a)])) for a in np.arange(10) * 2 * np.pi / 10 + 0.1]
    c.eye(hole, C, R, n=14); V, F = c.save(tmp_path / "cage.ply")
    free = np.ones(len(V)); free[json.loads((tmp_path / "cage_pinned.json").read_text())] = 0
    s = _seen(np.array(V), F, free, face) - RHO; s = s[abs(s) < 0.01]; assert len(s) > 56 and abs(s).max() < 0.0006, (s.min(), s.max())


def _brow_eye(face, line, **kw):
    c = Cage(face); hole = [c.add(c.closest([0.13 * np.cos(a), 0, 0.13 * np.sin(a)])) for a in np.arange(10) * 2 * np.pi / 10 + 0.1]
    if kw.pop("lid", False):                    # the outer ring of a lid of its own, under the brow
        a = np.arange(14) * 2 * np.pi / 14; kw["lid"] = [c.add(C + 1.02 * R * np.array([0.9 * np.cos(t), -0.43, 0.9 * np.sin(t)])) for t in a]
    c.eye(hole, C, R, brow=np.array([c.closest(p) for p in line]), n=14, **kw); return c, [n for n in c.notes if "brow's line ends" in n]


def test_a_brow_that_ends_short_of_the_eyes_corner_is_told_and_how_far_to_go(face):
    """the opening reaches 80 mm to each side; one end of the brow stops at 45. Traced on to the place the note names, it is quiet"""
    line = [[x, 0, 0.03] for x in np.linspace(-0.079, 0.045, 25)]; c, got = _brow_eye(face, line)
    short = float(got[0].split("ends ")[1].split(" mm")[0]); assert len(got) == 1 and abs(short - 33.5) < 2 and "no further" in got[0], got
    to = np.array(json.loads("[" + got[0].split("to about [")[1].split("]")[0] + "]")); assert abs(to[0] - c.openings[0][1][:, 0].max()) < 0.003 and abs(to[2] - 0.03) < 0.012, to
    assert not _brow_eye(face, line + [(np.array(line[-1]) * (1 - s) + to * s).tolist() for s in (0.25, 0.5, 0.75, 1)])[1]
    assert not _brow_eye(face, line, lid=True)[1]                                # its lid is no brow: nothing climbs
    assert len(c.openings) == 1 and np.allclose(c.openings[0][0], C) and np.allclose(np.hypot(*c.openings[0][1][:, [0, 2]].T), RHO, atol=0.006)       # what `lid` covers
