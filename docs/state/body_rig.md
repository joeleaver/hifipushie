# body_rig: how MakeHuman bodies deform when posed

## Current best (2026-12-29): LANDED, main 01c5fea8, Joe's yes
- gc_garrett v11 SAVED = the longer neck (base.head.neck_lift 0.015, 29 joints reseated; nothing else differs from v10, equal to
  br_garrett_n15). Go back = v10. His clothes still sit on the old body: the clothing session refits them. No DRESSED export with
  this neck exists (the pattern gate refuses the old shirt on it).
- Full game export, body only (br_garrett_n15_bare -> body_rig/exp/land_garrett_bare/garrett_bend_trial.glb, 24 correctives): bends
  as previewed. Body 15,676 triangles of 15,000 undressed (15,917 before this work); sheets r/land2_{arms,joints,head}.png.
- Production rig (Mixamo joints, twist + bend helpers) unchanged; its weights unchanged. New: pose correctives for people
  (`correctives_fill.is_person`: body source "makehuman" or "human") are `correctives_fill.py`'s: shoulder raise 50 / 85 (collar bone rising, muscle forms: C564) and one at each body's full reach (188 total; masses C568); a clip's still collar bone is turned by collar.py (C566), elbow 60 / 100 / 135,
  wrist 60 both ways, hip 90, knee 55 / 130 (its 90 key is the old one), per side; knee, elbow, wrist forms: hinge_forms.py (C567). Same drivers (json rig.correctives), same morph-target format.
- Blind reviews, shuffled pairs, old | new: Tess and Garrett, whole pose set 24 of 30 for the new (knees lost); knees, elbows,
  seat again after the knee was rebuilt (C547) 11 of 16. Six other builds 12 of 21: every clear win (11) is
  the new one's, its 9 losses are slight and 5 of them were the pointed knee.
- Knees after that: 130 deg, 9 builds, with a kneecap face (C553) 15 of 17 for the new; at 90 deg, 8 builds, 0 of 12, so a person
  keeps the OLD key there (C554, `correctives_fill.KEPT`). 110 (their blend) looked at on three bodies: no seam.
- Checked in real exports of br_tess and br_garrett: 22 targets and driver rows, posed skin as the preview (worst vertex 7 mm).
  bin/suite on bd034ca7: 2462 passed, 4 timed out
  waiting in the shared memory queue (test_artretopo pinned part, test_recolour_masks x3), so exit 1;
  those four passed on their own once the queue had room. The final sheets (sheet_{tess,garrett,shapes}.png) were rebuilt but not looked at.
- Overhead shoulders are the big win (torn before, on every build). Knees and elbows are small wins, near ties.

## Other body shapes (rest sheet: /mnt/data/hifipushie/body_rig/shapes_rest.png)
- No fat person can be made: weight 1.0 is BMI 24 (woman) / 26 (man); obese starts at 30. SHAPE job, not this thread.
- `height` scales the whole body: a short adult is an average one shrunk. The thin woman (weight 0) keeps a full bust.
- `fat.py` (scripts) extrapolates the weight targets to BMI 33 / 36 inside one process, for rig tests only.
- Per build, worst left: fat = thigh and belly, calf and thigh cut through each other instead of squashing, a jagged
  shoulder top with a knob on the man's back; thin = hollow groin, hips like pads; child, short, tall = as Tess.

## Known small faults, for later (Joe, 2026-12-29: "I think we're ok for now")
1. A dip above the kneecap on both bodies. Calf less full than a real one, shin line soft; a small pinch at the end of the fold.
2. Garrett's elbow: a thin bright sliver in the crook at a right angle, a flat bright patch at a half bend; bumps on the point (his detail map).
3. Arms overhead: a rough patch of shading in Garrett's armpit from the side, a trace of it on Tess. Wrist: no creases. Seat: no gluteal fold.
4. One leg raised alone: up to 4x stretch by the crotch (2.6x before the hips shared the middle; 5.7x with no fix).
5. Arms raised FORWARD: never looked at since the raised-arm rework (no key of their own); hips past 90 only partly helped.

## Faults from the export (pictures, scripts: /mnt/data/hifipushie/ear_shoulder)
1. EAR, FIXED (C571): the ear's texture chart lay over itself, so the rim and the dark hollow 15 mm behind it had the same
   texels. OLD: the export from before this work had it on both ears, Tess's too (body, lips, mouth). No chart of any part
   may overlap itself now (blender_unwrap.py `_unfold`): 0 shared texels on Garrett and Tess, was 2,427 and 7,084; new export in out/final, pictures in show/.
2. SHOULDER SHADOWS, FIXED (C572): the review camera, not the mesh. Every orthographic EEVEE look now fits its clip range
   (blender_clip.py) and shows the real soft arm shadow, as Cycles does. No engine was run. blender_cloth.py's own views
   still have the wide range (clothing session's file).
3. The knee: fault 1 of the list above (the dip above the kneecap, the pinch at the end of the fold), seen in the export too.
- Not faults: the lip specks (preview render only); a jagged armpit or a line across the elbow = the GLB imported WITHOUT
  merge_vertices=True (blender_game does it right).
- bin/suite does not export a rigged person: it passed with a crash in it (01c5fea8). After touching correctives run
  body_rig/scripts/allkeys.py (every key through the real solve).

## Garrett's rest shoulders
High and flat beside his concept: shoulder line 13 deg from the neck out, collar bones level (joint z = collar bone's z).
Proposal shown to Joe, NOT applied: turn the collar bones down ~10 deg (slope 18) or 18 (slope 22), arms' angle kept.
His body is approved: changing it needs Joe's yes, and his garments were fitted on it.

## Decisions in force
- Joint names, order and rest stay Mixamo's. Creatures and stylised bodies keep the old correctives (keys and targets
  identical on troll and goblin; the fox has none).

## Dead ends
- As-rigid-as-possible relax on a tube: a straw's kink. Smoothing the turn at the knee: a hose, no kneecap.
- Stretch alone at the knee: hardly shows without the sudden turn.

## Commands (/mnt/data/hifipushie/body_rig, scripts/env.sh first)
- `go.sh <model> <tag> <poses|->` rig + EEVEE shots (OLD=1 = the old correctives); `cmp.sh` before over after;
  `cross.py <tag_model>` crossing / stretched / squashed edges; `mix/` in-between and diagonal angles; `drop.py` shoulders.
- Models: br_tess, br_garrett (bare copies of dt_tess, gc_garrett), br_s_* (body shapes; `shapes.py`, `rest.py`, `bmi.py`).

## NEXT
His clothes refitted on v11 (clothing session), a dressed export (it gets both fixes above), then the knee.
Judge with the baked detail drawn (C569): `gv.sh` shoulders, `ev.sh` elbows (both run `fine.py`); `jgo.sh` one joint; `ez.sh` close-up of a crook.

## History
docs/notes/codified.md C547-C554, C558-C570.
- NECK + SHOULDERS: Joe asked for Garrett's shoulders 18 deg lower, then the neck first. base.head.neck_lift + shoulderdrop.proportion
  (reseats pinned joints): 15 mm on br_garrett_n15: collar line 14 mm lower, throat hollow only 2, hump gone, slope 20 deg by the tape with NO drop, poses as clean as
  before; + 18 deg (br_garrett_n15d18) = 28, bottle shoulders. Joe picked NECK FIX ONLY: saved as gc_garrett v11 (2026-12-29).
  Top of head over the pit, on the FINISHED skin: Garrett 294 (ANSUR 319, -2.1 sd; 296 with the lift), Tess 285 (300), women ~-1.6 sd: in range.
