# A tee or a shirt body in one step

`dress_build` takes ONE design and gives the sewn garment settled on the character's body; `dress_look` shows it. Tees and
shirt bodies without a collar only, so far, worn next to the skin on a realistic human body. Anything else: guide(topic="cloth").

The round: dress_build -> (a row FAILS: change the design; a row nobody measured: waive it in your own words) -> the same
call until it is settled -> dress_look, whole and close -> one change to the design -> dress_build. Change one thing a round
and read the numbers beside the last build's. A sim is the dear step: the check before it costs half a minute, so get the
lengths right there.

## A whole tee

```
call_tool("dress_build", {"name": "<model>", "garment": "tee", "garment_spec": {"color": "#7a8c99", "design": {
  "kind": "tee", "fit": "regular", "fabric": "jersey",
  "block_options": {"shoulder_ease": -0.1},
  "ops": [{"op": "neckline", "widen": 0.015, "front": 0.03}],
  "targets": {"body_length": "hips", "sleeve_length": "short", "neckline": {"style": "crew"}, "neckband_width": 0.016}}}})
```

## A whole shirt body

```
call_tool("dress_build", {"name": "<model>", "garment": "shirt", "garment_spec": {"color": "#d8dde3", "design": {
  "kind": "shirt", "from": "simon", "fit": "regular", "fabric": "cotton_shirting", "auto_true": true,
  "details": {"collar": "none", "cuff": "barrel", "hem": "shirttail"},
  "pattern": {"options": {"waistEase": 0.25, "hipsEase": 0.15, "lengthBonus": 0.2}},
  "targets": {"body_length": "seat", "sleeve_length": {"to": "long", "below": 0.02}}}}})
```

`garment_spec` keeps what you don't name, but `design` is replaced whole: send the whole design each time.

## What you design

| You want | Tee (drafted from a block) | Shirt (drafted by "simon") |
|---|---|---|
| overall room | `fit`: fitted, regular, relaxed | `fit`: slim, regular, relaxed: the band the check holds it to |
| room by girth, a fraction of the body's own | `targets.chest_ease`, `targets.hip_ease` (the side runs straight, the waist follows) | `pattern.options` `chestEase`, `waistEase`, `hipsEase` |
| length of the body | `targets.body_length`: waist, hips, seat, crotch, or {"to": "hips", "below": metres} | the same target says what is wanted; `pattern.options.lengthBonus` makes it: 0.01 is about 6 mm on a grown man. Another body needs another value: the first answer says how far off it is, before anything is fitted |
| sleeve | `targets.sleeve_length`: short, elbow, three_quarter, long, or your own: `ops` [{"op": "sleeve", "length": metres from the seam}] | the same target; `pattern.options.sleeveLengthBonus` makes it; the cuff counts in |
| shoulder | `block_options.shoulder_ease` narrows (-) or widens it; `targets.shoulder` "dropped" | set in |
| neckline | `targets.neckline`: {"style": "crew" or "round" or "v", "width": m seam to seam, "depth": m down the front}; a depth of your own also needs `ops` [{"op": "neckline", "front": metres deeper than the crew's}]; `neckband_width`. Cut to the base of the neck a neckband stands up like a mock collar: `widen` (m each side) lays it on the slope | the bare neck seam (no collar yet) |
| cuff | hemmed | `details.cuff`: barrel (the only one that can be built so far); `pattern.options.cuffEase` 0.1 to 0.35 (its room round the wrist; 0.3 unless you say, 2 in on a thin wrist), `cuffLength` 0.03 to 0.15 (its depth). A cuff is stiff: it starts as a smooth band and the sim changes it little, so row start_band_cuff FAILS one too tight for the arm over its whole depth: more cuffEase, or less cuffLength |
| hem | `targets.hem_shape`: straight, curved | `details.hem`: shirttail, straight_double |
| cloth | `fabric`: jersey, rib_knit, french_terry | `fabric`: cotton_shirting, oxford, linen |

A wrong name is refused with every valid one listed, and nothing is saved: that is also the way to see the lists. So is a
number outside an option's range.

There is no export yet: the settled drape and its pictures are where this route ends so far.

## Tool reference

### `dress_build`

`dress_build(name, garment, garment_spec=None, waive=None, wait=50)`

- `garment_spec`: the garment's entry: `design` (above), `color`. Each key given replaces that whole key, null removes it.
  Saved on the model (a checkpoint: history / revert). A design it can't build is refused and nothing is saved.
- `waive`: {row id: why}, for a row of the check that you accept. In your own words; printed in every later answer of that
  build. Rows that can't be built (unsewn seams, a girth smaller than the body, cloth starting through cloth) can't be
  waived. No reference picture at all: {"no_reference": why} stands for every choice (collar, cuff, fabric, ...) nobody could
  compare. Give every waiver in every call: they are part of what the job is.
- `wait`: seconds to wait for it, 0 to 280.

It is a job: the same arguments always mean the same build, so call again to wait, never "start over". Changed arguments
start a new one, and an older one that has not reached its sim stops. A new waiver or colour does not fit again.

1. The flat pattern is drafted on this body and checked: lengths, girths, seams that match. About half a minute.
2. The pieces are fitted on the body, cloth the fit left through cloth is pulled out (two to six minutes), and the start is checked: seams closed, no cloth through cloth.
3. One sim lets it hang (about two minutes). Nothing is pinned.

A FAIL stops it before the sim. Each row says what was built, what was asked, why, and what to change. Rows like collar, cuff
and fabric are UNMEASURED until someone compares them with a reference: do that by eye, then waive them saying what you saw.

The settled answer gives lengths built and asked, room, stretch by piece, seam gaps, where the neckline lies, the width down
the side, and whether it was still moving, the previous build's numbers in brackets. "A reading, not a verdict" is a trap seen
before that these numbers look like: check it in the picture.

### `dress_look`

`dress_look(name, garment, views=None, focus=None, compare="previous", references=None, size=760, save=None)`

Raw clay, one row a build: this build, your reference pictures, the previous finished build, both builds in the same frame.

- `views`: any of front, side, back, side_r (default the first three).
- `focus`: neck, shoulder, sleeve, cuff or hem: that place alone, rendered large. The arm shown is the character's left.
- `compare`: "previous", or null for this build alone.
- `references`: paths of pictures on this machine.
- `size`: a view's height in pixels, 200 to 1600.

Before the sim has finished it shows the fitted start, labelled so: that is not how the garment will hang.

A build stopped by the check, or not settled, ends in `next: dress_build` with the waivers it was asked with; a settled one in
the change to try next. Whole designs: the top of this page, guide(topic="tee").
