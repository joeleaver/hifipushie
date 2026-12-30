# STATE: Tess export -- rewritten 2026-12-29: Tess on her new head

## Current best
- **tn1**: /mnt/data/hifipushie/tess_new_head/exp/tn1/tn_tess.glb + _LOD1/2/3.glb, report tn_tess.json. NOT approved by Joe.
- Model workspace/tn_tess v6: head `tfge_4` (approved), body `dt_tess`, hair `th_W18` groom re-seated via hc_s2 at 1.24x,
  skin `tp_k19_a16` (not approved), frozen s18 coat / sweater / jeans. BUILD_VERSION 38.
- Options: role hero, lods, rig, face_shapes, cull_under_cloth; hair_clumps.FILL = 1.0 set in the script. No gate refused,
  nothing left out. 722 s, stored peak 4.83 GB.
- Triangles: LOD0 86,255 of 103,000 (card faces once; 106,947 with back faces), LOD1 49,712, LOD2 23,899, LOD3 9,699.
- rc2n (old head) is no longer on disk; its renders are: /mnt/data/hifipushie/judge/runs/rc2n_88b51928/renders.

## What the pictures show (r/joe_1..4*.png, singles in r/f1)
Good: reads as the approved head; skin, lips, nose, ears clean; smile natural without the lost fit files; no pinholes seen at
the teeth; no strip lines in the garment maps (rows at 128 checked by number and by eye).

Faults, worst first:
1. Arms straight up: the coat's sides stretch into flat wings at both armpits, holes in its back. Rest pose is fine. The
   garment export thread names the armpit as its next item (docs/state/garment_export.md). Not seen whether rc2n did this.
2. Skin through the sweater, her left chest: ~6 cm2, skin 2-6 mm in front of the knit (scripts/hole.py). Not in rc2n's
   pictures. Not known: the carry onto this body (up to 17 mm) or the sweater's decimation to 2,042 triangles.
3. Hair cards: chunky, a lifted ragged clump on the crown, wide parting, the cap's scribbles at both ears. rc2n had the same
   kind, less lift. The approved groom itself (r/sheet2_hair.png) is far better: the loss is in groom -> cards. This export
   passed FILL only, as rc2n did; tess_hair.md's better r47b settings were not used (check they still exist).
4. Coat collar crumpled and torn at the edge, lapel notch ragged: the same in rc2n.
5. Teeth lumpy close up (44 + 31 folded edges); irises greener here than in the skin view; small specks at a pocket.
Older, still open: nape bump (hidden by hair and collar here; also on the approved head), faint temple warmth, pale jaw
corner, no freckles, parting ~12% wider, colour step at the body's chart borders (1.58, not visible in these views).
Not checked: LOD1-3 by eye; seated and clip poses (assembly/r56/poses is gone, so culled faces may show in some); other
expressions; a blind review.

## Fixed on the way
- `asset_hidden.cull_tris` cuts the head / body split too (LOD1 failed to write). `base_gnm_parts.sd_gnm_piece` gum fix;
  mesh cache keys carry BUILD_VERSION. Garrett's jaw (gp_h6c, a copy) looked at from both sides with the gum fix: clean.
- Open, minor: `skin_read_frames.py:33`, `skin_marks_map.py:28` caches lack BUILD_VERSION; `scene_sync.look` shows old
  meshes until a sync.

## Commands (`. /mnt/data/hifipushie/tess_new_head/scripts/env.sh; cd $WT` first)
- Export: `CAP=12G python3 $TN/scripts/guard.py 8 3600 $TN/r/export.log /mnt/data/hifipushie/bin/capped $PY $TN/scripts/export.py`
- Pictures: the same with `CAP=8G`, `6 900 $TN/r/pics.log` and `$PY $TN/scripts/pics.py <glb> <out> [names]`; sheets: joe.py.
- HP_LOD_DUMP=<file> on an export keeps the LOD inputs.

## History (grep only)
docs/notes/game_ready.md "## r62" (rc2n made) to "## r72"; this page before 2026-12-29 in git (rc2n's settings, dead ends).

NEXT: Joe's yes or no on the face. Then the hair cards (3) on workspace/tn_hair alone, judged beside sheet2_hair; the sweater
(2) and the armpit (1) belong to the clothing thread. Re-export once those are in.
