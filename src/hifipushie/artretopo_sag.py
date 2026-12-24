"""Artist retopo: cage edges far longer than those round them, whose skin leaves the sculpt between its two ends (told by retopo_cage).

Only the cage's points and those the subdivision before the press adds are put on the sculpt; between them the skin is a smooth curve. On an edge much
longer than its neighbours that curve cuts a bulge or bridges a hollow, and nothing else looks wrong: the ends lie on the sculpt and
the faces are whole. Length alone says little (long quads down a straight back lie on it to 0.4 mm), so the sag is reckoned: the cage
subdivided `levels` times, put on the sculpt at the nearest place, moved out by what the last subdivision takes, and subdivided once more, as retopo_press
(after=1) does but for its relaxing. On two finished characters that came to within a few mm of the pressed mesh (correlation 0.95 over 686 edges).
Not looked at: edges with a pinned or a lid's vertex at an end (drawn off the sculpt on purpose), and a lid that is its own piece."""
from __future__ import annotations

import numpy as np

from .artretopo_extra import LIDS
from .artretopo_land import _shared, _wound
from .artretopo_lines import smoothed

LONGER = 1.5                # x the middle one of the edges round it
SAG = 0.005                 # x the sculpt's height: 5 mm on a character 1 m tall
TELL = 3                    # places named


def _edges(F):
    return np.unique(np.sort(np.stack([F, np.roll(F, -1, 1)], 2).reshape(-1, 2), axis=1), axis=0)


def _beside(E, F) -> list:
    """for each edge the others of its faces and at its ends"""
    n = int(E.max()) + 1; key = E[:, 0] * n + E[:, 1]; S = np.sort(np.stack([F, np.roll(F, -1, 1)], 2), axis=2); of = np.searchsorted(key, S[..., 0] * n + S[..., 1])
    out = [set() for _ in E]; at: dict = {}
    for q in of.tolist():
        for k in q:
            out[k].update(q)
    for k, e in enumerate(E.tolist()):
        for i in e:
            at.setdefault(i, []).append(k)
    return [sorted((s | set(at[a]) | set(at[b])) - {k}) for k, (s, (a, b)) in enumerate(zip(out, E.tolist()))]


def _finished(V, F, free, mesh, levels, near):
    """the skin as the press will deliver it round the vertices `near` (of the cage), its relaxing left out. V stays as it is (with levels=0 `smoothed` hands the same array back)"""
    P, G = smoothed(np.array(V), F, levels); w = _shared(free, F, levels); do = np.zeros(len(P), bool); do[near] = True
    for _ in range(2 + levels):
        do[np.unique(G[do[G].any(1)])] = True
    do = np.flatnonzero(do & (w > 1e-4)); P[do] += w[do, None] * (mesh.closest(P[do])[0] - P[do])
    X = P.copy(); X[do] += w[do, None] * (P - smoothed(P, G, 1)[0][:len(P)])[do]
    return smoothed(X, G, 1)[0]


def _along(ends, F, n, times):
    """the vertices along the cage's edges (m x 2), end to end, once a mesh of n vertices has been subdivided `times` times: each puts an edge's
    middle behind the vertices it had, in the edges' order"""
    row = np.asarray(ends)
    for _ in range(times):
        E = _edges(F); size = int(F.max()) + 1; key = E[:, 0] * size + E[:, 1]; a, b = row[:, :-1], row[:, 1:]; full = np.empty((len(row), 2 * row.shape[1] - 1), int)
        full[:, ::2] = row; full[:, 1::2] = n + np.searchsorted(key, np.minimum(a, b) * size + np.maximum(a, b)); row = full
        X, F = smoothed(np.zeros((n, 1)), F, 1); n = len(X)
    return row


def long_edges(V, F, pinned, groups, mesh, levels=1) -> list:
    """[{at, long, round (the middle length of the edges round it), sag (metres off the sculpt, + outside it)}], the worst first"""
    V, F = np.asarray(V, float), np.asarray(F); E = _edges(F)
    fixed = set(pinned) | {i for _, g in LIDS.values() for i in groups.get(g, ()) if not isinstance(groups[g], dict) or groups[g][i] > 0}
    free = np.ones(len(V)); free[sorted(fixed)] = 0; size = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1)
    usual = np.array([np.median(size[b]) for b in _beside(E, F)]); k = np.flatnonzero((size >= LONGER * usual) & (free[E] == 1).all(1))
    if not len(k):
        return []
    F = _wound(F); S = _finished(V, F, free, mesh, levels, np.unique(E[k])); row = _along(E[k], F, len(V), levels + 1); P = S[row]
    q, t = mesh.closest(P.reshape(-1, 3))[:2]; d = P.reshape(-1, 3) - q; out = 1 if mesh.signed_volume() >= 0 else -1
    off = (np.linalg.norm(d, axis=1) * np.where((d * mesh.face_normals[t]).sum(1) * out >= 0, 1, -1)).reshape(row.shape)
    worst = np.abs(off[:, 1:-1]).argmax(1) + 1; sag = off[np.arange(len(k)), worst]; ends = np.abs(off[:, [0, -1]]).max(1); lo, hi = mesh.bounds()
    told = np.flatnonzero((np.abs(sag) >= SAG * (hi[2] - lo[2])) & (np.abs(sag) >= 2 * ends))                # ends as far off: another fault than its length
    return [{"at": P[j, worst[j]], "long": size[k[j]], "round": usual[k[j]], "sag": sag[j]} for j in told[np.argsort(-np.abs(sag[told]))]]


def notes(V, F, pinned, groups, mesh, levels=1) -> list:
    """what to tell the artist, one line however many there are"""
    bad = long_edges(V, F, pinned, groups, mesh, levels); places = []
    for b in bad:                               # a row of them, or one and its mirror image, is one place
        if not any(np.linalg.norm(b["at"] * m - p["at"]) < 1.5 * p["long"] for p in places for m in ([1, 1, 1], [-1, 1, 1])):
            places.append(b)
    if not bad:
        return []
    one = "; ".join(f"{1e3 * p['long']:.0f} mm long at {p['at'].round(3).tolist()}, those round it about {1e3 * p['round']:.0f} mm: the skin between its ends "
                    f"{'stands' if p['sag'] > 0 else 'sinks'} about {1e3 * abs(p['sag']):.0f} mm {'off' if p['sag'] > 0 else 'into'} the sculpt" for p in places[:TELL])
    more = f"; and {len(places) - TELL} more places" if len(places) > TELL else ""
    return [f"long edges: {len(bad)} edge{'s' * (len(bad) > 1)} far longer than those round {'them' if len(bad) > 1 else 'it'}, in {len(places)} place{'s' * (len(places) > 1)} "
            f"(mirror images counted once), reckoned for retopo_press(levels={levels}), which is c.levels: "
            f"{one}{more}. Put another loop across the long edges there, or slide the loops at their ends closer together; where they cross a narrow cleft (a cloven hoof, two fused fingers): "
            "c.slot down its floor"]
