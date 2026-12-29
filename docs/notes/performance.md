# Performance invariants (keep these when changing things)

Moved verbatim from CLAUDE.md on 2026-10-19 (CLAUDE.md slimmed to <8 KB).

- `sdf.field_at` sorts points into Morton-ordered chunks, culls the primitive list per chunk (`_cull`: region
  "intersect" prims always stay) and runs chunks on a thread pool (`_run`; nested calls run inline). Grid
  blocks are processed the same way. Results are identical to the serial path (`_field_serial`).
- `sdf.PartGrid` keeps a part's block grid between builds; `update` diffs primitive fingerprints and redoes
  only blocks in the changed primitives' influence boxes (a shell part also gets its base's changed boxes).
  `store._LIVE` holds these per model plus each part's projected mesh; `_mesh_part` re-meshes and reuses the
  projection of every vertex at the same (quantised) position outside the changed boxes. Incremental builds
  must equal cold builds: compare faces/verts after any change here.
  `PartGrid` records its grid key/fingerprints only after its blocks are filled, and `store.build` holds a
  per-model lock (MCP tools run on worker threads) and drops `_LIVE` if a build fails: a half-updated grid
  (unwritten `np.empty` blocks) meshed into millions of vertices and NaNs that Taubin spread (cabin2, gable).
- `project` uses a tetrahedral stencil (value + gradient in 4 evaluations) and drops converged vertices.
- Displacement strokes query only nearby dab samples (KD-tree, `k` nearest within `radius`).
- Caches keyed by content: `compile_prims`, kit expansion, each stroke's seating, seated joints, KD-trees.
  `expand_mirror` copies structure but shares numeric leaf lists (`_tree_copy`): don't mutate those in place.
- `fit` works on a frozen copy (kits, strokes, seated joints expanded once) and applies the fitted values to
  the real model; its Jacobian recomputes a column only at points a changed primitive can reach.
- Renders go to one persistent headless Blender (`render._Blender`, `blender_render.py --serve`); the stroke
  overlay's visibility is a z-buffer splatted from the built mesh's vertices.

## Memory of an export (2026-12-29)
Peak = the parent + its child Blenders at one moment. What keeps it low; keep these when changing things:
- A part's field is a `sdf_blocks.BlockField`: one float per block, values only for blocks near the surface (~5% of a
  body's). Marching cubes takes it a slab at a time (`SLAB_CELLS`) and returns what the whole array would, bit for bit.
- A primitive that looks up k neighbours per point slices its points (`base_imls.IMLS_POINTS`): a grid chunk is 131,072
  points on each of 8 threads, x 32 neighbours x ~200 bytes = 0.8 GB a thread. Slicing gives the same values, and was
  7 x faster on Garrett's body.
- The Cycles bake is the export's peak: ~215 bytes per baked point, so a 2K atlas at 2 x 2 points takes ~3.6 GB in
  Blender whatever the settings. `blender_bake_maps` therefore holds one atlas's image at a time and only the scene
  objects it bakes; `asset_scene.atlas_maps` reads one atlas's maps back at a time.
  Baking the atlas in bands would cut it to ~1 GB, but Cycles seeds its jitter by pixel index: every texel's noise is
  redrawn (measured: mean 0.5 / 255, 99.9% within 4, worst 8), so the textures would no longer be identical.
- `asset_bake.bake` turns each map into its PNG's integers as soon as it is finished (100 MB per 2K vector map in
  float64) and frees what only one step needs.
