"""Artist retopo: what of the sculpt is not in the build, said while the artist can still act. Warnings, never refusals.

`pieces(body)`: the sculpt's loose shells other than the body (artretopo_body says which that is; horns, teeth, buttons: a fused sculpt keeps
them as shells of their own), as data: {where, centre, box, size_mm, triangles, share, pair, came, shells: a point on it, for the cut that takes exactly it}; crumbs are only counted.
retopo_start says which there are, retopo_primitives which of them it dropped (`dropped_text`), both when one may be the body itself (share).

`left_out(d, extrusion, reach)`: after the press, and in the report with what the bake really used: the places of the
sculpt that neither the mesh nor its normal map carries. A point of the sculpt is left out when it can be seen and either
- no bake ray can end on it ("missing"). blender_artretopo_bake casts each texel's ray from `extrusion` outside the mesh,
  inward along the mesh's smooth normal, for `reach` in all: it meets the sculpt from `extrusion` above the skin to
  `reach - extrusion` below it, nothing further. A thin part's second, shorter bake only replaces the first where it hit; or
- it is on a wall the mesh has not ("flat"): within reach, but steeper than STEEP to the skin and WALL high or more. The rays
  fall along such a wall and the map holds a sliver of it: a pit or a lump becomes a shaded patch on a smooth skin.
What stands out of the built skin is a "lump", what goes in under it a "pit", never one place; what lies further than BARE from anything built is
"bare": no cage covers that stretch.
It can be seen when enough of the sky over it is free of the rest of the sculpt (OPEN): that silences what lies behind an
eyeball, under a prop or between two parts that touch, with no list of such places.
Not looked at: what the artist cut away for a primitive or a part (gone from high_body.ply), and the mouth's inside (where the
nearest skin that faces alike is the cage's `mouth_inside`: a mouth is drawn deeper or shallower than sculpted on purpose, so TEETH fused into
the sculpt are not reported). Distances are to points STEP apart, good to about a tenth of a millimetre."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .artretopo_body import DOUBT, Body, surface, word
from .artretopo_mesh import Mesh, read_ply

# "Size" is the longest side of the sculpt's box: the height of a figure, the length of a crocodile.
SEEN = 0.01     # of the size: the smallest thing worth a line. A character filling a 1080-line screen shows it 11 pixels wide
ALIKE = 0.02    # of the size: how far a left and a right may differ and be a pair (what check_input lets a sculpt's mirror error be)
STEP = 0.003    # of the size: between sample points; three across the smallest thing worth a line
OPEN = 0.05     # of the sky (by the cosine, as light falls in): less is a pit over twice as deep as wide, (r / depth)^2 = 1/20, black in
                # any light: the colour baked at its mouth says as much as its walls would
STEEP = 0.5     # the cosine of 60 degrees: from there on the map gives a wall less than half the texels its surface would take
WALL = SEEN / 2 # of the size: how high such a wall must be. Seen from the side it shifts the picture by its height at most; a head
                # fills the screen at twice the whole figure's size, so this too is some ten pixels
SKY = 200       # directions looked along; a hundred over any point, so OPEN is some five of them
BARE = 0.1      # of the size: further than this from anything built a place is no lump on the skin: nothing was built there
LINES = 6       # places listed; the rest are counted
KEPT = 20       # places press.json holds


def or_words(f, *a, **k) -> dict:
    """f's answer, or {"failed": [what went wrong]}: a warning that breaks must be read, and must not take the step with it"""
    try:
        return f(*a, **k)
    except Exception as e:
        return {"failed": [f"{type(e).__name__}: {e}"]}


# ---- where a thing is, in words
def where(c, lo, hi, eyes=(), pair=False) -> str:
    """a point in an artist's words: side, height on the figure, and beside the eyes where it is near one"""
    c = np.asarray(c, float); H = hi[2] - lo[2]
    side = "left and right" if pair else "in the middle" if abs(c[0]) < ALIKE * H else "on its left (+x)" if c[0] > 0 else "on its right (-x)"
    out = f"{side}, at {100 * (c[2] - lo[2]) / H:.0f}% of the height"
    e = min(eyes, key=lambda e: np.linalg.norm(c - e["c"]), default=None)
    if e and np.linalg.norm(c - e["c"]) < 4 * e["R"]:       # still the same face, four balls away
        up = c[2] - e["c"][2]
        out += ", above the eyes" if up > e["R"] else ", below the eyes" if up < -e["R"] else ", level with the eyes"
    return out


def _pairs(things, H) -> list:
    """things {centre, box}, biggest first; a left and a right that mirror each other become one, `pair` set"""
    out, used = [], set()
    for i, a in enumerate(things):
        if i in used:
            continue
        flip = np.array([-1, 1, 1]); size = np.ptp(a["box"], axis=0); a["pair"] = False
        for j in range(i + 1, len(things)):
            b = things[j]
            if (j not in used and all(a.get(k) == b.get(k) for k in ("is", "kind", "came")) and abs(a["centre"][0]) > ALIKE * H / 2 and np.linalg.norm(a["centre"] * flip - b["centre"]) < ALIKE * H
                    and np.abs(size - np.ptp(b["box"], axis=0)).max() < ALIKE * H):
                used.add(j); left, right = (a, b) if a["centre"][0] > 0 else (b, a); a = {**left, "pair": True}
                if "mm" in left:
                    a["mm"] = max(left["mm"], right["mm"])
                if "shells" in left:
                    a.update({k: left[k] + right[k] for k in ("shells", "keep")}); a.update({k: max(left[k], right[k]) for k in ("share", "share_triangles", "taller")})
                break
        out.append(a)
    return out


def _told(a, lo, hi, eyes) -> dict:
    """a thing as plain data, with its place in words; to a thousandth of the size or finer (a sculpt may be 1 cm high)"""
    fine = max(0, -round(np.log10((hi - lo).max()))); size = (1000 * np.ptp(a["box"], axis=0)).round(fine)
    return {"where": where(a["centre"], lo, hi, eyes, a["pair"]), **a, "centre": a["centre"].round(3 + fine).tolist(), "box": a["box"].round(3 + fine).tolist(),
            "size_mm": (size if fine else size.astype(int)).tolist()}


# ---- loose pieces
def pieces(body: Body, left=None, eyes=()) -> dict:
    """{pieces: [...], crumbs: how many too small to see, crumb: the one of them with most triangles, body: how it was chosen, question: Body.question,
    named: by the artist}: every piece but the body, of the sculpt or of what cuts left of it (left: Body.kept's answer); where there is a question,
    but the one with most surface. share: its surface, share_triangles: its triangles, of the kept piece's; taller: than that; may_be: the body, by these. A piece that was the body's in the sculpt is
    a scrap of the cut; any other gets `shells`, a point naming its shell for a cut {type: shell, at} (a pair: the left one's and the right one's; None: no point does);
    keep: a point on a scrap, for body= (a pair: likewise two)"""
    question = "" if left else body.question; body = body if left else body.presumed()
    m, lab, big, whole = left or (body.m, body.shells, body.shell, body.shells)
    lo, hi = m.bounds(); H = (hi - lo).max(); order = np.argsort(lab, kind="stable"); T = m.tri; found = []; crumbs = 0; crumb = None; area = surface(m, lab)
    count = np.bincount(lab); tall = np.ptp(T[lab == big][..., 2])
    ids, at = np.unique(lab[order], return_index=True)
    for k, f in zip(ids, np.split(order, at[1:])):
        if k == big:
            continue
        P = T[f].reshape(-1, 3); box = np.array([P.min(0), P.max(0)])
        cut = whole[f[0]] == body.shell; fine = float(len(f) / count[big])
        if np.linalg.norm(box[1] - box[0]) < SEEN * H and fine < DOUBT:
            crumbs += 1
            if crumb is None or len(f) > crumb["triangles"]:
                crumb = {"triangles": len(f), "mm": float(f"{1000 * np.linalg.norm(box[1] - box[0]):.2g}"), "k": k}
            continue
        found.append({"centre": box.mean(0), "box": box, "triangles": len(f), "share": round(float(area[k] / area[big]), 3), "share_triangles": round(fine, 3),
                      "taller": bool(box[1][2] - box[0][2] > 1.001 * tall), "came": "cut off the body by your cut shapes" if cut
                      else "a separate shell in the sculpt", "shells": [] if cut else [body.point(int(whole[f[0]]))], "keep": [body.scrap(m, lab, k)] if cut else []})
    if crumb:
        k = crumb.pop("k"); crumb["at"] = body.scrap(m, lab, k) if left and whole[lab == k][0] == body.shell else body.point(int(whole[lab == k][0]))
    found.sort(key=lambda a: -np.linalg.norm(np.ptp(a["box"], axis=0)))
    told = [_told(a, lo, hi, eyes) for a in _pairs(found, H)]
    for p in told:
        p["may_be"] = max(p["share"], p["share_triangles"]) >= DOUBT or p["taller"]
    return {"pieces": sorted(told, key=lambda p: not p["may_be"]), "crumbs": crumbs, "crumb": crumb, "body": body.why(), "question": question, "named": body.at is not None}


def _doubt(r, p) -> str:
    """what to say of a piece that may be the body; empty when the choice is plain, or the artist's own, or asked for already"""
    if not p["may_be"] or (p["shells"] and (r["named"] or r["question"])):
        return ""
    much = " and ".join([f"has {100 * p[k]:.0f}% of the {w}" for k, w in (("share", "surface"), ("share_triangles", "triangles")) if p[k] >= DOUBT]
                        + ["stands taller"] * p["taller"]) + (" than" if p["taller"] else " of") + " the piece kept as the body"
    this, at = "one of these" if p["pair"] else "this one", p["shells"] or p["keep"]        # of a pair either may be it: a point for each
    is_ = lambda which: f"{which.format('the left one')}: {word(at[0])}; {which.format('the right one')}: {word(at[1])}" if p["pair"] else f"{which.format('this one')}: {word(at[0])}"
    return (f"NOT OBVIOUS which is the body: {this} {much}. {is_('If {} is')}" if p["shells"] else
            f"NOT a scrap: {this} {much}. Your cuts split the body: shrink them, or it is lost. {is_('If {} is the character')}")


def _crumbs(r) -> str:
    c = r["crumb"]; return f"{r['crumbs']} crumbs too small to see (most triangles in one: {c['triangles']}, {c['mm']:g} mm across{', at ' + str(c['at']) if c['at'] else ''})"


def _line(p) -> str:
    return (f"{'a pair' if p['pair'] else 'one'}, {p['where']}: {' x '.join(map(str, p['size_mm']))} mm{' each' if p['pair'] else ''} (x, y, z), centre "
            f"{[p['centre'][0] if not p['pair'] else '+-' + str(abs(p['centre'][0])), *p['centre'][1:]]}".replace("'", ""))


def pieces_text(r: dict) -> str:
    """for the input check: what else than the body there is"""
    if r.get("failed"):
        return f"what there is besides the body could not be listed ({'; '.join(r['failed'])})"
    L = [_line(p) + (f" ({_doubt(r, p)}, in retopo_primitives)" if _doubt(r, p) else "") for p in r["pieces"][:LINES]]
    if len(r["pieces"]) > LINES:
        L.append(f"{len(r['pieces']) - LINES} smaller ones")
    if r["crumbs"]:
        L.append(_crumbs(r))
    return (f"NOT SETTLED {r['question']}. Besides the one with most surface" if r["question"] else f"{r['body']}. Besides it") + f": {'; '.join(L)}"


def dropped_text(r: dict) -> str:
    """for retopo_primitives: what is no longer in the body, and what to do about it; empty when nothing was dropped"""
    if r.get("failed"):
        return ("DROPPED pieces could not be listed (" + "; ".join(r["failed"]) + "): only the body is kept; "
                "look at high beside body for a horn or a tooth that is gone\n")
    if not r["pieces"]:
        return f"dropped: {_crumbs(r)}, nothing else. {r['body']}\n" if r["crumbs"] else ""
    L = [f"DROPPED from the sculpt (only the body is kept; these will be in NOTHING you build unless you act). {r['body']}; "
         "if that is not the character (a floor, a backdrop, a cloak), body= a point on the piece that is:"]
    told = []
    for p in r["pieces"][:LINES]:
        L.append(f"- {_line(p)}; {p['came']}")
        if _doubt(r, p):
            L.append("  " + _doubt(r, p))
        if not p["shells"]:
            if not _doubt(r, p):
                L.append("  a scrap: grow the cut over it, or shrink the cut if it is skin you want")
            continue
        named = [q for q in p["shells"] if q]
        if len(named) < len(p["shells"]):
            L.append(f"  no point names {'it' if not p['pair'] else 'the left one' if p['shells'][1] else 'the right one' if named else 'either'} alone, for another piece lies on all of its "
                     "skin: keep it with a sphere or a cylinder as the part's cut")
        if not named:
            continue
        if all(q in told for q in named):
            L.append("  more of a shell named above: its cut takes this too"); continue
        told += named; cuts = [{"type": "shell", "at": q} for q in named]
        L.append(f"  keep it: parts=[{{\"name\": ..., \"bone\": \"Head\", \"cut\": {json.dumps(cuts)}}}] (then its own cage; all of the piece, nothing of the body)")
    rest = r["pieces"][LINES:]; at = [q for q in map(list, dict.fromkeys(tuple(q) for p in rest for q in p["shells"] if q)) if q not in told]
    if rest:
        L.append(f"- and {len(rest)} smaller ones" + (f"; each shell of them by a point on it, for the same cut: {', '.join(map(str, at[:KEPT]))}" if at else "")
                 + (f" and {len(at) - KEPT} more" if len(at) > KEPT else "") + ("; scraps of the cut among them" if any(not p["shells"] for p in rest) else ""))
    if r["crumbs"]:
        L.append(f"- and {_crumbs(r)}")
    return "\n".join(L + ["Or rebuild one as a primitive (items), or leave it out knowingly and say so in your decisions."]) + "\n"


# ---- what the build does not carry
def samples(m: Mesh, step, normals=None):
    """points no more than `step` apart all over m, and the normal at each: its triangle's, or `normals` (per vertex) blended"""
    T = m.tri; edge = np.linalg.norm(T - np.roll(T, 1, axis=1), axis=2).max(1); n = np.maximum(np.ceil(edge / step), 1).astype(int); P, N = [], []
    fn = m.face_normals if normals is None else None
    for k in np.unique(n):
        f = np.nonzero(n == k)[0]
        i, j = (a.ravel() for a in np.meshgrid(np.arange(k), np.arange(k), indexing="ij"))
        up, down = i + j < k, i + j < k - 1
        w = np.concatenate([np.c_[i[up] + 1 / 3, j[up] + 1 / 3], np.c_[i[down] + 2 / 3, j[down] + 2 / 3]]) / k
        w = np.c_[1 - w.sum(1), w]
        P.append(np.einsum("ab,fbc->fac", w, T[f]).reshape(-1, 3))
        N.append(np.repeat(fn[f], len(w), 0) if fn is not None else np.einsum("ab,fbc->fac", w, normals[m.F[f]]).reshape(-1, 3))
    P, N = np.concatenate(P), np.concatenate(N)
    keep = np.unique((P / (step / 2)).astype(np.int64) @ [1, 1 << 20, 1 << 40], return_index=True)[1]      # a fine sculpt has far more than asked
    return P[keep], N[keep] / np.maximum(np.linalg.norm(N[keep], axis=1), 1e-12)[:, None]


def smooth_normals(m: Mesh):
    t = m.tri; n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]); out = np.zeros_like(m.V)
    for k in range(3):
        for a in range(3):
            out[:, a] += np.bincount(m.F[:, k], n[:, a], len(m.V))
    return out / np.maximum(np.linalg.norm(out, axis=1), 1e-12)[:, None]


def _along(Q, d):
    """how far each point lies along d. Written out: a threaded matrix product this small waits longer for its threads than it works"""
    return Q[:, 0] * d[0] + Q[:, 1] * d[1] + Q[:, 2] * d[2]


def open_sky(P, N, block, step):
    """for each point (normal N) how much of the sky over it the points `block` leave free, 0..1, by the cosine: a depth picture
    of `block` along each of SKY directions spread evenly over the sphere"""
    k = np.arange(SKY) + 0.5; z = 1 - 2 * k / SKY; a = np.pi * (1 + 5 ** 0.5) * k; r = np.sqrt(1 - z * z); px = 1.5 * step      # no holes between samples
    free, all_ = np.zeros(len(P)), np.zeros(len(P))
    for d in np.c_[r * np.cos(a), r * np.sin(a), z]:
        cos = _along(N, d); on = cos > 0.2                           # nearer the horizon a surface hides itself, and light hardly counts
        if not on.any():
            continue
        u = np.cross(d, [1, 0, 0] if abs(d[0]) < 0.6 else [0, 1, 0]); u /= np.linalg.norm(u); v = np.cross(d, u)
        b = np.array([_along(block, u), _along(block, v)]); lo = b.min(1)[:, None]
        G = ((b - lo) / px).astype(np.int64); q = ((np.array([_along(P[on], u), _along(P[on], v)]) - lo) / px).astype(np.int64)
        w, h = G.max(1) + 1; top = np.full(w * h, -np.inf)
        np.maximum.at(top, G[0] + w * G[1], _along(block, d)); q = np.clip(q, 0, [[w - 1], [h - 1]])
        slope = np.sqrt(1 - cos[on] ** 2) / cos[on]             # how far its own skin rises within a pixel
        clear = top[q[0] + w * q[1]] < _along(P[on], d) + px * (1 + 1.5 * slope)
        free[on] += cos[on] * clear; all_[on] += cos[on]
    return free / np.maximum(all_, 1e-12)


def _joined(P, gap):
    """the points linked by steps under `gap`, as index arrays. One point stands for each cell a third of the gap wide (so a step may be
    a third off): a cage that misses half the sculpt leaves a million points, and all their pairs would take minutes"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    _, one, cell = np.unique(np.floor(P * 3 / gap).astype(np.int64) @ [1, 1 << 20, 1 << 40], return_index=True, return_inverse=True)
    e = cKDTree(P[one]).query_pairs(gap, output_type="ndarray")
    lab = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(len(one), len(one))), directed=False)[1][cell.ravel()]
    order = np.argsort(lab, kind="stable"); return np.split(order, np.nonzero(np.diff(lab[order]))[0] + 1)


def walls(P, height, H):
    """which of these steep points are on a wall worth a line, and how high it is (height: each point's, over the skin)"""
    tall = np.zeros(len(P))
    for on in _joined(P, 1.5 * STEP * H):
        if len(on) > 5:                                        # fewer are not a wall three samples high and wide
            tall[on] = np.ptp(np.percentile(height[on], [3, 97]))     # not its few strays
    return np.where(tall >= WALL * H, tall, 0.0)


def _inside(P, built, cell):
    """how far round each point what is built closes (the winding number: 1 inside it, 0 outside, a cage's open end counted for what it
    closes). Each cell's triangles stand as one, so P must lie further than a cell or so from the skin"""
    T = np.concatenate([m.tri for m, *_ in built]); n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]) / 2; area = np.linalg.norm(n, axis=1)
    at = np.unique(np.floor(T.mean(1) / cell).astype(np.int64) @ [1, 1 << 20, 1 << 40], return_inverse=True)[1].ravel()
    add = lambda w: np.bincount(at, w); n = np.array([add(n[:, k]) for k in range(3)]).T; c = np.array([add(area * T.mean(1)[:, k]) for k in range(3)]).T / np.maximum(add(area), 1e-30)[:, None]
    out = np.empty(len(P))
    for k in range(0, len(P), 256):
        r = c[None] - P[k:k + 256, None]; out[k:k + 256] = (np.einsum("abc,bc->ab", r, n) / np.maximum(np.einsum("abc,abc->ab", r, r), 1e-30) ** 1.5).sum(1)
    return out / (4 * np.pi)


def _outside(P, up, dist, built, H):
    """which of these points lie outside what is built. up: outside by the normal of the nearest skin, which holds near it; further off
    the nearest skin may be an edge (the neck a first cage ends at, the corner of a pit) whose normal says nothing"""
    cell = SEEN * H; f = np.nonzero(dist > 1.5 * cell)[0]; up = up.copy()
    if len(f):
        _, one, of = np.unique((np.floor(P[f] / cell).astype(np.int64) @ [1, 1 << 20, 1 << 40]) * 2 + up[f], return_index=True, return_inverse=True)
        up[f] = (_inside(P[f][one], built, cell) < 0.5)[of.ravel()]
    return up


def places(P, N, off, tall, H) -> list:
    """points grouped into places (nearer than SEEN of each other: one), those worth a line, biggest first. off: how far from
    everything built where no ray reaches (+ outside), else 0; tall: how high the wall it is on. What stands out and what goes in
    are never one place: a slot drawn too wide and too shallow is a lump at its sides and a pit at its floor, each with its measure"""
    from scipy.spatial import cKDTree
    groups = []
    for on in _joined(P, SEEN * H):
        out, in_, flat = on[off[on] > 0], on[off[on] < 0], on[off[on] == 0]
        if not (len(out) and len(in_)):
            groups.append(on); continue
        near = cKDTree(P[out]).query(P[flat])[0] < cKDTree(P[in_]).query(P[flat])[0]      # a wall goes with what it leads to
        for part in (np.r_[out, flat[near]], np.r_[in_, flat[~near]]):
            groups += [part[g] for g in _joined(P[part], SEEN * H)]
    found = []
    for on in groups:
        Q = P[on]; box = np.array([Q.min(0), Q.max(0)]); far = off[on][off[on] != 0]
        if np.linalg.norm(box[1] - box[0]) < SEEN * H:
            continue
        lump = far[0] > 0 if len(far) else np.einsum("ij,ij->i", Q - Q.mean(0), N[on]).mean() > 0      # a lump's walls face away from its middle
        most = float(np.abs(far).max() if len(far) else tall[on].max())
        found.append({"centre": box.mean(0), "box": box, "kind": "missing" if len(far) else "flat", "mm": round(1000 * most),
                      "is": "pit" if not lump else "bare" if len(far) and most > BARE * H else "lump"})
    return sorted(found, key=lambda a: -np.linalg.norm(np.ptp(a["box"], axis=0)))


def missing(full: Mesh, sources, built, eyes=(), hole=None) -> list:
    """the rule itself (module docstring). full: the whole sculpt; sources: the meshes of it to be carried; built: [(mesh, how far
    out, how far in its bake reaches)]; hole: per vertex of built[0], 1 inside the mouth"""
    from scipy.spatial import cKDTree
    lo, hi = full.bounds(); H = (hi - lo).max(); step = STEP * H; P, N = (np.concatenate(a) for a in zip(*(samples(s, step) for s in sources)))
    skins = [samples(m, step, smooth_normals(m)) for m, *_ in built]; far = max(max(b[1:]) for b in built)
    lost = np.ones(len(P), bool); near = np.full(len(P), np.inf); high = np.zeros(len(P)); cos = np.ones(len(P))
    for (Q, Qn), (_, out_, in_) in zip(skins, built):
        dist, i = cKDTree(Q).query(P, distance_upper_bound=far, workers=4); f = np.nonzero(i < len(Q))[0]; dist, i = dist[f], i[f]
        up = np.einsum("ij,ij->i", P[f] - Q[i], Qn[i]) > 0; lost[f[dist <= np.where(up, out_, in_)]] = False
        g = dist < near[f]; f, dist, i, up = f[g], dist[g], i[g], up[g]
        near[f] = dist; high[f] = np.where(up, dist, -dist); cos[f] = np.einsum("ij,ij->i", N[f], Qn[i])
    on = np.nonzero(lost | (cos < STEEP))[0]
    if hole is not None and len(on):
        on = on[_not_mouth(P[on], N[on], built, skins, hole)]
    if len(on):
        on = on[open_sky(P[on], N[on], samples(full, step)[0], step) >= OPEN]
    tall = np.zeros(len(P)); w = on[~lost[on]]
    if len(w):
        tall[w] = walls(P[w], high[w], H)
    on = on[lost[on] | (tall[on] > 0)]
    if not len(on):
        return []
    Q, Qn = (np.concatenate(a) for a in zip(*skins)); dist, i = cKDTree(Q).query(P[on])
    off = np.zeros(len(on)); f = lost[on]; up = np.einsum("ij,ij->i", P[on][f] - Q[i][f], Qn[i][f]) > 0
    off[f] = np.where(_outside(P[on][f], up, dist[f], built, H), dist[f], -dist[f])
    return [_told(a, lo, hi, eyes) for a in _pairs(places(P[on], N[on], off, tall[on], H), H)]


def _not_mouth(P, N, built, skins, hole):
    """which points do not belong to the mouth's inside: the skin nearest AND facing alike is another (the cheek's outside may be
    nearer to a deep mouth's wall than the mouth drawn is)"""
    from scipy.spatial import cKDTree
    alike = 0.1 * np.ptp(P0 := skins[0][0], axis=0).max()       # a skin facing the other way counts as a fifth of the size further off
    who, i = np.repeat(np.arange(len(skins)), [len(Q) for Q, _ in skins]), cKDTree(np.concatenate([np.c_[Q, alike * n] for Q, n in skins])).query(np.c_[P, alike * N])[1]
    m = built[0][0]; inside = np.asarray(hole)[cKDTree(m.V).query(P0[np.minimum(i, len(P0) - 1)])[1]] > 0.5
    return ~((who[i] == 0) & inside)


# ---- on a character's folder
def _ball(e, n=24) -> Mesh:
    a, b = np.linspace(0, np.pi, n), np.linspace(0, 2 * np.pi, 2 * n + 1)
    V = np.stack([np.outer(np.sin(a), np.cos(b)), np.outer(np.sin(a), np.sin(b)), np.outer(np.cos(a), np.ones(len(b)))], -1).reshape(-1, 3)
    q = np.add.outer(np.arange(n - 1) * len(b), np.arange(2 * n)).ravel(); w = len(b)
    return Mesh(np.asarray(e["c"]) + e["R"] * (V.round(12) + 0.0), np.concatenate([np.c_[q, q + w, q + w + 1], np.c_[q, q + w + 1, q + 1]]))


def _rod(it, n=32) -> Mesh:
    """a cylinder prop: its side and two lids"""
    k = "xyz".index(it["axis"]); a = np.linspace(0, 2 * np.pi, n + 1)[:-1]; ring = np.roll(np.c_[np.zeros(n), it["R"] * np.cos(a), it["R"] * np.sin(a)], k, 1)
    up = np.eye(3)[k] * it["length"] / 2; c = np.asarray(it["c"], float); i = np.arange(n); j = (i + 1) % n
    # the lids have their own corners: blended round the edge their normals would lean
    V = np.concatenate([c - up + ring, c + up + ring, c - up + ring, c + up + ring, [c - up, c + up]])
    return Mesh(V, np.concatenate([np.c_[i, j, j + n], np.c_[i, j + n, i + n], np.c_[j + 2 * n, i + 2 * n, 0 * i + 4 * n], np.c_[i + 3 * n, j + 3 * n, 0 * i + 4 * n + 1]]), weld=False)


def left_out(d: Path, parts=(), extrusion=0.012, reach=0.03) -> dict:
    """{places, uncaged, reach_mm, failed: what could not be looked at, in words} for the pressed body in d (a sculpt's folder) with its primitives and those of its parts
    that are pressed (parts: their names; the caller knows which are of today's cages)"""
    full, low = Mesh.load(d / "high.ply"), Mesh.load(d / "low.ply"); P = json.loads((d / "props.json").read_text()) if (d / "props.json").exists() else {}
    G = json.loads((d / "low_groups.json").read_text()) if (d / "low_groups.json").exists() else {}; hole = None
    if G.get("mouth_inside"):                                  # one weight per vertex as written; loading welds and sorts them
        from scipy.spatial import cKDTree
        hole = np.asarray(G["mouth_inside"], float)[cKDTree(read_ply(d / "low.ply")[0]).query(low.V)[1]]
    built = [(low, extrusion, reach - extrusion)]; eyes = P.get("eyes", [])
    built += [(_ball(e), 0.015, 0.03) for e in eyes] + [(_rod(i) if i["type"] == "cylinder" else _ball(i), 0.015, 0.03) for i in P.get("props", [])]
    sources, uncaged, failed, unread = [full], [], [], False                              # the bake's own numbers for a primitive: 15 mm out, 45 in all
    if P:
        body = Mesh.load(d / "high_body.ply"); sources = [body]; kept = [body]
        for c in P.get("cut_parts", []):
            try:
                piece = Mesh.load(d / c["file"])
            except Exception as e:
                failed.append(f"part {c['name']}: its file {c['file']} can't be read ({type(e).__name__}: {e}); nor are dropped loose pieces looked for"); unread = True; continue
            if not len(piece.F):
                failed.append(f"part {c['name']}: its cut kept nothing of the sculpt, so it is in nothing you build. Cut it again"); continue
            kept.append(piece)
            if c["name"] not in parts:
                uncaged.append(c["name"]); continue
            try:
                e = c.get("extrusion", 0.006); built.append((Mesh.load(d / f"part_{c['name']}_low.ply"), e, c.get("reach", 0.02) - e)); sources.append(piece)
            except Exception as e:
                failed.append(f"part {c['name']}: its pressed mesh can't be read ({type(e).__name__}: {e}); press it again")
        from .artretopo_run import cut_mask
        gone = ~np.isin(_key(full.V), np.concatenate([_key(k.V) for k in kept]))[full.F].any(1)     # neither kept nor in a cut: dropped
        gone &= ~cut_mask(Body(full), P.get("cut", []), recorded=True)
        if gone.any() and not unread:
            sources.append(full.submesh(gone))
    return {"places": missing(full, sources, built, eyes, hole), "uncaged": uncaged, "failed": failed,
            "reach_mm": [round(1000 * extrusion), round(1000 * (reach - extrusion))]}


def _key(V):
    return np.ascontiguousarray(np.asarray(V, "<f4") + 0.0).view("V12").ravel()


def left_out_text(r: dict, assumed: bool = False, file: str = "press.json") -> str:
    """empty when the build carries the sculpt. file: where the press kept the places. assumed: the bake did not say how far it reached, so the measure is the default's"""
    L = [f"LEFT OUT NOT FULLY CHECKED: {f}" for f in r.get("failed", [])]
    if L:
        L.append("Compare high with low by eye (retopo_look) for what the mesh lacks there.")
    guess = "; ASSUMED, this bake is older and does not say" if assumed else ""
    if assumed and not r["places"] and not L:
        L.append("left out: nothing, if the bake reached 12 mm out of the skin and 18 mm in (assumed: this bake is older and does not say)")
    if r["places"]:
        L.append(f"LEFT OUT: the sculpt shows these, the mesh does not (the bake reaches {r['reach_mm'][0]} mm out of the skin, {r['reach_mm'][1]} mm in{guess}). Draw each, or leave it knowingly:")
        for p in r["places"][:LINES]:
            if p["is"] == "bare":
                L.append(f"- no mesh there: {_line(p)}; nothing is built on this stretch, up to {p['mm']} mm from anything that is")
                continue
            L.append(f"- {p['is']}: {_line(p)}; " + (f"up to {p['mm']} mm from anything built, the map can't reach it" if p["kind"] == "missing"
                                                     else f"its walls, {p['mm']} mm, are not in the mesh: the map only shades them"))
        rest = len(r["places"]) + r.get("more", 0) - LINES
        if rest > 0:
            L.append(f"- and {rest} smaller ones ({file}, `left_out`, has the biggest {KEPT} of all)")
    if r.get("uncaged"):
        L.append(f"cut out as parts, no cage pressed yet, so in nothing built so far: {', '.join(r['uncaged'])}")
    return "\n".join(L) + ("\n" if L else "")
