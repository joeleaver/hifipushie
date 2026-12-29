# STATE: clothing unjam (plan: docs/proposals/clothing_unjam.md)

STATE (2026-12-28): M0 done, Joe picked start B (the fitted start). M1 (collarless shirt body on Garrett) accepted narrowly by
Joe: "good enough", hips a bit better, arms and shoulders maybe not; nervous because the collar is the hard part. Joe's order:
the blind repeat first, the collar third. "Doing it once after a ton of iterations doesn't buy us anything": no more hand
polishing of one shirt; a fresh agent in few tries is the measure. M2's tools are built and reviewed.
NEXT: the blind repeat, trial m2-1 (/mnt/data/hifipushie/trials/m2-1): one agent, only the MCP, a tee on tess, a shirt body on man.
No pair Joe accepts -> fix what the tools tell the agent before any new garment.
For M3: without a collar the neckline spreads (sides 9 -> 17 mm off the body, back 11 -> 12, front 6 -> 8): seat the band first.

## M2 tools: dress_build, dress_look (guide(topic="tee"); proof: /mnt/data/hifipushie/unjam_m2/smoke/)
- Flow: dress_job (job, key, record) -> flat gate -> fit -> start gate -> dress_settle -> dress_facts -> dress_answer; dress_look.
- The guide's tee through the tool (m2_smoke, a copy of unjam_tee; pictures unjam_m2/fix/m2_smoke_tee_*.png): settled, 646 / 180 mm
  as asked, stretch p99 under 5 %. A wearable tee, but the neckband stands 26 mm out at the sides and the back hangs clear of the seat.
- The FIT itself leaves cloth through cloth (a sleeve through itself or its cuff, 33-275 spots); giving cloth its lengths back alone
  left 3 of 5 tees refused at the start. The start now pulls crossings out along their contours (settle_untangle) and is read as the
  solver reads it, in double AND float (settle_scan, row start_unsure: a pair 1e-9 m off an edge passed the scene check and
  stopped a shirt's sim). On the 7 stored real fits (3 tees, 4 shirts) every one now passes the start gate; largest move 9-30 mm.
- Open: a tee sleeve with biceps_ease 0.12 or 0.20 comes out of the FIT tangled (505 and 1502 crossings): on_form, not the start.
- The guide's shirt through the tool (m2_review_shirt, 2026-12-28; pictures unjam_m2/fix2/m2_review_shirt_shirt_*.png): settled;
  body 710 mm (asked 710), sleeve 505 (502), stretch p99 under 4 %, 0.02 mm a frame. It reads as a shirt with real cuffs.
- CUFFS (C557): a made piece closed round a limb is BUILT for the start (settle_band: rolled from its flat pattern, lapped on its
  button, the sleeve brought to it), not repaired. The crumpling had two causes besides the fit: Simon's slit was sewn shut while the
  button lapped the cuff (now a closure of kind "lap"), and 33 mm of ease where that arm needs 45 (cuffEase 0.2 -> 0.3).
  Folds p95, L / R: start 48 / 73 -> 18 / 16 degrees, settled 66 / 81 -> 34 / 35; edges start within 2.4 % of the pattern.
  dress_build's answer now gives each settled cuff's folds beside its start's. A french cuff can't be drafted yet (ClosureError:
  no fastenings), so the guide offers only barrel; cuffEase 0.4 fails the flat seams row, 0.35 passes.
- Open on that shirt: one crease (67 and 57 degrees) in each cuff opposite its button, in from the sleeve seam: the sim makes it, the
  start has none; the cuff starts 24 mm up the arm from the fit and the sleeve bunches in a ledge above it; seams stand 1-1.5 mm
  apart, 5.6 at the shoulder point, 4 at the cuff. dress_look draws sewn seams closed up to 8 mm; the answer gives the gaps.
- settle_band is for any closed made piece; only cuffs have been through a sim. A collar band is tested on made-up cones only.
- A job is keyed on the content of the code it comes from (dress_job.FIT_CODE, BUILD_CODE): editing those files starts new builds.
- Not run: any second body past the flat gate, export of a settled garment (there is none yet: the tools say so).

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
- Every sim needs a pattern-gate PASS record (C38). cloth_check.pattern_gate was deleted (75ba7132), so M0's record came from
  the gate at 75ba7132^ (PASS, colour waived as in t5); M1 uses the new pattern_gate.pattern_gate (docs/state/pattern_gate.md).
- Trial t5's reference picture (ref1_crew_tee.png) is gone from disk: these were judged without a reference beside them.
- Scripts, logs, drapes: /mnt/data/hifipushie/unjam_m0/.
