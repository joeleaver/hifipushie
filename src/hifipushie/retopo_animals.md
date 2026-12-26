# Artist retopo: animals, and any skeleton you already have

The steps are the ones of guide(topic="retopo"); this is what differs. Start an animal on
four legs with `retopo_start(..., four_legged=True)`: whole views are then as wide as it is long (nothing guesses it; left out, they are as wide as
it is tall and crop it, and the answer asks: `longer_than_tall`). From `retopo_armature` on a skeleton is given. The cage, press, bake,
fill and assemble know nothing of legs: they are the same for a cow as for a person.

## The skeleton: `retopo_armature(name, bones=[...])`
```
bones=[{"name": "root", "parent": null, "head": [0, 0, 0]},
       {"name": "spine_01", "parent": "root", "head": [0, 0.5, 1.1]},
       {"name": "leg_front.L_01", "parent": "spine_02", "head": [0.18, -0.4, 1.0]}, ...]
```
Metres, z up, facing -y, the creature's LEFT at +x: the sculpt's frame. Any number of legs, a tail, ears, an udder, wings.
Names, parents and heads are kept exactly in rigged.glb, and every joint rests UNTURNED (a place, no rotation): clips made for the
skeleton you gave play on it. A skeleton made elsewhere is given whole; the wrong frame is refused and the turn it needs said.
| key | |
|---|---|
| `tail` | where the bone ends. Left out: the next bone of its name (`_01` -> `_02`), its only child, or the child most in line. The last bone of a chain needs one, or a marker after it |
| `skin` | `false`: it carries none. Markers (`..._end`, `_tip`, `_nub`, without children) and a root outside the body are so by themselves |
| `group` | the cage group (`c.groups`) that draws which skin follows it: a tail or an ear lying close to other skin. Bones in a row with one group share it by place |
| `joint` | what it turns (blade, shoulder, elbow, knee, fetlock, hip, stifle, hock, toe, spine, neck, head, jaw, tail, ear, other), where the answer's `skeleton` reads it wrong |

- LEFT AND RIGHT are paired by name (`.L` / `.R`, `_l_` / `_r_`, `Left` / `Right`, `FL` / `FR`, `HL` / `HR`, `RL` / `RR`, `LF` / `RF`; `BL` / `BR` in capitals). Only left ones given: the
  right ones are made. `notes` names a bone without its fellow (a misspelt name?): the trot and the leaps are then NOT RUN.
- READ THE ANSWER'S `skeleton`: which bones were taken for the front legs' blade, shoulder, elbow, knee, the hind legs' hip, stifle,
  hock, the neck, the tail. The poses bend by it. A wrong one: say `joint`.
- A joint lies at the pivot INSIDE the leg. On a hoofed animal the front leg's first bend above the ground is the KNEE (it
  folds back) and the hind leg's is the HOCK (it folds forward); elbow and stifle sit high, against the belly's line.
- The Mixamo rig's own parts (`joints`, `helpers`, the clavicle's share, fingers, eyelids) are not there; a jaw is a bone like another.

### Loose pieces
A piece of skin of its own inside the body's mesh (an eyeball, an ear tag, a horn: under a tenth of the surface) rides ONE bone
whole, so it can't dent: the bone of the skin nearest it. `loose_pieces` says which; `rides=[{"at": [x, y, z], "bone": "..."}]` says
another.

An object of its OWN (an eyeball or a horn cut out in retopo_primitives, a separate node of `mesh`) rides the `bone` you gave it there, else the nearest:
`props_placed` says which, `props` lists them all.

### A body finished elsewhere: `mesh`, `facing`
`mesh="/path/body.glb"`: this character's final.glb after more work on it (painted, eyes and tags joined in, turned). It must still be the
skin pressed here (98 % of low.ply's points within 1 % of its size): otherwise it is refused, as the weights and the cage's groups would be another
body's. An object named `lod1` in it becomes LOD1; without one there is no LOD1 and retopo_report finishes without. It is kept as
painted.glb. `facing="-z"`: the file looks along -z with y up (glTF's own front is +z); the mesh is read so and rigged.glb and
lod1_rigged.glb are written so. The bones stay in the frame above either way.

## Range of motion: `retopo_rom(name)`
The animal's own poses, a side view and a three-quarter one each, the LEFT leg moving; the weights are fitted to both sides.
| | |
|---|---|
| front leg | front_forward_45, front_back_40, front_fold (lifted, every joint bent), front_side_20, elbow_60, knee_90 |
| hind leg | hind_forward_45, hind_back_35, hind_fold, hind_side_25, stifle_60, hock_60 |
| trunk | neck_down_50, neck_up_25, neck_turn_50, spine_arch_30, spine_hollow_20, spine_bend_30, spine_twist_20 |
| rest | tail_up_60, tail_side_60, ears_back_40, ears_down_40, jaw_open_20, `<bone>_swing_25` and `_sway_25` for anything else with skin (an udder), mid`<k>`_forward_30 / _back_30 for legs between |
| gaits | trot (diagonal legs), leap_gather, leap_reach |

- `poses=["attach"]` is the attachment test on the first pressed cage: front_forward_45, front_fold, hind_back_35, hind_fold,
  neck_down_50, leap_gather. front_fold and hind_fold open the cage gate.
- Your own: `{"graze": [["neck_01", [1, 0, 0], 60], ...]}`, world axes: about x a negative turn swings a leg forward, about z the head
  turns.
- `NOT RUN:` lines name what was not checked: the people's poses, always, and the poses this skeleton has no joints for. A leg missing there
  that the animal has: its bones were read wrong; say `joint`.
- LOOK AT, joint by joint: the shoulder and the hip (the trunk's skin should slide with the leg, no crease running up the flank), the fold
  behind the knee and before the hock (kept round, not a paper edge), the throat with the head down, the tail's root, the udder with the hind leg
  back. Triangles in the red of the close-ups are squashed under half: a few in the pit of a full fold are normal.
- A game's own clips are the last proof: put them on rigged.glb and look at the trot and the leap.
