# STATE: disk (what hifipushie leaves behind)

**Current** (2026-12-01, branch claude/disk-budget-8914a6): prevention built; nothing on the real disk was deleted.
- `disk.py`: KINDS = what is derived, its budget for the whole home, least recently used first. Writers call
  `disk.wrote(kind, keep=[..])` after a write and `disk.touch(path)` on a hit. terrain_cache uses `disk.choose` too.
- `disk_protect.py`: approved, specs / history / refs / scenes / weights, symlink targets, open files, anything a spec,
  history entry, note, script or saved .blend names (the scenes load `_images` files by path: they are not packed).
- `disk_scratch.py`: marked temp folders, gone on exit / SIGTERM, a killed run's at the next start. bin/suite, conftest
  (every tempfile of a run), library code (`disk_scratch.mkdtemp`; a test refuses tempfile.mkdtemp in src).
- `disk_runs.py`: bin/capped leases each new folder of /mnt/data/hifipushie to the job that met it (14 days past its
  last write), refuses under 15 GB free; the run budget is said, refused once enforced. resources.heavy: the floor.
- `bin/disk` report | plan | apply <list> --delete | arm | runs [keep | close | enforce].
**Decisions in force**
- A home deletes nothing until armed (`bin/disk arm --by joe|coordinator`); run folders never delete themselves.
- A scene.blend never goes, except a live stage writer's own, unedited since its mark. Cloth sims (<key>.npz) never.
- A link to a whole folder protects all of it; `report` names the link. Retired stages go only by name, scene kept.
- Folders there before the first gate carry no lease: their deletion is Joe's or the coordinator's.
**Not bounded** (reported by folder only): models' own scene.blend (29 GB), hair_stage*.blend, history (2.3 GB), hair_body /
likeness / faceparse caches (3 GB together).
**Dry run on the real home** (2026-12-01, 7 min; GB total / budget / would go): scene_cache 25.9 / 8 / 18.5, stages 12.6 / 8 /
4.6, image_maps 10.5 / 4 / 0 (all shared by a link), image_orphans 9.2 / 2 / 0 (7.5 shared by that link, 1.7 named), cloth_pre
2.9 / 1 / 1.9, cloth_jobs 2.9 / 1 / 0.8 (2.1 named in notes). Automatic: 25.9 GB; retired_stages' caches by name: 10.6. The link is
/mnt/data/hifipushie/render1b/cloth/ws/_images (a whole-folder link): without it up to 6.5 + 7.2 GB more.
**NEXT**: independent review; Joe reads `bin/disk plan`'s list; `apply`; then `arm`; after the data-disk cleanup
`bin/disk runs enforce --by joe --budget <GB>`.
