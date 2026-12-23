"""Artist retopo: which colour skin takes that the sculpt never shows. numpy only: blender_artretopo_bake.py calls it inside Blender.

lid: an eyelid. Where enough of it shows at rest, the sculpt drew it: the rest goes on with the nearest of that. A lid tucked away
under a brow shows a corner or two at most, and those would colour all of it; it comes down in the brow's own colour, each point
from the skin straight out from it, and its edge from the skin right above the edge.
mouth: the mouth's inside is the bag from just behind the lips on, not only its last ring: the walls between would take the
lips' colour, and an open mouth would show a pale wall."""
import numpy as np

SHOWN = 0.1                       # of a lid's outer vertices: Marmalade's drawn lids 0.5, Mabel's 0.19; one tucked under a brow 0.025
LIP, DARK = 0.001, 0.005          # how far behind the sculpt's skin the mouth begins to darken, and where it is all dark


def nearest(at, colour):
    """colour (n x 3, nan where there is none) with every gap filled from the nearest point that has one"""
    has = np.isfinite(colour).all(1); out = np.array(colour, float)
    if has.any():
        src = np.nonzero(has)[0]
        for i in np.nonzero(~has)[0]:
            out[i] = colour[src[((at[src] - at[i]) ** 2).sum(1).argmin()]]
    return out


def lid(at, outer, own, above):
    """a lid's colours, n x 3. at: its vertices; outer: which are on its outer face; own: the sculpt's colour of those that show
    at rest, above: the colour of the skin straight out from each (nan: none)"""
    own, above = np.asarray(own, float), np.asarray(above, float); shown = np.isfinite(own).all(1)
    seen = shown.sum() >= SHOWN * max(np.sum(outer), 1)
    return nearest(np.asarray(at, float), own if shown.any() and (seen or not np.isfinite(above).any()) else above)


def mouth(inside, drawn, edges, depth):
    """{vertex: how dark, 0..1}: `inside` (the same, the bag's back) grown over `drawn` vertices towards the lips.
    depth: metres of each vertex behind the sculpt's skin"""
    nb = {}
    for a, b in edges:
        nb.setdefault(a, []).append(b); nb.setdefault(b, []).append(a)
    out = {i: w for i, w in inside.items() if w > 0}; todo = list(out)
    while todo:
        for b in nb.get(todo.pop(), ()):
            if b not in out and b in drawn and depth[b] > LIP:
                out[b] = min((depth[b] - LIP) / (DARK - LIP), 1.0); todo.append(b)
    return out
