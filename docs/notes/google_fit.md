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

## The built-in route on Tess and Garrett (generated pictures, no known lens)
Start, then four solves, against the same from the class mean. Median landmark error (mm) on pictures kept out of the solve:
- Tess: 3/4 1.03 against 1.37, side 1.12 against 1.50.
- Garrett: 3/4 1.25 against 2.42, side 1.64 against 2.92, front 1.01 against 1.97. On one picture the solve did read, his other
  profile, the class mean start is a little nearer (2.33 against 2.51).
- Blind votes (heads made before the ear fix, three voters, low confidence): Garrett Google's start 2 and Google's fit alone 1;
  Tess the class mean start 2 and Google's start 1. Joe preferred Google's Tess ("much more recognizable, and human-like"):
  his eye decides, and it became the default.
- Tess's ears and nose were first called too prominent by eye. Laid over her pictures, both outlines are hers within about 1 mm: a
  hairless clay head under hard light makes them look big. Check the outline before calling such a fault.
- Still there on Tess: a small crease just behind the nostril's wing in the side view. Filling the wing or easing the start of the
  smile line removes it but draws a nose-to-mouth line that ages her; giving the patch its starting shape, or filling the groove with
  headage's nasolabial op, does not remove it. Three blind reviewers each put the unedited head first for the whole face.

## Guards
- Ears (C555, `earfold.py`): the fit's many small components pushed the inner folds of an ear through each other (135 crossing
  triangle pairs at Tess's start). The start and every solve ease only the ear's inner shape until none cross; an ear that
  easing doesn't improve is left alone and said.
- No face: the network answers for any picture. Its own doubt is 0.17-0.40 % of its points' span on readable faces, 27-40 % on pictures
  with no face; past 3 % a picture is left out and named, and with none left the start falls back to the class mean, said.
- Not tried through this route: a known lens (these pictures have none); the phone sets above were run by scripts.

## Install
Outside the repo, in one folder ($HIFIPUSHIE_GOOGLE_GNM, default /mnt/data/hifipushie/gnm4):
- `repo/`: github.com/google/GNM at 69a73d4e70c0daacdb2af9e71cc8e52260868781 (Apache 2.0).
- `env/`: a Python 3.12 virtual environment with that repo installed (`pip install -e repo`; jax 0.12.2, CPU).
- `hf/gnm_head.npz` (sha256 89bfb586...c44) and `hf/glr_large/` (`model.tflite` sha256 78a9d416...9cc + `metadata.json`),
  from Google's model downloads named in the repo's README.
