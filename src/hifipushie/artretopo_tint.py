"""Artist retopo: which colour skin takes that the sculpt never shows. numpy only: blender_artretopo_bake.py calls it inside Blender.

lid: an eyelid. Where enough of it shows at rest, the sculpt drew it: the rest goes on with the nearest of that. A lid tucked away
under a brow shows a corner or two at most, and those would colour all of it; it comes down in the brow's own colour, each point from
the skin just above the brow's edge, in the same place along the hinge (`under_edge`). Straight out from the point lies whatever is painted there:
a pale blaze up the forehead came down on a dark lid.
mouth: the mouth's inside is the bag from just behind the lips on, not only its last ring: the walls between would take the
lips' colour, and an open mouth would show a pale wall. What tells the bag from drawn skin round the lips is `sight`: with the mouth
shut nothing outside sees the bag. How far a vertex is from the sculpt can't tell: drawn lips stand several mm off it too.
Of a mouth that stands open neither can: its bag shows. There the cage says which vertices are the bag (c.bag, c.mouth, c.lips), and it darkens
by how far behind the lips it lies."""
import numpy as np

SHOWN = 0.1                       # of a lid's outer vertices: drawn lids show 0.19 to 0.5 of them, one tucked under a brow 0.025
ABOVE = (3, 4, 5, 6, 7)           # degrees round the ball above the brow's edge: the middle one of the colours there. Nearer lies the edge's own shadow
GAP = 3                           # degrees with nothing over the ball: the brow has ended, and not in a nick
PAST = 20                         # degrees past the lid's own front edge that the brow over it may end. Beside the eye the skin goes on, down to the chin's edge
LIP, DARK = 0.001, 0.005          # how far from the sculpt's skin the mouth begins to darken, and where it is all dark
RAYS = 512                        # directions a vertex looks out in, all round; one open way and it shows (with 128, 8 vertices in an open slit slipped by)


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
    at rest, above: the colour of the brow over each (nan: none)"""
    own, above = np.asarray(own, float), np.asarray(above, float); shown = np.isfinite(own).all(1)
    seen = shown.sum() >= SHOWN * max(np.sum(outer), 1)
    return nearest(np.asarray(at, float), own if shown.any() and (seen or not np.isfinite(above).any()) else above)


def across(middle, axis=None):
    """(the hinge, the way out of the eye, up) of a lid whose middle lies `middle` from the ball's centre: `axis`, the eye's own, or a level one"""
    unit = lambda v: v / np.linalg.norm(v); z = np.array([0, 0, 1.0]); m = np.asarray(middle, float)
    h = unit(np.cross(z, m) if axis is None else np.asarray(axis, float)); up = unit(z - h[2] * h); f = np.cross(h, up)
    return h, f if f @ m > 0 else -f, up


def turned(w, frame) -> float:
    """how many degrees up from the way out of the eye w lies, round the hinge"""
    _, f, up = frame; return float(np.degrees(np.arctan2(w @ up, w @ f)))


def under_edge(w, frame, over, front, lower=False):
    """the colour just above the edge of the brow that hides the point w (from the ball's centre), in the same place along the hinge; None where nothing
    hides it, or the skin goes on without an edge as far as PAST beyond `front`, the degrees (`turned`) the lid's own front edge lies at. over(w): the colour of the skin straight out from there, None: there is none (nan: skin with no colour to use)"""
    h, f, up = frame; way = 1 if lower else -1; x, r = w @ h, np.linalg.norm(w - (w @ h) * h); a = turned(w, frame)
    at = lambda deg: over(x * h + r * (np.cos(np.radians(deg)) * f + np.sin(np.radians(deg)) * up)); edge, bare = None, 0
    if at(a) is None:
        return None
    for k in range(1, int(way * (front - a) + PAST) + GAP + 1):                                 # the way the lid shuts, until the ball lies bare
        bare = bare + 1 if at(a + way * k) is None else 0
        if bare == GAP:
            edge = a + way * (k - GAP); break
    got = [] if edge is None else [q for q in (at(edge - way * k) for k in ABOVE) if q is not None and np.isfinite(q).all()]
    return tuple(sorted(got, key=sum)[len(got) // 2]) if got else None


def sight(at, normal, blocked, off=1e-4) -> bool:
    """whether a point of the skin shows from outside: some way out from it, over the half of all directions its normal is in, that nothing
    blocks. blocked(origin, direction): whether a ray meets the mesh"""
    k = np.arange(RAYS) + 0.5; z = 1 - 2 * k / RAYS; a = np.pi * (1 + 5 ** 0.5) * k; r = np.sqrt(1 - z * z)
    D = np.stack([r * np.cos(a), r * np.sin(a), z], 1); o = np.asarray(at, float) + off * np.asarray(normal, float)
    return any(not blocked(o, d) for d in D[D @ np.asarray(normal, float) > 0])


def behind(at, lips, bag) -> dict:
    """{vertex of the bag: metres to the nearest of the lips' own line}"""
    P = np.asarray(at, float); L = P[list(lips)]
    return {i: float(np.sqrt(((L - P[i]) ** 2).sum(1).min())) for i in bag} if len(L) else {}


def lips(drawn, edges, line, bag) -> set:
    """the drawn vertices that are the skin of closed lips: their line, and what is drawn on outward from it. Not the bag behind"""
    drawn, bag = set(drawn), set(bag); got = set(line) & drawn; todo = list(got); nb = {}
    for a, b in edges:
        nb.setdefault(a, []).append(b); nb.setdefault(b, []).append(a)
    while todo:
        new = {j for j in nb.get(todo.pop(), ()) if j in drawn and j not in bag} - got; got |= new; todo += new
    return got


def mouth(inside, drawn, edges, depth, seen, bag=None):
    """({vertex: how dark, 0..1}, [vertices next to the inside kept the skin's colour because they show, where nothing was added to it]):
    `inside` (the same, the bag's back) grown over `drawn` vertices nothing outside sees, towards the lips.
    depth: metres of each vertex from the sculpt's surface; seen(vertex): its `sight`, asked only where it matters. bag: `behind`, of a bag the cage's own
    calls made. Where a mouth stands open, its bag shows, and where the sculpt is hollow behind the lips, it lies on the sculpt's
    skin: there both rules above take it for skin, and all of it goes by how far behind the lips it is"""
    nb = {}; bag = bag or {}; shows = {}
    for a, b in edges:
        nb.setdefault(a, []).append(b); nb.setdefault(b, []).append(a)

    def seen_(i):
        if i not in shows:
            shows[i] = seen(i)
        return shows[i]
    out = {i: w for i, w in inside.items() if w > 0}; todo = list(out); asked = set(); kept = []; more = len(out)
    own = [i for i in bag if i in out]; mine = set(own)              # the mouth's bag alone: a nostril or an ear may have one too
    while own:
        new = [b for b in nb.get(own.pop(), ()) if b in bag and b not in mine]; mine.update(new); own += new
    bag = {i: far for i, far in bag.items() if i in mine}
    if any(far > DARK and (depth[i] <= LIP or seen_(i)) for i, far in bag.items()):
        dark = {i: min((far - LIP) / (DARK - LIP), 1.0) for i, far in bag.items() if far > LIP}
    else:
        dark = {}
    while todo:
        for b in nb.get(todo.pop(), ()):
            if b in asked:
                continue
            if b in dark:
                asked.add(b); out[b] = max(dark[b], out.get(b, 0.0)); todo.append(b); continue
            if b in out or b not in drawn or depth[b] <= LIP:
                continue
            asked.add(b)
            if not seen_(b):
                out[b] = min((depth[b] - LIP) / (DARK - LIP), 1.0); todo.append(b)
            elif depth[b] > DARK:
                kept.append(b)
    return out, kept if len(out) == more and not bag else []


def notes(kept, at) -> list:
    """what to tell the artist of a mouth drawn by hand, whose bag nothing but the artist can tell from its lips"""
    return [f"mouth_inside: the dark stops at the group's own edge: the {len(kept)} vertices next to it (first at {np.round(at[kept[0]], 3).tolist()}) show from outside with the mouth at "
            "rest, so they keep the skin's colour. Right if they are the lips. If they are the walls of the bag (a mouth that stands open), add them to "
            "c.groups[\"mouth_inside\"], or draw the bag with c.bag, c.mouth or c.lips, which say where it is"] if kept else []
