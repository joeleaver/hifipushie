"""The FILL target of a person's pose correctives (correctives_fill.py) on synthetic limbs: a tube round a leg and an
arm with a hand. Light: numpy / scipy, seconds. uv run python -m pytest tests/test_correctives_fill.py"""
import numpy as np
from test_rig_bend import P, leg

from hifipushie import correctives as co
from hifipushie import correctives_fill as cf
from hifipushie import rig_bend, rig_model, rig_twist

KNEE = 0.055  # the tube's radius


def _bent(name="corr_LeftLeg_flex130"):
    bones, V, F, J, W = leg()
    J, W = rig_bend._arc_bend(bones, V, J, W)
    ks = co.keys(bones, person=True)
    k = next(x for x in ks if x["name"] == name)
    turns = rig_twist.drive_twist(bones, {k["joint"]: (k["axis"], k["deg"])})
    return bones, V, F, J, W, k, turns


def test_a_person_takes_the_fill_and_a_creature_keeps_its_own():
    bones = leg()[0]
    ours, theirs = co.keys(bones, person=True), co.keys(bones)
    assert [k["name"] for k in theirs] == ["corr_LeftLeg_flex90", "corr_LeftLeg_flex130"]
    assert [k["name"] for k in ours] == ["corr_LeftUpLeg_flex90"] + [k["name"] for k in theirs]  # (a hip as well)
    knee90, knee130 = ours[1:]  # at 90 deg a person's knee is the creature's own key (blind review), then the fill
    assert not knee90.get("fill") and knee130["prev"] == knee90["name"] and np.allclose(knee90["axis"], knee130["axis"])
    assert ours[0]["fill"] > 0 and knee130["fill"] > 0 and not any(k.get("fill") for k in theirs)
    half = co.weights_at(knee130, ours, 110.0)
    assert set(half) == {knee90["name"], knee130["name"]} and abs(sum(half.values()) - 1) < 1e-9
    assert np.allclose(ours[1]["axis"], theirs[0]["axis"])  # the same driver either way


def test_unbent_skin_is_left_where_it_is():
    _, V, F, *_ = leg()
    T, sel = cf.fill(V, F, V.copy(), np.tile(np.eye(3), (len(V), 1, 1)), np.linalg.norm(V - V.mean(0), axis=1), 0.2, 0.4)
    assert sel.any() and np.abs(T - V).max() < 1e-9


def test_a_bent_limb_keeps_its_girth_and_has_no_step():
    bones, V, F, J, W, k, turns = _bent()
    D = co.solve(bones, V, F, J, W, [k])[k["name"]]
    P0, P1 = (rig_model.pose(bones, X, J, W, turns) for X in (V, V + D))
    ring = np.arange(len(V)).reshape(-1, 24)
    knee = int(np.argmin(np.abs(V[ring].mean(1)[:, 2] - 0.48)))

    def width(X):  # across the hinge (x): the tube's own width, which a straw's kink would spread
        return np.ptp(X[ring[knee]][:, 0])
    assert abs(width(P1) / (2 * KNEE) - 1) < 0.15, width(P1)

    def step(X):  # the sharpest corner along the outer side (degrees between neighbouring edges)
        line = X[ring[:, 18]]  # y = -r: the front (a knee keeps a blunt corner there)
        e = np.diff(line, axis=0)
        e /= np.linalg.norm(e, axis=1, keepdims=True)
        return np.degrees(np.arccos(np.clip((e[1:] * e[:-1]).sum(1), -1, 1))).max()
    assert step(P1) < step(P0) and step(P1) < 30, (step(P0), step(P1))
    far = np.linalg.norm(V - bones[2]["head"], axis=1) > k["fill"]
    assert np.abs(D[far]).max() == 0


def test_the_two_segments_press_on_the_bisecting_plane():
    bones, V, F, J, W, k, turns = _bent("corr_LeftLeg_flex130")
    knee = bones[2]["head"]
    up, down = np.array([0, 0, -1.0]), bones[3]["head"] - knee
    down /= np.linalg.norm(down)
    posed = co._rot(k["axis"], k["deg"]) @ down
    X = rig_model.pose(bones, V + co.solve(bones, V, F, J, W, [k])[k["name"]], J, W, turns) - knee
    n, inner = up + posed, posed - up
    thigh = ((V - knee) @ (up + down) < 0) & (X @ inner > 0)
    shin = ((V - knee) @ (up + down) > 0) & (X @ inner > 0)
    assert thigh.any() and shin.any()
    assert (X[thigh] @ n).max() < 1e-9 and (X[shin] @ n).min() > -1e-9


def test_a_worn_layer_stays_over_the_skin():
    bones, V, F, J, W, k, turns = _bent()
    n = co.vertex_normals(V, F)
    n *= np.sign((n * (V - np.array([0.1, 0, 0])))[:, 0].sum())
    shell = V + 0.006 * n
    own = np.ones(len(V), bool)
    own[: len(V) // 3] = False  # (the skin's covered faces may be gone: the moves come from the whole skin)
    moves = cf.moves(bones, V, F, J, W, [k])
    skin = rig_model.pose(bones, V + co.solve(bones, V, F[own[F].all(1)], J, W, [k], skin=moves)[k["name"]], J, W, turns)
    whole = rig_model.pose(bones, V + co.solve(bones, V, F, J, W, [k])[k["name"]], J, W, turns)
    assert np.abs(skin - whole).max() < 2e-4  # with or without its covered faces
    worn = rig_model.pose(bones, shell + co.solve(bones, shell, F, J, W, [k], skin=moves)[k["name"]], J, W, turns)
    front = (V[:, 1] < -0.02) & (np.abs(V[:, 2] - 0.48) < 0.12)  # (the hollow of the knee folds: no layer order there)
    ns = co.vertex_normals(skin, F) * np.sign((co.vertex_normals(V, F) * n).sum())
    assert ((worn - skin) * ns).sum(1)[front].min() > 0.002


def test_a_scrap_of_skin_beside_the_joint_solves():
    bones, V, F, J, W, k, turns = _bent()
    scrap = np.array([[0.1, -0.06, 0.48], [0.11, -0.06, 0.48], [0.1, -0.06, 0.49]])
    V2, F2 = np.r_[V, scrap], np.r_[F, [[len(V), len(V) + 1, len(V) + 2]]]
    J2, W2 = np.r_[J, J[:1].repeat(3, 0)], np.r_[W, W[:1].repeat(3, 0)]
    D = co.solve(bones, V2, F2, J2, W2, [k])[k["name"]]
    assert np.isfinite(D).all() and np.abs(D[-3:]).max() < 0.02


def _arms():
    out = [{"name": P + "Spine2", "head": np.array([0, 0, 1.3]), "parent": -1}]
    for S, sg in (("Left", 1), ("Right", -1)):
        i = len(out)
        at = lambda *x: np.array([sg * x[0], x[1], x[2]], float)
        out += [{"name": P + S + "Arm", "head": at(.18, 0, 1.4), "parent": 0},
                {"name": P + S + "ForeArm", "head": at(.38, .01, 1.2), "parent": i},
                {"name": P + S + "Hand", "head": at(.55, -.01, 1.03), "parent": i + 1},
                {"name": P + S + "HandIndex1", "head": at(.62, -.04, .97), "parent": i + 2},
                {"name": P + S + "HandPinky1", "head": at(.60, .03, .95), "parent": i + 2}]
    return out


def test_the_two_sides_mirror_and_the_wrist_has_both_ways():
    ks = {k["name"]: k for k in co.keys(_arms(), person=True)}
    assert {f"corr_LeftArm_raise{d}" for d in (45, 90, 125)} <= set(ks)
    for n, k in ks.items():
        if k["side"] == "Left":  # a turn mirrored in x: (x, -y, -z)
            assert np.allclose(ks[n.replace("Left", "Right")]["axis"], k["axis"] * [1, -1, -1]), n
    f, e = ks["corr_LeftHand_flex60"], ks["corr_LeftHand_extend60"]
    assert np.allclose(f["axis"], -e["axis"])
    row = [ks[n] for n in ks if n.startswith("corr_LeftArm")]
    assert co.weights_at(row[0], row, 107.5) == {"corr_LeftArm_raise45": 0.0, "corr_LeftArm_raise90": 0.5,
                                                 "corr_LeftArm_raise125": 0.5}


def test_a_dead_straight_hinge_gets_no_key():
    bones = leg()[0]
    bones[3]["head"] = bones[2]["head"] + np.array([0, 0, -0.42])
    assert [k["name"] for k in co.keys(bones, person=True)] == ["corr_LeftUpLeg_flex90"]


def _knee_end(name):
    """(how far past the joint the outside of the bent knee reaches, how wide its end is, along the leg)."""
    bones, V, F, J, W, k, turns = _bent(name)
    knee = bones[2]["head"]
    down = bones[3]["head"] - knee
    out = np.array([0, 0, -1.0]) - co._rot(k["axis"], k["deg"]) @ (down / np.linalg.norm(down))
    out /= np.linalg.norm(out)
    X = rig_model.pose(bones, V + co.solve(bones, V, F, J, W, [k])[k["name"]], J, W, turns) - knee
    d = X @ out
    return d.max(), np.ptp(X[d > d.max() - 0.12 * KNEE] @ np.cross(k["axis"], out))


def test_the_outside_of_a_bent_knee_is_a_kneecap(monkeypatch):
    """Deep-bent, the knee's end is a broad flat face (the kneecap), not a point, and hasn't shrunk to get it. One sudden
    turn (an elbow's) reaches out past a hose's arc."""
    deep = _knee_end("corr_LeftLeg_flex130")
    monkeypatch.setattr(cf, "CAP", {})
    pointed = _knee_end("corr_LeftLeg_flex130")
    monkeypatch.setattr(cf, "corner", lambda V, M, *a: (M, None, None))
    hose = _knee_end("corr_LeftLeg_flex130")
    assert pointed[0] > hose[0] + 0.05 * KNEE, (pointed, hose)
    assert deep[1] > 1.25 * pointed[1] and deep[0] > 0.9 * hose[0], (deep, pointed, hose)


def test_a_knee_without_a_bend_helper_has_both_keys(monkeypatch):
    """rig.bend off: correctives' own 90 deg key can't be made, so the fill's stays (or 130 would drive from 0)."""
    monkeypatch.setattr(rig_bend, "arc_frames", lambda *a: [])
    ks = [k for k in co.keys(leg()[0], person=True) if k["motion"] == "Leg_flex"]
    assert [k["deg"] for k in ks] == [90, 130] and all(k["fill"] > 0 for k in ks) and ks[1]["prev"] == ks[0]["name"]


def test_a_worn_part_takes_the_kept_key_from_the_skin():
    """The 90 deg knee key isn't a fill, but a trouser leg still reads the skin's own move, or the two would part."""
    bones, V, F, J, W, *_ = _bent()
    ks = [k for k in co.keys(bones, person=True) if k["motion"] == "Leg_flex"]
    skin, own = cf.moves(bones, V, F, J, W, ks), co.solve(bones, V, F, J, W, ks)
    same = co.solve(bones, V, F, J, W, ks, skin=skin)
    still = {n: m if n == "at" else 0 * m for n, m in skin.items()}  # a skin that doesn't move: nor does what's worn
    assert all(np.abs(d).max() < 1e-9 for d in co.solve(bones, V, F, J, W, ks, skin=still).values())
    for k in ks:
        assert np.abs(own[k["name"]]).max() > 0.005 and np.allclose(same[k["name"]], own[k["name"]], atol=1e-4), k["name"]


def test_both_hips_share_the_middle_of_the_body():
    bones = [{"name": P + "LeftUpLeg", "head": np.array([.1, 0, .9]), "parent": -1},
             {"name": P + "RightUpLeg", "head": np.array([-.1, 0, .9]), "parent": -1}]
    V = np.c_[np.linspace(-.2, .2, 41), np.zeros((41, 2))]
    left, right = (cf.side_share(bones, P + s + "UpLeg", V) for s in ("Left", "Right"))
    assert np.allclose(left + right, 1) and left[-1] == 1 and left[0] == 0 and abs(left[20] - .5) < 1e-9
    assert (cf.side_share(bones[:1], P + "LeftUpLeg", V) == 1).all()  # no other side to share with


def test_a_move_stops_at_the_other_leg():
    """The left hip's target on a body with two legs: nothing of it past the middle (a leg raised alone)."""
    bones, V, F, *_ = leg()
    i = [b["name"] for b in bones].index(P + "LeftUpLeg")
    up = np.clip((V[:, 2] - bones[i]["head"][2]) / 0.12 + 1, 0, 1)  # the hips' skin over the top of the thigh
    J, W = np.tile([bones[i]["parent"], i], (len(V), 1)), np.c_[up, 1 - up]
    V = V - [0.06, 0, 0]  # the leg's inner side reaches past the body's middle
    bones = [dict(b, head=np.asarray(b["head"]) - [0.06, 0, 0]) for b in bones]
    hip = next(b for b in bones if b["name"] == P + "LeftUpLeg")
    bones.append({"name": P + "RightUpLeg", "head": hip["head"] * [-1, 1, 1], "parent": hip["parent"]})
    k = next(k for k in co.keys(bones, person=True) if k["name"] == "corr_LeftUpLeg_flex90")
    D = np.linalg.norm(co.solve(bones, V, F, J, W, [k])[k["name"]], axis=1)
    past = V[:, 0] <= -cf.MIDLINE + 1e-9
    assert D.max() > 0.005 and (V[:, 0] < 0).any()
    mid = np.abs(V[:, 0]) < 0.002
    one = [b for b in bones if b["name"] != P + "RightUpLeg"]
    alone = np.linalg.norm(co.solve(one, V, F, J, W, [k])[k["name"]], axis=1)
    assert np.all(D[past] == 0) and np.allclose(D[mid], alone[mid] * cf.side_share(bones, k["joint"], V)[mid], atol=1e-6)
    assert mid.any() and alone[mid].max() > 0.001


class _Ex:
    """What asset_export_rig._correctives reads of an export, for one leg."""

    def __init__(self, parts, origin, base):
        bones = parts["bones"]
        parts = {n: p for n, p in parts.items() if n != "bones"}
        self.spec = {"base": base} if base else {}
        self.rigged = {"bones": bones, "weights": {n: p[2:] for n, p in parts.items()}}
        self.skin_at = {n: p[0] for n, p in parts.items()}
        self.parts = {n: {"corner_vert": p[1].reshape(-1)} for n, p in parts.items()}
        self.report = {n: {} for n in parts}
        self.origin, self.defs, self.whole_skin, self.log, self.topo = origin, {}, {}, [], {}
        self.correctives, self.face_shapes, self.rest_w = True, None, None


PERSON = {"body": {"source": "human"}}  # (Tess and Garrett: humans.spec(source="human"))


def _export(monkeypatch, parts, origin, whole=None, skin=None):
    from hifipushie import asset_export_rig as er
    monkeypatch.setattr(er, "head_body_meshes", lambda *a: None)
    ex = _Ex(parts, origin, PERSON)
    ex.whole_skin.update(whole or {})
    ex.spec.update({"skin": skin} if skin else {})
    er._correctives(ex)
    return ex


def _tube(r, bones):
    """A tube of radius r down the short leg of test_rig_stub's rig, the hips' above the hip."""
    a, z = np.arange(24) * 2 * np.pi / 24, np.linspace(0.21, 0.02, 40)
    V = np.array([[0.1 + r * np.cos(t), r * np.sin(t), h] for h in z for t in a])
    q = [(i * 24 + j, i * 24 + (j + 1) % 24, (i + 1) * 24 + j, (i + 1) * 24 + (j + 1) % 24)
         for i in range(len(z) - 1) for j in range(24)]
    F = np.array([t for a, b, c, d in q for t in ((a, c, b), (b, c, d))])
    hip, knee = (np.clip((bones[i]["head"][2] - V[:, 2]) / 0.02 + 0.5, 0, 1) for i in (1, 2))
    J = np.tile([0, 1, 2, 0], (len(V), 1))
    return V, F, J, np.c_[1 - hip, hip - knee, knee, 0 * hip]


def test_a_wide_garment_takes_the_skins_keys(monkeypatch):
    """A garment wide enough to count as a stub limb (rig.ARC_GIRTH: rc2's coat, one thigh) must not fall back to the
    stub's target while the skin under it takes the fill."""
    from test_rig_stub import stub
    bones = stub()[0]
    skin, coat = _tube(0.012, bones), _tube(0.04, bones)
    for part, is_stub in ((skin, False), (coat, True)):
        girth = rig_bend.limb_girth(bones, part[0], *part[2:])
        assert any(f["stub"] for f in rig_bend.arc_frames(bones, girth)) == is_stub
    ex = _export(monkeypatch, {"bones": bones, "body": skin, "coat": coat}, {})
    assert {k["name"] for k in ex.corr_keys} == {k["name"] for k in co.keys(bones, person=True)}
    moves = cf.skin_moves(bones, [skin], ex.corr_keys)
    got = ex.parts["coat"]["shapes"]
    assert "corr_LeftUpLeg_flex90" in got
    for name, (D, *_) in got.items():
        k = next(k for k in ex.corr_keys if k["name"] == name)
        assert np.allclose(D, co.solve(bones, *coat, [k], skin=moves)[name]), name


def test_a_skin_split_over_atlases_is_solved_whole(monkeypatch):
    bones, V, F, J, W, k, turns = _bent()
    whole = _export(monkeypatch, {"bones": bones, "body": (V, F, J, W)}, {})
    z = V[F][:, :, 2].mean(1)
    parts, ids = {"bones": bones}, {}
    for i, m in enumerate((z < 0.45, (z >= 0.45) & (z < 0.6), z >= 0.6)):
        ids[f"body~{i}"], f = np.unique(F[m], return_inverse=True)
        v = ids[f"body~{i}"]
        parts[f"body~{i}"] = (V[v], f.reshape(-1, 3), J[v], W[v])
    v, f, j, w = parts["body~0"]  # (slabs need not have as many weight columns)
    parts["body~0"] = v, f, np.pad(j, ((0, 0), (0, 2))), np.pad(w, ((0, 0), (0, 2)))
    ex = _export(monkeypatch, parts, {n: "body" for n in ids})
    for n, v in ids.items():
        for name, (D, *_) in whole.parts["body"]["shapes"].items():
            got = ex.parts[n].get("shapes", {}).get(name)
            assert np.abs((got[0] if got else 0) - D[v]).max() < 1e-3, (n, name)


def test_the_covered_skin_is_solved_too(monkeypatch):
    """Faces dropped under a garment still count: the skin left bends as the whole skin does."""
    bones, V, F, J, W, k, turns = _bent()
    whole = _export(monkeypatch, {"bones": bones, "body": (V, F, J, W)}, {})
    seen = F[V[F][:, :, 2].mean(1) < 0.5]
    ex = _export(monkeypatch, {"bones": bones, "body": (V, seen, J, W)}, {}, {"body": F.reshape(-1)})
    at = np.unique(seen)
    for name, (D, *_) in whole.parts["body"]["shapes"].items():
        assert np.abs(ex.parts["body"]["shapes"][name][0][at] - D[at]).max() < 1e-3, name


def test_who_is_a_person(monkeypatch):
    """The bodies humans.py makes are people; a creature and the stylised template are not, and export as before."""
    from hifipushie import humans
    for source in ("human", "makehuman"):
        assert cf.is_person(humans.spec(age=30, sex=0.5, source=source)), source
    for spec in ({}, {"base": {}}, {"base": {"template": "male_stylized"}}, {"base": {"body": {"source": "template"}}}):
        assert not cf.is_person(spec), spec
    bones, V, F, J, W, k, turns = _bent()
    monkeypatch.setitem(PERSON, "body", {"source": "template"})
    ex = _export(monkeypatch, {"bones": bones, "body": (V, F, J, W)}, {})
    assert not any(k.get("fill") for k in ex.corr_keys)
    old = co.solve(bones, V, F, J, W, co.keys(bones, girth=rig_bend.limb_girth(bones, V, J, W)))
    for name, (D, *_) in ex.parts["body"]["shapes"].items():
        assert np.array_equal(D, old[name]), name


def test_the_skin_is_the_body_wherever_its_shading_goes(monkeypatch):
    """spec.skin.part names the part the skin SHADING goes on (often the tongue): the body still gets its moves. With no
    body in the export the log says so."""
    bones, V, F, J, W, k, turns = _bent()
    monkeypatch.setitem(PERSON, "body", {"source": "human"})
    plain = _export(monkeypatch, {"bones": bones, "body": (V, F, J, W)}, {})
    tongue = V[F[:4]].reshape(-1, 3) + [0, 0, 1.0]
    f = np.arange(len(tongue)).reshape(-1, 3)
    parts = {"bones": bones, "tongue": (tongue, f, J[F[:4]].reshape(len(tongue), -1), W[F[:4]].reshape(len(tongue), -1)),
             "body": (V, F, J, W)}
    ex = _export(monkeypatch, parts, {}, skin={"part": "tongue"})
    want = plain.parts["body"]["shapes"]
    assert want and set(ex.parts["body"]["shapes"]) == set(want) and "shapes" not in ex.parts["tongue"]
    assert all(np.array_equal(ex.parts["body"]["shapes"][n][0], want[n][0]) for n in want)
    assert not any("WARNING" in x for x in ex.log)
    assert any("WARNING" in x for x in _export(monkeypatch, {"bones": bones, "coat": (V, F, J, W)}, {}).log)
    monkeypatch.setitem(PERSON, "part", "hide")  # a base mesh that goes to a part of another name
    named = _export(monkeypatch, {"bones": bones, "hide": (V, F, J, W)}, {})
    assert set(named.parts["hide"]["shapes"]) == set(want) and not any("WARNING" in x for x in named.log)


def test_a_bent_knee_has_a_kneecap_face():
    """Deep-bent, the skin over the joint itself is turned half way over a kneecap's length, not all at one line; an
    elbow's isn't."""
    pivot, up, down, axis, r = np.zeros(3), np.array([0, 0, -1.0]), np.array([0, 0, -1.0]), np.array([1.0, 0, 0]), 0.05
    a, z = np.arange(24) * 2 * np.pi / 24, np.linspace(-0.12, 0.12, 97)
    V = np.array([[r * np.cos(t), r * np.sin(t), h] for h in z for t in a])
    M = np.tile(np.eye(3), (len(V), 1, 1))
    for cap, deg in ((cf.CAP["Leg"], 130.0), (0.0, 130.0)):
        T, stretch, along = cf.corner(V, M, pivot, up, down, axis, deg, 0.16, cap)
        front = V[:, 1] < -0.999 * r  # (a knee bent about +x: its front is -Y)
        front = front if stretch[front].max() > 0 else V[:, 1] > 0.999 * r
        turn = np.degrees(np.arccos(np.clip((np.trace(T[front], axis1=1, axis2=2) - 1) / 2, -1, 1)))
        half = np.ptp(V[front][:, 2][np.abs(turn - deg / 2) < 1]) if (np.abs(turn - deg / 2) < 1).any() else 0
        assert turn.min() < 1 and turn.max() > deg - 1
        assert (half > 0.6 * r) if cap else (half < 0.1 * r), (cap, deg, half)
    assert "ForeArm" not in cf.CAP
