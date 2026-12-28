"""Google's photo fit as a block-in's start (googlefit, C546), with a made-up worker: no JAX, no weights, no network.
uv run python -m pytest -q tests/test_googlefit.py"""
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from hifipushie import assets, blockin, blockin_models, blockin_steps, denselm, face_ruler, face_ruler_camera, face_ruler_compare
from hifipushie import googlefit, googlefit_worker, humanfit_map, store

try:
    assets.pack("gnm")
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False
need_gnm = pytest.mark.skipif(not HAVE, reason="GNM asset pack not installed")
IDX = [0, 1, 2]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path / "ws")
    monkeypatch.setattr(googlefit, "missing", lambda: [])
    return tmp_path


def _pics(d, n=2):
    out = []
    for i in range(n):
        Image.new("RGB", (64, 48), (10 * i, 0, 0)).save(d / f"p{i}.png")
        out.append(str(d / f"p{i}.png"))
    return out


def _fake(calls, identity=None, idx=IDX, weights=None):
    def worker(stage, job, outs):
        calls.append((stage, job))
        n = len(job.get("images") or job.get("focals"))
        if stage == "lm":
            w = np.ones((n, len(idx))) if weights is None else np.tile(weights, (n, 1))
            np.savez(job["lm"], idx=np.array(idx), points=np.zeros((n, len(idx), 2)), weights=w, unsure=np.full(n, .003))
            Path(job["pkl"]).write_bytes(b"x")
        else:
            np.savez(job["fit"], identity=np.zeros(253) if identity is None else identity, expression=np.zeros((n, 383)),
                     miss_px=np.ones(n), focal=np.array(job["focals"]))
    return worker


def test_a_fit_is_cached_by_the_pictures_content_and_the_lens(home, monkeypatch):
    calls = []
    monkeypatch.setattr(googlefit, "_worker", _fake(calls))
    p = _pics(home)
    googlefit.fit(p, [100.0, 100.0])
    googlefit.fit(p, [100.0, 100.0])
    assert [c[0] for c in calls] == ["lm", "fit"]
    googlefit.fit(p, [100.0, 120.0])                  # another lens: the landmarks stand, the fit does not
    assert [c[0] for c in calls] == ["lm", "fit", "fit"] and calls[-1][1]["focals"] == [100.0, 120.0]
    Image.new("RGB", (64, 48), (200, 0, 0)).save(p[1])  # same path, another picture
    googlefit.fit(p, [100.0, 100.0])
    assert [c[0] for c in calls][-2:] == ["lm", "fit"]


def test_bad_input_is_refused_by_name(home, monkeypatch):
    monkeypatch.setattr(googlefit, "_worker", _fake([]))
    with pytest.raises(ValueError, match="one focal length per picture"):
        googlefit.fit([], [])
    with pytest.raises(ValueError, match="needs its picture"):
        googlefit.start_identity([], np.zeros(170))
    with pytest.raises(ValueError, match="needs its picture"):
        googlefit.start_identity([{"yaw": 90, "size": [4, 4]}], np.zeros(170))
    ex = Image.Exif()
    ex[274] = 6
    Image.new("RGB", (8, 8)).save(home / "t.jpg", exif=ex)
    with pytest.raises(ValueError, match="stored turned"):
        googlefit.fit([str(home / "t.jpg")], [10.0])


def test_a_failed_stage_says_why_and_leaves_no_cache(home, monkeypatch):
    env = home / "g" / "env" / "bin"
    env.mkdir(parents=True)
    (env / "python").write_text("#!/bin/sh\necho 'boom: no memory' >&2\nexit 3\n")
    (env / "python").chmod(0o755)
    monkeypatch.setenv(googlefit.ENV, str(home / "g"))
    monkeypatch.setenv("HIFIPUSHIE_HEAVY_DIR", str(home / "heavy"))
    with pytest.raises(RuntimeError, match="'lm' stage .exit 3.: boom: no memory"):
        googlefit.fit(_pics(home), [1.0, 1.0])
    assert not list((store.HOME / "_cache" / "googlefit").iterdir())


def test_without_the_install_the_start_says_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path / "ws")
    monkeypatch.setenv(googlefit.ENV, str(tmp_path / "none"))
    assert not googlefit.available()
    v = [{"image": _pics(tmp_path, 1)[0], "yaw": 0}]
    with pytest.raises(RuntimeError, match="not installed .*glr_large.*google_fit.md"):
        blockin_models.start("gf_none", v, sex="male", start_from="google")
    with pytest.raises(ValueError, match='"google".* or "mean"'):
        blockin_models.start("gf_none", v, sex="male", start_from="gogle")
    with pytest.raises(ValueError, match="native"):
        blockin_models.start("gf_none", v, sex="male", start_from="google", attach="body")


@need_gnm
def test_the_start_keeps_the_class_means_size_and_the_fits_shape(home, monkeypatch):
    mean = np.asarray(blockin.data()["m_m"], float)
    rng = np.random.default_rng(3)
    full = np.r_[mean + rng.normal(0, 1, 170), np.ones(83)]
    calls = []
    monkeypatch.setattr(googlefit, "_worker", _fake(calls, full))
    v = [{"image": p, "size": [64, 48], "lens_mm": 24} for p in _pics(home)]
    r = googlefit.start_identity(v, mean)
    g = googlefit._size_dir()
    assert abs(g @ (r["c"] - mean)) < 1e-9 and abs(g @ (full[:170] - mean) - r["size"]) < 1e-9
    d = r["c"] - full[:170]
    assert np.linalg.norm(d - g * (d @ g) / (g @ g)) < 1e-9             # nothing but size was changed
    assert np.allclose(calls[-1][1]["focals"], 24 / 43.27 * 80, atol=0.01)   # the known lens reached the fit, in px


@need_gnm
def test_its_points_are_read_as_dense_landmarks(home, monkeypatch):
    _, gr, present, _ = denselm._groups()
    ok = gr["skin_exterior"] & present
    chin = int(np.flatnonzero(ok & np.any([gr[k] for k in dict(denselm.REGIONS)["chin"]], axis=0))[0])
    nose = int(np.flatnonzero(ok & np.any([gr[k] for k in dict(denselm.REGIONS)["nose"]], axis=0))[0])
    hidden = int(np.flatnonzero(~ok)[0])
    monkeypatch.setattr(googlefit, "_worker", _fake([], idx=[chin, nose, hidden, nose], weights=[1.0, 1.0, 1.0, 0.01]))
    a = googlefit.landmarks(_pics(home))
    assert len(a) == 2
    S = a[0]["set"]
    assert S["gnm"].tolist() == [chin, nose, -1, nose] and S["region"].tolist()[0] == "chin" and S["region"].tolist()[2] == "eyeball"
    assert np.allclose(a[0]["sigma_mm"], [2.0, 1.0, 1.0, 10.0])
    # through the ruler: the hidden point and the unsure one are left out, sigma in mm at the head whatever the camera
    head = {"gid": np.array([nose, chin]), "V": np.zeros((2, 3)), "dense_v": np.zeros(900, int)}      # (another set's, stale)
    monkeypatch.setattr(face_ruler_camera, "_cam_points", lambda cam, X: (None, np.zeros((len(X), 2))))
    monkeypatch.setattr(face_ruler_camera, "_proj_jac", lambda cam, h, v: (np.full((2, 3), float(v)), 0.5))
    pred = {**a[0], "xy": np.full((4, 2), 4.0)}
    ob = face_ruler_camera._dense_obs(head, {"cam": {}, "kind": "front", "chin": dict(googlefit.SOLVE)}, pred)
    assert [(o["name"], o["sig"], o["o"]) for o in ob] == [
        (f"glr_{chin}.x", 2.0, 2.0), (f"glr_{chin}.y", 2.0, 2.0), (f"glr_{nose}.x", 1.0, 2.0), (f"glr_{nose}.y", 1.0, 2.0)]
    assert (ob[0]["J"] == 0.5).all() and (ob[2]["J"] == 0.0).all()       # each at ITS vertex of this head (chin 1, nose 0)


def test_a_known_lens_is_held_only_for_a_google_start(tmp_path, monkeypatch):
    seen = []

    def fit(base, views, free, cam_prior):
        seen.append((len(views), cam_prior["lens_sd"]))
        return None, {"cameras": [{} for _ in views]}
    monkeypatch.setattr(humanfit_map, "fit", fit)
    monkeypatch.setattr(blockin_models, "view_base", lambda base, rj, i: base)
    Image.new("RGB", (8, 8)).save(tmp_path / "a.png")
    v = [{"image": str(tmp_path / "a.png"), "lens_mm": 24}, {"image": str(tmp_path / "a.png")}]
    assert len(blockin_models.fit_cameras({}, v)) == 2 and seen == [(2, blockin.FIT_LENS_SD)]
    want = [(1, googlefit.LENS_SD), (1, blockin.FIT_LENS_SD)]
    for kw in ({"hold_lens": True}, {"rj": {"blockin": {"start": "google"}}}):
        seen.clear()
        assert len(blockin_models.fit_cameras({}, v, **kw)) == 2 and seen == want


class _Reached(Exception):
    pass


@pytest.mark.parametrize("start,dense,want", [("google", None, "points"), ("google", False, False), (None, None, None), (None, "google", "points")])
def test_the_solve_reads_googles_points_by_itself(tmp_path, monkeypatch, start, dense, want):
    img = str(tmp_path / "a.png")
    Image.new("RGB", (8, 8)).save(img)
    b = {"root": "r", **({"start": start} if start else {})}
    rj = {"views": [{"image": img, "yaw": 0, "lens_mm": 24}, {"image": img, "yaw": 90}], "cameras": [{}, {}], "blockin": b}
    got = {}

    def compare(src, **kw):
        got.update(kw)
        raise _Reached
    monkeypatch.setattr(blockin_models, "_refs", lambda n: json.loads(json.dumps(rj)))
    monkeypatch.setattr(blockin_steps, "cameras_fit", lambda *a: {"stale": False})
    monkeypatch.setattr(blockin_steps, "identity", lambda s: np.zeros(170))
    monkeypatch.setattr(store, "load", lambda n: {"base": {}})
    monkeypatch.setattr(face_ruler_compare, "compare", compare)
    monkeypatch.setattr(googlefit, "landmarks", lambda images: [f"points of {Path(i).name}" for i in images])
    with pytest.raises(_Reached):
        blockin_steps.solve_step("m", dense=dense, chin={"size": True})
    assert got["dense"] == (["points of a.png"] * 2 if want == "points" else want)
    assert (got["chin"].get("dense_regions") == googlefit.REGIONS) == (want == "points") and got["chin"]["size"] is True
    held = face_ruler.PHOTO_CAM_DIST_HELD if start else face_ruler.PHOTO_CAM_DIST_LENS
    assert got["cam_sd"]["front"][6] == held and got["cam_sd"]["profile"][6] > 7.0     # (no lens known there)
    rj["views"].append({"image": img, "yaw": 0})                       # a second front without a lens shares that prior
    rj["cameras"].append({})
    with pytest.raises(_Reached):
        blockin_steps.solve_step("m", dense=dense)
    assert got["cam_sd"]["front"][6] == face_ruler.PHOTO_CAM_DIST_LENS


def test_a_pictures_doubt_is_its_sigma_over_its_points_span():
    pts = np.zeros((1, 3, 2, 2))
    pts[0, :2, 1] = [100.0, 40.0]
    w = np.stack([np.full((2,), .5 / s ** 2) for s in (0.3, 40.0, 0.3)])[None]
    assert np.allclose(googlefit_worker.unsure(pts, w, 3), [.003, .4, np.inf])       # a face, none, all points in one place


def test_pictures_of_different_sizes_go_on_one_canvas():
    a, b = np.full((4, 6, 3), 7, np.uint8), np.full((8, 3, 3), 9, np.uint8)
    a[3, 5] = 1
    out, own = googlefit_worker.common_canvas([a, b])
    assert [p.shape for p in out] == [(8, 6, 3)] * 2 and own.tolist() == [[6, 4], [3, 8]]
    assert (out[0][:4, :6] == a).all() and (out[1][:8, :3] == b).all()       # every pixel where it was


@need_gnm
def test_a_picture_without_a_face_is_named(home, monkeypatch):
    mean = np.asarray(blockin.data()["m_m"], float)
    v = [{"image": p, "size": [64, 48]} for p in _pics(home)]
    calls = []
    fake = _fake(calls, np.r_[mean, np.zeros(83)])

    def worker(stage, job, outs, blind=(1,)):
        fake(stage, job, outs)
        if stage == "lm":
            z = dict(np.load(job["lm"]))
            z["unsure"][[i for i in blind if i < len(z["unsure"])]] = .31      # (its weights look like any other picture's)
            np.savez(job["lm"], **z)
    monkeypatch.setattr(googlefit, "_worker", worker)
    r = googlefit.landmarks([x["image"] for x in v])
    assert r[0] is not None and r[1] is None
    calls.clear()
    monkeypatch.setattr(googlefit, "_worker", lambda s, j, o: worker(s, j, o, blind=(1,) if len(j.get("images", [])) == 2 else ()))
    e = googlefit.start_identity(v, mean)
    assert e["miss_px"] == [1.0, None] and e["unread"] == ["p1.png"]
    assert [Path(f).name for s, j in calls if s == "lm" for f in j["images"]] == ["p0.png"]      # the fit's own pictures: without it
    assert [len(j["focals"]) for s, j in calls if s == "fit"] == [1]
    monkeypatch.setattr(googlefit, "_worker", lambda *a: worker(*a, blind=(0, 1)))
    Image.new("RGB", (64, 48), (1, 2, 3)).save(v[0]["image"])
    with pytest.raises(ValueError, match="no face in any"):
        googlefit.start_identity(v, mean)


@need_gnm
def test_an_unread_picture_in_the_middle_leaves_the_others_their_own_numbers(home, monkeypatch):
    mean = np.asarray(blockin.data()["m_m"], float)
    v = []
    for i, f in enumerate((50, 85, 135)):
        p = home / f"m{i}.png"
        Image.new("RGB", (64, 48), (40 * i, 9, 9)).save(p)
        v.append({"image": str(p), "size": [64, 48], "lens_mm": f})
    want = [humanfit_map.lens_prior(x)[0] for x in v]
    assert len(set(want)) == 3
    monkeypatch.setattr(googlefit, "landmarks", lambda images: [None if im.endswith("m1.png") else {} for im in images])
    got = {}

    def fit(images, focals):
        got.update(images=[Path(p).name for p in images], focals=list(focals))
        return {"identity": mean, "miss_px": [1.5, 2.5]}
    monkeypatch.setattr(googlefit, "fit", fit)
    e = googlefit.start_identity(v, mean)
    assert got["images"] == ["m0.png", "m2.png"] and np.allclose(got["focals"], [want[0], want[2]])
    assert e["miss_px"] == [1.5, None, 2.5] and e["unread"] == ["m1.png"]


@need_gnm
def test_a_google_start_is_recorded_and_stays_with_its_forks(home, monkeypatch):
    mean = np.asarray(blockin.data()["m_m"], float)
    monkeypatch.setattr(googlefit, "_worker", _fake([], np.r_[mean + 0.3, np.zeros(83)]))
    held = []

    def cams(base, views, rj=None, hold_lens=False):
        held.append(hold_lens)
        return [{} for _ in views]
    monkeypatch.setattr(blockin_models, "fit_cameras", cams)
    monkeypatch.setattr(blockin_models, "with_anchor_points", lambda v: v)
    monkeypatch.setattr(blockin_models, "_boxes", lambda base, rj: [[0, 0, 1, 1] for _ in rj["views"]])
    v = [{"image": p, "yaw": y} for p, y in zip(_pics(home), (0, 45))]
    e = blockin_models.start("gf_g", v, sex="male", start_from="google")
    b = blockin_models._refs("gf_g")["blockin"]
    assert b["start"] == "google" and b["root"] == "gf_g" and "cam_carried" not in b and e["start"]["google"]["miss_px"] == [1.0, 1.0]
    assert np.allclose(blockin.identity(store.load("gf_g")), googlefit.at_size(mean + 0.3, mean), atol=1e-4)
    blockin_models.fork("gf_g", "gf_f")
    assert blockin_models._refs("gf_f")["blockin"]["start"] == "google"
    blockin_models.start("gf_m", v, sex="male", start_from="mean")    # no trace of it
    assert "start" not in blockin_models._refs("gf_m")["blockin"] and np.allclose(blockin.identity(store.load("gf_m")), mean, atol=1e-4)
    assert held == [True, False]


@need_gnm
def test_a_start_and_a_solve_open_an_ear_that_crosses_itself(home, monkeypatch):
    from hifipushie import earfold
    crossed = googlefit.at_size(2.0 * np.random.default_rng(4).normal(size=170), blockin.data()["m_m"])
    assert earfold.crossing(crossed) > 0
    monkeypatch.setattr(googlefit, "_worker", _fake([], np.r_[crossed, np.zeros(83)]))
    monkeypatch.setattr(blockin_models, "fit_cameras", lambda base, views, rj=None, hold_lens=False: [{} for _ in views])
    monkeypatch.setattr(blockin_models, "with_anchor_points", lambda v: v)
    monkeypatch.setattr(blockin_models, "_boxes", lambda base, rj: [[0, 0, 1, 1] for _ in rj["views"]])
    e = blockin_models.start("gf_e", [{"image": _pics(home)[0], "yaw": 0}], sex="male", start_from="google")
    assert "EARS" in e["start"]["google"]["ears"] and earfold.crossing(blockin.identity(store.load("gf_e"))) == 0
    c0, got = blockin.identity(store.load("gf_e")), {}
    monkeypatch.setattr(blockin_steps, "cameras_fit", lambda *a: {"stale": False})
    monkeypatch.setattr(googlefit, "landmarks", lambda images: [None for _ in images])
    monkeypatch.setattr(face_ruler_compare, "compare", lambda src, **kw: {"dc": crossed - c0, "notes": ["n"], "views": []})

    def step(src, moves, _identity=None, **kw):
        got["c"] = _identity
        raise _Reached
    monkeypatch.setattr(blockin_steps, "step", step)
    with pytest.raises(_Reached):
        blockin_steps.solve_step("gf_e", chin={"size": True})
    assert earfold.crossing(got["c"]) == 0 and np.linalg.norm(got["c"] - crossed) < 0.3 * np.linalg.norm(crossed)


@need_gnm
def test_googles_fit_is_the_default_and_a_start_without_it_says_why(home, monkeypatch):
    mean = np.asarray(blockin.data()["m_m"], float)
    fake = _fake([], np.r_[mean + 0.3, np.zeros(83)])
    monkeypatch.setattr(googlefit, "_worker", fake)
    monkeypatch.setattr(blockin_models, "fit_cameras", lambda base, views, rj=None, hold_lens=False: [{} for _ in views])
    monkeypatch.setattr(blockin_models, "with_anchor_points", lambda v: v)
    monkeypatch.setattr(blockin_models, "_boxes", lambda base, rj: [[0, 0, 1, 1] for _ in rj["views"]])
    v = [{"image": _pics(home)[0], "yaw": 0}]

    def started(name, **kw):
        e = blockin_models.start(name, v, sex="male", **kw)["start"]
        google = blockin_models._refs(name)["blockin"].get("start") == "google"
        assert google == ("google" in e) == ("why_mean" not in e)
        assert google or np.allclose(blockin.identity(store.load(name)), mean, atol=1e-4)
        return e.get("why_mean")
    assert started("d_g") is None
    assert "attach" in started("d_b", attach="body")
    monkeypatch.setattr(googlefit, "missing", lambda: ["model"])
    assert "not installed" in started("d_i")
    monkeypatch.setattr(googlefit, "missing", lambda: [])

    def blind(stage, job, outs):
        fake(stage, job, outs)
        z = dict(np.load(job["lm"]))
        z["unsure"][:] = .31
        np.savez(job["lm"], **z)
    Image.new("RGB", (64, 48), (1, 2, 3)).save(v[0]["image"])
    monkeypatch.setattr(googlefit, "_worker", blind)
    assert "no face" in started("d_n")
    with pytest.raises(googlefit.NoFace):
        blockin_models.start("d_x", v, sex="male", start_from="google")

    def broken(*a):
        raise RuntimeError("out of memory")
    monkeypatch.setattr(googlefit, "_worker", broken)
    Image.new("RGB", (64, 48), (4, 5, 6)).save(v[0]["image"])
    with pytest.raises(RuntimeError, match="out of memory"):          # a fit that broke is not a fit that cannot run
        blockin_models.start("d_y", v, sex="male")
