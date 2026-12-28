"""Google's GNM Head Prediction run on a set of pictures: a SCRIPT for ITS OWN Python (googlefit.py starts it; it is never
imported by hifipushie, whose environment has no JAX). One stage per process, so its landmark network and its optimiser
are never in memory together (about 3 GB each).

  python -P googlefit_worker.py lm  job.json    pictures -> landmarks (job["lm"] .npz) + the fitter's inputs (job["pkl"])
  python -P googlefit_worker.py fit job.json    + job["focals"] (px, one per picture) -> job["fit"] .npz: identity, expression

The fit is Google's same-person preset (one identity over all pictures, an expression and a camera per picture), with two
differences: each picture's focal length is GIVEN, and the start is GNM's average face (not its GMR network's guess: on a
test set that start changed the fitted face by 0.21 mm, and the network needs over 4 GB)."""
import dataclasses
import json
import pickle
import sys

import numpy as np      # (Google's own modules are imported in the stages: common_canvas is tested without them)


def common_canvas(pics: list) -> tuple:
    """(the pictures on canvases of one size, their own (n, 2) width x height): its reader takes one size only. Added
    on the right and below, so every pixel keeps its coordinates."""
    own = np.array([[p.shape[1], p.shape[0]] for p in pics])
    w, h = own.max(0)
    return [np.pad(p, ((0, h - p.shape[0]), (0, w - p.shape[1]), (0, 0)), mode="edge") for p in pics], own


def unsure(points, weights, n: int) -> np.ndarray:
    """Per picture (n of them), how unsure the network is of its points: its median sigma (its raw weight is .5 / sigma^2) over the
    span of the points. Read BEFORE the weights are normalised by each picture's own median, which hides it."""
    span = np.ptp(points.reshape(n, -1, 2), axis=1).max(1)
    sigma = np.sqrt(.5 / np.maximum(np.median(weights.reshape(n, -1), axis=1), 1e-12))
    return np.where(span > 0, sigma / np.maximum(span, 1e-9), np.inf)


def _run(processors, obs, par):
    from gnm.prediction.fitter.processors import pipeline
    return pipeline.ProcessorPipeline(processors=tuple(processors)).process(obs, par)


def _gnm(job):
    from gnm.prediction import gnm_loader
    from gnm.shape import gnm_numpy
    g = gnm_numpy.GNM.from_custom_file(job["models"] + "/gnm_head.npz")
    gnm_loader.register_fitter_vertex_groups(g)
    return g


def lm(job):
    import jax
    from gnm.prediction.fitter import collection as C
    from gnm.prediction.fitter import parameters as Pm
    from gnm.prediction.fitter.processors import box, image_io, intrinsics, landmark_weights, landmarks as lp
    from gnm.prediction.fitter.scenarios import collection_builder, scenario
    from gnm.prediction.predictors import landmarks
    from gnm.prediction.predictors.detectors import iterative_detector
    from PIL import Image
    net = landmarks.LandmarkModel.from_custom_dir(job["models"] + "/glr_large")
    pics, own = common_canvas([np.asarray(Image.open(f).convert("RGB")) for f in job["images"]])
    b = collection_builder.CollectionBuilder.from_scenario(
        scenario.Scenario.SINGLE_PERSON_IMAGES, gnm_np=_gnm(job), image_processor=image_io.ImageProcessor.from_images(pics))
    obs, par = _run((b.processors[0], box.IndependentImageBoxProcessor(detector=iterative_detector.IterativeDetector(model=net)),
                     lp.DenseLandmarksProcessor(model=net)), C.Collection(), Pm.FittingParameters())
    doubt = unsure(np.asarray(obs.points), np.asarray(obs.weights), len(pics))
    obs, par = _run(b.processors[1:], obs, par)
    # each picture's own size, not its canvas': where a point is out of frame, and where the picture's centre is
    size = par.camera.image_size
    own_ = np.broadcast_to(own.reshape(1, len(pics), 1, 2).astype(np.float32), np.asarray(size.value).shape)
    par = par.replace(camera=dataclasses.replace(par.camera, image_size=size.update(jax.numpy.asarray(own_))))
    obs, par = _run((landmark_weights.OutOfFrameWeightsProcessor(), intrinsics.IntrinsicsFromImageSizeProcessor(focal_scale=1.0)), obs, par)
    obs = obs.replace(image=C.Collection().image)       # (the pictures themselves are not needed again)
    with open(job["pkl"], "wb") as f:
        pickle.dump(jax.tree_util.tree_map(np.asarray, (obs, par)), f)
    n = len(pics)
    np.savez(job["lm"], idx=np.asarray(net.decoder.metadata.landmark_indices), points=np.asarray(obs.points).reshape(n, -1, 2),
             weights=np.asarray(obs.weights).reshape(n, -1), unsure=doubt)


def fit(job):
    import jax
    from gnm.prediction.fitter import parameters as Pm
    from gnm.prediction.fitter import first_order_fitter, forward
    from gnm.prediction.fitter.losses import face_losses
    from gnm.prediction.fitter.processors import pnp_initializer
    from gnm.prediction.fitter.scenarios import presets
    from gnm.shape import gnm_jax
    gn = _gnm(job)
    gj = gnm_jax.GNM.from_gnm(gn)
    with open(job["pkl"], "rb") as f:
        obs, par = jax.tree_util.tree_map(jax.numpy.asarray, pickle.load(f))
    n = len(job["focals"])
    foc = par.camera.focal_length
    px = np.broadcast_to(np.asarray(job["focals"], np.float32).reshape(1, n, 1, 1), np.asarray(foc.value).shape)
    par = par.replace(camera=dataclasses.replace(par.camera, focal_length=foc.update(jax.numpy.asarray(px))),
                      gnm=Pm.FittingParameters.default(gnm_jnp=gn, num_people=1, num_frames=n).gnm)
    obs, par = _run((pnp_initializer.GNMPnPInitializer(gnm_np=gn),), obs, par)
    stages = tuple(dataclasses.replace(s, overrides={**s.overrides, "identity_prior.weight": job["prior"]})
                   for s in presets.same_person_preset())

    def fw(parameters, collection):
        return forward.landmark_fitting_forward(gnm_jnp=gj, parameters=parameters, collection=collection)
    out = first_order_fitter.FirstOrderFitter(stages=stages, forward_fn=fw, losses=face_losses.build_face_loss(gnm_np=gn),
                                              verbose=False).fit(obs, par).parameters
    miss = np.linalg.norm(np.asarray(fw(out, obs).landmarks_2d).reshape(n, -1, 2) - np.asarray(obs.points).reshape(n, -1, 2), axis=2)
    np.savez(job["fit"], identity=np.asarray(out.gnm.identity.value).reshape(-1), miss_px=np.median(miss, 1),
             expression=np.asarray(out.gnm.expression.value).reshape(n, -1),
             focal=np.asarray(out.camera.focal_length.value).reshape(n, -1)[:, 0])


if __name__ == "__main__":
    with open(sys.argv[2]) as fh:
        {"lm": lm, "fit": fit}[sys.argv[1]](json.load(fh))
