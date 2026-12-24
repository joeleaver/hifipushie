# Artist retopo (a fused concept sculpt -> rigged game character): STATE 2026-12-23
Director 2026-11-17: cartoon / Pixar / non-realistic characters and most organic shapes go concept -> oxidegen
make_point_cloud (mesh_ply) -> THIS -> rig -> ROM -> refine. It replaces loop-plan (branch loop-plan stays unmerged,
untouched) and limb loops. Codified from the oxidegen spike artifacts/budget3d_spike/retopo/ (3 rounds, Mabel +
Scraps); its lessons are in retopo_guide.md (the playbook) and the tools. Ledger C514 (provisional until blind runs).

## Where things are
- Code: artretopo_*.py (each docstring is the spec; numpy / scipy /
  PIL; no trimesh / shapely / cv2), blender_artretopo_*.py,
  tools_retopo.py (18 tools: start, look, slices, measure, check, fit, fit_cylinder, primitives, cage, press, bake,
  fill, assemble, compare, armature, rom, lod, report), tests/test_artretopo.py.
- **Before landing a change to this code** (`artretopo_*`, `blender_artretopo_*`, `tools_retopo.py`): besides `bin/suite`, run its slow tests,
  which the suite's fast tier skips, on the same head: `/mnt/data/hifipushie/bin/capped uv run pytest -q -m slow tests/test_artretopo*.py`.
- Folded in from Hettie (oxidegen, 11-17): its rules are in the guide. Weights module: blender_artretopo_weights.py.
- Playbook: guide(topic="retopo") = src/hifipushie/retopo_guide.md; worked cages: examples/retopo/{mabel,scraps}_cage.py
  (guide topics retopo_mabel / retopo_scraps). Blind kit: docs/blind/artist_retopo.md.
- Regression: /mnt/data/hifipushie/artretopo/regression/ (run.py, scraps_props.json, mabel/, scraps/).

## Prod input (oxidegen mesh_ply, v186): read this before a blind run
mesh_ply is turned by the concept camera's yaw, so a 3/4 concept leaves the character ~33 deg off: NOT mirror-
symmetric about x = 0 (mirror error 0.11-0.15). retopo_start now finds the mirror plane and turns it back (Mabel
+33.25, Scraps -32.75, The Major +33.75 deg; error -> 0.005-0.01; Mabel then matches the spike's frame within ~1 cm).
Facing is checked by eye (mirror symmetry can't tell face from back; the nearest turn is taken). Feet on z = 0.

## Open (ranked)
1. The racers' build goes on one at a time (braynard-racing's own notes say which).
2. Mabel knee_up 133 / crouch 182 squashed (stubby-leg knee crease); huge-head arms_up stretch.
3. Spring bones for hanging parts (Hettie's wattle) next; a wing's loop layout and parts' cages untried blind; karts:
   not this path (oxidegen kart-retopo).
4. No CLAUDE.md thread line: it is at 8189 of 8192 bytes (test_codified); the coordinator adds one if it trims.

## How it works now (12-21 .. 12-23; proofs under /mnt/data/hifipushie/racer-*)
- start / clean / repose each make a new sculpt, state.json says which is current, made.json ties the steps by content. Still to do: port run.py.
- Weights: solved over the 20 poses and their mirror images, on a copy welded along the UV seams, four bones a vertex (artretopo_posefit, _skin).
  Turned over, 20 poses summed, ours / the approved files: Mabel 8 / 413, Marmalade 0 / 938. Trap: a wholly pinned cage bakes black.
- Tail, ears, eyelids: optional joints + cage groups (artretopo_extra, blender_artretopo_{extra,lids,eyes}); a separate lid piece: made-up shape only.
- Low detail: what its rays missed or hit too deep comes from the finished full mesh (blender_artretopo_lod). By vertex, or by "invented skin": worse.
- Lines: `c.trace`, `c.eye`, `c.lips`, `c.loops`, `c.lid` draw a face; `c.follow` reports how far a loop strays from its line.
- Colour the sculpt never shows (artretopo_tint): a lid with under 10 % showing at rest takes the brow above it, else what shows of it (today's
  Marmalade and Mabel: no vertex changed); an eye's drawn rim takes the sculpt's colour beside it; the mouth is dark from 5 mm behind the lips on.
- Left out (artretopo_leftout; 10 s at 1M triangles): retopo_start and retopo_primitives name the sculpt's loose shells; the press and the report name
  what neither the mesh nor its bake carries: out of the bake's rays, or a wall steeper than 60 deg and 0.5 % of the height that the skin lacks.
  A loose piece is cut by name, {type: shell, at: a point on it}: the printed cut keeps all of it. The warning never stops a step (NOT FULLY CHECKED).
  Which piece is the body: artretopo_body, once, on the sculpt as it came: most surface, or `body=` a point on it. Not yet its: artretopo_arm `_loose` (vertices).

## Open
- LEFT OUT finds on the shipped racers: Mabel's horns (dropped), her hooves' clefts (12 mm) and hands' clefts (17 mm); Marmalade's ear hollows' outer
  walls. All true (looked at: /mnt/data/hifipushie/racer-leftout/claims.jpg), none drawn yet. It does not look inside mouths (teeth fused in).
- Faint ridges on the back beside a moved shoulder; lumps on a raised tail's root.
- Marmalade's redrawn face, posed (/mnt/data/hifipushie/racer-facepose, poses_*.jpg): mouth dark, lids in the brow's colours, full-detail lid shut over the ball.
  Low detail: lids whole at half and shut, no back faces (a lid's weights go by the cage's groups: blender_artretopo_lodweights, lod1_groups.json).
- Marmalade: the eyeball beside the half-shut lid, 16 mm2 through the shut one; the cream patch on the dark lid; the lip pocket from the side, 49 mm2.
- Mabel's redrawn eyes (/mnt/data/hifipushie/racer-mabeleyes, eyes.jpg): the brow IS the lid (`c.eye(brow=)`, no shell), accepted 12-23. Left: half shut, white
  climbs at the outer corner; wide, a notch at the lid's outer end; low detail: that notch at rest, facets on the nose side, a dark step at the corner when shut.
- Mabel: creases under the jaw when the head turns. An eye's support lies nearer than `out` on a flat face; moving it moves every character's.
- `over_ball` takes a level lid hinge, `joints.lids.axis` may tilt; no fast test that the rig calls `own_lip`; a mouth sculpted with its lips
  6 mm apart gets no dark inside and says nothing; nothing warns of a cage edge far longer than its neighbours (the skin along it sags).
NEXT: draw what LEFT OUT names on Mabel (horns as a part, the clefts in hooves and hands), then look whether the wall height (0.5 %) is right by eye.
