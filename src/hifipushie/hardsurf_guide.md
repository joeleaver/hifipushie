# Hard surface from the point cloud (hardsurf_*)

A concept image becomes a point cloud (oxidegen `make_point_cloud`: Gaussian splats, rendered from 50 views and fused
into a closed mesh). For a CHARACTER you press a cage onto that sculpt (retopo_*). For HARD SURFACE (props, vehicles,
furniture, machines, buildings) you don't: the sculpt is lumpy (3 mm voxels, splat noise), and pressing re-imports the
lumps. A hard-surface artist **measures and idealises**: fits clean primitives to the sculpt, then bakes the colour and
the real detail onto them. Worked example: guide(topic="hardsurf_example") (Hettie's crate kart, Braynard Racing).

## The flow
1. `hardsurf_start` (fused mesh, the renders' views.npz, the concept) -> `hardsurf_frame`: stand it on its footprint,
   square it up, scale to ONE dimension you know (an overall length, a wheelbase, a table height). Check the views:
   the front must face -y. A near-square footprint is warned: give `yaw0` (PCA can't pick the long axis).
2. READ the sculpt against the concept, part by part (`hardsurf_look` with centre/scale for close-ups, `hardsurf_vote`).
   Name every part a modeller would make separately: things that turn, move, or are made of a different material.
3. FIT each part (`hardsurf_fit`):
   - **turned** (anything round about an axis: wheels, cans, bottles, knobs, posts, lamps). The revolution vote throws
     out whatever touches it at a few angles and averages the noise round the turn.
   - **sweep** (a slab: seats, planks, walls, signs, panels): read a `hardsurf_vote` width vote, draw the profile off it
     (or the biggest region of it), sweep it across the width with quarter-round sides; `side` blends a second profile
     over the outer part (bolsters, raised rims).
   - **outline_tube** (a frame round a floor), **trace** (a tube's centreline + radius), **ring** (a rim's centre +
     radius), **part** (boxes, plates, 3D plates, tori, `radial` arrays for lugs / studs / rivets / teeth).
4. `hardsurf_build` -> each part's distance from the sculpt. `hardsurf_check` -> FLOATING groups (attach them) and
   overlapping pairs (read them). Look beside the sculpt, then beside the concept.
5. `hardsurf_bake` (one atlas; colour projected from the renders) -> `hardsurf_rig` (rigid joints, numeric tests).
6. Log every call where the sculpt and the concept (or the game) disagree: `hardsurf_disagree`.

## What the sculpt gets wrong (read it, don't trust it)
- **Fused splats fill under floors** down to the ground (shadow/occlusion): read the floor's TOP, model a floor.
- **Splats invent and exaggerate** where the concept is unclear: an extra part lying on the ground behind a vehicle, a
  sign 25 % too tall, a round bar bulged to a deep oval. Concepts are pictures, not specs either: the artist owns the
  call (clearances, hitbox, what's there), and logs it.
- **Small hard detail is 1-3 voxels**: bolts, lugs, slots, rivets, thin rods survive only as blurry colour. Model them
  as parts (`radial`, small tubes) or fuse finer where it matters (crop the splat round the part, fuse at 1-2 mm).
- **Non-round parts, and shells thinner than ~2 voxels or noisy, fail the revolution vote** (a fused bell's mouth
  votes 0.2-0.5; lugs average away; a round 6 mm cup wall is fine): `turned` warns over 30 % weak votes; read the vote
  map and draw the profile by hand.
- Touching parts merge in a vote (a crate wall reads wider because the tyre is in the same section): crop windows.

## Colour and detail
- Colour comes from the point cloud's RENDERS (768 px), not the fused vertex colours (3 mm, dull): projected at the
  sculpt point each texel covers (a wide transfer bake finds it), depth-tested, weighted by how square-on the view is.
  Typical: 70-87 % of texels projected, the rest vertex colour + push-pull fill.
- A part you MOVE off the sculpt (a crate wall back 7 cm, an axle forward) keeps `bake_offset` = measured - placed:
  it bakes where the sculpt has it. Without it, it projects whatever is behind (black).
- Metals carry the generator's lighting and dark smears: `clean` (default 0.45 for metal >= 0.5) pulls them to their
  median colour and lifts the smears. Set `nmap` low (0.3-0.5) on clean metal and tubes: the sculpt's lumps are noise.

## Rig (rigid parts)
Joints are hinges, spinners and sliders at a pivot about an axis; `follows` links one to another by a ratio (a second
door, a gear train, a steering wheel turning 3.3x its road wheels). The tests are NUMBERS: each moved part turned by the
expected angle about the expected axis (a sign error shows here), and the CLEAR range (the largest value before the
moved parts cross the rest). A range blocked at rest means the parts already cross: fix the model, not the range.

## Checking yourself
- Overlays and comparisons share ONE camera (frame them by the sculpt), and LOD copies are hidden in renders.
- Clean is not right: put every result beside the concept and the sculpt.

## Tool reference

### `hardsurf_start`
hardsurf_start(name, mesh, views=None, concept=None)

Start a hard-surface object: copy the fused mesh (closed PLY), the point cloud's renders (views.npz: colour
is projected from them at bake) and the concept into its folder; refuses an open or inside-out mesh.

### `hardsurf_frame`
hardsurf_frame(name, up="y", contact_h=0.06, contacts=None, exclude_centre=None, yaw="pca", yaw0=None, scale=None, flip=False)

Square the fused mesh up on its ground footprint: contacts = the regions contact_h over its lowest point (keep
the N biggest with `contacts`; `exclude_centre` drops ones within that |x| after the first turn); yaw "pca" |
"pairs" (left/right contact pairs) | degrees; `yaw0` the first turn when the footprint is near square (warned);
scale {"extent": "y", "value": 1.3} or {"pair_gap": 0.82}; flip if the front came out at +y.

### `hardsurf_look`
hardsurf_look(name, mesh="high", views=None, centre=None, scale=None, step=0.05, style="colour")

Gridded orthographic views of the framed fused mesh (mesh="high") or the built parts (mesh="parts.glb") to read positions off (same
viewer as retopo_look: views front|back|side|side_r|top|below|3q; centre + scale frame a part).

### `hardsurf_vote`
hardsurf_vote(name, kind, axis, origin=None, t=None, rmax=0.2, values=None, window=None, step=0.006, angles=36)

The evidence as text you can read: kind "turned" (cells (t along axis, r from it) solid at most of `angles`
directions round origin/axis, t=[t0,t1]) or "width" (a profile: sections at `values` along axis "x"|"y"|"z" over
window [a0,a1,b0,b1] of the other two axes, voted). '#' > 0.7, '+' > 0.5, '.' > 0.2. Draw profiles off it.

### `hardsurf_fit`
hardsurf_fit(name, kind, part)

Fit a part to the fused mesh and add it to parts.json (a part with the same name is replaced). kind:
"turned" {name, origin, axis, t0, t1, rmax, [step, angles, keep, tol], + part keys}: a lathe part from the
  revolution vote (warns when the vote is weak: thin shell / not round -> draw the profile, kind "part");
"sweep" {name, profile [[a,b],...], x0, x1, [axis "x", round_r, side (2nd profile), side_from, n]}: a slab;
"outline_tube" {name, axis, value, window, r}: a tube round a plane's biggest outline pulled in by r (a frame);
"trace" {start, direction}: measure a tube's centreline + radius (returns it; add it as kind "part");
"ring" {centre, normal, [rmin, rmax]}: a ring's centre + radius (wheels, rims; returns it);
"part" {any part dict, hardsurf_parts.TYPES}: add a part you wrote (boxes, plates, radial lugs / studs ...).

### `hardsurf_build`
hardsurf_build(name, drop=None)

Mesh every part (one object each, artist seams) and report each part's distance from the fused mesh (median /
95th percentile, mm): far parts are invented on purpose (fine) or misplaced (look). `drop` removes parts first.

### `hardsurf_check`
hardsurf_check(name, glb="parts.glb", touch=0.004)

Game-ready checks as numbers: FLOATING groups (parts touching nothing within `touch`; attach them: a post, a
batten, a longer axle) and OVERLAPPING pairs (read them: an axle in its hub is meant).

### `hardsurf_bake`
hardsurf_bake(name, res=2048, depth_tol=0.012)

Bake every part into one atlas: colour PROJECTED from the point cloud's renders at the fused-mesh point each texel
covers (vertex-colour fallback where no render sees it, push-pull fill, metals cleaned), normals from the fused mesh per part
`nmap`. Needs the renders: hardsurf_start's `views` (views.npz), refused without.

### `hardsurf_rig`
hardsurf_rig(name, joints, lod_ratio=0.35)

Rigid-parts rig + numeric tests. joints: [{name, kind hinge|spinner|slider, parts, pivot, axis, parent,
range [lo, hi] (deg / m), follows {joint, ratio} (linked: doors, gears, a steering link), static}]. Reports each
joint's turns (angle / axis / sign) and its CLEAR range (largest values before the moved parts cross the rest).

### `hardsurf_disagree`
hardsurf_disagree(name, where, sculpt_says, concept_says, call)

Log a place where the fused mesh and the concept (or the game) disagree, and the call you made. The fused mesh
is evidence, not the spec: splats invent parts, bulge bars, fill under floors.
