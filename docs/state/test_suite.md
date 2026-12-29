# Tests: output is the only gate

**Rule (Joe, 2026-12-28), until Joe says the system works:** the only test that counts is the output: a picture beside its
reference and Joe's yes or no. hifipushie has no test suite. **Agents add no tests**, ask for none in a review, and
run none but the smoke run. Work goes in quick rounds, a picture each time.

**Before a landing:** `bin/suite`, once, on the head that lands. Exit 0 = passed; 1 = failed, fix it; 2 = no answer (aborted, or
started inside resources.heavy), never read as a pass. Read the exit code in its own step before a push.
- tests/test_smoke.py: the tools start, the saved examples open, a character is saved, built and exported, every save stays
  in its history and comes back, a pinned garment file keeps its content.
- tests/test_disk*.py: the disk clean-up never takes saved work, whenever it is killed.
- Nothing else runs, not even once a day.

**Reviews:** one read of the diff for code that would crash or lose saved work. No second round over tests.

**How it works:** a fresh empty HIFIPUSHIE_HOME per run, under bin/capped, two test processes. A plain `pytest` moves itself into
the same CPU and memory limit (tests/run_slice.py).

**What went:** 3871 tests on 2026-12-28. Git has them: `git log --diff-filter=D --oneline -- tests/<file>`, then
`git show <commit>^:tests/<file>`. Comments in src/ and older notes still name them; a ledger row held only by such a test
holds as DOC.

**Known faults whose tests went (still open):** fold run-off 26.5 deg and sprung fall ripple 16.9 mm (threads_hard.md);
skin:wrinkle_folds has a per-pixel noise mask the shader budget forbids.

NEXT: nothing here until Joe says the system works.
