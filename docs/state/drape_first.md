# STATE: drape first (docs/proposals/drape_first.md; approved 2026-11-16)

Steps 4-6 rebuilt the draper's way: TOILE (the garment's 3D surface on the body), MARK, CUT AND FLATTEN.
Runs R1 (C489) -> R2 (C490) -> R2b (C491) -> R3a (toile, C492) -> R3b (mark + cut, C493) -> R3c / R3c-2 (made pieces, C494)
-> R3d (lengths from the toile, C495) -> R3e (cap ease, girth rings, C496) -> R3f / R3f-2 (collar draped, C497-C498).
History: docs/notes (grep C489-C495); spikes/r1_*, r2_*, r2b_*.

## Tools (each module's docstring is the spec)
- garment_toile = step 4 (toile*.py). Proof /mnt/data/hifipushie/r3a (all rows PASS).
- garment_mark = step 5 (mark.py, mark_lines.py, mark_split.py, mark_tool.py, mark_flap.py): marks cut their region
  exactly; rows marks, separate, pieces, seams, gorge. Proof /mnt/data/hifipushie/r3b: PASS (10 pieces, 17 step-1 seams).
- garment_cut = step 6 (cut.py, cut_tool.py, flatten.py, cut_made.py, cut_flap.py, cut_layers.py, cut_collar.py, cut_ease.py): each
  piece one disc, LSCM + ARAP, strain per piece; runs named; plain seams trued; then MADE pieces: flaps (lapel unfolded
  across its roll onto the front), layers (facing / canvas traced off the front's flat), collar (cut from step 4's
  flap behind its gorge marks, fall unfolded about the roll). The block -> draft_own_gate.gate.
  Writes cut/flat.npz, pattern.json, cut.json, flat_sheet.png, cut_3d.png.
- Record: steps 5 / 6 name garment_mark / garment_cut. chain_garment's from_chain writes only 8; a build that stops is
  step 7's failure, back to step 6 (R3b-2).
## R3d..R3g (C495-C512), details in codified.md: step 6 tapes / places from the toile; collar draped on the toile and
  unfolded at the cut; lapels + collar ONE turned flap (toile_flap, split at the gorge by mark_flap); the roll drawn ON
  the toile (R3f-10: collar rises to the trace, strain 13.6 %); shaped cloth (cut_shape, +-8 % per run); cone points =
  2 x the roll's turn (crease rule); flatten by the threads (flatten_threads; body 90, collar 45 deg).
## R3h (C513): gentler collar. Proof /mnt/data/hifipushie/r3h. The cone is the neck edge's corner at the side neck
  point carried up the 30 mm stand (fall folded down turns with it: +125 deg). Fall re-landed along its outer edge
  (fan_fall: curvature -300 -> -184, thread 5.81 -> 4.84 %). Step 4's collar row fails cone points > CONE_MAX_DEG 15.
## R3i (C515): the front neckline ONE arc on the toile (toile_neck.py, 12 mm behind the HPS, r 23 mm, gate 35 deg read).
  Side-neck turn 76 -> 33 deg per 10 mm; cones +125 -> +147 / +144 (the turn's SUM sits in one cone window).
## R3i-2 (2026-11-17, C516). Proof /mnt/data/hifipushie/r3i2 (go.sh, cut.log, seams.py, lapreal.py; ws = R3i's toile).
- test_toile_flap's gorge (43.2 / 45.4): the lapel was flattened with the BODY's up as its warp; a turned flap's threads
  are its piece's reflected across the roll (flatten_threads.turned_up, in the tangent plane; cut_flap + gorge_seam use
  it): test 42.6 3D -> 43.2 / 42.7. On the JACKET the lapel's gorge reads 47.4 3D vs flat 40.7 (z) / 45.0 (isotropic) /
  61.8 (turned): its mesh twists at the gorge corner (turned up flips between rows 0 / 4 / 8): open.
- NECK RUNS, what was wrong: step 6 NAMING, not the toile. The front's curved neckline (HPS -> gorge, 50.5 mm, falls
  41 mm) was classed "side" by slope = front_2; front.L:neck was the lapel's gorge run past the corner. The collar's
  columns took the nearest neck edge: back 136.9 / front 22.4 vs garment 109.4 / 46.1 (3D). Fix (cut.runs_of): a
  declared edge in two runs hands the shorter (seam | it | one other free edge) to that edge. Now back 109.9 / 109.4,
  front 49.5 / 49.8 (3D, off 0 mm); split_gorge cuts the rest as notch.
- Against step 1 / body: back 110 vs step 1 73 (+50 %); body neck tape CB -> widest 94.3, widest -> CF 103.1 (girth 406);
  the toile's CB sits 26 mm under the tape's CB (draft back depth 15 below the HPS; the tape rises at the back). The
  shoulder seam meets the neck at the neck tape's widest point (= body_tape hps.L): not placed forward.
- THE GORGE (reference + traces.json): the roll trace's top (69, 1508.6) is step 4's gorge point, 40 mm straight below
  the HPS. The collar_top trace starts at the collar end's gorge corner (106, 1485) and turns at the notch (124, 1496):
  37 mm out, 23 mm lower. Step 1's own words: the gorge runs "from the notch to about 3 cm short of the shoulder", i.e.
  the drafted front neckline is the GORGE LINE carried up to the shoulder seam: nearly straight from the notch toward
  the HPS (~40 deg above level), no 90 deg turn. CORRECTED (coordinator, enlarged crop): the dark jacket collar RISES
  beside the neck behind the light shirt collar to just under the jaw; only the notch sits low (about collarbone level).
- Cut (bias, unchanged toile): thread 4.37 %, shear 21.6 deg mean; cones +147 / +144 / -62; flat 410 x 126, neck 346 /
  roll 354 / outer 539. Neck seams flat / garment: front 57.2 / 49.3, back 116.9 / 104.5 (threads 13.5-30.8 %).
  style_lengths: neck_back 115 vs 73, neck_front 58 vs 77 (now info), gorge 53 vs 69 (info), end 54 vs 35.
- Not done (budget): step 4 not rebuilt, so cones, collar height and looks are R3i's (look_dev4_arc.png).
## Left: downstream readers (chain_garment piece_start, garment_details, draft_own_tool.flat_check) read FLAT from a
  FreeSewing draft dir, not pattern.json; side / sleeve_under tapes; seam truing / shape rows not thread-aware yet.
NEXT: step 4 by construction: the front neckline = the gorge line (collar_top trace's gorge corner -> notch) carried up
to the shoulder seam, the roll crossing it; the gorge point off that line, not the roll's top; KEEP the collar's height
beside the neck (to the trace); then cones / height / look; cut on the bias. Still a cone -> Joe: seam along the roll.
