# body_rig: how MakeHuman bodies deform when posed

## Current best (2026-12-28)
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

## Open faults, ranked by what shows
1. Garrett's arm thins more below the shoulder than a real man's; his shoulder top is a little flat between neck and arm overhead. His
   neck-to-shoulder line is level with the arms out (a ridge there swelled his neck). Only these two bodies looked at.
2. Knee: calf less full than a real one, shin line soft. Knee and elbow past ~90 deg: a small pinch at the end of the fold, a few faces still cross inside it; an elbow at 135 stretches a little more than with the old key.
3. Tess's elbow at 130 is lumpy with a ragged pinch in the crook; a dip above the kneecap on both. Wrist: no creases; bent back it was judged without a reference. Seat: no gluteal fold.
4. One leg raised alone: up to 4x stretch by the crotch (2.6x before the hips shared the middle; 5.7x with no fix).
5. Arm raised forward, and hips past 90: only partly helped (no key of their own).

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
Joe judges the bending as a whole (raised arm redone after Joe's no: r/joe6_*, `uz.sh`; joe2_* arms out, joe3_* knees, joe4_* elbows, joe5 wrists; one joint again: `jgo.sh`).
No tests, no landing before his yes. Then: read the diff, merge main, smoke run, tell the coordinator.

## History
docs/notes/codified.md C547-C554, C558-C568.
- NECK + SHOULDERS: Joe asked for Garrett's shoulders 18 deg lower, then the neck first. base.head.neck_lift + shoulderdrop.proportion
  (reseats pinned joints): 15 mm on br_garrett_n15: collar line 14 mm lower, throat hollow only 2, hump gone, slope 20 deg by the tape with NO drop, poses as clean as
  before; + 18 deg (br_garrett_n15d18) = 28, bottle shoulders. Joe picked NECK FIX ONLY: saved with body_rig/scripts/apply_garrett.py --save once landed; then clothes refitted.
  Top of head over the pit, on the FINISHED skin: Garrett 294 (ANSUR 319, -2.1 sd; 296 with the lift), Tess 285 (300), women ~-1.6 sd: in range. NEXT: land, then save it.
