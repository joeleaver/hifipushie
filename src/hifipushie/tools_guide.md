# hifipushie tools: the core, find_tool / call_tool, and the core reference

Read the playbook (guide(topic="")) and the domain's guide before working: each starts with describing the reference.

The server registers a small core natively (guide, find_tool, call_tool, list_models, get_model, kit_reference,
put_model, edit_model, look, check, measure, history, revert, review_view). Every other tool runs through
`call_tool(name, args)`, in any host: clients don't refresh their tool list mid-session, so tools are never switched
on later. `find_tool("<what you want to do>")` ranks every tool and gives its purpose, parameters and an example
call; `find_tool("")` lists every tool by domain. Before working in a domain, read its guide topic.

| domain | holds | full docs |
|---|---|---|
| core (native) | guide, find_tool, call_tool, list_models, get_model, kit_reference, put_model, edit_model, look, check, measure, history, revert | here |
| plan | set_plan, set_reference, compare, fit, clearance, style_check | here |
| scene | sync, pull, heavy_status, heavy_queue | here |
| export | export, export_asset, rig | here |
| human | human, measure_human, fit_human, nudge_human, human_reference, block_in_start, block_in_look, block_in_step, set_expression, lid_read, eye_ruler, face_ruler, brow_read, skin, look_skin, skin_reference, skin_from_reference, skin_project | guide(topic="human"), guide(topic="block_in"), guide(topic="skin") |
| likeness | likeness, fit_likeness, likeness_points, character_read, project_reference, texture_from_reference, reference_brief, check_references | guide(topic="likeness") |
| hair | groom_hair, tie_hair, look_hair, hair_reference, export_hair | guide(topic="hair") |
| cloth | dress_build, dress_look (tees, shirt bodies without a collar); garment_plan, body_tape, draft_pattern, pattern_parts, chain_garment, garment_details, look_chain, garment_appearance, export_garment, garment_record, pattern_check | guide(topic="cloth") |
| terrain | set_terrain, check_terrain, look_terrain, export_terrain, terrain_history | guide(topic="terrain") |
| plants | grow_plant, edit_plant, get_plant, look_plant, look_plants, plant_form, plant_reference, export_plant, wind_plant, sync_plant, plant_history, grow_stand, look_stand, export_stand | guide(topic="vegetation") |
| clutter | make_clutter, look_clutter, clutter_kit | guide(topic="clutter") |

Every tool's MCP description is the short form; its full text (parameters, behaviour, timings) is a section of the
topic named above, and guide(topic="<tool name>") returns just that section.

## Tool reference

The full documentation of this topic's tools: their MCP descriptions are the short form. guide(topic="<tool name>") returns one section. These are the core, plan, scene and export domains (non-core ones via call_tool).

### `guide`

`guide(topic='')`

The hifipushie playbook: how to work in stages (plan, blockout, secondary forms, detail), rules for
strokes and parts, how to judge renders and diagnose artifacts. Read it before modelling.
topic="terrain": the terrain vocabulary (landscapes and game levels in a level designer's words: world kinds,
basins, passes, canyons, sites, routes, walls, cover, intent checks), for set_terrain and the other terrain tools.
topic="hair": hair from a description of the hairstyle: realistic strand grooms (tied with tie_hair, loose with
groom_hair), short cuts as shells, game export (export_asset; export_hair is the hair alone); topic="hair_locks": stylised sculpted locks.
topic="dress": a tee or a shirt body without its collar in one step (dress_build, dress_look); topic="cloth": every other garment: garment_plan -> body_tape -> draft_pattern -> chain_garment ->
garment_details -> look_chain -> export_garment; garment_record shows every step.
topic="skin": human skin the way character artists texture it, in stages (base tone, colour zones, large
features, fine features, micro detail, cosmetics, shading check), with skin, look_skin and skin_reference.
topic="vegetation": trees the way vegetation artists make them (a species' habit, age and setting grown, then
limbs drawn and pruned, judged against a photo, foliage and bark, export), with grow_plant, edit_plant,
look_plant, plant_reference, export_plant and plant_history.
topic="human": whole people on ONE mesh (human(source="human")) and how to measure and fit them without breaking
what you weren't looking at: measure_human, fit_human (set measures, a solver finds the sliders), nudge_human
(move a landmark), human_reference (match named points in reference images), with integrity and side-effect
reports on every change.
topic="block_in": THE DEFAULT for a person's head from pictures: the artist block-in loop (a base of the right kind,
an eye-registered sheet beside the pictures, one small whole-face step a round, a target table, lids by measure), with
block_in_start, block_in_look, block_in_step and lid_read.
topic="tool:<name>": always that tool's section, also where a topic has the tool's name (skin, human, likeness).
Each domain topic is a short core (describe the reference first, stages, craft rules, self-review); its details
are sub-topics it names (e.g. cloth_design, vegetation_styles, hair_tied, blockin_solve, paint, rigging).
topic="clutter": the small things a terrain is scattered with (boulders, river rocks, cobbles, slabs, driftwood,
bushes, litter, reeds) as game assets in five styles, with make_clutter, look_clutter and clutter_kit.
topic="likeness": the facial-likeness checklist (forensic examiners' feature list, likeness artists' order,
anthropometry): what to look at and measure on a reference, for the likeness and fit_likeness tools.

### `find_tool`

`find_tool(query='', limit=5)`

Find the tool for a job: ranks every hifipushie tool (native or not) by word match on its name and docs, and
gives each one's purpose, parameters and an example call (non-core tools run through call_tool). query: what you
want to do, e.g. "fit a garment" ("" lists every tool by domain); limit: how many.

The order of the answer: a job that uses a domain's own words (clothes, hair, skin, a human, terrain, plants,
clutter) leads with that domain's steps in order, under its workflow line, the tool the job's verb names first
("look at the garment" -> look_chain). Outside a domain, a tool that is for the job (the job's word in its name or
its first sentence) comes before one that only mentions the word. When no tool is named for the job, the guide
leads: its "Which path" table says where an unknown subject starts.

### `list_models`

`list_models()`

List saved models.

### `get_model`

`get_model(name)`

Return a model's stored spec (JSON) plus a measurement summary.

### `kit_reference`

`kit_reference()`

Parameters and defaults for the kits (hand, face), strokes (clay, crease, flatten), paint and plans.

### `put_model`

`put_model(name, spec, note='', joins=None)`

Create a model or replace its whole spec. Missing keys get defaults. The stored plan (set_plan) is kept
unless the new spec gives one, or "plan": null to drop it. Returns a summary. joins=["ear", "tail"] adds a
join_report line per part (WARNING under 0.75: a stalk or neck), every save.
A whole worked spec to start from (a fox, a chair): guide(topic="example").

### `edit_model`

`edit_model(name, ops, note='', joins=None)`

Apply a batch of edits atomically (joins: as put_model). Ops:
{"op":"set","kind":"joints|bones|blobs|kits|strokes|paint|parts|anatomy|prefabs|instances|...","name":n,"value":{...}}
    merge fields, creates if new; a null field removes it. kind is any top-level key holding named entries.
{"op":"set_key","key":"story|style|rig|weather|...","value":v}  replace a whole top-level key; null removes it
{"op":"delete","kind":...,"name":n}
{"op":"rename","kind":...,"name":n,"to":m}  joint/bone renames update references
{"op":"move","joints":[names],"delta":[dx,dy,dz]}   shift a group of joints (e.g. a whole leg)
{"op":"scale_r","joints":[names],"factor":f}         thicken/thin at those joints
{"op":"global","value":{"blend":0.04}}
Edit only ".L" and centre elements; ".R" follows automatically.

### `look`

`look(name, views=None, size=448, grid=False, focus=None, zoom=1.0, resolution=160, matcap='clay_studio.exr', strokes=False, shading='clay', paint=True, paint_layer=None, hide_parts=None, only_parts=None, clip=None, camera=None, instances=False, save=None)`

Build the mesh and return a clay contact sheet.
views: any of front, side, top, three_quarter (default set), back, left, three_quarter_back, below.
All panels share one scale; front/side/top get rulers in world units (grid=True adds grid lines).
focus=[x,y,z] + zoom>1 for close-ups (e.g. the face). resolution = voxels across the longest axis
(160 is quick; 256-320 for detail). In a close-up, resolution counts across the region around the
focus instead, so small features (lids, lips, fingers) get proportionally finer voxels; parts outside
that region are left out. strokes=True draws every stroke's path on the views (orange clay, blue crease,
green flatten, named at their start; hidden parts left out): check placement before judging form.
shading: "clay" (soft studio matcap), "raking" (one low light from the left: shows shallow forms, planes
and dents the clay hides), "curvature" (warm = convex, cool = concave, grey = flat, stronger = tighter:
an evenly tinted area is blobby; crisp forms show as bright lines), "flat" (unlit colour: judge paint).
paint: show the spec's paint layers (default); False shows plain clay per part.
paint_layer: show that one layer's mask in false colour instead (purple 0, teal 0.5, yellow 1), to see
where a mask stack lands before judging colours.
hide_parts / only_parts: leave those parts out / show only those (no rebuild; "hair" hides the hair's locks): the body under clothes, the
inside of a house without its roof, one part alone. With only_parts the views frame the parts shown.
clip: cut the model with a plane and drop what's beyond it, e.g. {"z": 2.2} drops everything above
z = 2.2 (a plan view of a house: use views=["top"]; a torso cross-section), {"-y": 0} drops everything
with y < 0 (the front half, seen from the front), {"x": 0} the +X half; any plane: {"point": [x,y,z],
"normal": [x,y,z]} drops the side the normal points into; a list applies several. Cut solids get flat
caps in their part's colour, darkened, so walls read as walls. Views keep the uncut model's framing.
camera: {"fitted": "<label>"} = the camera fit_concept_camera fitted to a concept (square panel; look_matched
renders it at the concept's own size). Or a perspective panel from inside or around the model: {"eye": [x,y,z], "target": [x,y,z],
"fov"?: degrees across (default 70), "name"?}. eye [x, y] stands a person there: on the lowest floor with
1.8 m of headroom, eye 1.6 m above it ("eye_height" to change); target [x, y] looks level at eye height.
A list gives several panels. Alone it replaces the default views (views adds orthographic ones back).
Perspective panels have no rulers (sizes change with depth) and no stroke overlay.
Painted looks (paint=True, shading "clay" or "flat", no strokes; clip and close-ups too) are rendered from the model's
Blender scene (synced first: see `sync`) in EEVEE with real lights; paint_layer then shows that layer's
mask glowing orange on grey clay. Painted clips leave out what's beyond the plane (it casts no shadow either)
and cap the cut solids; painted close-ups frame the scene's own meshes. The geometric views (raking,
curvature, strokes, instances) show plain clay per part; shading="clay" with paint=False gives clay clips and
close-ups at the build resolution.
instances=True marks every placed prefab instance on the orthographic views: a dot at its origin, an arrow
along its front (the prefab's local -Y: build prefabs facing -Y, like creatures) and its name. With a top
view (and a clip) it's the floor plan with which way each piece of furniture faces.
save: also write the contact sheet to this PNG path (to show someone who can't see tool images).
shapes: a face-kit model posed in its face shapes, without an export: {"jawOpen": 0.8, "mouthSmileLeft": 0.3, ...}
(absolute ARKit weights, as an engine sets them), "rest" (face_shapes.rest) or a preset ("smile", "frown", ...); {} is
the closed neutral. The model is meshed as export_asset meshes it (the lips' slit at its fine voxel, at the export's
resolution 256, whatever `resolution` says) and the export's own shape code runs on it, so it is the GLB less its
decimation (facepose.py). Correctives are set by formula (jawOpen_mouthSmile = min(jawOpen, mouthSmile)); one given by
hand is kept and said. ~10 s a look; the first after a geometry change ~25-40 s (meshing + the lips' seal, cached).
paint=False is the exact one; a painted look carries the moves onto the scene's coarser meshes (nearest posed point
of the same part) and says when its lips aren't meshed apart.

From the tool's description (in full):
See the model from any side or close up: build and render a contact sheet (clay, or painted from the Blender
scene). views (front, side, top,
three_quarter, back, ...), focus=[x,y,z] + zoom for close-ups, resolution (160 quick, 256-320 detail), shading
"clay"|"raking"|"curvature"|"flat", strokes=True overlays stroke paths, paint / paint_layer (one mask),
hide_parts / only_parts, clip (plane cuts), camera (perspective eyes; a fitted camera's name, e.g. "concept",
looks from the painting's angle), instances, save (PNG path), shapes (a
face-kit model posed in face-shape weights as the export makes them: {"jawOpen": 0.8, ...}, "rest" or a preset;
paint=False is meshed exactly as the export).

### `check`

`check(name, resolution=160, save=None, only_parts=None, hide_parts=None)`

Check the model against its plan: per view, the plan against the model's silhouette (grey = both,
blue = plan only: the model is missing it, red = the model sticks out); IoU and edge-error bands in world units (placed exactly, no rescaling); landmark joints vs
their planned heights; planned sections vs measured width and depth. Run it after every stage.
Always also audits realism: missing story, identical copies at even spacing, things square to the axes,
identical parts, big perfectly flat faces, paint without wear or dirt (works without a plan too).
And walks a person through every doorway (box cuts with targets reaching the floor, 1.6 m+ tall): a door
swung across the opening, furniture in the way, a step too high; names what blocks it. And lists props
(instances) cutting into anything else, how deep and into what (a chair pushed into a table leg).
only_parts / hide_parts: which parts the silhouettes count (judge the body, not the prop it holds); default:
the plan's "parts" (a list of part names), else all.

### `measure`

`measure(name, along, samples=11, lo=None, hi=None)`

Cross-section sizes as numbers, from the exact field (independent of build resolution).
along = a bone name or a list of bones (a chain, e.g. a tail or leg): planes perpendicular to each bone
at `samples` evenly spaced t, giving the distance from the axis to the surface on each side (w-/w+ along
the bone's width axis, h-/h+ along its height axis; compare with joint radii) and the connected section
area. Use it to find pinches, bulges and lumps along a limb.
along = "x" | "y" | "z": planes across that world axis (optionally only between lo and hi), listing every
separate part in each slice with its ranges on the other two axes, e.g. "y" gives body width and
height from nose to tail, "z" shows where the legs merge into the body.

### `history`

`history(name)`

List saved versions of a model.

### `revert`

`revert(name, version)`

Restore an earlier version (saved as a new version, so nothing is lost).

### `set_plan`

`set_plan(name, plan, note='', save=None)`

Set (or replace) a model's plan: the 2D blockout you model against. Creates the model if it doesn't
exist. Returns the plan drawn with rulers, so you can check proportions before modelling anything.
plan = {"views": {"front"|"side"|"top": {"shapes": {name: shape}}}, "landmarks": {name: {"z", "joint"?}},
        "sections": {name: {"z", "near": [x, y], "width", "depth"}}}
shape = {"ellipse": [cu, cv, ru, rv], "rot"?} | {"capsule": [u0, v0, u1, v1], "r": r | [r0, r1]} |
        {"poly": [[u, v], ...], "smooth"?: true}, plus "op": "subtract" to cut out. u, v are the view's
world axes (front X,Z; side Y,Z with the creature facing -Y; top X,Y); ".L" shapes mirror in front/top.
kit_reference has the details.

### `set_reference`

`set_reference(name, view, image_path, flip=False, threshold=40.0)`

Attach a reference image for view "front", "side" or "top". The silhouette comes from the alpha
channel if present, else from difference against the corner background colour (threshold).
Our side view shows the creature facing LEFT; set flip=True if the reference faces right.
Returns the extracted mask so you can check it.

### `fit_concept_camera`

`fit_concept_camera(name, image, mask=None, label='concept', az=None, el=None, resolution=96)`

THE way to compare a character sculpt with its concept starts here (gates.md LOOK). Fits the perspective camera
the concept image was drawn from: azimuth, elevation, roll, focal length and aim, maximising the IoU of the
model's silhouette with the image's foreground (a sweep of starts, Nelder-Mead, a finer polish). The foreground is
the image's alpha, or everything not connected to the border's background colour; pass mask= (white figure on
black) for a busy background. Conventions as look's views: az 0 = from the front, + = round toward the creature's
left (+X); el + = from above. Saved as <model>/cameras/<label>.json. Returns the overlay (red = model only,
blue = image only) and the camera. IoU under 0.85 is flagged: the model's shape is far off, or the mask is wrong.
Re-fit after big shape changes; small ones keep the camera. Puddles (pud2): az -19, el +8.5, IoU 0.93.

From the tool's description (in full):
Fit the perspective camera a concept image was drawn from, by the model's silhouette against the image's
foreground (IoU; mask: a white-on-black PNG when the background isn't plain). Saved under `label`; then
look_matched renders from it pixel-aligned, feature_tiles cuts review tiles, look(camera={"fitted": label})
uses it too. az / el: a starting guess (default: a sweep). points: pin features the picture shows to the model's
masses, [{"at": "snout", "px": [x, y]}, {"at": "eye.R", "px": [x, y]}, ...] (pixels of the picture; the
figure's right is ".R"): a round figure's outline barely changes as it turns, and fitted on the outline alone the
camera can be turned well off; with 2 to 4 pins it is not, and the answer says how far each pin is missed.
Returns the overlay (red = model only, blue = image only) and the camera.

### `fit_matched`

`fit_matched(name, targets, only, params=None, lock=None, press=None, iterations=20, max_step=0.01, stiffness=0.05, resolution=128)`

Fit elements' numbers (a sheet's spine and stations, a blob's place and size ...) to the pictures their fitted
cameras see (fit_concept_camera first). Each target names a camera and a box; with `elements` it scores that
part's OWN outline, traced in the image (`outline` polygons in image pixels, or `mask`), against the pixels where
the part is seen in front of the rest. A whole silhouette can't see a part spreading over the body behind it or
shrinking inside it; a part target can. A target without elements scores the whole silhouette (default mask: the
camera's image foreground). `press` = {"elements", "mm": 3, "join": [x, y, z]}: those elements may sink into the
rest only in the buried piece at the join (within 1 cm of it); anywhere else deeper than mm is a residual by its
depth. Without it an outline fit buries tips, which change no outline (Puddles' ears, 20-41 mm into the head).
Trace the part where it meets the body too: that line is what stops it spreading. Judge the result by
look_matched / feature_tiles and the blind review, not by IoU: outlines can't see form.
### `fuse`

`fuse(name, a, b, fill=None, width=None, sides=None, note='')`

Work two masses into ONE flowing mass, as a modeller smooths two lumps of clay together. The hollow between `a`
and `b` fills and the line between them goes; the rest of the model blends against the fused mass as before.
Use it when two masses that are one form in the reference read as two in the look: a head and body that should
be one pear and are two balls with a neck crease (a snowman), a snout that should grow out of a face. A blob put
in the gap makes a ring (a scarf); a bigger `blend` on one mass rounds it against everything; this is the join
of THIS pair.
fill: how far the two are worked into each other, in metres (0.05 a soft crease, 0.15 a clear waist, 0.25 one
mass with a slight pinch; the hollow fills by about a sixth of it). OR width: how wide the figure is at its narrowest between the two, in metres, read off the
reference's outline at that height: the fill is found for you (two masses one above the other only). One of the
two. fill=0 parts them again (of a fuse of three or more, it takes `b` out). Fusing a third mass to one already
fused brings it into that fuse WITH ITS OWN fill and sides: a jaw worked into a head by 0.05 does not change how
far the head is worked into the body. Each mass's fill is how far IT is worked into the rest of its fuse; the
widest are worked together first.
sides: {side: 0..1} with sides front (where the figure faces), back, left, right, up, down: on that side of the
fuse's middle only that part of the fill is worked in (0 a crease, 1 all of it). The same fill all round can only
trade a snowman's neck (too little) for a bean (too much); a head that runs smooth into the body behind and at
the sides and stands over the chest in front is sides={"front": 0.2}. The waist is then reported front and back.
Returns the front and side look, and the waist as measured: its width (across x), depth (across y) and height,
with what they were before. The masses must both add clay, in the same layer and part; a mass in a kit's group
can't be fused. In the spec it is two keys on each mass: "fuse": "<tag>", "fill": metres.

From the tool's description (in full):
Work two masses into ONE flowing mass, as a modeller smooths two lumps of clay together: the hollow between `a`
and `b` fills and the line between them goes (a head and body that should read as one pear, not two balls with
a neck crease). Give fill (how far the two are worked into each other, in metres: 0.05 leaves a soft crease,
0.15 a clear waist, 0.25 one mass with a slight pinch) OR width (how wide the figure is at its narrowest between the two, in metres, read off the
reference: the fill is found for you). sides: {"front": 0.2} works in only that part of the fill on
that side (front, back, left, right, up, down): smooth behind and creased in front, which the same fill all
round can't give (it trades a snowman's neck for a bean). fill=0 parts them again. Returns the look and the
waist as measured.

### `grab`

`grab(name, of, view, at, to, radius, label='', remove=False, note='')`

Take hold of clay that is already there and move it: a modeller's move brush. In a flat view, the clay of the
masses `of` at the point `at` goes to `to`; the clay within `radius` of the point taken hold of follows, all of it
there, less the further out, none at `radius`: a ball of clay, as a brush has, not the whole depth of the view (so
a chin pulled forward from the side stays a chin and does not become a shelf across the face). The surface stays
smooth. Only the named masses move; they blend with their neighbours as before. On a symmetric model a grab off
the centre line is made on both sides: never add the other side's yourself.
view: "front" (at, to are [x, z]), "side" ([y, z]; the figure faces -y, so its front is the lower y) or "top"
([x, y]): metres, read off the rulers of `look` (grid=True helps). of: names of bones or blobs (the centre or the
".L" one).
Use it where the WHOLE FORM of a mass should lean, swell or flatten in a way its own numbers can't say: a head's
upper corners out, a belly fuller low down, a back line straighter. It is a broad move, as a modeller's is at the
blockout: the clay goes at most a fifth of the radius, and the radius is at least 0.3 of the mass it moves (a
smaller pull is refused, with the radius it needs: pulls of a few centimetres with a small radius left shelves,
trenches and creases in four blind blockouts).
It is NOT for the last centimetre of an outline, nor for a place look_beside lists: an outline that is off along a
mass is the mass's own size, place or shape. Grabs on the same mass add up.
label names the grab (default grab1, grab2 ...): the same label replaces it; remove=True with a label takes it
off. On a symmetric model a grab on a ".L" mass is made on its ".R" twin, and a grab off the centre line of a
centre mass is made on the other side too. Returns the look from that view and three-quarter. In the spec:
"grabs": {label: {"of", "view", "at", "to", "radius"}}.

From the tool's description (in full):
Take hold of clay that is already there and move it, as a modeller's move brush does: in a flat view, the clay
of the masses `of` at the point `at` goes to `to`, and the clay within `radius` of it follows, less the
further out it is (a ball of clay round where you took hold, not the whole depth of the view), so the surface
stays smooth and the form stays round. view "front" (points are [x, z]),
"side" ([y, z]; the figure faces -y) or "top" ([x, y]), in metres, read off look's rulers. Use it where the
WHOLE FORM of a mass should lean, swell or flatten in a way its own numbers can't say: a head's corner out, a
belly fuller low down. It is a BROAD move: the clay goes at most a fifth of the radius, and the radius is at
least 0.3 of the mass (a smaller pull dents the clay: it is refused, with the radius it needs). It is not for an
outline's last centimetre: that is the mass's size or place. label names it: the same label replaces it, remove=True takes it off.
Mirrored on a symmetric model.

### `look_matched`

`look_matched(name, label='concept', resolution=192, samples=32, only_parts=None, hide_parts=None, save=None)`

The model from a fitted camera, at the concept's own size, pixel-aligned (the same box crops the same feature
from both), in form-revealing clay: big area lights, a soft world, no hard shadows, so creases, necks and stalks
read as form. Cycles, ~1 min at 1024 px. Returns concept | render; the render is <model>/cameras/<label>_render.png.
Judge it by feature_tiles + review_view, never by eye from a camera you picked.

### `feature_tiles`

`feature_tiles(name, features, label='concept', out_dir=None, min_px=448, pad=0.2)`

Named, same-box tiles from the concept and its matched render (look_matched first): features {region: [element or
part names] | [x0, y0, x1, y1] in image pixels}. Each region's box is its elements' bounds through the fitted
camera, squared, padded by pad and scaled to >= min_px. Region names are what the blind reviewer reads: plain
words, no numbers ("left ear", "right arm, elbow"). Returns the paths and one review_view call per region, one pair per
region.

### `read_reference`

`read_reference(name, image=None, views=None, height=None, mask=None, boxes=None, detail='medium', view=None, focus=None, save=None)`

Reads a reference picture for a sculpt. With image + views (one name per figure, left to right; boxes {view: [x0,
y0, x1, y1]} when the figures touch) it cuts the sheet, saves each view's crop and, for "front" / "back" / "side" /
"side_r", a camera in fit_concept_camera's format (label = the view's name: look_matched, feature_tiles, fit_matched
and look(camera={"fitted": view}) work from it). height: metres, feet to top of the first flat view. Returns the
view as picture | numbered patches | form lines with pixel rulers, and the patch table. Without image: shows `view`
again, closer with focus, re-cut with detail. The sculptor's page: guide(topic="features").

### `flap`

`flap(name, mass, base, length, width, rise="up", face="forward", fold=0, fold_at=0.5, round=None, thickness=None, pointed=0.4, flare=None, blend=None, part=None, note='')`

A flap of clay made as a modeller makes a folded ear: a thick lump blocked straight on the figure, then its top BENT
over (the `bend` tool, made for you). For a folded or upright ear, a comb, a tongue, a tab.
- base: [x, y, z], the middle of where it grows from, ON the surface of the mass it grows from (read off the rulers
  of `look` or `look_beside`); it is sunk in a little by itself. Off the surface: the answer says it floats.
- rise: the way it stands: words ("up", "up out", "up out back"; out is away from the centre line) or [x, y, z].
- face: the way its broad face looks ("forward", "forward out"), made square to rise; the bend goes toward it. The
  answer says from which views it shows broad and from which edge-on.
- length: base to tip laid straight; width: across its base; thickness: through its base (default 0.6 of the
  width: a clay ear is a thick lump, not a strap); pointed: 0 the same width to its end .. 1 narrowing to a point.
- fold: degrees the top bends over toward its face (0 upright; 90 the top sticks out forward; 150 to 180 it lies
  down along the standing part); fold_at: where along its length the bend starts; round: the bend's radius in
  metres, how broad the rim over the top is (default 0.6 of the thickness; under half the thickness the inside creases). The bend
  keeps the clay's thickness and squeezes the inside of the fold into a cup.
- flare: metres the root swells into the clay it grows from, a soft collar (default a quarter of the width; 0 none).
A name ending ".L" is made on the left (+x) and mirrored. The same name again replaces it: change ONE thing at a
time, then `look_beside(name, focus=[mass])` to see it close up beside each reference view and the painting.
It builds only where the part has been read first (`study_part`, then `study_part` with your reading).
In the spec: the bone `<mass>` (its numbers under "flap") on joints `<stem>_root`, `<stem>_tip`, and the bend
`flap:<mass>` under "bends".

From the tool's description (in full):
A flap of clay made as a modeller makes an ear: a thick lump standing on the figure, blocked straight, its
top then BENT over. A folded ear, a comb, a tongue, a tab. base: [x, y, z], the middle of where it grows from,
ON the surface of the mass it grows from (read off look's rulers; it is sunk in a little by itself). rise: the
way it stands, words ("up", "up out", "up out back": out is away from the centre line) or [x, y, z]. face: the
way its broad face looks ("forward", "forward out"); it is made square to rise; the fold bends toward it.
length: base to tip laid straight, m; width: across its base; thickness: through its base (default 0.6 of the
width: clay ears are thick lumps, not straps); pointed 0..1 (0 the same width to its end, 1 narrowing to a soft
point). fold: degrees its top bends over toward its face (0 none; 90 the top sticks out forward; 150 to 180 it
lies down along the standing part); fold_at: where along its length the bend starts; round: the bend's radius,
m: how broad the rim over the top is (default 0.6 of the thickness: a soft rim; under half the thickness the
inside of the fold creases). The
bend keeps the clay's thickness and makes the cup inside the fold. flare: metres the root swells into the clay
it grows from (default a quarter of the width; 0 none). A name ending ".L" is made on the left (+x) and
mirrored. The same name again replaces it: change ONE thing at a time. It builds only where the part has been
read first: study_part, then study_part with your reading.
Then look_beside with focus=[mass]. The bend is the model's bend "flap:<mass>"; the bend tool bends any other
mass the same way.

### `bend`

`bend(name, masses, path, label=None, remove=False, note='')`

Bend masses along a path, as a modeller bends clay (Blender's curve modifier, ZBrush's bend curve): a tail curled,
a horn swept back, a trunk, a finger, a drooping brim, an ear's top laid over. Block the mass STRAIGHT first, then
bend it. path: two or more points; the first is where the bending starts, on the mass's own line, and the path's
first step goes along that line. Clay past the start is carried along the path keeping its length and thickness;
past the path's end it goes on straight; before the start it stays put. A gentle curve gives a round rim; a curve
tighter than the clay is thick squeezes the inside into a crease. ".L" masses bend mirrored on the right. The same
label again replaces the bend; remove=True takes it off. In the spec: "bends": {label: {"of", "path"}}.

From the tool's description (in full):
Bend masses along a path, as a modeller bends clay: a tail curled, a horn swept back, a trunk, a finger, a
drooping brim, an ear's top laid over. Block the mass STRAIGHT first (put_model / edit_model), then bend it.
path: two or more points [[x, y, z], ...] in metres: the first is where the bending starts, ON the mass's own
line (for a bone, a short first step along its own line is added for you); the clay past the start
is carried along the path keeping its length and thickness, and past the path's end it goes on straight. A
gentle curve gives a round rim, a tight one squeezes the inside into a crease. Clay before the start stays put.
masses: the masses to bend (".L" ones bend mirrored on the right too). label: the bend's name (default
"bend1", ...); the same label again replaces it; remove=True takes it off.

### `trim`

`trim(name, of, view, a, b, off, soft=0.004, label='', remove=False, note='')`

Cut clay away along a straight line drawn in a flat view: a modeller's trim (knife). The line runs through the
points a and b; the clay of the masses `of` on the `off` side of the line is cut away, all the way through the
depth of the view, and the cut face is flat. For the flat front of a snout (side view, a line up and down in
front of the head, off "front"), a flat sole under a hoof (a level line, off "down"), a seat, a squared-off end.
view: "front" (a, b are [x, z]), "side" ([y, z]; the figure faces -y) or "top" ([x, y]): metres off `look`'s rulers.
off: the side that goes: up, down, left (+x), right (-x), front (-y), back (+y). It has to be a side the line has:
a level line has an up and a down side, a line up and down has a left and right (front view) or a front and back
(side view).
of: the masses cut (the centre or the ".L" one), or "all". soft: how far the cut's edge is rounded, metres; 0 is
knife sharp. label names the trim (default trim1, trim2 ...): the same label replaces it, remove=True takes it off.
On a symmetric model a trim on a ".L" mass, or off the centre line, is made on the other side too.
The cut is made where the figure stands now (after its grabs). A mass blended wide into its neighbours fills the
cut back in a little at the join.

From the tool's description (in full):
Cut clay away along a straight line drawn in a flat view, as a modeller's trim (knife) does: the line runs
through a and b, and the clay of the masses `of` on its `off` side is cut away all the way through the depth,
leaving a flat face: the flat front of a snout, a flat sole under a hoof, a seat, a squared-off end. view
"front" (points are [x, z]), "side" ([y, z]; the figure faces -y) or "top" ([x, y]), in metres read off look's
rulers. off: the side that goes: up, down, left (+x), right, front (-y) or back. of: the masses cut, or "all".
soft: how far the cut's edge is rounded, metres (0: knife sharp). label names it: the same label replaces it,
remove=True takes it off. Mirrored on a symmetric model. To take a SHAPE out instead (a mouth, a socket), use
carve.

### `carve`

`carve(name, cutter, of, soft=None, back=False, note='')`

Take one mass OUT of others: a modeller's boolean subtract. The mass `cutter` stops being clay and becomes a hollow
of its own shape in the masses `of`, and only in them. For a mouth cavity, an eye socket, a nostril, a notch.
First make the cutter as an ordinary mass (`put_model` / `edit_model`: any shape, where the hollow should be,
sticking out through the surface it opens to), look at it, then carve it. Afterwards the cutter is still in the
spec: move, resize or reshape it and the hollow follows. soft: how far the hollow's rim is rounded, metres.
back=True makes the cutter clay again. A cutter can't be fused into other masses.
(In the spec: the cutter carries "op": "subtract" and "targets": [masses].)

### `study_part`

`study_part(name, what, at, size=0.08, reading=None)`

Before you model a part (an ear, a snout, a horn): the same part cut from every reference picture, each flat view
and the painting, one large picture each, and an order to read it in, written out step by step: each picture on its
own, naming what hides what; the part split into sub-forms; each sub-form's size on each axis, read only from a
picture where nothing is in front of it; a check that the 3D shape makes every outline; only then the part in
words. at: the part's middle [x, y, z] (read off the rulers; it need not be modelled yet); size: half the box's side.
Why: where one part hides another in a view (a folded lobe in front of an ear's root, seen from the side), the
outline reads as one broad shape; looking plainly, every reader in the blind trials got it wrong. Then call it
again with `reading` (the five steps written out, each on its own line starting "1." to "5."): it is kept with the
model, and `flap` builds a part only where it has been read.

From the tool's description (in full):
Study ONE part of the reference before you model it (an ear, a snout, a horn): the same part cut from every
    reference picture (each flat view and the painting), one large picture each, and the order to read it in.
    what: the part in plain words ("the left ear"); at: [x, y, z], its middle in metres (read off read_reference's or
    look_beside's rulers; it need not exist in the model yet); size: half the box's side, m (the part and a little
    of what it grows from). Why the order: where one part hides another in a view (a folded lobe in front of an
    ear's root, seen from the side), the outline reads as one broad shape, and plain looking got it wrong every time
    in blind trials; reading each view alone, naming what hides what and taking each size only from a view where
    nothing is in front of it got it right. First call: the pictures and the steps. Then call it again with
    reading="1. ...
2. ...
...5. ..." (the five steps written out): it is kept with the model, and flap builds a
    part only where it has been read. Seconds.

### `review_part`

`review_part(name, masses, region, context=...)`

A fresh pair of eyes on ONE part (an ear, the snout): the part rendered in clay through the concept painting's own
camera, cut with the same box from the painting, and judged by an independent reviewer who sees only the two
pictures, no captions and none of your reasoning. It describes the form, then the differences, worst first, and
ends with a verdict. The maker of a part sees what they meant; a fresh reviewer sees what is there. Use it once a
part looks right to you, before you call it done. masses: the part's masses (a flap: `<mass>` and `<stem>_top<side>`);
region: plain words ("the ear"). Needs the painting's camera, pinned (fit_concept_camera with points). A minute or two.

From the tool's description (in full):
A fresh pair of eyes on ONE part of the model: the part rendered in clay through the concept painting's own
camera, cut with the same box from the painting, and judged by an independent reviewer who sees only the two
pictures (no captions, no numbers, none of your reasoning). Its form first, then the differences, worst first.
masses: the part's masses (e.g. ["ear.L", "ear_top.L"]); region: what the reviewer is told it is, plain words
("the ear"). The one who made a part sees what they meant; a fresh reviewer sees what is there: in blind trials
the maker passed an ear whose base was plainly wrong, and two fresh reviewers named it unprompted. A minute or
two (a render and a review). Needs the painting's camera (fit_concept_camera).

### `look_beside`

`look_beside(name, views=None, ignore=None, on_purpose=None, resolution=176, save=None)`

The model beside its reference, view by view: the comparison a modeller makes all the time. For each flat
reference view (front, side, side_r, back: `read_reference` cuts them and gives each its camera) the model is seen
from that view's own camera at the picture's own pixels, straight from the field: seconds, no render. One picture
per view, three panels: the reference | the model with the reference's outline AND the lines inside it in red |
the difference (red = only the reference has clay there: add; blue = only the model: take away), its worst places
numbered. Look at each picture: an outline can match round the wrong figure (a bean where the reference has a head
on a body), and the red lines inside it are what show that.
The text lists, per view, the numbered places biggest first: how far the outline is off, where (in the view's own
axes: front and back x, z; side y, z) and on which mass (a mirrored model is off the same way on both sides: it is
said once, for the ".L" mass). No fix comes with a place: it is a question about its mass.
Then the PROPORTIONS, once for the front and once for the side: the figure's width (front: across the middle;
side: from its foremost to its hindmost clay) by height, at the places where the reference itself is widest and
narrowest (a head, a waist, a belly on one figure; a head, a neck, a chest on another), for the reference and for
the model, and each widest place against the next one down. This is the balance of the masses, which a difference
map can't show: a head small against its body reads there as a thin strip. The model's width is given without its
paired masses (ears, arms, legs) and with them; the reference's limbs count where they lie against it.
The painting's own angle (view "painting"): once `fit_concept_camera(name, image=<the concept painting>)` has found
the camera the painting was made from, look_beside shows the model from there as well, with the flat views or
alone (views=["painting"]). Its picture: the painting with the model's outline and inside lines over it in blue |
the model with the painting's outline and inside lines (snout, eyes, mouth, folds) in red | the difference. This
is the view where a figure reads as itself and where a mass in the wrong place shows: a blue shape sitting beside
the painted thing it stands for, a red line crossing bare clay. Its places are given by the painting's own pixel,
the mass they are on (the nearer limbs are as often the ".R" twins: the text says which side the camera stands
on) and which way the model's outline would move to meet the painting's. Kept on purpose:
on_purpose=[{"view": "painting", "at": [px, py] as listed, "why": "..."}].
What to do with it: fix the BIGGEST difference on the whole figure first. A mass in the wrong place or of the
wrong size is its own joint or size (most differences are, and the proportions say which); two masses that
should be one form are a `fuse`; a whole form that should lean or swell is a broad `grab`; a folded ear is a `flap`; a face that should be flat is a
`trim`; a red line with nothing under it is form still to make. The overlap is not the goal: it rises when clay is
piled wherever an outline is short, and the figure gets worse. After every change look at the clay itself.
Pieces that touch nothing are listed (FLOATS): an outline can't show one.
These are differences, not faults. A modeller departs from a concept on purpose: a limb held away from the body
for the rig, a choice between two pictures that disagree, something left for a later pass. Record such a place:
on_purpose=[{"view": "front", "at": [x, z] as the list gives it, "why": "arms held out for the rig"}]. From then on
it is shown apart with its reason, drawn pale, and left out of the numbered list and of the overlap; it holds for
the mirrored side and for the view that shares the plane (front and back). A reason is required. A record whose
place no longer differs is said, with the call that takes it back ("remove": true). The record is kept beside the
reference's views, not in the spec, so a new spec does not lose it.
focus: masses to see CLOSE UP (an ear, a snout): every view's three panels are cut to that mass (its own side,
with its group: a flap's folded part) and drawn as large as a whole view, beside the same part of each reference
view and the painting. A small part is a few pixels in a whole-figure view: judge it close up.
ignore: masses left out of the model (a limb held away from the body for the rig, which the picture shows
hanging); the reference's own limb still shows where the picture has it. views: which views (default: every flat
view, and the painting when its camera is fitted). save: a folder; the pictures are written there as beside_<view>.png. The outline overlap in the text is one
number among these, never the verdict.

From the tool's description (in full):
Compare the model with its reference pictures, view by view, and see what to change: the model beside each
flat reference view (front, side, back; read_reference first) AND from the concept painting's own angle (view
"painting": fit_concept_camera once, on the painting), one picture a view: the reference with the model's
outline over it (the painting) | the model, its parts tinted, with the reference's outline and inside lines in
red | the difference (red = add clay, blue = take away) with its worst places numbered. The text lists those
places biggest first, with the mass each is on, the PROPORTIONS (how wide and deep the figure is where the
reference is widest and narrowest: the balance of the masses), and the pieces that touch nothing. Seconds, no render: use it
after every change. LOOK at the pictures: the painting's view is where a figure reads as itself, and where a
mass in the wrong place shows (a snout beside the painted snout) that no outline number says. These are
differences, not faults: where you differ ON PURPOSE (a limb held out for the rig, a choice between pictures
that disagree) record it with on_purpose=[{"view", "at": [u, v] as listed, "why"}]: it is then shown apart with
its reason and left out of the list and the overlap. ignore: masses to leave out. focus: masses to see CLOSE
UP (an ear, a snout): every picture is cut to them and drawn large, beside the same part of each reference view
and the painting. save: a folder for the pictures, or a .png file name (the first picture; the rest beside it).

### `mark_features`

`mark_features(name, features=None, remove=None, notes=None, view=None, focus=None, save=None)`

Adds named features to the model's feature map (kind, on, join, separate, authority, inferred, says, marks per
view) and returns the map drawn on `view`, the table and what the map still owes. With no features it only shows
the map. Marks and fields: guide(topic="features").

### `build_masses`

`build_masses(name, how, symmetry=True, view=None, save=None)`

Builds masses of the feature map into the model from their marks (masses.py): how {feature: {"as": "ball" |
"drum" | "trunk" | "tube", ...}}. A ball is a super blob from the marks' boxes (a drum: a cylinder along the
longest; a flap: a sheet along its broadest mark's long axis); a trunk is a loft with a section per height
(width from the front or back mark, depth and lean from the side mark); a tube is a chain of bones along the
mark's own middle line, its thickness read across that line, "joints" stations; an end cut from another mass
runs on under it. A ".L" is built and mirrored. What no mark
shows is listed as ASSUMED. The built elements are written into the map, and the feature report follows.
Per feature: "as" (required); "round" 2 = round in section .. 12 = square (ball 2, trunk 2.3 by default); "sections"
(trunk, 7); "joints" (tube 4, flap 4: stations along it); "along" "x" | "y" | "z" (drum, flap: the axis, when
the longest extent is not it); "edge" (drum: metres its rims are rounded); "thick", "cup", "puff" (flap: metres
thick, metres its edges lift, 0 = a slab .. 1 = a lens); "socket" true | metres (ball: hollow the mass it is on
round it); "part" (any name: its own piece); "blend" (metres: 0.003 crisp .. 0.02 the default .. 0.04 no line);
"depth", "depth_ratio", "x", "y" (what a missing view would have given). There is no way to tilt a ball or drum:
a slanted thing is a tube or a flap. The sculptor's page: guide(topic="features").


### `build_forms`

`build_forms(name, how, view=None, save=None)`

Lays FORMS of the feature map on the built masses as strokes (forms.py): how = {feature: {"as": "raise" | "sink"
| "rim", ...}}. The stroke's path is read off the form's mark in ONE flat view, every point a ray from that view
onto the part of the mass the form is `on` (a mass of another part in front is not in the way). "raise": clay
along the mark's own middle line, as wide at each place as the mark is there (a round mark: one dab; a `line`
mark: a ridge, "width" metres half across); "sink": the same pressed in (a hollow; a line: a groove or crease);
"rim": a raised ring, along the middle of a mark with a hole in it, or just inside the edge of a filled mark
("width": half its breadth). "band": a ring all the way round a mass built as a tube (a stroke round the bone
nearest the mark, at the mark's place along it, as broad as the mark is along the limb; negative depth: pressed in). A mark in separate pieces (a row of rings, two bumps) is one stroke per piece.
"depth": metres out or in; left out it is guessed from the breadth and listed as ASSUMED (one view can't show it:
look from the side). "profile": "soft" | "round" | "flat" | "sharp". "view": the flat view to lay it from (default:
where its mark is largest). Places of a mark that miss the mass from that view are left out and said. A ".L" is
laid and mirrored. Laying a form again replaces its strokes. Returns the forms' rows of the feature report and a
picture (a stroke's footprint is what changes when it is taken out). The sculptor's page: guide(topic="features").

### `feature_report`

`feature_report(name, elements=None, views=None, view=None, resolution=144, save=None)`

A model measured against its feature map from each reference view's camera. elements {feature: [element names,
patterns like "tuft*", or "part:<part>"]} is remembered in the map; a feature with none is NOT MADE. A feature's
footprint is the pixels its elements (and those of everything on it) change when taken out of the model, where
nothing stands in front. Returns the rows and, for `view`, the picture with its marks beside the model with its
footprints (green right, red off, blue outline = not made). Reading it: guide(topic="features").

### `join_report`

`join_report(name, parts, side='L', sections=False)`

How a part joins the body, measured. SEAM = the part's skin where the rest of the model is within 1.5 mm; its
length along its main axis over the FOOTPRINT (the part's width within 2.5 cm of the rest) is the ratio: ~1 =
joined along its base, ~0.5 = a stalk or neck; under 0.75 = WARNING. Also given across the seam. parts: element or
part names; a base name takes side ("ear" -> ear.L); "ear,earroot" measures two elements as one piece. The rest
excludes the part's mirror twin. sections=True: two flat cuts through each join (the rest grey, the part red, 1 cm
grid, up = out of the body). A silhouette can't show a stalk and a shaded render hides it under the overhang:
measure it. put_model / edit_model(joins=[...]) report it on every save.

### `compare`

`compare(name, views=None, fit='auto', resolution=160, against='auto', only_parts=None, hide_parts=None)`

Compare model silhouettes to the references. Per view: IoU, a diff image
(grey = match, red = model has extra, blue = model is missing) and band tables of edge errors
in world units, which tell you which joint/blob to move and by how much.
fit: "auto" searches the reference scale/offset for best overlap, so only shape differences remain
(absolute size is ignored); "height"/"width" instead match that dimension, bottom-aligned.
against: "refs" (set_reference images), "plan" (the model's plan, placed exactly: no rescaling), or "auto"
(the plan if there is one). only_parts / hide_parts: which parts the silhouette counts (the body without the
prop it holds); default: the plan's "parts", else all.

### `fit`

`fit(name, views=None, only=None, lock=None, params=None, iterations=20, max_step=0.02, stiffness=0.05, align='auto', resolution=160, against='auto', only_parts=None, hide_parts=None)`

Auto-fit the model to its reference silhouettes and save the result as a new version.
Moves joints, joint/bone radii, blob offsets and blob sizes (params: any of "pos", "r", "offset",
"size") to minimise the distance between model and reference outlines. Only what the given views can
see changes: a side-only fit leaves X alone. Details (subtract ops, layer>=1 blobs) stay fixed unless
named in `only`; `only`/`lock` take joint, bone and blob names. max_step caps any move per iteration (m);
stiffness is a spring toward the starting values (higher = more conservative).
Block out the body plan by hand first: fitting is local and can't fix a missing or misplaced limb.
against: "refs", "plan" (fit the blockout onto the plan's outlines, placed exactly; joints tied to plan
landmarks keep their planned height) or "auto" (the plan if there is one). only_parts / hide_parts: which parts
the silhouettes count, and whose elements may move (default: the plan's "parts", else all). Returns the diff images, IoU before/after and every change; `revert` undoes it.

### `clearance`

`clearance(name, region=None, path=None, floor=None, height=1.8, radius=0.25, step=0.2, spacing=None)`

Can a person walk here? Walkability of an environment from the exact field (vertical and horizontal rays;
independent of build resolution). Give one of:
region = [[x0, y0], [x1, y1]]: a top-view character map over that floor area ('.' a person fits, ',' floor
and headroom but within `radius` of a wall or object, 'h' headroom below `height`, '#' blocked: wall,
furniture, or less than half the height free, ' ' no floor at that level) plus walkable area, floor
flatness (spread, largest step between neighbouring cells) and least headroom. `spacing` defaults to ~60
columns across.
path = [[x, y], ...]: along the polyline every 5 cm, floor height, headroom and clear width (rays left and
right of the direction of travel at five heights above the floor), a table every 25 cm plus the narrowest
point and a verdict: does a person `height` tall and 2 x `radius` wide pass (doors: walk a path through).
floor: the level to stand on (z); default the most common height with `height` of free space above it.
step: floor bumps up to this count as floor (thresholds, rugs); more is an obstacle or a step.

### `style_check`

`style_check(name, colours=True, save=None)`

Measure a model against its style sheet's rules (spec.style.sheet; sheets: stylised_realist, ...). A sheet is a
reusable bundle of a style's decisions: base head fit/pose defaults, part settings (skin subsurface), paint
layers on the landmark joints, the look preset (lights) and the rules it was written from; the model's own spec
wins key by key (null deletes a sheet key). Rules measured: face ratios on the posed head (chin over philtrum,
nose and mouth widths), the eye opening (height/width, iris share, how much of the iris each lid covers) and,
with colours=True, skin saturation/hue lit vs shadow sampled from a front render in the style's look (syncs the
scene first; save= keeps that render). Each line: PASS/FAIL, value, target, why.

### `sync`

`sync(name, resolution=256, hair_only=False, cloth_only=False)`

Bring the model's Blender scene (workspace/<model>/scene.blend) in line with the spec, after taking back
what a person changed in it (moved/turned/scaled instances, exposed paint numbers: see `pull`). One object
per part and per prefab (collection instances), paint as shader nodes, AO and sky baked by Cycles (each
asset shades only itself; props never shade the building). Only what changed is redone: moving a prop is
~2 s, a paint change rebuilds only the parts it touches (a few s), new geometry is meshed and measured. Open the
.blend in Blender to look around and edit; the next sync or look brings the edits back.
Live: when the person's running Blender has this scene.blend open with the Blender MCP add-on's server started
(port 9876, or $BLENDER_MCP_PORT), sync and pull run inside that session: changes appear in their viewport as
they're made, their unsaved moves and tweaks come back, and the session is saved to scene.blend afterwards.
hair_only: only the hair's locks (after pulling what a person changed in the scene; seconds): enough after
groom_hair or lock edits when the body hasn't changed. look_hair doesn't need it (it renders the spec's hair).
Garments (spec["cloth"]) go in as meshes in the collection "cloth" with their pattern uv, sewing-detail maps and a
colour node a person can change; only hung ones go in, a sync never starts a sim. cloth_only: just
the garments (seconds). A person's sculpt of a garment in Blender comes back with pull as offsets on that sim.

### `pull`

`pull(name)`

Take back what a person changed in the model's Blender scene, without re-syncing it: instances they moved,
turned or scaled become instance edits (the story's weather offsets taken back out), and exposed paint
numbers (a layer's opacity and colour, mask ranges, noise scale, near distances; nodes named hp:...) come
back into the spec, and garments: their colour node, roughness, and their shape (a sculpt/clean-up in Blender,
kept as per-vertex offsets on top of that sim: cloth.<g>.sculpt). Only values changed from what the last sync wrote count. Reports instances that now cut
into something (scene_sync.clear_of slides one out). Reads the person's running Blender when it has the scene open
(unsaved edits too), else the saved file.

### `heavy_status`

`heavy_status()`

Who holds the machine's heavy-job memory and who is waiting, across every session and agent on this machine:
each running heavy job (export_asset, export_terrain tiles, cloth sims, stand exports, Cycles hair looks) with
its declared peak GB, pid, start time and working directory; the waiting queue in the order it will be served
and why each waits (memory, the GPU, behind older jobs). Jobs are admitted by a memory budget in FIFO order;
small jobs may pass one that waits for memory a few times; one GPU job at a time. A cancelled tool call
releases its job.

### `heavy_queue`

`heavy_queue()`

The machine's heavy-job queue (exports, cloth sims, terrain tiles), with nothing about the host in it: each
running job's kind, label, GB declared and minutes running; each waiting job's position, GB, why it waits
(memory, the GPU, behind older jobs), GB of jobs ahead of it and minutes waited. Your own session's jobs are
marked "<- yours", with a last line like "yours: 3rd in queue, 18 GB ahead". Fast; changes nothing.

### `export`

`export(name, path, resolution=256)`

Build at the given resolution and write an OBJ (Z up, metres). Import it into Blender with
bpy.ops.wm.obj_import(filepath=..., forward_axis='Y', up_axis='Z').

### `export_asset`

`export_asset(name, out_dir, triangles=None (role or 15000), texture=2048, resolution=256, atlases=1, texel_density=None, instancing=True, preview=True, hide=None, save=None, rig=False, fbx=False, face_shapes=False, asset_name=None)`

Budgets: `role` = "hero" | "main_npc" | "secondary_npc" | "crowd" fills triangles, per-part weights, texel density
and LOD ratios from budgets.json (a mainstream PC target, every number sourced: guide(topic="game_export")); explicit
arguments win; the reply carries one budget line per part (OVER flagged). `lods` = True or shares of LOD0 (by part:
head / hair halve, below the neck drops faster; face shapes on LOD0 only, hero LOD0-1). `cloth_triangles` decimates
garments like a LOD. `preview` renders the exported GLB re-imported in EEVEE as a game draws it (materials from the
shading notes <asset>_shading.json/.md written beside it).

Export a game-ready asset: a low-poly mesh (about `triangles` drawn, one mesh per part), UV atlases and PBR
textures baked from the exact model: basecolor, normal (tangent space, MikkTSpace, OpenGL/glTF green-up),
roughness, metallic, specular, ao, orm (R ao, G roughness, B metallic, glTF packing) and height (16-bit; low
poly + height = the sculpt; its range is in the json). Writes <name>.glb (glTF 2.0: Y up, facing +Z, metres,
one material per atlas with KHR_materials_specular), the PNGs and <name>.json (conventions, per part:
triangles, mm per texel, islands; per prefab: instances and savings; timings) into out_dir.
Every texel is projected onto the exact surface, so sculpted detail the low poly drops lands in the normal
and height maps. The paint maps (basecolor, roughness, metallic, specular) and the AO map are baked by Cycles
from the model's Blender scene (synced first), per pixel from its shader nodes; AO is each asset's own (a
prop never shadows the building or another prop: the engine lights them). Roughness, metallic and specular
come from paint layers and part settings (kit_reference, PAINT).
Instancing (default on): every prefab (even with one instance: a movable asset) is exported once (mesh "<prefab>", parts "<prefab>/<part>",
meshed in its own box at up to `resolution` voxels across it) with a glTF node per instance (extras.prefab),
and baked once, at its first instance (paint, AO, sky as it stands there). prefabs.<p>.export = "unique" bakes
its instances into the scene instead (when paint must differ per copy). `triangles` counts drawn triangles.
Budgets: triangles go where one joint decimation of all parts puts them (geometric error, so flat walls get
few and small round parts enough; every part gets at least max(300, triangles/100) per copy, or its parts.<p>.min_triangles: lower it for many-instance prefabs like chain links). Per part in
spec["parts"][p]: "triangle_weight" (x its share), "texel_density" (x its texels per metre), "texel_focus":
[{"at": point | joint | blob, "radius": m, "density": w}] (islands there get w x more: a character's face),
"atlas": name (its own atlas and material, e.g. "interior"), "uv": "planar" (a swappable flat surface: a clock's
dial, a sign, a screen: its own material with upright 0..1 planar UVs, so an engine swaps its texture by one
property; the json's parts.<p>.material names that material).
Atlases: texel_density (texels per metre, e.g. 512) opens as many atlases as that needs at `texture`^2 at most
(a prefab's parts stay on one), each the smallest power of two that holds its parts; the log says if any
part falls short. Without it, atlases=n splits the parts over n atlases of `texture`^2 by texture load.
preview: render the exported GLB (currently with Cycles) to check the textures; the judging render is the GLB
re-imported into Blender EEVEE set up like a game (its own materials, no ray tracing); hide:
parts, instances or prefabs left out of it (e.g. roof and walls, to see an interior).
rig: the export rig (the `rig` tool's: Mixamo's skeleton for humanoids, named chains otherwise) and the parts
skinned to it, 4 weights per vertex: characters. Humanoids also get twist bones (extra leaf joints after the
Mixamo set; each has node extras.hifipushie_twist {driver, mode, share, axis} and the json's rig.twist +
rig.twist_recipe say how an engine drives them from the hand's / arm's roll; undriven they change nothing) and
a rigid head (face, jaw, teeth, tongue, eyes and whatever a face shape moves are Head 1.0). rig may be
{"twist": false | count | {"arm", "forearm", "upleg", "leg"}, "rigid_head": false} to override spec["rig"].
Decimated triangles bend less cleanly than modelled edge loops at elbows and knees; judge it with the `rig`
tool first. fbx: also <name>.fbx (Blender converts the
GLB: skeleton, skin, embedded textures, no leaf bones, Y-primary bone axis), for Unity/Unreal import.
face_shapes: True (all) or a list of ARKit blendshape names: morph targets for lipsync and expressions on a
character with the face kit and a mouth that can open (kits.face.mouth.interior: slit, mouth bag, teeth,
tongue), or a GNM base head: each shape is a set of GNM EXPRESSION COEFFICIENTS evaluated on every component (skin
and mouth sock by index on the one mesh, GNM's own teeth + gums and tongue by their own vertices: the lower row and
the tongue move with the jaw as GNM's basis says, the upper row never, tongueOut uses GNM's tongue components). GNM's
own mouth is the default (parts "teeth" and "tongue"; nothing to set on a one-mesh human on its own quads; a
field-meshed body needs base.head.mouth_gap >= 0.002); base.head.interior keeps the face kit's interior (rigid with
the jaw) on older specs and is the fallback when a style pushed the lips off GNM's surface (the log says so). On
the one human mesh with its own quads (base.body.source "human", parts.body.topology "wrap") the head's vertices
ARE GNM's: shapes go by vertex index (no projection), GNM's mouth sock closes the mouth, the lips close on GNM's
contact ring, and mouth_gap is best left out (GNM's own lips; the export closes them). True
= all 52 ARKit names (mouth and jaw, lids, brows, cheeks, nose, and eyeLook*, which turn the eyeballs' own part)
plus the corrective jawOpen_mouthClose, which a player sets to min(jawOpen, mouthClose) each frame: mouthClose
alone only seals the lips (Audio2Face drives it with the jaw shut). On every part that moves (the head's part,
teeth, tongue, eyeballs), the same vertices as the neutral (mouth closed), each shape its full extent at weight
1, additive; names in glTF mesh.extras.targetNames, FBX blend shapes, and the json's face_shapes. Tune amounts /
the jaw / the blink's lid seal (`lid_seal`: false | amount | {amount, over, band, reach}) in
spec["face_shapes"] (kit_reference FACE SHAPES). The slit's part is meshed fine enough to keep the slit open.
A rest expression (a character whose neutral face is a grin or a scowl): spec face_shapes.rest = {ARKit name: weight}.
It is carried, not baked: the mesh stays the closed neutral and each face-shape mesh's glTF mesh.weights (default
weights every loader applies, Playweft's too) are the rest, correctives by formula; extras.restExpression names them;
the rig notes say how an engine plays clips over it. (Baking it measured 20-57 mm off for a closed mouth or a viseme:
engines clamp the negative weights it would need; facepose.compare_rest.) Judge it first: look(shapes="rest").
The log lists each skin part's most uneven shapes (a vertex moving outside its neighbours' range; smooth ~0) and
WARNs over 0.2: a sawtooth in whatever is painted there. Check blinks posed: rig(glb=, shapes={"eyeBlinkLeft": 1}).
asset_name: what the exported files, nodes, meshes and materials are called (default the model's name; a game
that already loads "hero.glb" with hero_body etc. gets the same names from a model saved under another name).
Takes one to a few minutes at 2048 for a prop or creature (texture=1024 for quick checks), ~25 min for a
furnished building; progress in workspace/<model>/progress.log.
- recolour_masks: `[{"R": [part, ...], "G": [...], "B": [...], "A": [...]}, ...]`: those parts bake a neutral base +
  RGBA mask textures in one material, each channel's default colour in the json; a colour scheme is a tint per channel.

### `rig`

`rig(name, pose=None, resolution=160, size=640, save=None, drive_twist=True, glb=None, focus=None, zoom=1.0, views=None, shapes=None, engine=True)`

The export rig, a separate step over the modelling skeleton (spec bones stay for modelling): fits it,
skins the model and renders a test pose (front and side), so weights are judged before export_asset(rig=True).
Humanoids (pelvis, chest, neck, head, shoulder/elbow/wrist, hip/knee/ankle .L/.R) get Mixamo's skeleton and
names (mixamorig:Hips ... LeftHandIndex4, fingers from the hand kit): Mixamo animations, Unity Humanoid and
Unreal's IK retargeter map it as is. spec["rig"] = {"joints": {"LeftShoulder": joint or [x, y, z], ...}} moves
a rig joint; {"type": "chains", "root": joint, "chains": {"spine": {"joints": [...]}, "tail": {"from": "spine",
"joints": [...]}, "leg_front.L": {...}}} gives any creature clean named chains ("<chain>_01"...).
Twist bones (humanoids): extra leaf joints AFTER the Mixamo set, "<Side><Arm|ForeArm|UpLeg|Leg>Twist<k>",
children of their segment's joint, that spread a roll along the segment instead of wringing one joint (a hand
turned palm down is ~75 deg of forearm roll: without them the wrist takes it all). The forearm's and shin's
FOLLOW the hand's / foot's roll (shares rising to 1.0 at the wrist); the upper arm's and thigh's COUNTER their
own joint's roll (-1.0 at the shoulder: the deltoid stays put). Nothing animates them: an engine drives them
from the listed shares (the export's json has the recipe per engine), and undriven they change nothing.
spec["rig"]["twist"] = false | count | {"arm": 2, "forearm": 3, "upleg": 1, "leg": 1} (the default; up to 4).
The head is rigid: skull, face, jaw, teeth, tongue and eyes are Head 1.0, the falloff to the neck is on the
throat (spec["rig"]["rigid_head"] = false | {"band": m, "under": m}).
pose: "seated" (hips and knees at 90 degrees: characters sit, and clothes that cross each other show there), or
{rig bone: [[axis x, y, z] or "roll", degrees]} instead of the default test pose ("roll" = about the
bone's limb: the forearm for a Hand, its own length for an Arm); drive_twist=False leaves the twist bones still
(what an engine without drivers shows). The text reports each twist chain's test (hand rolled 75 and 105 deg:
twist by station along the forearm, what is left at the wrist, the worst cross-section's area against rest:
a candy wrapper is a dip under ~0.8), the head's weights by height, and the WEIGHTS AUDIT: every joint turned
alone through its usual range, with how far its own skin ends from a rigid turn, how far other bones' skin moved
(and whose), flipped triangles, weight one digit's bones hold on another digit, left / right asymmetry, sums and
influence counts; lines ending "<- BAD" are what to fix. Then LAYERS, seated: for each pair of parts, how many
vertices of one lie on the other at rest and are under it posed (clothes crossing each other or the skin: a
jagged line). Clothes read the skin's weights under them, so layers agree; parts.<p>.rig_weights ("surface" |
"around" | "distance") and rig_smooth (rounds over the part's own mesh, 0) change that per part (guide: rigging).
glb: an exported <name>.glb to judge INSTEAD of this tool's own build: the real low poly with the weights and
joints an engine gets. Do this for hands and faces: the look build here is coarse (the text says when its voxel
is too big for the fingers: they fuse at rest and no pose of them means anything). focus: a rig bone to centre
on (with zoom, e.g. focus="LeftHand", zoom=6), views: e.g. ["front", "left", "back"]; shapes: {face shape:
weight} added before posing (glb only: {"jawOpen": 1} with a head turn). pose = {} renders the rest pose: look
at it first, so a mesh fault isn't blamed on the weights. Rest pose = as modelled. With glb the image has two
rows: the GLB as an engine draws it (its maps and normal map: judge faces and silhouettes there) over its bare
mesh in clay (facets and folds); engine=False leaves the first out (faster).

### `review_view`

`review_view(region, reference, result, context='', stage='', not_stages='', dry=False, out_dir=None, checklist=None)`

The LOOK gate (docs/notes/gates.md): an independent, blind art-director review of ONE view, one region: the reference
crop beside the result crop, nothing else. The input gate (reviewgate) REFUSES a contact sheet (grid gutters), an
image too big or too long to be a crop, a caption band, and numbers or claims in `region` or `context` (names and
context are neutral words: "a game character's knit sweater"). A fresh reviewer with no context and no stake (bin/review:
a headless Claude with only Read) lists every fault MAJOR / MINOR worst first with a "needs:" line and ends VERDICT
PASS / FAIL. ~1 min. dry=True: no reviewer is run; you get the pair image and the prompt to hand to an independent
agent (ONE image per message), never your own reading. stage / not_stages scope it (faults of other stages are listed
apart and don't count). out_dir: where pair_0.png / review.md go (default under the workspace).
One call = one view: every checklist region (and each camera of it) is its own call. Construction reviews give the
diag view of a region (look_chain single views) as its own call beside the clay one.
The text ends with the next step: on FAIL fix every independent MAJOR (grouped by cause) and review again; no
verdict = the review did not run (never 0 MAJORs).
NO REFERENCE (trials t6 / t7 had none, and no independent look ran): reference="" judges the result alone against a
fixed checklist, default "hang" (how clothes hang: no wings at the sides, the sleeves rest on and follow the arm, one
smooth shoulder line into the sleeve, the hem clear of the legs and the seat, no seam spikes, the collar / hood sits,
cloth with weight). Give it each look_chain single view (front, side, back, a focus close-up), one per call.

### `judge_asset`

`judge_asset(glb, head=None, tag=None, against=None, only=None)`

bin/judge as a tool (docs/notes/judge.md): ONE validated way to judge a game asset. The GLB re-imported in Blender
and rendered at the standard shots under the game rig (and photo-lit face features with head=<model>, whose
reference photos are cropped by their own landmarks), RGBA, feature crops (<= 512 px; native pixels for the 1 m / 3 m
game-distance crops). Self-checks every run: uv orientation, triangles drawn == the GLB's, two-sided materials, the
view transform / lights recorded; measures re-validated (the reference against itself ~0, a planted blot found). It
REFUSES to report when a check fails. against: another GLB (the approved build) rendered at the same cameras and crop
boxes: per crop L* p10 / p50 / p90, chroma, blotch, edge difference. only: crop name filters; tag: the run's name.
Heavy: renders under bin/capped with the GPU lock (minutes; cached per GLB content). Numbers are measures, not a
verdict: the text ends with the next step (review the crops one per review_view call; the blind A/B with controls
is `bin/judge ab`).

### `call_tool`

`call_tool(name, args=None)`

Run any hifipushie tool by name, native or not, exactly as a native call (images included). args: that tool's
arguments as an object. find_tool("<job>") names the tool, its parameters and an example call; guide(topic=<tool>)
has its full text. Unknown, missing or mistyped args: an error naming the parameters it expects.
