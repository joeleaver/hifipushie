# STATE: disk (what hifipushie leaves behind)

**Current** (2026-12-01, branch claude/disk-budget-8914a6): prevention built, review round 1's 12 findings worked through.
Nothing on the real disk was deleted, armed or approved. bin/suite on 37268825: PASS, 1063 passed, 31 skipped (17.2 min beside
the dry run). Targeted, -m "": 313 passed; test_skin's shader budget fails on the base too (known_failures.txt).
- `disk.py`: the policy; writers call `disk.wrote(kind)` after a write, `disk.touch(path)` on a hit (False = it is gone).
- `disk_kinds.py`: KINDS, whitelisted file names only. `disk_refs.py`: every file in the roots read as bytes for names
  (index: <home>/_cache/disk_names.json). `disk_protect.py`: approved, links, open files; a missing root refuses.
- `disk_evict.py`: rename into `_disk/trash-*`, survey again, then commit or put back; the per-model flock.
- `disk_lists.py`: lists, and approvals by the list's hash. `disk_scratch.py`: marked temp folders (boot id, PID namespace).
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
**Not bounded**: models' own scene.blend, hair_stage*.blend, history, hair_body, denselm, faceid, arrange.
**Dry run** (real home, 2026-12-01, every kind; 1186 s the first time, 16 s with the index; GB total / budget / would go):
scene_cache 25.9/8/18.5, stages 12.6/8/0, image_maps 10.5/4/0, cloth_pre 2.9/1/1.9, cloth_jobs 2.9/1/0, hair_strands 0.7/1/0,
face_reads 1.3/1/0, retired_stages 10.6/0/0, image_ids 9.2 (report only). Total 76.5, would go 20.4. No lashes atlas and no
.blend is listed. Retired stages: held by approved.json and names.
Joe had the 607 links of /mnt/data/hifipushie/render1b/cloth/ws (an October profiling run) removed the same day, targets
untouched: image_maps would go 6.5, face_reads 0.3, total 27.2.
Side effect: workspace/_cache/disk_names.json (68 MB, the index).
**Found**: about 9.0 of image_ids' 9.2 GB are copies `images.ingest` made of generated maps (405 of 415 mk_base_). Being
named and loaded by saved scenes they stay report-only.
**NEXT**: review round 2 of the fix diff only (5e525cc8..HEAD). Then Joe reads a `bin/disk plan` list.
