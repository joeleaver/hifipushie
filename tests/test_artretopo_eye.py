"""Artist retopo: an eye that stands out as a ball (`c.eye`), on a made-up face that rises toward the ball and meets it in a circle."""
import json

import numpy as np
import pytest
from test_artretopo_face import sheet

from hifipushie import artretopo_eye as eye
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


def test_the_rim_lies_straight_across_from_a_hole_that_runs_close_by():
    """a hole close by below (a muzzle's side) and far off elsewhere: below, a point across from each of its vertices and none between"""
    a = np.radians(np.arange(0, 360, 2.0)); edge = np.c_[np.cos(a), np.zeros(len(a)), np.sin(a)]
    t = np.radians([20, 90, 160, 200, 232, 257, 300, 340]); far = np.array([2, 2, 2, 2, 1.3, 1.25, 1.3, 2]); H = np.c_[far * np.cos(t), np.zeros(8), far * np.sin(t)]
    P = eye.rim_points(edge, H, 16, [edge[10], edge[80]], 0.4); at = np.degrees(np.arctan2(P[:, 2], P[:, 0])) % 360
    assert len(P) == 16 and sorted(x for x in at if 231 < x < 301) == pytest.approx([232, 257, 300], abs=1)
    assert [min(abs(at - x)) < 1 for x in (20, 160)] == [True, True]                          # the brow's ends are kept
    assert np.linalg.norm(np.roll(P, -1, 0) - P, axis=1).max() < 0.75                         # and no stretch is left bare
    whole = eye.rim_points(edge, H * 1.0, 8, (), 5.0); assert len(whole) == 8                  # close by all the way round: one each


def test_the_support_lies_on_skin_that_comes_steeply_forward_below_the_eye(tmp_path):
    """a wall that comes at the viewer from under the eye (a muzzle): `out` straight aside of the edge is deep inside it. The supporting loop walks up the skin"""
    out = 0.008; wall = sheet(lambda x, z: -3.0 * np.maximum(-z - 0.06, 0), h=0.003, w=0.2); c = Cage(wall)
    hole = [c.add(c.closest([0.13 * np.cos(a), -0.2 * max(-np.sin(a), 0), 0.13 * np.sin(a)])) for a in np.arange(10) * 2 * np.pi / 10 + 0.1]
    r = c.eye(hole, C, R, n=14); S = np.array([c.V[i] for i in r["support"]]); far = np.array([np.linalg.norm(r["line"] - p, axis=1).min() for p in S])
    assert (S[:, 1] < -0.005).any()                                                           # some of it is on the wall
    assert far.min() > 0.4 * out and far.max() < 1.3 * out, far.round(4)                      # neither on the edge itself nor far up the wall


@pytest.mark.parametrize("side", (1, -1), ids=["left", "right"])
def test_how_far_a_line_ends_short_of_the_eyes_edge(side):
    """an eye that looks outward, its opening 35 mm wide to each side; the line ends 30 and 20 mm from the middle, 10 degrees up"""
    m = np.array([side, 1, 1]); c = np.array([0.06, -0.1, 0.8]) * m; f = np.array([0.5, -0.75 ** 0.5, 0]) * m; h = np.array([0.75 ** 0.5, 0.5, 0]) * m; up = np.array([0, 0, 1.0])
    a = np.linspace(0, 2 * np.pi, 73)[:-1, None]; edge = c + 0.03 * f + 0.035 * (np.cos(a) * h + np.sin(a) * up); lift = np.cos(np.radians(10)) * f + np.sin(np.radians(10)) * up
    at = lambda x: c + x * h + np.sqrt(0.055 ** 2 - x * x) * lift
    for line in ([at(-0.03), at(0), at(0.02)], [at(0.02), at(0), at(-0.03)]):
        got = {k: (s, p) for k, s, p in eye.ends_short(line, edge, c)}; assert set(got) == {"toward the nose", "outward"}
        assert np.isclose(got["toward the nose"][0], 0.005) and np.isclose(got["outward"][0], 0.015) and np.allclose(got["outward"][1], at(0.035)), got
    assert max(s for _, s, _ in eye.ends_short([at(-0.036), at(0.04)], edge, c)) < 0
    slant = np.cos(0.45) * h + np.sin(0.45) * up; assert np.allclose(eye.hinge_of(edge, c, slant)[0], slant) and abs(eye.hinge_of(edge, c, slant)[1] @ slant) < 1e-9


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
