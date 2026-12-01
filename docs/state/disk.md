# STATE: disk (what hifipushie leaves behind)

**Current** (2026-12-01, branch claude/disk-budget-8914a6): prevention built, review rounds 1 (12 findings) and
2 (N1-N8) worked through; the suite and the dry run below are from before round 2 (the index is rebuilt: VERSION 2).
Nothing on the real disk was deleted, armed or approved. bin/suite on 37268825: PASS, 1063 passed, 31 skipped (17.2 min beside
the dry run). Targeted, -m "": 313 passed; test_skin's shader budget fails on the base too (known_failures.txt).
- `disk.py`: the policy; writers call `disk.wrote(kind)` after a write, `disk.touch(path)` on a hit (False = it is gone).
- `disk_kinds.py`: KINDS, whitelisted file names only. `disk_refs.py`: every file in the roots read as bytes for names
  (index: <home>/_cache/disk_names.json). `disk_names.py`: the pieces that could hold a name, one file's budget.
  `disk_match.py`: the one rule for which names they hold (models in approved.json too). `disk_read.py`: the readers (`disk_stream`, `_zip`, `_npy`, `_guess`). `disk_protect.py`: approved, links, open files; a missing root refuses.
- `disk_evict.py`: rename into `_disk/trash-*`, survey again, then commit or put back; the per-model flock.
  `bin/disk recover`, and every write, puts a killed sweep's trash back unarmed (a mark only with all it vouches for:
  ENTRIES.jsonl); what its COMMIT names goes only if armed, or by `apply` of the list whose hash it carries.
- `disk_lists.py`: lists, and approvals by the list's hash. `disk_scratch.py`: marked temp folders (boot id, PID namespace,
  path + device + inode + birth time: a copy or a moved one stays; so does one with an older mark). A stale one goes aside
  (.gone, may come back), then .dead (decided): a killed sweeper's is put back or finished by the next.
- `disk_runs.py`: run folders' leases keyed by device:inode. No code deletes a run folder; `close` only records.
- `bin/disk` report | plan | approve | apply <list> --delete | arm <list> | disarm | runs [keep | close | enforce].
**Decisions in force**
- `approve` and `arm` are Joe's or the coordinator's. --by proves nobody; an agent must not run them.
- A home deletes nothing until armed, and arming takes an approved and applied list. Arming is of one folder (path, device,
  inode): a copy is not armed.
- Content-id images are only counted. Retired stages (`_g3_`: spikes/garrett3/stage.py still writes it) go only by list.
- A stage goes only if its scene.blend is exactly the one its writer recorded (scene.synced.json). Stages from before the
  record stay, so the automatic total drops.
- store.prune_stages is back as main has it, for `_skin_` (look_skin) and the spikes: it bypasses the protections above.
- A process of ours that cannot be read refuses a sweep, except the desktop daemons in disk_scratch.DAEMONS.
- A file that is damaged, cut short or over its bound refuses the sweep by name: move or delete it, or wait for its writer.
- A background sweep has its own limits (nice, RLIMIT_AS), not bin/capped: its gate refuses on a full disk. Looking again
  with files in the trash takes 5 min at most, or all go back. An empty list can't be written, approved, applied or armed on.
- _diskclean_20261201: its delete.txt, keep.txt, deleted.log and archive_files.txt name nothing, by exact path and SHA-256
  (disk_refs.RECORDS); of its archive the members' paths don't count, their text does. Everything else there counts.
**Not bounded**: models' own scene.blend, hair_stage*.blend, history, hair_body, denselm, faceid, arrange.
- A model named anywhere in approved.json (log, notes, keys) is protected, not only the current entries' models.
**Dry run** (real home, 2026-12-01, after the run folders went; every kind; 480 s from no index, 23 s with it; GB total /
budget / would go): scene_cache 25.9/8/18.5, image_maps 10.5/4/6.5, retired_stages 10.6/0/4.3 (by list only), cloth_pre
2.9/1/1.9, cloth_jobs 2.9/1/1.9, face_reads 1.3/1/0.3, stages 12.6/8/0, hair_strands 0.7/1/0, image_ids 9.2 (report only).
Total 76.5, would go 33.4. Side effect: workspace/_cache/disk_names.json (36 MB, the index).
Joe had the 607 links of /mnt/data/hifipushie/render1b/cloth/ws (an October profiling run) removed, targets untouched.
**Found**: about 9.0 of image_ids' 9.2 GB are copies `images.ingest` made of generated maps (405 of 415 mk_base_). Being
named and loaded by saved scenes they stay report-only.
**Review 3** (10 findings) fixed in a91f7e28 + dd2a1cf6; a fresh review of 93f1cbd6..dd2a1cf6 found no blockers.
Dry run after the coordinator's 88 GB deletion (dd2a1cf6, read-only, 119 s), GB total/budget/would go: scene_cache 0.54/8/0,
stages 0.57/8/0, image_maps 3.98/4/0, cloth_pre 1.04/1/0.04, cloth_jobs 1.04/1/0.03, hair_strands 0.74/1/0, face_reads
1.00/1/0, retired_stages 0.75/0/0.57, image_ids 0.76 (report only). Total 10.43, would go 0.64.
**Open minors** (all keep, none loses data): a stage's own file holding a longer name (`_g3_tess2.blend`) holds the
shorter stage, against `disk_refs._count`'s docstring; a mark stays in trash for good if ENTRIES.jsonl was lost (not
fsynced) or the writer made a new mark, re-reported every sweep; a `*.br` file that is not brotli refuses the whole sweep;
raw deflate is not unpacked. A Flatpak app (unreadable sandbox) running stops every scratch sweep: right, but sweeps stall.
**Skin maps stored once** (C523, branch claude/agitated-faraday-d27cb4): a drawn picture (images.DRAWN) is read in place, so a scene
saved from now on names the mk_ map and holds it. The mk_ totals above predate that. Encoding, 8 base + 6 stubble + freckles
+ folds, pixels identical in PIL, bpy and EEVEE: RGB run-length PNG 0.85 of RGBA's bytes and 0.74 s (6.1 s before);
optimised PNG 0.85 at 5.4 s; lossless WebP 0.68 at 3.2 s, not taken: another extension changes the image's name, so keys.
**Old copies** (read-only, 2026-12-01): 1230 content-id files, 8.71 GB, pixel-equal to a drawn map. 190 (1.34 GB) are named,
nearly all by .blend files; 1040 (7.38 GB) by nothing found (disk_names.json, and ids in json/py/md/txt/sh of the repo
and data root). Recreating one needs its mk_ map, so list them before image_maps is swept. Joe decides; nothing done.
**Open**: the maps' keys hold 50 vertices and not the landmarks or HAIRS_PER_M2 (older than this; review's finding 5).
**NEXT**: `bin/suite` PASSES on dd2a1cf6 (1839 passed, 12.0 min under load). The coordinator lands it; then Joe approves a
list, applies, arms. Then the minors above.
