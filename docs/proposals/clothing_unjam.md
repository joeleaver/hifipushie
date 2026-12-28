# Clothing: why it is stuck, and the way out (approved by Joe, 2026-12-28)

Pictures, in date order: workspace/clothing_retro_sheet.png (git-ignored).

## Why it is stuck
1. **Every collar failure replaced the whole garment method.** The no-sim dress form, chains and drape first each replaced a
   method whose body cloth was usable. No method had to beat the last one in a picture before replacing it.
2. **A success on one stiff part became the rule for soft cloth.** Chains made a good shirt collar (C260), then became the only
   way to start any garment (C262). Twenty-odd step-5 runs followed without a jacket (drape_first.md).
3. **Steps were perfected in order, so the riskiest came last.** About 62 blind trials on steps 0-4 (highest trial numbers);
   2 on step 5, both refused; none after. No garment has gone validly through every step.
4. **The hardest garment was the test for everything.** 13 of 24 drape-first rounds were only the notch collar and lapel. Its
   height is traced from a photo of a man with another build and pose, which gives the horns beside the neck.
5. **The current route does not connect.** garment_cut's pattern cannot be read by chain_garment (tools_cloth._chain_gate).

October is evidence, not a route to restore. Tess's outfit took 18 sessions and hand sculpting; the jacket was hand-tuned
over 20-odd versions; the recipe did not carry to a second body.

## The route
Library block altered to the body -> pieces arranged round the body -> sewn and draped in ZOZO -> stiff parts (collar, cuffs,
lapels) built on the finished drape -> look beside the reference -> alter the pattern -> repeat.
- KEEP: reading, body tapes, FreeSewing drafts, ZOZO, cloth_made, chains for stiff parts, export.
- PARK: toile / mark / cut, the one-piece notch collar (no R3j), the hussar, the suit jacket.
- DELETE after M2: the losing start, whole-garment chains, their tools and gates. Until then do NOT remove cloth.build or
  cloth_made (legacy_removal.md's remaining cuts wait).

## Rules
- Every run ends with a whole-garment picture beside the reference and the best so far.
- A method replaces another only by winning that comparison. At most two runs in a row on one part.
- The raw drape is shown before any finishing. Hand sculpting or a code change for one body counts as a failure.
- Hard refusals only for what cannot be built (unsewn seams, girth under the body, illegal solver start); the rest is advice.

## Milestones (each: one run, one repair in total, Joe judges the picture)
| | Joe sees | Stop when |
|---|---|---|
| M0 Which start works | First the saved tee job re-run from main, twice, the second nudged 1 mm (does the engine run; is the result stable?). Then one tee on Garrett from two starts, both settled by ZOZO, raw: (A) `cloth.place`, (B) the `pattern_form` fit | A start needing a second repair is out. Both out: stop, and choose between the toile as the start and an outside draper |
| M1 Shirt body, no collar | Reference, arranged pieces, raw drape, beside the 28 Oct shirt | Two sims and still worse than that shirt's body: tees and knits only for now |
| M2 Blind repeat | A fresh agent with two tools (build, look): a tee on Tess, the shirt body on a third body | Two agents, five sims a garment, no pair Joe accepts: fix the feedback before any new garment |
| M3 Shirt collar | The cloth_made collar and the C260 chain collar on the same frozen drape, unlabelled | One round each, neither picked: a modelled collar fitted to the neckline, subject closed |
| M4 Dressed character | Shirt + trousers, standing and walking, exported | Skin showing or tearing after one rigging fix: rigging becomes its own thread |
| M5 Jacket body, then lapel | Body and sleeves first; no lapel work until Joe passes them | Two sims and the front still juts: jackets parked |

## Known risks
- cloth.build with ZOZO was called a dead end on 28 Oct as a fair hang reference (58 % of vertices held, or 58 crushed pairs at
  the start: zozo_ref.md at e530ad02). M0 tests exactly this.
- Nothing here has been run on today's main. NICO-TOP did not answer a ping on 2026-12-28.
- Tess's coat hung differently on its two mirrored fronts (cloth.md:7027), hence the 1 mm test.

## Decided (Joe, 2026-12-28: "take your recommendations")
1. Chains for stiff parts only, replacing "chains only" (C262).
2. Soft cloth is simulated, after the arranged pieces have been looked at; solver stretch nobody can see is accepted.
3. Tee, shirt, then jackets.
