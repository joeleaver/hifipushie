"""Artist retopo, inside Blender: the skin that follows a tail, the ears and the lids (artretopo_extra.py has the bones, the
shares and the reasons; blender_artretopo_weights.run calls these two).

set_aside: right after bone heat. What heat gave these bones is noted and taken off them, so the passes for the jaw, the head
and the neck see a skin without them.
lay: after those passes. Each tail or ear takes the share of the skin its cage group draws (`tail` / `ear`), spread along its
bones by place; each lid takes its cage group's."""
import numpy as np

import artretopo_extra as EXTRA
import blender_artretopo_skin as SKIN
from artretopo_skeleton import hanging


def _table(body, names):
    for n in names:
        if n not in body.vertex_groups:
            body.vertex_groups.new(name=n)
    return [g.name for g in body.vertex_groups], SKIN.table(body)


def set_aside(body, JT, PFX) -> None:
    """the chains' groups are left empty"""
    for bones, _, _, home, _ in EXTRA.chains(JT):
        names, W = _table(body, [PFX + b for b in bones] + [PFX + home]); cols = [names.index(PFX + b) for b in bones]
        t = W[:, cols].sum(1)
        W[:, cols] = 0; W[(t > 0) & (W.sum(1) < 1e-6), names.index(PFX + home)] = 1; SKIN.write(body, names, W)


def lay(body, JT, G, look, PFX) -> dict:
    """the shares written; how many vertices follow each bone's chain. G: low_groups.json; look: each vertex's place in it"""
    P = np.array([(body.matrix_world @ v.co)[:] for v in body.data.vertices]); said = {}
    drawn = lambda g, sg: None if g not in G else np.asarray(G[g], float)[look] * (P[:, 0] * sg >= 0 if sg else 1)
    todo = []
    for bones, group, sg, home, line in EXTRA.chains(JT):
        t = drawn(group, sg)
        if t is not None:                                # none: a piece of its own rides these bones
            todo.append((bones, t[:, None] * EXTRA.along(P, line), home))
    if "turn" in (JT.get("lids") or {}):
        for k in JT["lids"]["turn"]:
            stem, group = EXTRA.LIDS[k]
            todo += [([s + stem], t[:, None], "Head") for s, sg in EXTRA.SIDES for t in [drawn(group, sg)] if t is not None]
    for bones, share, home in todo:
        names, W = _table(body, [PFX + b for b in bones] + [PFX + home]); at = names.index
        if "skeleton" in JT:
            legs = hanging(JT["skeleton"], home); leave = [at(n) for n in names if n in legs]
        else:
            leave = [at(n) for n in names if home == "Hips" and n[len(PFX):].startswith(("LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg"))]
        SKIN.write(body, names, EXTRA.give(W, [at(PFX + b) for b in bones], share, at(PFX + home), leave))
        said[bones[0]] = int((share.sum(1) > 1e-3).sum())
    return said
