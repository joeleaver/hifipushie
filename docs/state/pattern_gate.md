# STATE: pattern gate (validate the pattern before simulating)

STATE (2026-12-28): the gate deleted in 75ba7132 is replaced by a small one, `pattern_gate.pattern_gate`. Measured on the M0
tee's saved fit (start B): PASS, collar / cuff / layering / fabric read against trial t5's reading. Not yet run through
pattern_form.on_form in one go, nor on a woven garment's fit.
NEXT: M1's shirt body through it before its first sim. Its sheet must state body_length and sleeve_length (targets), or
the reading must: without either those rows are UNMEASURED and block.

## What it is
- `pattern_gate.pattern_gate(model, garment, spec=, waive=, res=, refs=, lifts=)`: drafts and fits the garment
  (pattern_form.on_form, no sim, minutes; pass that result as `res` if you have it), measures the flat pattern and the
  fitted start, writes /mnt/data/hifipushie/pattern_gate/<gate_key>.json (pattern hash + body hash) and returns it.
- Statuses: PASS / FAIL (numbers) | UNMEASURED (blocks) | WARN (off its band but buildable: advice) | SIM (judged on the
  settled garment) | INFO. Verdict: PASS, PASS_WAIVED (every blocking row waived by name with a reason), else FAIL.
- Rows, flat (pattern_gate_flat.py): complete, details, closed, seams, truing, girth_chest / waist / hips / seat,
  girth_upper_arm.L / .R. Lengths (pattern_gate_lengths.py): body_length, back_length (with a reading), sleeve_end,
  shoulder_width, and target:<item> for every other number in the sheet's `targets`. Start (pattern_gate_start.py): start_sewn, start_body, start_crushed, start_crossing,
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
  round the body is WARN, up to 10 points of ease past that band; beyond that FAIL (another scale or another body).
- closed reads the outline, not named lines: every free edge of a body or sleeve piece must be a hem (faces down), a
  neckline with nothing to go on it, a fastened or worn-open front's edge, a sleeveless armhole or a named vent.
- A seam over 10 mm open at the start FAILs start_sewn (M0 0.0 mm, the worst fit on record 4.6).
- Lengths are measured against everything stated for them: the sheet's `targets`, its own block / sleeve length, and a
  visible reading (t along waist-knee / elbow-wrist, or width_m). Nothing stated, or a reading that can't be compared:
  UNMEASURED. +-15 mm for a stated length, +-30 for a reading and for the shoulder (unstated: the body's own shoulder).
- Crushed pairs (own cloth under 1 mm) predict trouble, they don't prove it: under 0.3 mm FAIL (0.22 mm failed at frame 0),
  0.3-1 mm WARN (the M0 tee ran from 4 at 0.68-0.98, fine settles from 39-55 at 0.3-0.8).
- Crossings FAIL away from seams, WARN at a sewn edge (the M0 tee ran with 2).
- Stretch: over 3 % of faces past the cloth's limit FAILs, unless the job lifts them itself (`lifts=True`, as M0's settle did
  with releaseIdx: the record then says needs_lift and opens only a job whose in.npz has a releaseIdx); more than 28 doubled faces always FAIL.
- A sleeve cap is judged on its kind's cap_ease (garment_kb), not on the band of one draft.

## Not measured (open)
- A kimono or raglan tee doesn't draft at all today (`cloth.pieces`: no hps / armhole_front), so it can't be gated.
- A jacket, coat or dress sheet that says neither buttons nor "open" for its front FAILs closed: say which it is.
- A tailcoat (carlton): its tail pleat, tail centre and cuff edges FAIL closed as unsewn; not looked into.
- Trousers and skirts with no torso piece: closed and girths come back UNMEASURED. Buttons and belts counted: UNMEASURED.
- A garment over another: over_garment UNMEASURED (ease over it, cloth through it).
- Folds, laps, interfacing, dimensions of a chosen detail: listed as details_not_read (INFO).
- The record is keyed by pattern + body, not by the start: a different start of the same pattern isn't measured again
  (the record's "start" says which was). A local run_zozo has no start check of its own; only paid ones run preflight.

## Commands
- tests: uv run pytest -q tests/test_pattern_gate_check.py tests/test_pattern_gate_lengths.py tests/test_pattern_gate.py
- gate: CAP=10G /mnt/data/hifipushie/bin/capped uv run python -c "from hifipushie import pattern_gate as pg;
  pg.pattern_gate('<model>', '<garment>', refs='<reading.json>')"

## History
docs/notes/pattern_gate.md (grep).
