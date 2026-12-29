"""F4 (trial s4-28): step 2's panel shares each from a source (reference or convention, never typed), the seams placed
round the body for the step-2 look, and the a>b short-way hint on a converter refusal."""
import numpy as np
import pytest

from hifipushie import panel_shares as ps

PIECES = {"front.L": {}, "side.L": {}, "back.L": {}}
READ = {"views": [{"view": "front", "image": "x.png"}],
        "fit_read": {"view": 0, "widths": [{"at": "chest", "garment": [[450, 560], [806, 560]],
                                             "body": [[473, 560], [783, 560]]}]}}


def _loop(a=0.17, b=0.12, n=400):
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[a * np.sin(th), -b * np.cos(th), np.full(n, 1.3)]


def _check(panels, loop=True):
    bad = []
    out = ps.check(panels, PIECES, READ, (lambda g: _loop()) if loop else None, bad)
    return out, bad


def test_inferred_or_typed_shares_refused_by_name():
    out, bad = _check([{"girth": "chest", "shares": {"front": {"source": "convention"}, "side": {"source": "inferred"},
                                                     "back": .38}}])
    assert any("side.source 'inferred'" in b and "never draft / block / inferred" in b for b in bad)
    assert any("shares.back" in b and "never a typed share" in b for b in bad)
    out, bad = _check([{"girth": "chest", "shares": {k: {"source": "convention", "share": .3} for k in
                                                     ("front", "side", "back")}}])
    assert any("front.share 0.3: not typed" in b for b in bad)


def test_reference_share_walked_round_the_body_and_convention_fills_the_rest():
    R = ps.ring(_loop())
    out, bad = _check([{"girth": "chest", "shares": {
        "front": {"source": "reference", "view": 0, "at": [[806, 562]], "what": "front / side seam at the silhouette"},
        "side": {"source": "convention"}, "back": {"source": "convention"}}}])
    assert not bad
    sh = {k: v["share"] for k, v in out[0]["shares"].items()}
    assert sh["front"] == pytest.approx(2 * R["s_side"] / R["round_mm"], abs=0.01) and sh["front"] == pytest.approx(.5, abs=.01)
    assert sh["side"] == pytest.approx(.22 * .5 / .6, abs=.01) and sh["back"] == pytest.approx(.38 * .5 / .6, abs=.01)
    # a point off the girth's level, one outside the garment, and the wrong number of points are refused
    _, bad = _check([{"girth": "chest", "shares": {
        "front": {"source": "reference", "view": 0, "at": [[700, 760]], "what": "x"},
        "side": {"source": "reference", "view": 0, "at": [[900, 560], [700, 560]], "what": "y"},
        "back": {"source": "convention"}}}])
    assert any("off the chest level" in b for b in bad) and any("outside the garment" in b for b in bad)
    _, bad = _check([{"girth": "chest", "shares": {
        "front": {"source": "reference", "view": 0, "at": [[806, 560]], "what": "x"},
        "side": {"source": "convention"}, "back": {"source": "convention"}}}], loop=False)
    assert any("no body" in b for b in bad)
