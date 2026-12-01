# STATE: disk (what hifipushie leaves behind)

**Current** (2026-12-01, branch claude/disk-budget-8914a6): prevention built, review round 1's 12 findings worked through.
Nothing on the real disk was deleted, armed or approved. **Unverified on this head: bin/suite, and the real-home dry run.**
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
**Dry run**: the totals of 5e525cc8 (25.9 GB automatic) no longer hold. A new one was started and its result not read.
**NEXT**: 1. `bin/suite` on the final head (not run). 2. tests/test_images, test_terrain_style, test_cloth_precache (-m ""),
test_codified, test_skin*, test_surfaceread, test_hair_strands, test_likeness (result not read / not run). 3. disk.plan on
the real home from Python with every kind; put its totals and its time here. 4. review round 2 of the fix diff only.
Then Joe reads a `bin/disk plan` list.
