# STATE: clothing unjam (plan: docs/proposals/clothing_unjam.md)

STATE (2026-12-28): M0 run; both starts drape a tee on Garrett that reads as a real T-shirt, raw. Waiting for Joe's pick.
NEXT: Joe picks start A or B from the sheet -> M1, the shirt body without its collar, beside the 28 Oct shirt.

- Engine from today's main, on the desktop's own GPU: the saved October tee job repeats in 59 s, mean 0.5 mm from October's
  result (p95 2.8, max 14); start nudged up to 1 mm: mean 2.1 mm (p95 7.8, max 19). Stable enough; the back moves most.
- Tee on Garrett (workspace/unjam_tee, trial t5's pattern), 144 frames, 1 cm mesh. A = cloth.build's own route (cloth.place);
  B = pattern_form.on_form, then one ZOZO settle. Stretch p99: A 3.7 %, B 1.8 %. A: 0 self-intersections (B not measured).
- A used its one repair: at coarse 2 cm the fine settle refused (one neckband triangle 1.77x), so it ran once at 1 cm.
  A's neckband kinks at both sides of the neck. B's neckband is smooth, but its sleeve hems peak and its upper back wrinkles; B
  started with 4 crushed spots at the sleeve hems by the underarm (start_self_check) and has its one repair left.
- Both: neckband stands off the neck at the sides and back; seams show as slits (raw, not welded).
- Every sim needs a pattern-gate PASS record (C38). cloth_check.pattern_gate was deleted (75ba7132), so M0's record came from
  the gate at 75ba7132^ (PASS, colour waived as in t5); M1 uses the new pattern_gate.pattern_gate (docs/state/pattern_gate.md).
- Trial t5's reference picture (ref1_crew_tee.png) is gone from disk: these were judged without a reference beside them.
- Scripts, logs, drapes: /mnt/data/hifipushie/unjam_m0/.
