"""R3i (C514): the toile's front neckline is ONE smooth curve on its surface from the neck seam at the side neck point to
the gorge point (toile_neck.py): no corner over the limit where the neck seam ends; the collar flap built on it, its
gorge seam equal (one set of vertices), its cone points and its bias flatten read (synthetic torso + neck)."""
import numpy as np

from hifipushie import toile_flap, toile_neck
from hifipushie.cut_shape import CONE_MAX_DEG, cone_points
from test_toile_flap import flap_toile


def test_the_neckline_has_no_corner_and_the_collar_on_it():
    t, toile_open, pcs, edges, s1 = flap_toile()
    cv = t.info["front_neck"]["curve"]
    assert cv["z_falls"] and cv["radius_mm"] >= 1000 * toile_neck.TURN_ARC_M / np.radians(toile_neck.NECK_TURN_MAX_DEG) - 0.1
    V, F = toile_flap.drape(t, toile_open)
    ne = t.info["neck_edge"]
    print("neck edge", ne, "curve", cv)
    assert ne["turn_max_deg"] <= toile_neck.NECK_READ_MAX_DEG, ne  # (no corner where the seam ends)
    from hifipushie import mark_flap
    from hifipushie.flatten import flatten
    from hifipushie import flatten_threads as ft
    from hifipushie.mark_split import areas
    from hifipushie.cut_shape import cb_up
    P = mark_flap.parts({"flap:V": V, "flap:F": F, "flap_layout": np.array(t.flap_layout)})
    nr, nc, ks = (int(x) for x in P["collar_grid"])
    X = P["collar:V"].reshape(nr, nc, 3)
    YL = P["lapel.L:V"].reshape(nr - ks, -1, 3)
    assert np.array_equal(X[ks:, -1], YL[:, 0])  # (the gorge seam: the same vertices both sides)
    CV = P["collar:V"]
    CF = toile_flap._grid_faces(np.arange(nr * nc).reshape(nr, nc))
    cones = cone_points(CV, CF, (nr, nc, ks))
    U, S, Fk = flatten(CV, CF, grain=45.0, up=cb_up(X))
    th, num = ft.numbers(CV, Fk, U, S, 45.0, areas(CV, Fk))
    print("cones", cones, "threads", num["threads"])
    k = nc // 2 + int(np.argmin(np.abs(X[0, nc // 2:, 0] - X[0, nc // 2:, 0].max())))  # (the side neck point's column)
    assert not [c for c in cones if abs(c[1] - k) <= 3 and abs(c[2]) > CONE_MAX_DEG], (k, cones)  # (no cone there)
    assert num["strain_mean_pct"] < 2.0, num  # (on the bias, R3g's method)
