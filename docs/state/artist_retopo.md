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
- Folded in from Hettie (oxidegen, 11-17): backface hits = coverage misses, diffusion seeded from true hits, ring_clip
  for fused limbs, finger chains (wings = arms) weighted by geometry, pose-time aim, the wheel grip solved by IK + a
  curl search, separate parts (cut, own cage + press, base clipped under the body, own bake reach / near, contact
  shadow refilled), beak split + bag, head_only, shoulder midline fade, neck_ramp, normalise, foot hub + cone tips.
  Weights module: blender_artretopo_weights.py. Rig re-run: Mabel arms_forward_90 stretched 16 -> 5, rest +-3.
- Playbook: guide(topic="retopo") = src/hifipushie/retopo_guide.md; worked cages: examples/retopo/{mabel,scraps}_cage.py
  (guide topics retopo_mabel / retopo_scraps). Blind kit: docs/blind/artist_retopo.md.
- Regression: /mnt/data/hifipushie/artretopo/regression/ (run.py, scraps_props.json, mabel/, scraps/).

## Regression (spike's high.ply, its final settings) vs the spike
- Cages: identical vertex for vertex (Mabel 478 v / 476 q; Scraps 568 / 566; Scraps' lower lip now pinned too).
- Press (levels 1, relax 6, after 1): Mabel 7616 quads, 4 folds (spike 4-5); Scraps 9056, 96 (spike 101-108).
- Bake repair: Scraps misses 43.8k / invented 1162 verts (spike 45.8k / 1146). final_cmp: same look, a little cleaner
  at the lip crevice and ear edge (hole fill is now nearest + smoothing, not OpenCV TELEA).
- ROM: every pose within +-3 edges of the spike, both characters. arms_up (aimed 30 deg off vertical): with the
  spike's 11-17 morning aim Mabel 4/128 (spike 4/123), Scraps 41/39 (41/39); with Hettie's pose-time aim (no clavicle
  share, helper half the aim) Mabel 24/51, Scraps 20/54. The spike's rom_final.txt files predate the aimed pose.

## Prod input (oxidegen mesh_ply, v186): read this before a blind run
mesh_ply is turned by the concept camera's yaw, so a 3/4 concept leaves the character ~33 deg off: NOT mirror-
symmetric about x = 0 (mirror error 0.11-0.15). retopo_start now finds the mirror plane and turns it back (Mabel
+33.25, Scraps -32.75, The Major +33.75 deg; error -> 0.005-0.01; Mabel then matches the spike's frame within ~1 cm).
Facing is checked by eye (mirror symmetry can't tell face from back; the nearest turn is taken). Feet on z = 0.

## Fixed after the regression (2026-11-17, Joe asked)
- Mabel's mouth sat on the muzzle front 3 cm above her lip crease and gaped 6 mm (the spike's too): the lip arc now
  goes onto the crease (`c.crease`), lips 0.5 mm apart, a thin lip-roll ring before the bag: closed at rest.
- Scraps' eye: skin beside a prop takes the sculpt's own vertex colour at the nearest body point (the dark socket
  ring is back); only pinned (invented) skin is diffused. mouth_open_20 stretched: Mabel 239, Scraps 482 (the roll).

## Open (ranked)
1. The racers' build goes on one at a time (braynard-racing's own notes say which).
2. Mabel knee_up 133 / crouch 182 squashed (stubby-leg knee crease); huge-head arms_up stretch.
3. Spring bones for hanging parts (Hettie's wattle) next; a wing's loop layout and parts' cages untried blind; karts:
   not this path (oxidegen kart-retopo).
4. No CLAUDE.md thread line: it is at 8189 of 8192 bytes (test_codified); the coordinator adds one if it trims.

## 2026-12-21: told, not guessed; nothing overwritten (branch puddles-retopo-lessons)
- retopo_repose: the caller marks each hand and a loop round the arm's root (artretopo_arm, artretopo_patch); no Blender.
- start / clean / repose each make a new sculpt; state.json says which is current (artretopo_state); made.json ties cage
  -> press -> bake -> fill -> rig -> rom by content (artretopo_made). Old run folders are refused.
- Still to do: port the regression kit (run.py: the old layout).

## 2026-12-22: weighed as it ships (branch retopo-rig-weights)
- Weights are made on a copy welded along the UV seams, four bones a vertex on body and LOD1 (artretopo_skin,
  blender_artretopo_skin); retopo_rom reports seam_gap_mm and any vertex over four bones. Duvet and Marmalade re-rigged on
  copies: seams 76 / 21 mm -> 0; crouch's stretched edges 51 -> 6, 132 -> 32 against what the exporter's cut shipped.
- Left out of the racers' limit4.py scripts: their fade heights and wool boxes (one character's numbers), eyelid and tail
  bones (a feature of its own).
NEXT: repair Max, Hettie, Mabel and Scraps' shipped weights; eyelid and tail bones as joints of retopo_armature.
