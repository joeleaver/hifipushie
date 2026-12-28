# STATE: pattern gate (validate the pattern before simulating)

STATE (2026-12-28): the gate deleted in 75ba7132 is replaced by a small one, `pattern_gate.pattern_gate`. Measured on the M0
tee's saved fit (start B): PASS, collar / cuff / layering / fabric read against trial t5's reading. Not yet run through
pattern_form.on_form in one go, nor on a woven garment's fit.
NEXT: M1's shirt body through it before its first sim.

## What it is
- `pattern_gate.pattern_gate(model, garment, spec=, waive=, res=, refs=, lifts=)`: drafts and fits the garment
  (pattern_form.on_form, no sim, minutes; pass that result as `res` if you have it), measures the flat pattern and the
  fitted start, writes /mnt/data/hifipushie/pattern_gate/<gate_key>.json (pattern hash + body hash) and returns it.
- Statuses: PASS / FAIL (numbers) | UNMEASURED (blocks) | WARN (off its band but buildable: advice) | SIM (judged on the
  settled garment) | INFO. Verdict: PASS, PASS_WAIVED (every blocking row waived by name with a reason), else FAIL.
- Rows, flat (pattern_gate_flat.py): complete, details, closed, seams, truing, girth_chest / waist / hips / seat,
  girth_upper_arm.L / .R. Start (pattern_gate_start.py): start_sewn, start_body, start_crushed, start_crossing,
  start_stretch, over_garment. Then the checklist's items: collar, cuff, closure, layering, fabric against `refs`
  ({"targets": {garment: {item: {"value", "visible"}}}}), UNMEASURED without one; the rest SIM.
- `cloth_job.require_pattern_gate(job_dir)`: reads job_dir/pattern_gate.json (keys written by cloth.build; not part of
  input_hash) and refuses (SimNotSubmitted) without a PASS record.
- Enforced at: cloth._blender_job (local Blender), cloth_job.run_zozo (local and rented), cloth_job.run_external (paid
  remote). Free remotes (have.sh, nobox.sh) and garments with no pattern exempt.
- Override: HIFIPUSHIE_SIM_WITHOUT_PATTERN_GATE="<reason>" -> record "overrides", job_dir/pattern_gate_override.log,
  <gate dir>/overrides.jsonl.

## Decisions in force
- Girths: FAIL only under the body (a knit: under by more than its declared fit's negative ease); off the fit's band but
  round the body is WARN.
- Crushed pairs (own cloth under 1 mm) predict trouble, they don't prove it: under 0.3 mm FAIL (0.22 mm failed at frame 0),
  0.3-1 mm WARN (the M0 tee ran from 4 at 0.68-0.98, fine settles from 39-55 at 0.3-0.8).
- Crossings FAIL away from seams, WARN at a sewn edge (the M0 tee ran with 2).
- Stretch: over 3 % of faces past the cloth's limit FAILs, unless the job lifts them itself (`lifts=True`, as M0's settle did
  with releaseIdx); more than 28 doubled faces always FAIL.
- A sleeve cap is judged on its kind's cap_ease (garment_kb), not on the band of one draft.

## Not measured (open)
- Trousers and skirts with no torso piece: closed and girths come back UNMEASURED. Buttons and belts counted: UNMEASURED.
- A garment over another: over_garment UNMEASURED (ease over it, cloth through it).
- Folds, laps, interfacing, dimensions of a chosen detail: listed as details_not_read (INFO).
- The record is keyed by pattern + body, not by the start: a different start of the same pattern isn't measured again
  (the record's "start" says which was). A local run_zozo has no start check of its own; only paid ones run preflight.

## Commands
- tests: uv run pytest -q tests/test_pattern_gate_check.py tests/test_pattern_gate.py
- gate: CAP=10G /mnt/data/hifipushie/bin/capped uv run python -c "from hifipushie import pattern_gate as pg;
  pg.pattern_gate('<model>', '<garment>', refs='<reading.json>')"

## History
docs/notes/pattern_gate.md (grep).
