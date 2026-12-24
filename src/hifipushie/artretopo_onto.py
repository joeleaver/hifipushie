"""Artist retopo: which skin a vertex is pressed onto when more than one lies along its normal (plain Python: imported by the
tools, and inside Blender as a sibling module, so that the press and what `Cage.land` expects of it are one rule).

The nearest, either way. One exception: the BACK of a thin wall. A brow that hangs over an eye is a shell with the socket's wall a
few mm behind it; a vertex drawn a little behind the brow is nearer to that wall, and pressed onto it leaves a pit in the brow. So
where the nearest skin faces squarely the other way, and other skin within THIN faces squarely the vertex's way, it goes to that
one. Squarely: skin met at a slant says nothing about sides, and lies far off along the surface (taking any skin that faces the
vertex's way threw vertices of an eye's open edge up to 28 mm sideways).

`on_skin`: whether a vertex that isn't pressed is the sculpt's skin all the same. A lid's vertices keep their place, but where a brow is the
lid they lie on the skin, forehead and all: called invented, their colour came from the few vertices there and not from the sculpt."""
THIN = 0.015                # the other skin lies at most this far from the vertex, and from the nearest skin (metres)
SKIN = 0.004                # a lid's vertex no further than this from skin that faces its way is that skin (metres)
SQUARE = 0.7                # cosine between the vertex's normal and the skin's: 45 degrees or less


def choose(hits):
    """hits: [(distance along the vertex's normal, + ahead and - behind, cosine between the two normals)]. The distance to go,
    None without hits"""
    h = sorted(hits, key=lambda x: abs(x[0]))
    if not h:
        return None
    t0, facing = h[0]
    if facing < -SQUARE:
        for t, f in h[1:]:
            if f > SQUARE and abs(t) <= THIN and abs(t - t0) <= THIN:
                return t
    return t0


def on_skin(hits):
    """hits as in `choose`: whether the skin is right there, facing the vertex's way"""
    return any(f > SQUARE and abs(t) <= SKIN for t, f in hits)
