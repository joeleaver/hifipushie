# Artist retopo (a fused concept sculpt -> rigged game character): STATE 2026-12-26
Director 2026-11-17: cartoon and most organic shapes go concept -> oxidegen make_point_cloud (mesh_ply) -> THIS -> rig -> ROM -> refine. The playbook is
retopo_guide.md. Ledger C514 (provisional until blind runs).

## Where things are
- Code: artretopo_*.py (each docstring is the spec; numpy / scipy / PIL; no trimesh / shapely / cv2), blender_artretopo_*.py, tools_retopo.py (18 tools: start, look,
  slices, measure, check, fit, fit_cylinder, primitives, cage, press, bake, fill, assemble, compare, armature, rom, lod, report), tests/test_artretopo*.py.
- **Before landing a change to this code** (`artretopo_*`, `blender_artretopo_*`, `tools_retopo.py`): besides `bin/suite`, run its slow tests,
  which the suite's fast tier skips, on the same head: `/mnt/data/hifipushie/bin/capped uv run pytest -q -m slow tests/test_artretopo*.py`.
- Playbook: guide(topic="retopo") = src/hifipushie/retopo_guide.md; worked cages: examples/retopo/{mabel,scraps}_cage.py (topics retopo_mabel / retopo_scraps). Blind kit: docs/blind/artist_retopo.md.
- Regression: /mnt/data/hifipushie/artretopo/regression/ (run.py, scraps_props.json, mabel/, scraps/).

## Prod input (oxidegen mesh_ply, v186): read this before a blind run
mesh_ply is turned by the concept camera's yaw, so a 3/4 concept leaves the character ~33 deg off: NOT mirror-
symmetric about x = 0 (mirror error 0.11-0.15). retopo_start now finds the mirror plane and turns it back (Mabel +33.25, Scraps -32.75, The Major +33.75 deg; error -> 0.005-0.01).
Facing is checked by eye (mirror symmetry can't tell face from back; the nearest turn is taken). Feet on z = 0.

## Open (ranked)
1. The racers' build goes on one at a time (braynard-racing's own notes say which).
2. Mabel knee_up 133 / crouch 182 squashed (stubby-leg knee crease); huge-head arms_up stretch.
3. Spring bones for hanging parts (Hettie's wattle) next; a wing's loop layout and parts' cages untried blind; karts: not this path (oxidegen kart-retopo).

## How it works now (12-21 .. 12-23; proofs under /mnt/data/hifipushie/racer-*)
- start / clean / repose each make a new sculpt, state.json says which is current, made.json ties the steps by content. Still to do: port run.py.
- Weights: solved over the 20 poses and their mirror images, on a copy welded along the UV seams, four bones a vertex (artretopo_posefit, _skin).
  Turned over, 20 poses summed, ours / the approved files: Mabel 8 / 413, Marmalade 0 / 938. Trap: a wholly pinned cage bakes black.
- Tail, ears, eyelids: optional joints + cage groups (artretopo_extra, blender_artretopo_{extra,lids,eyes}); a separate lid piece: made-up shape only.
- Low detail: what its rays missed or hit too deep comes from the finished full mesh (blender_artretopo_lod). By vertex, or by "invented skin": worse.
- Lines: `c.trace`, `c.eye`, `c.lips`, `c.loops`, `c.lid` draw a face; `c.follow` reports how far a loop strays from its line.
- Pits and ear hollows: rim, wall and floor all free, pressed (12-24; pinned, the rim sank up to 5 mm inside an ear's lip and its paint smeared; giving pinned points
  the sculpt's colour in the bake was tried: the form stays wrong, and an ear's paint comes right only with a 6 mm reach, whose other risks are untested: /mnt/data/hifipushie/racer-ears/pits). Mabel's and Marmalade's finished cages are as they were.
- Narrow clefts (12-24): `c.slot(line)` (artretopo_slot). Mabel's hoof and hand clefts on a copy, before | after: /mnt/data/hifipushie/racer-ears/slot; her finished cage is as it was.
- Colour the sculpt never shows (artretopo_tint): a lid with under 10 % showing at rest takes the brow just above the brow's edge, in the same place
  along the hinge, else what shows of it; the low detail's drawn lids are copied from the full mesh; an eye's drawn rim and closed lips take the sculpt's colour beside them; the mouth is dark from 5 mm behind the lips on.
- Left out (artretopo_leftout; 10 s at 1M triangles): start and primitives name the sculpt's loose shells, press and report what neither the mesh nor its bake carries (out of the
  bake's rays, or a wall over 60 deg and 0.5 % of the height). A loose piece is cut by name, {type: shell, at: a point on it}. A warning never stops a step (NOT FULLY CHECKED).
- Which piece is the body (artretopo_body; 12-24, Joe's decision): the one with most surface AND most triangles; where they differ retopo_primitives stops, names both and asks for `body=`,
  which always wins. Both can agree on the wrong one (a floor meshed as finely as the character): said, not asked. Repose has no such choice (artretopo_arm).

- Any skeleton (12-26): retopo_armature `bones=` (artretopo_skeleton, _animal: poses by role; _unturned: the glb keeps names, parents, rests; _given: a finished mesh). Topic retopo_animals.
  Proved on a 41-bone cow with a game's own trot, leap, walk and stand clips. A check that is only a person's says NOT RUN in rom_final.txt.
- Through the oxidegen runner (artist_caps POLICY): sculpt, concept, finished mesh come in as library versions, cage code, pressed cage, final, rigged, LOD glbs and the report go back as task files.

## Open
- LEFT OUT finds on the shipped racers: Mabel's horns (dropped), her hooves' clefts (12 mm) and hands' clefts (17 mm); Marmalade's ear hollows' outer
  walls. All true (looked at: /mnt/data/hifipushie/racer-leftout/claims.jpg), none drawn yet. It does not look inside mouths (teeth fused in).
- Faint ridges on the back beside a moved shoulder; lumps on a raised tail's root.
- Marmalade's redrawn face, posed (/mnt/data/hifipushie/racer-facepose, poses_*.jpg): mouth dark, lids in the brow's colours, full-detail lid shut over the ball.
  Low detail: lids whole at half and shut, no back faces (a lid's weights go by the cage's groups: blender_artretopo_lodweights, lod1_groups.json).
- Marmalade: her lip pocket is shut (the 49 mm2 counted the lips' own skin). Her finished cage has no `c.lid(cover=True)`: with it and shut 47 (/mnt/data/hifipushie/racer-lids2/fix, compare.jpg)
  the ball beside the lid half shut goes from 97..126 mm2 to 0, through the shut one 10 to 0, both detail levels; at rest and wide as before.
- Mabel's redrawn eyes (/mnt/data/hifipushie/racer-mabeleyes, eyes.jpg): the brow IS the lid (`c.eye(brow=)`, no shell), accepted 12-23. Left: half shut, white
  climbs at the outer corner; wide, a notch at the lid's outer end (her brow's line stops 6 mm short of the eye's edge, and `c.eye` now says so; traced on, both go: a numpy trial); low detail: that notch at rest, facets on the nose side, a dark step at the corner when shut.
- Mabel: creases under the jaw when the head turns. An eye's support lies nearer than `out` on a flat face; moving it moves every character's.
- Eyes set aslant: one hinge, said in retopo_primitives `eyes=[{c, R, axis}]` (artretopo_extra.hinged), proved on made-up balls only (tests/test_artretopo_slant.py);
  a brow that slants with no axis said is taken for a level eye, and nothing asks.
- Said now, not silent (12-24): several balls on a side (the lids' `c` picks), a group name the tools use (artretopo_names), long edges whose skin sags
  (artretopo_sag; true on both racers: Mabel 6 places, 13 mm at a hand, Marmalade 2), an open mouth's bag painted dark (cage_bag.json -> low_bag.json).
  A long edge is reckoned for `c.levels`: pressed with other levels, the press says the note is out of date.
NEXT: draw what LEFT OUT names on Mabel (horns as a part, the clefts in hooves and hands), then look whether the wall height (0.5 %) is right by eye.
