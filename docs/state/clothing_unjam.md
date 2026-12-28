# STATE: clothing unjam (plan: docs/proposals/clothing_unjam.md)

STATE (2026-12-28): M0 done, Joe picked start B (the fitted start; A dropped). M1 run: a collarless shirt body on Garrett,
two sims of two used. It reads as a real shirt; two blind judges split 1-1 against the 28 Oct shirt's body, both "slight",
each choosing the shirt shown second: no worse, not clearly better. Waiting for Joe's verdict on the sheet.
NEXT: Joe accepts -> M2 (blind repeat: build and look as tools); Joe says worse -> tees and knits only (the kill rule).

## M1 (workspace/unjam_shirt; scripts, jobs, renders: /mnt/data/hifipushie/unjam_m1/)
- Route: pattern_form.on_form (88-167 s) -> pattern_gate -> settle_start.clear -> one ZOZO settle, 144 frames (102-108 s).
- Sim 1: fins at both side hems, 459 mm wide against 385 below. CAUSE = the cut, not the cloth: the back piece ran 480 mm at
  the waist to 558 at the hip. waistEase 0.3, hipsEase 0.12 (521 -> 527) removed them: 377 mm. October's shirt has the same.
- Soft pieces' stretch p99 under 1 % (October up to 3 %); seam gaps p95 1.7 mm (2.6).
- Faults left, worst first: CUFFS ragged and flared, stretched up to 2x (p99 1.5-1.6): stiff parts, to be modelled, not
  simulated; ARMHOLES fold over the sleeve at the shoulder point; a small square step where the side seam meets the hem curve;
  sleeves bland, few elbow folds; neckline stands wide (no collar holds it). Seams show as slits (raw, not welded).
- The fit is touchy: a sleeve 20 mm shorter tangled the armpit (27 crossings). Kept 522 mm (wrist + 2 cm, as October's).
- No reference photo of this shirt exists: seven gate rows are waived by name for that, the collar for M1's scope.
- settle_start: clearing the body had put the front lap 1.3 mm the wrong way round; it now keeps order by signed gap. Known
  gap: over a slit inside the under piece (a dart) a few vertices can start touching; start_crushed flags it.

## M0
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
