# Google's photo fit as a head's start (2026-12-28)

The default start of `block_in_start` since 2026-12-28 (Joe, on the Tess and Garrett sheets); `start="mean"` is the class
mean, also used (and said) where the fit cannot run. Code: `googlefit.py` (docstring = spec), `googlefit_worker.py`.

## What was measured
Four people's phone photos and one generated set, before this was built in. Landmark error is Google's own points against
the fitted head, so it favours Google's side; the blind votes don't.
- Two phone sets, refitted through the phone's true lens. Median landmark error (mm, front / side): our heads before
  1.44 / 1.82 and 1.51 / 2.93; Google's fit alone 1.20 / 1.31 and 1.11 / 1.22; our solve from the class mean 0.93 / 1.58
  and 0.86 / 1.57; our solve from Google's fit 0.92 / 1.41 and 0.83 / 1.35.
- Blind, shuffled, 8 comparisons: the solve from Google's fit best in 6, never worst; Google's fit alone worst in 6.
- Google's fit alone: pinched chins, some cheek bulge beside the mouth; keeps small features the class mean start loses.
- Lens, landmarks and start changed together against the old heads; only the start's own effect was separated.

## Install
Outside the repo, in one folder ($HIFIPUSHIE_GOOGLE_GNM, default /mnt/data/hifipushie/gnm4):
- `repo/`: github.com/google/GNM at 69a73d4e70c0daacdb2af9e71cc8e52260868781 (Apache 2.0).
- `env/`: a Python 3.12 virtual environment with that repo installed (`pip install -e repo`; jax 0.12.2, CPU).
- `hf/gnm_head.npz` (sha256 89bfb586...c44) and `hf/glr_large/` (`model.tflite` sha256 78a9d416...9cc + `metadata.json`),
  from Google's model downloads named in the repo's README.
