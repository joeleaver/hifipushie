# Artist retopo (a fused concept sculpt -> rigged game character): STATE 2026-11-17
Director 2026-11-17: cartoon / Pixar / non-realistic characters and most organic shapes go concept -> oxidegen
make_point_cloud (mesh_ply) -> THIS -> rig -> ROM -> refine. It replaces loop-plan (branch loop-plan stays unmerged,
untouched) and limb loops. Codified from the oxidegen spike artifacts/budget3d_spike/retopo/ (3 rounds, Mabel +
Scraps); its lessons are in retopo_guide.md (the playbook) and the tools. Ledger C514 (provisional until blind runs).

## Where things are
- Code: artretopo_{poly,mesh,sculpt,cage,mouth,check,measure,run,steps,fill,sheets,study,report}.py (numpy / scipy /
  PIL; no trimesh / shapely / cv2), blender_artretopo_{common,press,bake,assemble,compare,rig,rom,posecheck,look}.py,
  tools_retopo.py (18 tools: start, look, slices, measure, check, fit, fit_cylinder, primitives, cage, press, bake,
  fill, assemble, compare, armature, rom, lod, report), tests/test_artretopo.py.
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

## 2026-12-21: told, not guessed; nothing overwritten (branch puddles-retopo-lessons)
- retopo_repose: the caller marks each hand and a loop round the arm's root (artretopo_arm, artretopo_patch); no Blender.
- start / clean / repose each make a new sculpt; state.json says which is current (artretopo_state); made.json ties cage
  -> press -> bake -> fill -> rig -> rom by content (artretopo_made). Old run folders are refused. Still to do: port run.py.

## 2026-12-22: weighed as it ships (branch retopo-rig-weights)
- Weights on a copy welded along the UV seams, four bones a vertex (artretopo_skin); retopo_rom reports seam_gap_mm: 76 / 21 mm -> 0.

## 2026-12-23: weights over all poses (branch claude/racer-improvements-6f92f0)
- artretopo_posefit: shares solved over the 20 poses + mirror images; retopo_rom counts turned_over (seen; LOD1). Unwrap keeps
  lengths; the gutter is filled whole; the press counts what is out of its reach. Proof: /mnt/data/hifipushie/racer-proof.
- Turned over, 20 poses summed, ours / the scripts' approved file: Mabel 8 / 413, Marmalade 0 / 938; 14 unseen poses 9 / 442, 29 / 752. Trap: a wholly pinned cage bakes black.
- Blind look: a near tie with the approved files. More EVEN makes the back ridges worse (tried 20, 60). Open: faint ridges on the back beside a moved shoulder; Mabel's 8 (leg poses).

## 2026-12-23: tail, ears, eyelids (branch claude/racer-lids)
- Optional joints "tail" / "ears" / "lids" + cage groups (guide "A tail, ears, eyelids"): artretopo_extra, blender_artretopo_{extra,lids,eyes}.
  retopo_rom measures how much eyeball shows half shut, shut, wide. The fit keeps its best round; head-only skin never moves.
- Eyeball seen with the lids shut, left / right, ours | approved: Marmalade 0.0 / 0.0 % | 0.0 / 0.0; Mabel 3.7 / 3.5 | 5.1 / 4.7.
  Turned over: 0 in every pose but lids_shut (skin folding under the brow: 190, 104; approved 78, 12).
- Proof: /mnt/data/hifipushie/racer-lids. Open: a cream patch on Marmalade's dark lid (nose side, the sculpt's colour there), small crumples
  at the lid's inner corner, lumps on top of a raised tail's root; a separate lid piece is tested on a made-up shape only.
## 2026-12-23: colour round the eyes (branch claude/racer-smears)
- Black smears, chin dashes and torn patch edges are gone on both racers, LOD1 too: what its rays missed, or hit deep past a nearer surface, comes from the
  finished full mesh (blender_artretopo_lod). By vertex, or by "invented skin", was worse. Proof: /mnt/data/hifipushie/racer-smears/f2.
- Open: retopo_primitives keeps only the biggest piece and drops the rest unnamed (Mabel's horns); nothing says when a cage skips a feature
  (her nostrils: normal map only); a brow needs its edge in the cage (fitting the cage to its own smoothed surface doubled creases).

## 2026-12-23: a loop's own line (branch claude/racer-limitfit-da77e4)
- `c.follow` + artretopo_lines: cage and press report how far a loop strays from its line. It only checks. Marmalade's face redrawn by hand outside the
  repo, pressed in Blender: brow 16.5 deg (sculpt 17, was 52-62), muzzle 1.5 mm off (was 5.4), sharp edges 63 = 63; folded quads 10, was 2 (outer eye corners).
NEXT: cage methods that DRAW it (trace a line, rings 8 to 12 / 16, land a rim, eye, ball / pit); then Mabel's nostrils; bake, rig, pose; seat and grip.

## 2026-12-23: eye rim, lid rows (branch claude/racer-facepose; stopped at the budget, bake / rig / pose NOT settled)
- `c.eye`: rim 1 mm inside the ball, rim points straight across from a close hole. Pressed in Blender with n=18: folded 2, sharp 14 (before the lid rows).
- `c.lid` adds shell rows (STEP 25 deg): one face from the front row to the root cut through the ball. Fast tests only: not pressed, baked or posed since.
- Pose pictures and range-of-motion numbers so far are from before the lid rows (ball seen through the shut lid; low detail shows into the head).
NEXT:
1. `artretopo_mouth.sock` lays bag rings from -x to +x, but the opening runs from the line's own first corner: a lip line drawn from +x gives a twisted bag, a
   wall close behind the lips. Not run: `side = 1 if xs[half] > xs[0] else -1`, `x = mc[0] + side * w * math.cos(...)`; test a line and its reverse.
   Until then draw the lip line from -x to +x.
2. `lid_colour` spreads the few lid vertices that show at rest over the whole lid: a lid hidden under the brow takes the colour of its peeping corner.
   Wanted: next to nothing showing, read the skin over the lid (ray outward). Put the choice in artretopo_extra, with a fast test.
3. Press to pose sheets again (all.sh in the work folder), low detail with lids half and shut first; then the pose questions.
