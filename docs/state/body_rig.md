# body_rig: how MakeHuman bodies deform when posed

## Current best (2026-12-28)
- Production rig (Mixamo joints, twist + bend helpers) unchanged; its weights unchanged. New: pose correctives for people
  (`correctives_fill.is_person`: body source "makehuman" or "human") are `correctives_fill.py`'s: shoulder raise 45 / 90 / 125, elbow 60 / 100 / 135,
  wrist 60 both ways, hip 90, knee 90 / 130, per side. Same drivers (json rig.correctives), same morph-target format.
- Blind review, 30 shuffled pairs over Tess and Garrett, before the knee fix: new better 24, old better 4 (all knees), same 2.
  The knee was then rebuilt (C547) and the hips share the crotch; see "Judging" for the second look.

## Open faults, ranked by what shows
1. Arm overhead: Garrett's back shows a short jagged crease at the shoulder blade; armpit corner; no deltoid shape reads.
   The collar bone doesn't rise with the arm unless the clip turns the Shoulder joint.
2. Knee and elbow past ~120 deg: a few faces still cross inside the fold; no flesh bulge.
3. Wrist: a smooth bend, no creases or wrist bones. Seat: no gluteal fold.
4. Arm raised forward, and hips past 90: only partly helped (no key of their own).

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
- Models: br_tess, br_garrett (bare copies of dt_tess, gc_garrett).

## NEXT
A collar-bone rhythm: a driver note that turns the Shoulder joint with the arm (about a third past 30 deg), and an
arm-forward key; then the overhead back crease.

## History
docs/notes/codified.md C546-C550.
