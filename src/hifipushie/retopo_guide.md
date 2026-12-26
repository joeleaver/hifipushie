# Artist retopo: a fused concept sculpt -> a rigged game character

For cartoon / Pixar-style / non-realistic characters and most organic shapes. The input is a fused mesh made from a
concept image (oxidegen `make_point_cloud`: its `mesh_ply` file): a dense, lumpy, one-piece SCULPT with vertex colours.
You retopologise it the way a human artist does: you study it, decide where every loop goes, and write a LOW CAGE of
quads as code. The tools subdivide it, press it onto the sculpt, bake the sculpt's detail and colour into normal and
colour maps, rig it, and bend it through a range of motion so you can see where it breaks.

Your decisions are the product: which loops, where, how many, what is invented. The tools give you slices, gridded
views, numbers, and refuse a broken cage. Nothing chooses loops for you.

THE JOB IS RETOPO PLUS REDESIGNING THE LIMB ATTACHMENTS. A concept sculpt is posed for a picture, not for animation:
its arms are usually fused or pressed to the torso, the shoulder roots too small or too low, the legs merged into the
belly, with no real armpit and no real crotch. Retopologising those joins as they are gives a character that tears
the first time it lifts an arm or a knee. Before any loop, decide each attachment for a body that MOVES: where the
shoulder root runs (as tall as the arm is thick), where the real armpit is, where each hip root runs and whether the
legs part through a crotch vertex or come out of a pelvis floor. Then build that in the cage, inventing (pinning) the
surface the sculpt doesn't have: the torso's side under a fused arm, the arm's inner side, the crotch. The mechanics:
"Shoulders, and arms fused to the body", "Limbs fused along their length", "Legs: thin or wide" (pelvis floor or
crotch split) below. The sculpt is the evidence for the shape; it is not the authority on how the body bends.

Two worked characters are the reference for every decision below: `examples/retopo/mabel_cage.py` (a cow on two
legs: arms fused to the torso, wide stubby legs, painted eyes, horns, ears, a big muzzle with a mouth) and
`examples/retopo/scraps_cage.py` (a goat: thin legs, googly eyeballs and a gas-mask canister held in the teeth, both
rebuilt as primitives, fur drips, swept horns, crescent ears): guide(topic="retopo_mabel") and
guide(topic="retopo_scraps") show them. Read the one closest to your character before you write a line; copy its
structure, never its numbers.

## The frame
Metres-ish (a fused concept spans about one unit), z up, the character faces -y, its left is +x, mirror plane x = 0.
oxidegen's mesh_ply: feet on z = 0, but turned by the concept camera's yaw (a 3/4 concept leaves the character ~30
deg off the front): `retopo_start` finds its mirror plane and turns it back (it says by how much); check the face
really looks toward -y. (The two examples were made in an older frame centred on the origin, feet at z -0.5: their
numbers are theirs.) Paired parts are built once in a `for sd in (+1, -1):` loop with x * sd.
Horizontal ring directions: `az(deg)`, 0 = front (-y), 90 = +x side, 180 = back, 270 = -x.

## The steps (tools; each makes files in the character's folder; each is its own call)
1. `retopo_start(name, mesh, concept)`: take in the sculpt and the concept; input check (watertight, outward, symmetric);
   a gridded front / side / top sheet. Look at it beside the concept: is the face really toward -y? Each sculpt (this
   one, a cleaned one, a reposed one) has a folder of its own with everything made from it, and none is ever changed:
   see `retopo_start` below.
2. Study: `retopo_slices` (horizontal and vertical cuts with numbers), `retopo_look` (gridded views of any part,
   `centre` + `scale` to frame a head or a hand), `retopo_measure` (a tip's extreme vertex, ray hits, a part's
   thickness, the colour at a point). Write down the numbers you will use (see "Study").
2a. `retopo_clean(name, colour_from="left"|"right", smooth=400)`: one side lit differently in the point cloud (a grey
   band down a flank, a white ear top) takes the clean side's colours, mirrored; pitting is smoothed (not fur).
2b. `retopo_repose(name, pivot, hands, cut, radius)`: ARMS INTO THE BIND A-POSE (65 deg out) before anything is
   cut or caged, whenever the arms hang down or are fused to the torso (see "Bind in an A-pose").
3. Eyes and props: if the concept has eyeballs that stand out (googly eyes) or a held / worn hard object (a canister,
   a cup, a weapon), rebuild each as a primitive: `retopo_fit` (sphere; pick an eye's vertices by colour: read the
   colour with `retopo_measure what="colour"`), `retopo_fit_cylinder` (from cross-sections), then `retopo_primitives` (cut
   them out of the sculpt -> high_body.ply). Skip for painted eyes and soft parts.
4. `retopo_cage(name, code)`: your cage. Refused if it isn't a closed quad manifold (the refusal names the open
   edges' places). Look at the red cage over the sculpt from every side before going on. After TWO closed body cages a
   third is refused until the attachments have moved once (step 5b): design the sockets, then test them.
5. `retopo_press`: subdivide, press, relax. Folds are counted and listed; look at them:
   `retopo_look(mesh="low", style="wire", folds=True, centre=..., scale=...)`. `retopo_check` repeats any check.
5b. THE ATTACHMENT TEST, on the first pressed cage, before any bake: `retopo_armature` (it rigs the pressed cage
   itself when there is no bake of it) then `retopo_rom(poses=["attach"])`: arms up (30 deg off vertical), arms down
   (back to the concept's pose, reposed characters), arms forward, knee up, crouch, head turn. Fix what tears in the
   cage. STOP-LOSS: two rounds per fault at most; a third means the attachment itself is wrong: rethink it from the
   structure (where the root runs, what is invented), never another nudge of the same loops or a weight knob.
   On four legs the same test is the front leg forward and folded, the hind leg back and folded, the neck down.
6. `retopo_bake` (UVs from your seams, raw normal + colour bakes and masks) -> `retopo_fill` (the repairs) ->
   `retopo_assemble` (final.glb, shown beside the sculpt). `retopo_compare` renders any result beside the sculpt from
   any view; `retopo_look(mesh="final", style="flat")` shows the maps alone.
7. `retopo_armature(name, joints)` (an animal: `bones`): the skeleton from your joints, weights, LOD1 weights -> rigged.glb.
8. `retopo_rom`: the range of motion (20 standard poses, or yours): numbers, a sheet, close-ups (red faces: edges
   squashed below half or stretched past 1.8 x their rest length). Fix the worst pose at its cause (a loop, a joint,
   a pin), not with a weight knob.
9. `retopo_lod` (LOD1 rigged on its own), then `retopo_report`.

## Study (before any code)
An artist turns the model round and measures it. You slice it.
- `retopo_slices(axis="z", at=[...])` every 3-5 cm from the feet to the crown: each region's centroid and extent. The
  torso is the big region; arms and legs are the small ones beside / under it. Where an arm's region MERGES with the
  torso's (one region where you expected two), the concept drew the arm pressed to the body: the arms are FUSED there
  (decision below). A leg's width tells you thin (< ~1/3 of the hip width) or wide.
- `retopo_slices(axis="x", at=[...])` through an ear or a horn sideways; `axis="y"` along a horn that sweeps back.
- `retopo_look(mesh="high", centre=<head>, scale=0.4 * height)`: eyes, muzzle, mouth line, ear and horn roots; read
  their centres off the grid.
- Write a short list before coding: ring heights (hips, waist, chest, armpit, shoulder top, neck, under the jaw,
  cheeks, eyes, brow, crown), the arm's thickness and its free part's start, leg thickness, muzzle oval (centre,
  half width, half height), eye centres, ear and horn root positions and tip boxes.

## The cage
### Principles
- Quads only, closed, every vertex on a face. 16 round every body ring (k: 0 front, 4 +x side, 8 back, 12 -x side);
  6 round a thin limb, 6 round a horn, 8 round an ear, 12 round the muzzle root. Same counts ring to ring; where a face needs
  more points than the ring round it, `c.join` / `c.loops` step up in quads.
- A ring is a CONTOUR: `c.hring(z, dirs, centre, pick)` slices at z, takes the region nearest `pick`, puts a vertex
  where each direction's ray from `centre` leaves it. Down a limb, every ring uses the SAME directions as the hole it
  grows from (`c.dirs_from(hole, centre)`): no twist. A crescent section (a cupped ear) breaks centre rays: use
  `c.ring_even` (the outline resampled by length).
- A limb grows out of a HOLE: leave cells out of a band (`c.bridge(a, b, skip={...})`) and list the hole's boundary
  in order; the limb's first ring bridges to it. Holes come in sizes 2 x 1 cells (6 vertices: a thin arm or horn) and
  2 x 2 (8: an eye, an ear).
- Ends close with `c.cap_grid` (crown 6 x 2, pelvis floor 4 x 4, hoof 3 x 2), `c.cap6` / `c.cap8`, or to a point
  (`c.close_to(ring, tip)`).
- Every position comes from the sculpt (a slice, a ray, `c.front(x, z)`, `c.closest(p)`) or is INVENTED on purpose
  and pinned (`c.pin`): pinned vertices are not pressed; subdivision interpolates them. Invent where the sculpt has no
  usable surface: under a fused arm, behind a prop, inside the mouth and eyes, across a deep crease.
- An edge the eye reads (a brow over an eye, a lip, a crease) is a LINE on the sculpt: read it off with `c.trace`, draw the loop on
  it, and tell the cage with `c.follow(name, loop, line)` ("A face: lines first"). A rim comes out inside the points it is drawn
  with: eight points round an eye turned a straight brow 17 deg above the eye's centre into an arch at 60. More points along the
  line, a supporting loop 5-15 mm off on each side, and `c.land(loop)`, which moves the points out by what the smoothing takes.
- Mirror by building both sides in one loop over `sd`. The cage is your code: comment each decision with its reason
  (the comments are your decision log's evidence).

### Torso and neck
Rings from the hips to the shoulder tops (5-6 rings), the neck (2), then the head rings. Ring centres on the mirror
plane: `centre=c.centre_of(z, pick)`. The shoulder holes are cells left out of the top band: `skip={3, 4, 11, 12}`.

### Bind in an A-pose (`retopo_repose`)
A character bound arms-down tears in the armpit the first time it lifts an arm past ~120 deg: the skin under the arm
has to open 150 deg about one joint (Max: five rounds of shoulder loops, pivots and weights on an arms-down bind all
left arms_up crushed below and stretched above). Rigged characters bind with the arms ~65 deg out: arms-up is then
+85 deg and arms-down -65 deg, each inside what one joint's skin takes. So turn the SCULPT first, then design on it:
`retopo_repose(name, pivot=[x, y, z], hands={"left": [...], "right": [...]}, cut=[[x, y, z], ...], radius=r)`. YOU say
which skin is the arm; the tool never guesses, and turns nothing you did not mark. Read every number off
`retopo_slices` first:
- pivot: the LEFT shoulder's pivot, on the arm's axis where it leaves the torso (the arm's centroid x at its root, the
  shoulder's height);
- hands: a point on the skin of each hand (`retopo_measure`'s tip, or a slice through the hand);
- cut: a closed loop of points round the LEFT arm's root, along the crease where it meets the torso. Slice z at 5-6
  heights from the armpit to the shoulder's top: in each outline where arm and torso are one region, the two concave
  corners are the crease, one in front, one behind. Take the front corners going up, one or two points over the
  shoulder's top (an x or y slice), the back corners going down, then one or two under the armpit, where the arm parts
  from the torso. 12-16 points in order; each within ~2% of the height of the skin; they are joined over the mesh. The
  crease is deeper in front than behind (Puddles: x 0.20 and 0.24), so don't force it into a plane. It is mirrored for
  the right arm; when the arms differ give {"left": loop, "right": loop}. A hand fused to the hip as well: a second loop
  round that place, cut=[loop, loop]. Arms that are separate parts of the mesh: cut=None;
- radius: the farthest the arm's skin lies from the straight line pivot - hand (half its thickest section, plus the
  elbow's bend). What was reached beyond it is refused: a cape, a wing or a belly that hangs on the arm;
- reach (3 cm): how far past the cut the torso's skin still flares up to the arm. That skin is rebuilt: too small
  leaves a rim round the old arm, too big flattens the side or runs into the chin (one that would cut something loose
  from the body is refused).
A refusal says which point and what to change (a point off the skin, the skin running on to the body and where, a loose
piece marked instead of the arm). A loose button or fleck wholly on an arm goes with it (`carried`); one across the cut,
off the arm's skin or reaching past `radius` stays on the body with a `warning`; a closed void inside the arm is dropped. The answer says per side how many vertices
moved and their box: check both. The torso closes as the skin round the hole bends, and the arm's stump as a dome: the
arm is then a part of its own that only touches the torso, and the CAGE joins them, so never press the armhole from
there. Look close up from the front, the flank, the back and above before any cage; a loop that ran beside the crease
shows as a slice of arm on the flank. Call again to change a number: it starts from the unturned sculpt. The rig keeps
the turn as its bind (the arms_down pose). The cage code then gets `repose` (`repose.turn(p, sd)`,
`repose.unturn(p, sd)`: a rest-frame point on the sd arm to the A-posed frame and back; `repose.arm_axes(sd)`: the
turned arm's out, forward and along-the-arm unit vectors).

### Sockets first: the armhole and the hip roots are their own loops
Before any other loop, design each socket as a loop that comes OUT OF THE TORSO'S LOOP FLOW (a hole of cells left
out of the torso's rings, never a ring pasted onto the side): the armhole a 2 x 2-cell hole of 8 from the armpit up
to the shoulder top (as tall as the arm is thick), the hips a pelvis floor with a hole per leg (thin or short legs)
or a crotch split (wide legs). The arm grows out of its hole flush: `rings = c.limb_root(hole, target, steps=3,
push=(sd * 0.018, 0, 0), bulge=0.008, outer=(sd, 0, 1), min_x=...)` lofts rings from the hole (pushed off the body)
to the arm's own section at its root (target: points, same order as the hole), bulging the shoulder's cap; bridge
the last ring to the arm's next ring. Under a raised (reposed) arm, widen the torso's rings at the armpit a little
(a fillet: Max's FLARE 1.2 / 1.08 / 1.025 on the three rings under the hole): without it the 65 deg arm folds through.

### Shoulders, and arms fused to the body (an arms-down bind)
The shoulder root must be AS TALL AS THE ARM IS THICK (armpit to shoulder top = the arm's own thickness): a small root
necks the raised arm through a hole. If the slices show the arm fused to the torso (the concept drew arms down):
1. put the real armpit at the height that gives that root, even if the sculpt is fused above it;
2. under the arm, the torso's side carries on as an INVENTED surface: move those ring vertices to the torso's real
   half width and pin them (Mabel: `TORSO_SIDE`);
3. the arm grows on smooth vertex TRACKS from the root to its first free ring: `mids = c.tracks(hole, ring0, down,
   pinned_out=(sd, 0, 0))` (cubic Hermite: each track leaves the body along the sculpt's normal and arrives along the
   arm; tracks starting on invented vertices leave sideways and stay invented). Bridge hole -> mids -> rings.
The rig adds a shoulder half-angle helper; a TURNED (custom) arm pose gives the clavicle 0.3 of any lift past 60 deg (aimed poses, all the standard ones, take none).

### Limbs fused along their length (a wing pressed to the flank, an arm glued to the side)
Where the slices show one region for body + limb all the way down, give the limb its own cross-section: `c.ring_clip(
origin, normal, u, v, n, keep_side=((x_in, y), (1, 0)), pick2d, start_dir)` keeps the part of the contour beyond the
flank line x_in (measured per height: where the body's side would be), resamples it evenly and pins the vertices on
the cut (the limb's invented inner side). The torso's vertices under the limb are invented ~1.2 cm inside x_in.

### Wings
A wing is an ARM: the Mixamo arm chain inside the paddle (shoulder at the wing root, elbow and wrist along its
leading edge) plus finger chains across the tip: joints `"fingers": {"Index": [4 points], "Middle": [...], "Ring":
[...]}` (left side) add LeftHandIndex1..3 etc. A folding / grip pose: the upper arm aimed at an elbow point beside the
belly, the forearm aimed at the rim, the fingers curled about their own x axis (`["LeftHandIndex1", "lx", -40]` for
each joint of each finger). No wing loops of their own yet: build it from ring_clip contours like a fused arm.

### Feet with toes (a bird's foot, a paw)
A foot HUB: the leg's last ring, two rings round the foot (6 round, the band's FACES centred on the toe directions),
holes left in the band between them for each toe (`bridge(hub0, hub1, skip={faces})`), the sole a cap grid. Each toe
a 4-ring tube out of its hole: rings in planes across the toe at fractions of its length; its tip is the sculpt's
furthest point inside a narrow cone round the toe's guessed direction (`c.extreme_cone(hub_centre, direction, 12)`:
a box tip picks the neighbouring toe); close a 4-ring toe with `c.close_small(ring, tip)` (a tip ring and one quad:
a fan of quads to a point folds).

### Legs: thin or wide
- No Leg (knee) helper bone on short legs (the default helpers are Arm and ForeArm): on Max it spread the knee's bend
  up the thigh and down the shin (a rubbery crouch). Ask for it (`helpers=["Arm", "ForeArm", "Leg"]`) only on long legs.
- THIN legs (a goat's, a bird's): close the torso with a pelvis FLOOR (`cap_grid(T[0], 4, 4, ...)`) and cut a hole
  in it per leg, sized to the leg (`holes={(3, 1), (3, 2), (0, 1), (0, 2)}`). The crotch between the holes belongs to
  the hips. (A half-hip loop as the root of a 5 cm leg swings the whole crotch with it.)
- WIDE stubby legs (a cow's, a bear's): split the hip ring through one crotch vertex (`c.bottom(0, y)`, pinned with the
  back's middle vertex: a deep crease, relaxed across); each leg loop = half the hip ring + the crotch vertex.
Seams: the root loop, an inner line down the leg (the vertex facing the other leg), the sole.

### Head
Rings under the jaw, cheeks, eye bottoms, eye middles, brow, crown, closed by a 6 x 2 grid (from inside the head
looking up when the crown is lumpy). Deep creases are PINNED so the press relaxes across them instead of into them:
the throat under an overhanging jaw, the jaw's corners where that crease turns up the cheek.

### A face: lines first, then the loops between them
Draw a face from its lines outward, not ring by ring from the front. In this order:
1. Lines. `c.trace(points, kind)` for an edge or a crease you can see: 3-5 rough points off a close-up, each within 8 mm of it, put
   on the sculpt with `c.front(x, z)`. "ridge" stands out (a brow's lower edge, a pit's rim), "valley" runs in (between the lips, the
   crease round a muzzle). `c.meets(centre, R)` for the line where a ball (an eye from `retopo_fit`) goes into the skin.
2. Points. `c.spread(line, n, closed, at=corners)`: n points evenly along the line. Name its corners in `at`, or they are cut off.
3. The hole. `c.cut_out(pick)` takes the old faces away and gives the hole's loop, in order. Leave 10 mm or more between it and
   the line, and a row of faces between two holes.
4. The rim: add the points, `c.pin`, `c.land`, `c.follow`. A pinned vertex isn't pressed; a landed one comes out where it is drawn.
   For a brow, an eye, lips. A pit's or an ear's rim stays free (below): away from eyes and closed lips a pinned vertex loses the sculpt's own paint.
5. The skin between: `c.loops(hole, rim, at, hold)`. The hole is the coarser loop, or equal; the rim has 0, 2, 4 ... more, at most
   three times as many. `hold=(0.006,)` is the supporting ring that keeps the rim sharp. `c.join(a, b)` is the same with no rings between.
   Look for one edge far longer than those beside it, down the middle between two holes above all: the press puts its ends on the sculpt and
   the skin between sags and swells (a 119 mm edge down a nose: a 2 mm ridge). Put points in it, in both holes' loops.
   The cage's note "long edges" names those along which the skin will leave the sculpt by more than 0.5 % of its height; smaller ones only you see.

A brow's edge, 7 cm wide at z = 0.60, as the top of a loop of 16 (numbers made up):
```python
hole, = c.cut_out(lambda p: p[1] < -0.05 and abs(p[0]) < 0.06 and 0.51 < p[2] < 0.63)
brow = c.trace([c.front(x, 0.60) for x in (-0.034, 0, 0.034)], "ridge", name="brow")
under = [c.front(x, z) for x, z in ((0.03, 0.56), (0, 0.54), (-0.03, 0.56))]
line = np.vstack([brow, under])                                  # round once: out along the brow, back below
rim = [c.add(p) for p in c.spread(line, 16, closed=True, at=brow[[0, -1]])]
c.pin(rim); c.land(rim); c.follow("brow", rim, line, closed=True)
c.loops(hole, rim, at=(0.5,), hold=(0.006,))                     # then close the inside: a pocket, a grid
```
The other side: the same code with every x times -1 (`p * [-1, 1, 1]`), the ball's centre too.

What the notes mean:
- "trace 'brow': next to no ridge between points 1 and 2": nothing bends that way there. Look close up: the edge ends (end the line
  there), it is a "valley", or the line needs a point more. Edges finer than `size` (4 mm) are smoothed away: give a smaller one.
- "trace: point 1 ... is 20 mm off the sculpt" / "land on one place": a rough point is off the skin, or two are too close together.
- "meets: no closed line": wrong centre or radius, or the eye was cut out with a margin wider than `gap` (then a wider `gap`).
- "loops of 12 and 17 vertices can't be joined": the counts must differ by an even number. Change n in `c.spread`.
- "cut_out: what is taken away touches itself": two holes meet at one corner. Take the faces between them too.
- "land: 2 of 28 vertices come out more than 1.0 mm from where they were drawn": usually a sharp corner. 2 mm at a brow's end
  is fine; elsewhere add a supporting ring or points. `strays_mm` of `follow` is the measure that counts.
- "pressed with levels=0, but the cage's landed vertices allow for levels=1": a cage as fine as LOD1 is pressed with `levels=0`. Say
  `c.levels = 0` in its code: `c.land` then allows for one smoothing, not two.
- "long edges: 4 edges far longer than those round them": reckoned before the press, for `c.levels`: the ends lie on the sculpt, the skin between
  them does not. Another loop across them there, or slide the loops at their ends closer together; over a narrow cleft, `c.slot`. Pressing with another `levels`? Say `c.levels` first.
What goes wrong without a note: `c.land` keeps the place a vertex has when you call it, so `c.put` first, `c.land` after (again
after every move). A traced line can take a stronger edge next to yours: look at its points before drawing on it.
Redrawing part of a cage that is there: add its vertices and quads, pins, groups and seams first, then `c.cut_out` the part (its bag too) and drop
what is left of the old `mouth_inside`, `jaw`, `freeze`, pins and seams. The hole's own vertices are often two on one line at a corner: `c.put` them like a
fan round the form, or the rings between them cross.
Rings share the way out evenly, so they crowd where it is short (under a jaw, at a mouth's corner): one ring fewer there cured 16 folds.
`c.loops` runs straight through the air where a slice finds no skin between the loops: look at the rings.

### Nostrils and other pits
A nostril, an ear hole, a navel: rings run from the skin over the rim and down the wall to a floor, all on the sculpt.
```python
hole, = c.cut_out(lambda p: p[1] < -0.05 and abs(p[0] - 0.03) < 0.03 and 0.44 < p[2] < 0.50)      # 10 mm or more outside the rim
line = c.trace([c.front(x, z) for x, z in ((0.042, 0.47), (0.03, 0.482), (0.018, 0.47), (0.03, 0.458))], "ridge", closed=True)
mid = line.mean(0); rim = [c.add(p) for p in c.spread(line, 12, closed=True)]
c.follow("nostril", rim, line, closed=True)                                        # nothing pinned
c.loops(hole, rim, at=(0.5,), hold=(0.005,))                                       # the skin outside
floor = [c.add(c.front(*(mid + 0.6 * (c.V[i] - mid))[[0, 2]])) for i in rim]       # the rim at 0.6 of its size, on the floor
c.loops(rim, floor, at=(0.3, 0.7))                                                 # down the wall
g = c.cap_grid(floor, 3, 3, lambda i, j, p: c.front(p[0], p[2])); c.fill(g, 3, 3)
```
- A nostril in a muzzle: draw the mouth's loops over the whole muzzle first, then `c.cut_out` the faces round each nostril. That hole is ragged:
  `c.slide(hole, line)` with the rim's own line at 1.85 of its size (`c.front(*(mid + 1.85 * (q - mid))[[0, 2]])` for each q) makes it round.
  The rim then has as many vertices as the hole, 12 or more; the floor's grid is `cap_grid(floor, len(floor) // 2 - 3, 3, ...)`.
- Put the rough points just OUTSIDE the rim: `c.front` inside it lands on the floor, and the trace is refused ("land on one place") or
  runs down there.
- A pit that goes in at a slant: `c.front` meets its wall, not its floor. With d its direction (a unit vector), send the rays down it:
  `q = c.V[i] - mid; q = q - (q @ d) * d; c.hit(mid + 0.6 * q + 0.012 * d, d)` for each floor point, and the same for the grid's inside.
- Two rings on the wall did for a pit twice as deep as it is wide. A dent a few mm deep needs none of this: the bake draws it.
- Pin nothing: the press lays rim, wall and floor on the sculpt. A pinned rim cuts straight across between its points (3 to 5 mm inside an
  ear's lip), and its colour is spread in from round it: the paint smears over the edge. A free one comes out 1 to 4 mm along the skin from
  its line. Where the sculpt has no usable floor, invent one as deep as the eye sees, and pin that.

### Muzzle and mouth
- A closed mouth on its traced line: trace it from corner to corner (kind "valley"), then `m = c.lips(line, n=16)`. It makes the lips,
  the bag, the seam and the groups `jaw`, `freeze`, `mouth_inside`. The steps below are for a mouth made from inset loops.
  - The bag must reach back towards the jaw's joint (`bag=((.8, .02, .02), (.7, .05, .024), (.5, .085, .024))` on a big head): a shallow one stretches its back wall across the open mouth. Open the mouth after the rig and look.
  - Join your loops to `m["support"]`, never to `m["mouth"]`: `c.loops(muzzle_hole, m["support"], at=(.3, .6))`. The support runs `out=.012`
    from the line, about as far as the lips' vertices stand apart; nearer, it folds at a corner where the line climbs.
  - Under an upper lip that hangs over, `c.front` at the line's height hits the lip's front, and the trace finds no valley: give z 1-2 mm lower, on
    the lower lip. The line ends where the crease does, not where the dark of the picture does: look at the corner from close by.
  - Leave `roll` at .003: a deeper roll, or lips turned down behind the line, folds and gapes at the corners.
  - The lower lip lies .5 mm behind the upper (`tuck`). Not 0: the rig joins points in one place along a UV seam and would sew the mouth up.
  - Spread the hole's vertices like a fan round the line: the hole follows a smile or a sulk, it isn't a level oval round it.
- The muzzle's ROOT is its own oval loop of 12, seen from the front (centre, half width, half height measured from the
  front view), made from the head rings' vertices moved onto the oval (`c.front(x, z)`; below the chin from under it).
- Concentric loops forward to the nose pad: `c.inset(root, centre_xz, 0.78)` then `0.5`, bridged.
- The MOUTH: the small loop's bottom arc (lip=[1, 2, 3]) and its corners (0, 4) go ON the lip crease: look at the
  muzzle from the side; where an upper lip overhangs, the crease is a notch under it, not the inset loop's arc on the
  front (Mabel's sat 3 cm too high and read as a smile): `c.put(r2[k], c.crease(c.V[r2[k]][0], z_lo, z_hi))`.
  `c.mouth(r1, r2, lip=[1, 2, 3])` splits it into two lip lines 0.5 mm apart (both pinned: pressed, they weld shut;
  further apart, the subdivided slit gapes), closes the upper lip / nose pad with a grid, adds the mouth bag
  ("sock": ellipse rings with real height behind the slit; a flat bag folds over itself when the jaw opens) and its
  cap (a thin lip-roll ring first, so the lips meet at rest), and writes the groups `jaw` (lower lip, the loop below it, the bag's lower half; corners 0.5), `mouth_inside`
  (painted dark, flat normals; head + jaw weights only; it ends a ring behind the lips, or the dark runs out over them) and `freeze` (not relaxed).
  The bake darkens the whole bag, from 1 to 5 mm behind the lips on, also where the mouth stands open: `c.bag`, `c.mouth` and `c.lips` say which
  vertices it is. Of a bag drawn by hand the bake knows only the group: put its walls in too; if they stay pale, its note says where the dark stops.
  `jaw_extra=[...]`: chin vertices
  that ride the jaw too. A prop held in the teeth: the lips and jaw WRAP a shell just outside it (invented, pinned).

### A beak (or any mouth that opens along a line through the muzzle)
The beak is a muzzle: its root loop, concentric insets, a cap grid to the tip. It opens along a PATH from each corner
at the base through the loops to the tip: `up = c.split(path_inner)` copies the path's inner vertices 1.5 mm up and
gives the faces above them the copies (both lines pinned); the opening loop is `[corner] + path + [corner] + [up[i]
for i in reversed(path)]`; `rings, cap = c.bag(opening, rings=((0.75, 0.045, 0.016), (0.5, 0.075, 0.022)))` puts the
sock behind it. Write the groups yourself as `c.mouth` does: jaw (the lower half of the beak and of every ring, the
corners and the base row 0.5, the cap's front row 1, its middle 0.5), mouth_inside (the rings + cap less the opening),
freeze (opening + rings + cap). And `head_only` (next).

### head_only: a muzzle or beak that sits on the chest
`c.groups["head_only"] = set(root) | {the insets, the cap grid, the opening, the bag}`: the rig blends those vertices
to Head (keeping their Jaw share). Without it a beak resting on the chest has its lower half owned by Neck / Spine and
smears when the head turns.

### Eyes
- An eyeball that stands out, its rim, the pocket behind it and the brow over it: `c.eye(hole, centre, R, brow)`.
  - `n`: rim points, an even number more than the hole has. An edge that waves or comes to a point: more (18 to 20 round a big eye). Where the hole
    runs close by (a muzzle's side) the rim keeps one point straight across from each of its vertices; the added ones go elsewhere.
  - `out`: how far aside of the rim the supporting loop lies. The rim is inside the ball, so from the edge you see it is nearer, about half of
    `out` on a flat face. Where the skin comes steeply forward beside the eye (a muzzle under it) the loop walks `out` up that skin instead.
- An eyelid's edge: `c.lid(line, centre, R)` puts a drawn lid's edge on a line across the eye, usually the brow's traced edge; no vertex
  numbers. Draw the lid first, in rows from corner to corner, all in `c.groups["lid"]` (lower lid: "lid_low" and `group="lid_low"`):
  a shell over the ball, the edge, at least one row of lining behind it. It moves the edge and the row on each side, pins them, lands the
  edge and returns it in the line's order. Cage inside the ball past the lid's ends goes straight in beneath them.
  - It adds rows behind the front one until the shell goes round the ball in steps of 25 degrees or less: a shell that spans more cuts through
    the ball, and the ball shows through the lid as it shuts.
  - Once per eye, `line` and `centre` mirrored for the right one. `facing`: the way the eye looks, (0, -1, 0).
  - `cover=True` runs the lid on beneath the skin past both corners of the eye `c.eye` drew there: a brow's line often ends short of them, and half shut a sliver of
    ball shows beside the lid. The cage notes a lid that needs it.
  - `off=.04`: how far outside the ball (x R). `lift=.002`: how far past the line, so it hides under the brow (a dark slit there: more).
    `hold=.012`: how far above the edge the next shell row lies; at .016 the lid showed through the brow.
  - Its colour: what shows of the lid at rest; of a lid hidden under a brow, the brow's skin just above its edge, at both detail levels. Nothing to paint by hand.
    A shell drawn without `c.lid` is told from the brow's skin by the brow lying over it: cage the brow too, and finely, or its colour is
    the sculpt's there (a brow that has lid shares itself isn't pressed: in 20 mm faces it lies too far off to tell, in 10 mm ones not). Better `c.lid`.
- A brow that goes round the ball itself (its face 1.1 to 1.25 R from the centre) can BE the lid: `c.eye(..., brow=...)` with no `lid`, and shares in
  `c.groups["lid"]` for the rim, pocket and skin. No second shell, so no ring shows, and it opens wide too. Its line has to reach as far as the eye's own
  edge at both corners, or the lid climbs there half shut and leaves a notch when wide: `c.eye` notes an end that stops short, and the place to trace it on to. No
  further than that: past the eye's edge the skin beside it folds. The share of an edge point: the degrees (round the lids' hinge) from it down
  to the eye's lower edge below it, over the most any point has (that is `shut`); it fades over 65 degrees up the forehead and 15 mm past the corners, and below
  a corner by how far there is left to go. Shares that small at the corners leave the edge sagging when half shut, and slivers of ball at the corners
  when shut: give the ends most of the middle's share, they go down in front of the cheek. Nothing pinned there but the rim: the brow's skin keeps the
  sculpt's own colour (no `c.lid` on it: that makes it a drawn lid). Give the shares out last, after every move: from places the vertices had before, skin turns inside out at the corner.
- Trace BOTH halves of a mouth: a sculpt's painted mouth line is rarely mirrored, and lips drawn 5 mm off it leave its colour smeared on a lip.
- Painted / flat eyes: an eye hole of 4 cells, two concentric insets (0.62, 0.3), one quad. The eye loops sit on the
  muzzle's top edge and under the brow.
- Eyeballs that stand out (googly): rebuild each as a sphere (`retopo_fit`, then `retopo_primitives`). Snap the eye hole
  onto the circle where the eyeball meets the skin (`c.snap_to_sphere(hole, centre, R + 4 mm, axis, 62)`, each
  vertex keeping its angle round the eye axis, then `c.closest`), a lid ring ON the eyeball (52 deg), a hidden ring
  inside it (35 deg) and a `cap8`, all pinned. The eyeball is parented rigidly to the Head bone.

### Clefts narrower than a quad
A cloven hoof's cleft, the slit between two fused fingers: a few mm wide, deep, your columns 20 mm or more apart. One column down its floor makes a
wide V of it, the skin up to 18 mm under the sculpt beside it, and broken shading. Three columns do it: lip, floor, lip. Draw the one, then open it:
```python
line = [r[k] for r in rings]                 # the vertices down the cleft's floor, one a ring, in order: 4 or more
left, right = c.slot(line)
```
- `line` runs from where the cleft closes to where it closes (its end vertices stay one, on the skin there), or to the last vertex before two fingers
  part, the one both fingers' roots share: the slit then runs out into the gap by itself. Call it after everything round the cleft is drawn, once a cleft, and for each side
  of the character. An edge from the line to the columns beside it is two edges now: don't bridge along the old ones after.
- The lips are read off the sculpt, the floor's vertices put on its floor. A lip lies past the cleft's mouth, where its wall ends: never inside it, on whatever slope the
  skin goes on. `width=0.012`: how far out on that skin, lip to lip at most, in metres (left out: 0.4 of the way across between the columns beside it); less where
  the skin lies flat sooner. A cleft wider than that keeps its own width, and says so if you gave one.
- "the cleft is still 9 mm deep at the line's end": add the next vertices to `line`. "the sculpt shows no two walls": the line has left the cleft there.
- After the press look at the cleft from the front, from the side and at its ends, beside the sculpt, in low detail too. "folded" may name a few faces inside the slit: nobody sees them.
  Folds on the lips: a smaller `width`; if the call says the cleft itself is wider than that, move the columns beside it further out instead.

### Ears
Out of a 2 x 2 hole in the head bands. Rings in planes x = const going outward: `c.ring_even((x * sd, 0, 0), X, Y, Z,
8, pick, start_dir)` (an ear's section is a crescent). Close to the ear's REAL tip: `c.close_to(ring,
c.extreme(box_lo, box_hi, (sd, 0, 0)))`, the whole sculpt's furthest vertex out that way.
A round tip needs a ring close under it, or it comes out as a low roof; a hollow needs a loop on its lip's crest and one on its floor, or the
lip is shaved off and the hollow shows from the side. An ear that stands up, on rings of 8 with a vertex in front (numbers made up):
```python
tip = c.extreme((0.02, -0.1, 0.9), (0.14, 0.1, 1.2), (0, 0, 1))                     # r: the last ring, still open
mid = np.mean([c.V[i] for i in r], 0); out = lambda p: (p - mid) / np.linalg.norm(p - mid)
last = c.bridge_new(r, [c.closest(p + 0.55 * (tip - p) + 0.012 * out(p)) for p in (c.V[i] for i in r)]); c.cap8(last, tip)
hole, = c.cut_out(lambda p: p[1] < -0.01 and abs(p[0] - 0.08) < 0.04 and 0.98 < p[2] < 1.06)     # the 2 x 2 faces over the hollow: a loop of 8
rough = [c.front(x, z) for x, z in ((0.108, 1.02), (0.099, 1.052), (0.08, 1.065), (0.061, 1.052), (0.052, 1.02), (0.061, 0.988), (0.08, 0.975), (0.099, 0.988))]
line = np.array([c.front(*p[[0, 2]]) for p in c.spread(rough, 48, closed=True)])                 # on the lip's crest, round once
mid = line.mean(0); rim = [c.add(p) for p in c.spread(line, 8, closed=True)]                         # not pinned
floor = [c.add(c.front(*(mid + 0.6 * (c.V[i] - mid))[[0, 2]])) for i in rim]
c.join(hole, rim); c.join(rim, floor); c.cap8(floor, c.front(*mid[[0, 2]]))
```
Take the lip's points off close-ups from the front: `c.trace(..., "ridge", closed=True)` runs back on itself where the hollow's lower side has no lip.

### Horns
Out of two cells of the crown grid. Rings in planes across the horn (z = const for a horn going up, y = const for one
sweeping back). EVEN the root's directions round the tube (`dirs` at equal angles starting from the hole's first
vertex): a hole's 3-on-top / 3-below directions make a crease along the horn. The hole's front edge becomes the
horn's top when it rises and sweeps back. Close to the extreme vertex along the horn (`c.extreme`).

### Soft parts kept as their own pieces (a comb, a wattle, a crest)
1. Cut it out: `retopo_primitives(parts=[{name, cut: [shapes], bone, extrusion, reach, near}])` -> part_<name>.ply (it
   rides `bone` by name: a wattle the Jaw, a comb the Head). Skin within 2.5 cm of it keeps its bake; holes there are filled smoothly.
2. Its own small cage: `retopo_cage(name, code, part=<name>)` (rings sliced off the whole sculpt; `low`, the pressed
   body, is in scope). Clip its base UNDER THE BODY's own surface ring by ring: `c.ring_clip(..., keep_side=((0.0,
   low.top(0, y)[2] - 0.008), (0, 1)), ...)` (a flat cut leaves it floating over a sloping crown with a dark gap). A
   lobe lying against the body (a wattle on the collar) can't be parted by a slice: rings from its own cut-out points
   (part_<name>.ply), idealised (an ellipse per height, smoothed along it). Code that reads `low` ties the part to that
   body: after another body is pressed, run the part's cage and press again (the bake refuses the old one).
3. `retopo_press(name, part=<name>)`; the bake picks it up (its extrusion / reach; texels within `near` of the body are
   invented: its base bakes the skin); the fill refills its CONTACT SHADOW (texels darker than 0.6 x its median: the
   splat baked the body's shadow into it).

### Props and accessories
A hard object (canister, cup, gem, button eye) is a primitive, not part of the skin: `retopo_primitives` items
`{name, type: cylinder|sphere, axis, c, R, length, bone}` (bone "Jaw" for a thing held in the teeth, else "Head" or
leave it). Measure it from x-plane cross-sections (`retopo_slices(axis="x")`). The cut (`cut` shapes, or each
primitive grown 6 mm) leaves the skin around it open: slice rings off the WHOLE sculpt (closed contours; the tools do)
while rays and the press land on the body. A ring that would land on the prop is invented as a shell just outside it.

### Messy surfaces (fur clumps, drips, wool)
Press at a COARSE level (`levels=1`: ~2 cm quads can't follow clumps), then subdivide once more UNPRESSED
(`after=1`): the form stays clean and the clumps return through the normal map (bake extrusion 2 cm, reach 4 cm).
Smoothing the sculpt first (Taubin) barely moves fur: don't.

### Seams (UVs)
Mark them on the cage (`c.seam(loop)`, `c.seam(chain, closed=False)`); Catmull-Clark keeps them. The set that worked:
down the back (crown to pelvis), every limb root + an inner line down the limb + the sole, ear and horn roots (+ an
ear's inner line), eye holes, the NECK ring (the head is its own island: the face gets texels).
The unwrap keeps lengths, not angles (a snout or a tail's end no longer shrinks to a third of the resolution), and each island
gets its share by area: a part that needs MORE texels than its size gives it is a seam decision, not a setting.

## Press (`retopo_press`)
Defaults are the ones that worked: `levels=1, relax=6, after=1` -> ~9k quads for a 0.5k-quad cage; LOD1 is the
pressed level-1 mesh (~2.3k quads, the same loops). Pressing is along normals both ways (3 cm limit): thin and
touching parts keep their own side. Folds = faces whose normal disagrees with the sculpt's there: on fur ~100 of 9k
are the clumps the form doesn't follow (fine); a cluster on a limb or face is a cage fault (a ring crossing itself, a
hole with twisted order). Look: `retopo_look(mesh="low", style="wire", centre=..., scale=...)`.
A cage whose every vertex is pinned (a designed part) is not relaxed: its outline is kept exactly, and press.json
says `relax_skipped`; give such a part `after=0` too.
`LEFT OUT` (first in the press's text, and again in the report): what the sculpt shows and your mesh does not: a horn that was
dropped, a pit or a cleft nobody drew. "The map can't reach it": no bake ray ends there (further than extrusion outside the skin or
reach - extrusion inside). "The map only shades them": walls steeper than 60 deg, 0.5% of the sculpt's longest side or more, on a skin without them.
"Lump": the sculpt stands out of your mesh there; "pit": it goes in under it (a slot drawn too wide and too shallow is both, each with its own
measure); "no mesh there": further than a tenth of the sculpt from anything built, a stretch no cage covers. press.json (a part's: part_<name>_low_press.json) holds the biggest 20 and
counts the rest. NOT FULLY CHECKED says what could not be looked at, and why; the press stands. In the report of an older bake the reach is ASSUMED.
Look at each (`retopo_look` centre=, clay, high beside low), then draw it or leave it and say so in your decisions. It doesn't look inside the mouth.
`unreached` (and `unreached_at`): pressed vertices with no sculpt within 3 cm along their normal. They stay where the cage put them and
the bake finds nothing there: move the cage nearer. `levels=0` presses a cage that is already as fine as LOD1 should be.

## Bake (`retopo_bake`)
- extrusion / reach: a smooth sculpt 0.012 / 0.03; fur, drips, a lumpy coat 0.02 / 0.04.
- Thin parts (ear and horn tips) get a second bake at 4 mm composited by a thickness mask (automatic).
- Repairs (automatic): texels whose ray found nothing, or the sculpt from behind (its far wall, through the hole an eye or
  a prop was cut out of), are filled from the nearest texels that hit it. Skin beside an eye, a prop or a cut part keeps
  what it read; only a wide miss there, and invented (pinned) skin, takes a colour diffused over the SURFACE from trusted
  skin (sRGB -> linear first), with flat normals; the mouth inside is dark and flat.
- final_cmp.jpg: the sculpt (left) beside yours (right): whole figure, back, head. Judge it: the silhouette, the
  face, the colour patches. Black smudges = a bake miss or an invented area that should be smaller.
- `head=[x, y, z]` frames the head close-up when the default (the top third's centre) misses it.

## Rig (`retopo_armature`)
This is the two-legged rig. AN ANIMAL, any number of legs, or a skeleton a game has already: `bones=[...]`, guide(topic="retopo_animals").

Joints you give (metres, LEFT side for paired joints; read them off slices and side views; inside the body, at the
joint's pivot, not on the surface): hips, spine, spine1, spine2, neck, head, head_top, clavicle, shoulder, elbow,
wrist, hand_end, hip, knee, ankle, toe, toe_end; for a mouth: jaw (the hinge, under the ear) and jaw_tip (the chin).
The rig: Mixamo bone names (`mixamorig:`), bone heat weights, half-angle helpers on shoulder and elbow (knee on request), the
clavicle taking 0.3 of an arm lift past 60 deg, a Jaw leaf bone under Head driven by the cage's jaw group, the mouth
inside on the head (+ jaw) only, empty vertices copying their nearest weighted neighbour, props parented rigidly
(eyes to Head; a held prop to Jaw), LOD1 weights copied from the full mesh. No vertex, body or LOD1, keeps more than four
bones (all a game file holds), so rigged.glb moves exactly as the rigged.blend the range of motion checks.

### A tail, ears, eyelids (optional joints)
Left out, no such bones. With the cage's groups, drawn when you build those rings (both sides in one group, share 1 on
the part, 0.5 on its root ring):
| joints | bones | cage group |
|---|---|---|
| `"tail": [[x, y, z], ...]` root to tip, any number, on or off the centre line | Tail1.. under Hips | `tail` |
| `"ears": [[x, y, z], ...]` the LEFT ear, root to tip | LeftEar1.., RightEar1.. under Head | `ear` |
| `"lids": {"upper": {"shut": 45, "wide": 15}, "lower": {...}}` the LEFT eye, either lid or both | LeftEyeLid (upper), LeftEyeLidLow, and the right ones, under Head | `lid`, `lid_low` |
Points run down the MIDDLE of the tail or ear, a joint where it should bend (3-5 for a tail). A tail or ear with neither
its group nor a piece of its own (retopo_primitives parts) is refused; a lid needs one or the other too. Where the tail's share is a half or more, the thighs have none.
A LID IS PART OF A BALL round the eyeball's centre, so that it slides over the eye: a skin fold or a half shell 3-5 % outside
the ball (retopo_press leaves these groups where you draw them, not on the sculpt, and holds their outer face at least 3 %
outside: subdividing draws a coarse shell inside),
reaching far enough back under the brow to cover the eye when it has turned down. It hinges at the centre of the eyeball
`retopo_primitives` knows, round a line from corner to corner of the eye: straight across; for an eye that faces outward a turned one,
`"axis": [0.88, 0.47, 0]` in the lids. AN EYE SET ASLANT (one corner higher) has a leaning hinge, and `c.lid`, the press and the rig all shape
the lid by it, so say it before the cage: `retopo_primitives(eyes=[{c, R, "axis": [0.87, 0, 0.5]}, {c, R}])`, from the inner corner to the outer
one, z up; the other eye gets the mirrored one. 44 degrees at most; an eye that isn't
the other's mirror image needs its own (without one its lids hinge level, and nothing says so). The joints then need no `axis`; one that leans more than 5 degrees from the eye's is refused.
`retopo_primitives` given more than one ball on a side (a bead, a highlight; a nose in the middle is on neither): `"c": [x, y, z]` in the lids says which is the
left eyeball, and `"R"` too where two share a centre; without it the rig refuses. The right eye is the ball across from it, and need be no exact mirror image.
A straight brow slanting over a level eye is no slanted eye: go by the eye's own corners.
`shut` / `wide` are degrees from rest, 45 and 15 if left out. Where the lid check still shows ball under the shut lid's edge, a `shut` of a degree or two more
closes it (47 on a big ball). In the game a POSITIVE turn about the bone's own x shuts any lid, upper or lower,
left or right. Give the whole lid share 1: skin shared with the head is drawn into the ball as it turns, so let the
hand-over lie off the ball. Its colour is the sculpt's nearest skin; the ball behind it keeps the sculpt's own eyeball colour (else
the nearest on the ball), so opening wide shows eye, not skin: look at both. A lid that is its own piece: `retopo_primitives(parts=[{"name": "lid_L", "cut": [...], "bone": "LeftEyeLid"}])`,
its cage a CLOSED half shell (an outer face, a lining 3 % inside the ball, a rim joining them): retopo_press leaves all of it on its ball.

### Weighting passes (automatic, in order)
Bone heat, then: half-angle helpers (shoulder, elbow, knee); the jaw from the cage's group (what bone heat gave the
jaw beyond it goes to Head); feather fingers by geometry (tents along the tip, gaussians across the finger lanes: bone
heat blurs them into each other); head_only to Head; SHOULDERS NEVER OWN THE MIDLINE (a clavicle's weight fades to
Spine2 from 15 % to 60 % of the shoulder's |x|: bone heat gave a chin on the chest to both clavicles); `neck_ramp`; tail, ears, lids;
empty vertices from their nearest neighbour; every short total normalised to 1; four bones a vertex. All of it runs on a
copy welded along the UV seams, so a seam's two sides hold the same weights and never open.
FOUR BONES: the spine's share (and clavicle + shoulder + arm's) goes to the two bones either side of its mean place; what
a dropped bone held goes to the kept bones that move that vertex most alike in the standard poses; the skin round it is
evened out.
OVER ALL POSES (round the four-bone limit): the shares are worked out with every standard pose, and its mirror image, at once: edges keep their length,
no triangle turns over, folds stay round, the belly keeps its thickness under a raised thigh. Lips keep their drawn jaw share all but where a triangle would turn over. The
answer's `turned_over_before` / `turned_over` count it: aim for 0; a handful can be left in
the extreme leg poses, and `retopo_rom` says which poses and how many show. No knob to set: look there, then at the cage's loops. `skin.over_4_before` in the answer: how many
vertices had more.
NO NECK (a hen, a blob): give joints `"neck_ramp": [z0, z1]` (the collar band): Spine2 / Neck / Head are re-laid by
height over it so a head turn twists softly through the collar instead of creasing one row. Its head_turn_60 still
counts ~240 stretched edges: pure twist shear (r 0.24 m x 60 deg over 20 cm), it reads fine; 60 deg is a neckless
body's design limit.

### A racer's grip on a wheel
Joints `"wheel": {"c": [x, y, z], "r": radius, "tilt": deg}`, `"grip_deg"` (where on the rim, from 3 o'clock) and
`"fingers"`: retopo_rom adds `wheel_grip`, solved by two-bone IK (each wrist just outside its grip point, elbow out and
down, the hand aimed over the rim) and a search over the fingers' curl (the tips nearest the rim's centre line); the
wheel is drawn only in that pose. Never hand-set grip angles.

## Range of motion (`retopo_rom`)
(A skeleton given as `bones` has poses of its own: guide(topic="retopo_animals").)
EVERY ARM POSE IS AIMED (a direction in the world, not a turn from the bind), so an A-pose bind and an arms-down bind
are asked for the same motion; arms_down (reposed characters only) aims each arm back where the concept drew it.
`poses=["attach"]` runs the attachment test (arms_up_150, arms_down, arms_forward_90, knee_up_100, crouch,
head_turn_60): on the FIRST pressed cage, rigged without a bake. (Before 2026-12-21 arms_side_80, arms_forward_90,
arms_back_40 and elbows_120 turned from the bind: an A-posed character's numbers from then need a rerun.)
20 standard poses: rest, arms_side_80, arms_up_150, arms_forward_90, arms_back_40, elbows_120, leg_forward_80, knee_up_100,
leg_back_35, leg_side_40, crouch, spine_forward_40, spine_side_30, spine_twist_45, head_turn_60, head_turn_back_60,
sit, sit_head_turn (the driving seat), head_down_up, mouth_open_20. The director's limits: arms "up" means each arm AIMED 30 deg off vertical, out to the side, not
straighter (that clips the head; these characters don't need it).
What the two references reached (squashed / stretched edges of ~18k):
| pose | Scraps (thin legs) | Mabel (stubby legs, huge head) |
|---|---|---|
| arms_side_80 | 0 / 0 | 0 / 13 |
| arms_up_150 | 20 / 54 | 24 / 51 |
| elbows_120 | 17 / 0 | 39 / 11 |
| knee_up_100 | 34 / 2 | 133 / 29 |
| crouch | 49 / 0 | 183 / 24 |
| head_turn_60 | 2 / 0 | 13 / 55 |
`turned_over` (`turned_over_seen`: not hidden in a crease; `lod1_turned_over`): triangles inside out against the bones' own turn. Aim
for 0 in every pose; a handful can be left in an extreme leg pose: look at them there, they may show; `folds` compares a face with its neighbours and misses a patch that turned over whole.
`seam_gap_mm` (and LOD1's) is how far a UV seam opens in that pose: 0, always; anything else is a slit in the skin (a rig
from before 2026-12-22, or weights edited by hand on one side of a seam: run retopo_armature again). A line "more than four
bones" means the same: the shipped file moves differently from these pictures.
mouth_open_20's few hundred "stretched" edges are the mouth bag opening: expected. Read the close-ups, not only the
counts: a red band across a joint's crease (knee, elbow) is compression and reads as a crease; a red tear at an
armpit or a lip corner is a fault. Stubby legs crease at the knee whatever the weights (Mabel): accept or rebuild
the leg's loops; huge heads stretch the shoulders in arms_up.
LIMITS ARE PER CHARACTER, not one human table: a short wing paddle can't do elbows_120 (the stretch sits on 0.7 mm
edges at the wing root), a neckless body turns its head 60 deg at most. Run the poses the character really needs,
with its own angles (your own poses, below), and say which standard ones you dropped and why.
With a tail: tail_up_90, tail_side_90, sit_tail_up; with ears: ears_back_40, ears_down_40; with lids: lids_half, lids_shut,
lids_wide, and THE LID CHECK (close_lids.jpg + `LIDS` lines): how much of each eyeball shows at rest, half shut, shut and
wide (from five directions round its gaze), and how far the lid sinks into the ball or lifts off it. Aim for 0 % shut, more
than rest when wide, 0 mm sunk or lifted. A fault is followed by its cause and what to change: an angle in the joints (rig again) or
the lid's skin in the cage (press, bake again). It measures the full mesh, not LOD1; look at the pictures for the lid's line.
Your own poses: `poses=["rest", "arms_up_150", {"wave": [["LeftArm", "aim", [0.5, -0.3, 0.8]],
["LeftForeArm", [1, 0, 0], -60]]}]` (a bone, a world axis and degrees, or "aim" and a direction; the clavicle
share and the half-angle helpers are added for you) and close-ups `close={"wave": {"view": [-0.6, -1, 0.2],
"target": [x, y, z], "scale": 0.3}}` ("wave#2" for a second view of a pose).
Fix at the cause: an armpit tearing or a pinched shoulder = an ATTACHMENT fault (the shoulder root too small or too
low, the armpit not invented under the arm): fixed in the cage, never in the weights; a thigh dragging belly skin on
knee_up (a web) = an attachment fault too (a hip loop as the leg's root: use a pelvis floor, or move the crotch); a mouth corner tearing = jaw weights missing the 0.5
corners. Weight knobs (global smoothing, limb fades, a hip helper) made every one of these worse.

## Gotchas (each cost a round)
- A closed cage's facing: Blender's recalc guesses inward on some cages; the press re-winds and checks the SIGNED
  VOLUME. Your fused input must have positive volume (retopo_start says).
- Slice the WHOLE sculpt for rings; a cut one (props removed) has open contours (dropped).
- Colour diffusion: the bake's pixels are sRGB; emission is linear: convert before mixing.
- glTF import packs its images: reloading doesn't take; load the file and swap it into the nodes.
- glTF import splits vertices at UV seams: import with merge_vertices=True, and weld by place
  before weighting: it leaves the doubles whose normals differ (Duvet: 228), and those seams tore.
- Bone heat already makes a vertex group named after the Jaw bone: reuse it; a second "Jaw.001" is never driven.
- Un-subdividing triangles for a LOD leaves speckles: LOD1 is the coarse pressed mesh with its own unwrap and bake.
  What its rays miss, or find deep inside the head (a lid), it copies from the finished full mesh: look at LOD1's pictures too.
- Nearest-point pressing folds thin cupped ears and touching armpits: press along normals.
- Texture-space filling pulls colour from unrelated UV neighbours (shards): fill on the surface.
- final.glb / rigged.glb hold LOD1 on top of LOD0: every render but LOD1's own must hide the lod objects, or LOD1's
  bake z-fights through as black "shards" (the dark shards seen on Scraps' lips were this). The tools do.
- A bake ray that meets the sculpt from BEHIND reads its dark interior: coverage counts it as a miss (the tools do);
  colour is spread into invented skin only from skin the bake truly hit.
- An AIMED bone is aimed from its CURRENT direction at pose time (its parent may have moved) and takes no clavicle
  share (that pulls an aimed arm inward); its helper turns half the aim.

## Dead ends
Weight smoothing over the whole body; raising the hips; a thigh-weight fade by distance; a hip half-angle helper
(5 x stretches); Taubin smoothing of fur; a flat copy of the closed slit as the mouth bag; a half-hip loop as a thin
leg's root; ring fitting from a skeleton chain (the old quad-retopo); a rule engine deriving loops from a description
(loop-plan): both replaced by this.

## Not covered yet (extension points)
Wings (Hettie, The Major): rigged as arms + finger chains (above); a wing's own loop layout beyond ring_clip
contours is untested (Hettie is in progress in the oxidegen spike). Soft parts' own cages (comb, wattle), a beak's
mouth split along its mid-line, and toes: in progress there too. Hard-surface props and vehicles (the karts): a different press (no relax across hard edges) and a vehicle rig;
not this path. Hands with fingers: a hand ring + finger holes like an ear's, untested.

## Tool reference

### `retopo_start`
`retopo_start(name, mesh, concept=None, align=True, four_legged=None)` (four_legged=True for an animal on four legs: guide(topic="retopo_animals")): name is the character (folder `<HIFIPUSHIE_HOME>/retopo/<name>`; a path
with "/" is used as is). mesh: the fused sculpt PLY (oxidegen make_point_cloud's mesh_ply). concept: the image. Returns
the concept, a gridded front / side / top sheet, the input check (vertices, bounds, height, signed volume, open edges,
parts, mirror error; `faults` must be empty or explained).
The folder: `state.json` says which sculpt is current, and what each was made from and how; `<id>/high.ply` is a sculpt
(id: its content), read-only, never changed; beside it lies everything made from it. start, clean and repose each make a
new sculpt and switch to it: its folder begins empty, while the one before keeps its props, cages and passes (the answer
says where: `previous_sculpt`). retopo_start with an earlier sculpt's file goes back to it as it was. Any later tool
refuses a file made from another cage, bake or rig than the one there now, and names the tool to run again. To edit a
sculpt by hand, save it elsewhere and retopo_start on that. A folder from before 2026-12-21 (high.ply at its top) is
refused: start under a new name.

### `retopo_look`
`retopo_look(name, mesh="high", views=["front","side","top"], centre=None, scale=None, step=0.05, style="colour",
over=None)`: mesh high | body | cage | low | lod1 | final; views front, back, side (from its left: faces left),
side_r, top, below, 3q, 3qr; centre [x, y, z] and scale (the view's width) frame a part; step the grid spacing;
style colour (vertex colours / textures) | clay | wire; over "cage" draws the cage in red. Grid labels are
coordinates.

### `retopo_slices`
`retopo_slices(name, axis="z", at=[...], mesh="high")`: planes z = const (horizontal; in-plane x across, y up the
sheet) or x / y = const; every region with centroid, ranges, area (cm2), holes, largest first, and one sheet with the
outlines in colour per plane. Use the centroids as rings' `pick` and `centre`.

### `retopo_fit`
`retopo_fit(name, near, radius, rgb=None, tol=60)`: least-squares sphere through the sculpt's vertices within radius
of near (and coloured within tol of rgb 0-255: pick an eye's white or yellow). Returns c, R, rms (rms under ~1.5 mm:
it is a ball).

### `retopo_primitives`
`retopo_primitives(name, eyes=[{c, R, axis}], items=[{name, type, axis, c, R, length, bone}], cut=None, margin=0.006,
parts=[{name, cut: [shapes], bone}], body=None)`: writes props.json, high_body.ply (what the cut shapes leave of the body) and part_<name>.ply per part. Shells of their own in the sculpt (horns, teeth) are dropped unless you act: DROPPED, first in the text,
names each with a cut to paste that takes the whole piece and nothing else; settle every one (a part, a primitive, or left out knowingly). cut shapes: {type: sphere, c, R} or
{type: cylinder, axis, c, R, span: [lo, hi] along the axis, bounds: {"y": [lo, hi]} optional}: every triangle whose middle is inside; or
{type: shell, at: [x, y, z]}: the whole loose piece with the skin at that point, every triangle of it and none of the body (refused when that
skin is the body's, when `at` is further than 1% of the sculpt's size from any, or where two pieces touch: a point there names neither). A part without a name (or with one over 40 bytes), or whose cut keeps nothing, is refused;
a refused call changes nothing. Shows the body.
Which piece is the body: the connected piece of the sculpt, as it came, that has both most surface and most triangles; the text says which, with its size.
- "which piece is the body?" (nothing was changed; retopo_start says NOT SETTLED): the two measures name different pieces, a character on a floor of a few big
  triangles, or beside a small prop meshed very finely. Both are named with size, place, triangles, surface and a point. Look (`retopo_look` mesh=high), then
  make the same call with `body=` the character's point, and give it in every later call too. Asked of "the pieces your cuts split the body into": the same, or shrink the cuts.
- `body=[x, y, z]`, a point on the body's skin, goes over both measures, always, and is kept in props.json. Of a body your cuts split, it keeps the piece the point is on.
- Both measures can name the wrong piece (a floor or backdrop as finely meshed as the character, a cloak round it), and then nobody asks: read the first
  DROPPED line and look at the picture. NOT OBVIOUS: a dropped piece has half the kept one's surface or triangles, or stands taller: if that one is the character, `body=` the point given.
- NOT a scrap: your cuts went right through the body and much is lost with the smaller side: shrink them, or `body=` that side. "Next to nothing of the body is left": the cuts took it all but a crumb.

### `retopo_cage`
`retopo_cage(name, code, part=None)`: code is Python run with: `c` (the Cage), `s` (the body sculpt), `full` (the whole sculpt), `low` (the pressed body, if any),
`props` (props.json), `az`, `X`, `Y`, `Z`, `np`, `math`, `fit_sphere`, `repose` (after retopo_repose, else None). Cage API:
- vertices: `c.add(p)`, `c.put(i, p)`, `c.pin(i | [i...])`, `c.V[i]`
- sculpt: `c.front(x, z)`, `c.top(x, y)`, `c.bottom(x, y)`, `c.crease(x, z_lo, z_hi)`, `c.hit(origin, d, last=False)`, `c.closest(p)`,
  `c.centre_of(z, pick)`, `c.extreme(lo, hi, direction)`; `s.slice(origin, normal, u, v)` -> regions (`.centroid`,
  `.area`, `.exterior`, `.contains(p)`, `.ray_exit(c, d)`), `s.normal_at(p)`
- rings: `c.hring(z, dirs, centre=None, pick=(0, 0))`, `c.ring(origin, normal, u, v, dirs, centre2d, pick2d)`,
  `c.ring_even(origin, normal, u, v, n, pick2d, start_dir, ccw=True)`, `c.ring_clip(origin, normal, u, v, n,
  keep_side=((x, y), (nx, ny)), pick2d, start_dir, ccw=True, pin_inner=True)`, `c.dirs_from(loop, centre_xy, axes=(0, 1))`,
  `c.inset(loop, centre_xz, scale)`, `c.snap_to_sphere(loop, centre, R, axis, theta_deg)` (points),
  `c.tracks(hole, ring0, down, pinned_out=None, n=2)` (rings), `c.limb_root(hole, target, steps=3, push=None,
  bulge=0.0, outer=None, min_x=None, pin=True)` (rings, bridged from the hole: a limb grown flush out of its socket)
- faces: `c.bridge(a, b, skip=())`, `c.bridge_new(prev, points, pin=False)`, `c.quad(a, b, c, d)`,
  `c.cap_grid(loop, nx, ny, interior)` -> {(i, j): vertex}, `c.fill(grid, nx, ny, holes=())`, `c.cap6(r)`,
  `c.cap8(r, centre_point, pin=False)`, `c.close_to(r, tip_point)`
- `c.split(path, offset=(0, 0, 0.0015))` -> {vertex: upper copy}, `c.bag(opening, rings)` -> (rings, cap): each ring
  `(shrink, depth, height)` = width as a fraction of the opening's, metres behind it (deeper each ring), FULL height
  in metres (checked),
  `c.extreme_cone(origin, direction, deg=12, min_dist=0.03, box=None)`, `c.close_small(ring4, tip)`
- `c.mouth(r1, r2, lip=[1, 2, 3], gap=0.0005, bag=((0.95, 0.005, 0.0015), (0.75, 0.018, 0.016), (0.5, 0.04,
  0.022)), jaw_extra=[])`
- `c.follow(name, loop, line, closed=False, within=0.004)`: loop (vertices, each joined to the next by an edge) is meant to lie on line
  (points [x, y, z] in order). `lines_unpressed` here and `lines` in `retopo_press`: strays_mm and where (at), line_without_rim_mm
  (the line runs on where the loop doesn't) and where (line_at), each drawn point's distance; a note when over `within` (metres)
- lines off the sculpt: `c.trace(points, kind="ridge" | "valley", closed=False, size=0.004, reach=0.008, name=None)`: points [x, y, z] in
  order (closed: don't repeat the first), a dense line back; size: the patch the bend is read over, reach: how far off the edge a point may be.
  `c.meets(centre, R, gap=0.003)`: the closed line in front of the ball where the skin stands `gap` off it, from its outer corner, up first.
  `c.spread(line, n, closed=False, at=())`: n points; open keeps both ends, closed starts at at[0]
- between loops: `c.loops(a, b, at=(0.33, 0.67), hold=(), pin=False)`: a the coarser or equal; `at` fractions of the way from a along the skin,
  `hold` metres from b, furthest first; returns the rings. `c.join(a, b, pin=False)`: either may be the finer; returns the vertices it added. Both find
  where the loops start on each other and which way they run
- `c.slide(loop, line)`: a hole's vertices evenly onto a closed line; the loop may be ragged or cross itself, none of it pinned
- `c.even(ids, rounds=5)`: free vertices toward the middle of their neighbours along the skin: the rings beside a slid hole, or its slivers show in low detail
- `c.loops(..., coarse=k)`: the first k rings keep the first loop's count. Use it when that loop lies in a crease (under a chin): the small quads that change the count fold there
- `c.cut_out(pick)`: pick(p) True for a face's middle, or a set of vertices (every face that touches one); returns the loops round what is
  left open, longest first (at the mesh's own border the loop runs along the border)
- `c.slot(line, width=None)`: the edges down a narrow cleft's floor open to three columns, lip | floor | lip; `line` its vertices in order, 4 or more; `width` metres, lip to
  lip at most; returns (left lips, right lips) as one goes along the line on the skin. Groups, pins, seams and followed lines go with it. Refused, the cage as it was: a line
  that isn't joined, meets itself, turns back or lies on a border, faces that are no quads, no cleft there, a second call
- `c.land(i | [i...])`: pinned vertices that come out where they are at this call; how far they miss is in the notes when over 1 mm
- `c.levels = 1`: the `levels` you will press with; `c.land` allows for it
- `c.seam(loop, closed=True)`, `c.groups[name] = {vertex: weight} | {vertices}` (jaw, mouth_inside, freeze, head_only; tail, ear, lid, lid_low); `c.loops`, `c.join` and `c.lid` turn a set into
  {vertex: weight} when a new vertex takes only a share of it: add to it by `c.groups[name] = {**dict.fromkeys(old, 1.0), v: 1.0}`, not `.add`
  A group may have any name of your own but a few the tools, Blender or a mesh file use ("press", "m", "x", ...): the cage is refused and says which.
Refused (nothing saved past the code) when edges are open, non-manifold, or a face isn't 4 distinct vertices. Notes
(not refusals): inconsistent winding (the press fixes it), quads folded across a diagonal (look at them).

### `retopo_press`
`retopo_press(name, levels=1, relax=6, after=1, part=None)`: see Press (part: a separate part's cage, no LOD1). Returns cage volume, LOD1 quads, low quads, folds (and
where), `left_out` (what the build does not carry), `unreached` (vertices with no sculpt within the press's reach, and `unreached_at`: 0, or bring the cage closer there), invented vertices, `lines` (each `c.follow` loop on the pressed mesh: how far off its line, where); a sheet of the cage over the sculpt and the low mesh, 4 views.

### `retopo_measure`
`retopo_measure(name, what, point=None, direction=None, lo=None, hi=None, radius=0.01, mesh="high")`: what "extreme"
(lo, hi: the box corners; direction: the vertex furthest that way inside it; a horn / ear tip), "ray" (point,
direction: every hit, nearest first, with its distance), "thickness" (point: from the nearest surface point inward
along its normal to the far side), "colour" (point, radius: the mean vertex colour, 0-255).

### `retopo_check`
`retopo_check(name, what="low")`: "input" (as retopo_start), "cage" (as retopo_cage's refusal), "low" (the press's
numbers + the low mesh's volume and open edges).

### `retopo_fit_cylinder`
`retopo_fit_cylinder(name, axis, at, pick)`: axis x | y | z; at: stations along it (inside the prop); pick: a point in
the section's plane near the prop's centre (axis x: (y, z); y: (x, z); z: (x, y)). Returns c, R, R_spread and every
slice's circle (centre, R, rms): stations whose R departs from the rest are past the cylinder's ends (or a rim:
a second, wider cylinder).

### `retopo_bake`
`retopo_bake(name, res=2048, extrusion=0.012, reach=0.03, thin_extrusion=0.004, thin_reach=0.015)`: see Bake. Writes
the raw maps and masks and low_uv.glb; ~3 minutes on the CPU. Shows the raw colour and normal maps.

### `retopo_fill`
`retopo_fill(name)`: repairs every baked tag (low, lod1, each prop) into filled/ (the bake's own maps stay raw); returns
the misses and invented texels per tag. retopo_assemble needs it: raw maps are never assembled.

### `retopo_assemble`
`retopo_assemble(name)`: the repaired maps into low_uv.glb -> final.glb (body, props, LOD1); renders final_cmp.jpg
(sculpt left, yours right: whole figure 3/4, back, head).

### `retopo_compare`
`retopo_compare(name, result="final.glb", views=None, head=None)`: result final.glb | rigged.glb | lod1_rigged.glb |
low.ply (clay); views [{name, view: [dx, dy, dz] (from the target toward the camera), target: [x, y, z], scale}];
head frames the standard head view.

### `retopo_clean`
`retopo_clean(name, colour_from=None, smooth=0, keep=None, fade=0.01)`: before retopo_repose (a repose is undone:
`repose_undone` has its numbers, call it again) and retopo_primitives (the new sculpt has none). Seconds. Colour: each vertex on the other side takes the colour of
the source side's vertex nearest its mirror point, blended over 1.2 cm at the middle (`side_difference_rgb`: the mean RGB
difference between the sides before and after). Smooth: Taubin (no volume loss): 400 rounds clear pits of about 1 cm on
a 3 mm mesh and keep snouts, ears and hooves; small raised eyes and nail grooves soften: put `keep` spheres on them.
Always starts from the sculpt as it came, so a second call never smooths twice.

### `retopo_repose`
`retopo_repose(name, pivot, hands, cut, radius, theta=65, reach=0.03)`: see "Bind in an A-pose". Seconds. Before
retopo_primitives and the cage: the turned sculpt starts with none. Returns per side `moved_vertices`, `box`, `carried`,
`left_behind`, `own_part`; `cut_faces`, `holes_closed` (two per loop), `rebuilt_vertices`, a `warning`, and a clay
front / side / top sheet. The rebuilt skin takes its colour from the rim round it: run retopo_clean first, and look at
the sides if the character is patterned there (a soft shade of the old join can stay).

### `retopo_armature`
`retopo_armature(name, joints=None, helpers=["Arm","ForeArm"], bones=None, mesh=None, rides=None, facing="+z")`: `joints` for two legs, `bones` (with
mesh, rides, facing) for anything else: guide(topic="retopo_animals"). `joints`: see Rig (optional joints: jaw + jaw_tip, fingers, neck_ramp, tail,
ears, lids). ~1 minute. Rigs final.glb, else low_uv.glb
(the raw bake: a trial only, with a `warning`; retopo_lod and retopo_report refuse it), when made from the low.ply there
now; else the pressed cage itself (low.ply, its pressed parts and lod1.ply: the EARLY rig for the
attachment test, no UVs). Writes rigged.glb, rigged.blend, rig.json (bones, helpers, jaw vertices, which bone holds
each prop, LOD1 weights, the repose bind, `early`).

### `retopo_rom`
`retopo_rom(name, poses=None, clavicle=0.3, close=None, close_ups=True)`: see Range of motion; `"attach"` in poses
expands to the attachment test; clavicle is the share for your own upper-limb poses given as a TURN (aimed ones take none). On an
early rig the answer says `early_rig`; retopo_lod and retopo_report refuse an early rig, a rig of the raw bake (low_uv.glb) or one of another final.glb;
retopo_rom refuses a rig of an older press. ~2-4 minutes. Returns
the ROM sheet (every pose, front + 3/4), the standard close-ups, the mouth close-ups, your close-ups, the numbers.

### `retopo_lod`
`retopo_lod(name)`: LOD1 (the pressed coarse mesh, its own 1K bake, weights copied from the full mesh) with the rig
and props -> lod1_rigged.glb; a picture of it.

### `retopo_report`
`retopo_report(name, decisions, out_dir=None)`: decisions is your log in markdown (what you read off the sculpt, every
loop decision and its reason, each look and what you changed after it, what is still wrong and why). Copies the
deliverables (final.glb, rigged.glb, sheets, numbers, every cage version; default `report/` in the current sculpt's
folder) and writes report.md, which opens with what is LEFT OUT by the reach the bake really had. Refused unless the final, rig, ROM and LOD all come from the cage there now.
