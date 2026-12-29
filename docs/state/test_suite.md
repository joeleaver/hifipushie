# Test suite

**Rule (Joe, 2026-12-28):** until Joe accepts how a thing looks, its picture is its test, with one or two quick checks at
most. Detailed tests come after acceptance. Stored data, file formats, refusals and tool contracts are tested always.

**Gate:** `bin/suite` (fast tier), once per landing, in the background; `bin/suite --full` (all). Exit 0 = nothing new against
tests/known_failures.txt; 1 = new failures; 2 = no verdict. Never inside resources.heavy (it refuses). Never two at once.

**The prune (2026-12-28):** 3871 tests -> 2050 (fast tier 2675 -> 1939), 289 files -> 249. Every file sorted KEEP / MIXED / SMOKE / REMOVE with its
reason and seconds: /mnt/data/hifipushie/test_prune/table.tsv (totals.txt, DEFERRED.md beside it).
- Kept in depth: accepted heads and their attach, game export, rigs, the jacket's current route, disk and store, tool
  contracts, static guards.
- Cut to smoke or gone: parked garment routes (chain, toile, mark / cut, folds), shirt collars and bands, hair and skin looks,
  retopo variants, terrain looks.
- No test now covers: made shirt collars and rib bands, collars / lapels / open fronts on the form, clutter files coming
  back through the artist runner. Add tests when Joe accepts the look.
- Known faults whose tests went (still open): fold run-off 26.5 deg and sprung fall ripple 16.9 mm (threads_hard.md);
  skin:wrinkle_folds has a per-pixel noise mask the shader budget forbids.

**Measured:** @MEASURED@

**How it works:**
- tests/conftest.py: environment, cwd, tool registry and patched attributes restored after every test and module; limits per
  phase (60 s, slow 900 s, `@pytest.mark.timeout(s)`) on time the test had a CPU; `network` skip when PyPI is
  unreachable; `HIFIPUSHIE_TEST_CPULOG=<file>` logs CPU per phase. A file that patches hifipushie at import is refused.
- tests/slow_tests.txt: slow from 3 CPU s, except the static guards named in its header. `--full` then `--recut` rewrites
  it whole: put the header's exceptions back after.
- bin/suite: a fresh empty HIFIPUSHIE_HOME per run (tests needing a workspace model skip: chinread, denselm, readmix,
  refread, solvereads, nativedefault; they run only from the primary checkout), under capped; each file whole in one process,
  processes by free memory.

**Traps:**
- The memory guard refuses big builds under 6 GB free: test_recolour_masks and test_tiles can fail for that alone.
- test_face_shapes / test_facepose set store.HOME at import: collected with workspace tests, those fail with "no model".
- test_lip_astray.py holds no test: a script run by hand on Tess's export.

NEXT: @NEXT@
