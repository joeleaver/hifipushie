"""Brows (blockin_brows) and iris (blockin_eyes_evidence.limbus) read off a drawn picture."""
import numpy as np
from PIL import Image, ImageDraw

from hifipushie import blockin_brows as bb, lidfold
from hifipushie import blockin_eyes_evidence


def _points(w=600, h=500):
    """Detector points of an upright face: nasion 168 over the chin 152, the irises, their rims, the brows' contours."""
    P = np.zeros((478, 2))
    P[168], P[152] = (w / 2, 200), (w / 2, 460)
    P[13] = P[14] = (w / 2, 400)
    for s, cx in enumerate((200.0, 400.0)):
        c = np.array([cx, 250.0])
        P[lidfold.IRIS_C[s]] = c
        for i, d in zip(lidfold.IRIS_RIM[s], ((1, 0), (0, -1), (-1, 0), (0, 1))):
            P[i] = c + 16.0 * np.array(d)                      # the detector's ring: 16 px (it under-reads)
        up, lo = bb.BROWS[s]
        xs = np.linspace(cx - 50, cx + 50, 5) if s else np.linspace(cx + 50, cx - 50, 5)
        for k, (iu, il) in enumerate(zip(up, lo)):
            P[iu], P[il] = (xs[k], 172.0), (xs[k], 188.0)
    return P


def test_limbus_reads_the_edge_not_the_detectors_ring():
    P = _points()
    im = Image.new("RGB", (600, 500), (205, 170, 150))
    d = ImageDraw.Draw(im)
    for s in (0, 1):
        c = P[lidfold.IRIS_C[s]]
        d.ellipse([c[0] - 45, c[1] - 22, c[0] + 45, c[1] + 22], fill=(235, 230, 225))      # the white
        d.ellipse([c[0] - 20, c[1] - 20, c[0] + 20, c[1] + 20], fill=(70, 62, 48))          # a 20 px iris
        d.ellipse([c[0] - 6, c[1] - 6, c[0] + 6, c[1] + 6], fill=(5, 5, 5))
    lb = blockin_eyes_evidence.limbus(im, P)
    for e in lb:
        assert abs(e["r_px"] - 20.0) < 1.0, e
        assert np.allclose(np.array(e["rgb"]) * 255, (70, 62, 48), atol=6), e["rgb"]
    assert abs(blockin_eyes_evidence.iris_scale(im, P) - 0.8) < 0.05
    # a picture with no readable limbus (one flat colour): the detector's own radius is kept
    assert blockin_eyes_evidence.iris_scale(Image.new("RGB", (600, 500), (128, 128, 128)), P) == 1.0


def test_band_reads_a_drawn_brow():
    """A dark band 12 px thick whose lower edge is 6 px UNDER the detector's (the detector's band is a guess): the
    reader returns the drawn edges, at 0.25 mm / px."""
    P = _points()
    im = Image.new("RGB", (600, 500), (205, 170, 150))
    d = ImageDraw.Draw(im)
    for cx in (200, 400):
        d.rectangle([cx - 70, 182, cx + 70, 194], fill=(60, 45, 35))
    im = im.resize((600, 500))
    for side in bb.band(im, P, mmpx=0.25):
        ok = side["contrast"] > 0.3
        assert ok.sum() >= 8
        assert np.allclose(side["low"][ok], 194.5, atol=1.2), side["low"]
        assert np.allclose(side["top"][ok], 181.5, atol=1.2), side["top"]
    # the same picture enlarged x2 and cropped is read at the same columns (how a render is read at the photo's)
    big = im.resize((1200, 1000), Image.LANCZOS).crop((100, 100, 1200, 1000))
    for side in bb.band(big, P, mmpx=0.25, scale=2.0, origin=(50, 50)):
        ok = side["contrast"] > 0.3
        assert np.allclose(side["low"][ok], 194.5, atol=1.2), side["low"]
