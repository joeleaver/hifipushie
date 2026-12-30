# Export memory

Goal: a lower peak in `asset.export`, same output. What keeps it low: docs/notes/performance.md "Memory of an export".

- Done, mesh and bake (part 1): sparse part grids, baking in strips, one atlas at a time. Garrett's bare body 4.8 GB.
- Done, clothes onward (part 2, c7c7d4b7, 148037b1, de014319): neighbour hits bounded (`near.py`), garment maps in bands of
  rows (`cloth_maps.py`, `cloth_weave.py`), the scene's live grids and the bake data freed after use, measured peaks kept per
  code version (`resources.PEAKS_SINCE`: change it when an export comes to use clearly less).
- Compared old and new on Tess's and Garrett's garments at 385 to 1024 px: identical. Not run: a 2K map, a whole export.
- Only skimmed: face shapes, correctives, LOD decimation. `spec._COMPILED` still holds the compiled primitives.
- `cloth_layers.py` (about 730 lines) and `cloth.py` (about 11,380) are still over the size limit.

NEXT: read the smoke run's result (/mnt/data/hifipushie/export_memory/suite.out) or run it, review the branch, then Tess's real
export gives the dressed character's peak.
