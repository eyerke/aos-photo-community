"""Learn global Lightroom settings and camera/time-dependent corrections locally.

The fit stores numeric scene descriptors and agreed develop settings.
Inference never looks up a reference sidecar or training photo.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .train import KEY_SLIDERS, shutter_seconds


def describe(path: Path, orientation=1) -> list[float]:
    """Work on the same upright embedded preview used by the library."""
    from .raw_decode import orient_image

    with Image.open(path) as src:
        src.draft("RGB", (720, 480))
        image = np.asarray(orient_image(src.convert("RGB"), orientation))
    h, w = image.shape[:2]
    scale = 720 / max(h, w)
    small = cv2.resize(image, (round(w*scale), round(h*scale)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    # Long, nearly horizontal or vertical segments provide evidence for roll.
    lines = cv2.createLineSegmentDetector().detect(gray)[0]
    geometry = [0.] * 6
    if lines is not None:
        x, y, u, v = lines.reshape(-1, 4).T
        length = np.hypot(v-y, u-x)
        angle = np.degrees(np.arctan2(v-y, u-x))
        tilt = (angle + 45) % 90 - 45
        use = (length >= 24) & (np.abs(tilt) < 7)
        horizontal = np.abs((angle+90) % 180-90) < 45
        for i, group in enumerate([use, use & horizontal, use & ~horizontal]):
            if not group.any():
                continue
            a, weights = tilt[group], length[group]
            grid = np.arange(-5, 5.01, .15)
            vote = np.exp(-.5 * ((grid[:, None]-a)/.46)**2) @ (weights**1.4)
            peak = int(vote.argmax())
            geometry[i*2:i*2+2] = [float(-grid[peak]), float(vote[peak]/(250+sum(weights**1.4)))]
    thumb = cv2.resize(small, (96, 96), interpolation=cv2.INTER_AREA).astype(np.float32)/255
    r, g, b = np.moveaxis(thumb, -1, 0)
    luma = .2126*r + .7152*g + .0722*b
    values = [float(h>w)]
    for region in (luma, luma[22:74,25:71], luma[:32], luma[64:]):
        values.extend(np.percentile(region, [5, 25, 50, 75, 95]).tolist())
    for channel in (r, g, b, r-b, g-(r+b)*.5):
        values += [float(channel.mean()), float(channel.std()), float(channel[22:74,25:71].mean())]
    values += [float((luma > .97).mean()), float((luma < .03).mean())]
    return values + geometry


DETAIL = ("Texture", "Clarity2012", "SaturationAdjustmentGreen", "SaturationAdjustmentYellow", "Sharpness")
TARGETS = (*KEY_SLIDERS, *DETAIL, "CropAngle")
STATIC = ("GrainAmount", "GrainSize", "GrainFrequency", "SharpenRadius", "SharpenDetail",
          "SharpenEdgeMasking", "ColorNoiseReduction", "ColorNoiseReductionDetail",
          "ColorNoiseReductionSmoothness", "LuminanceNoiseReductionDetail",
          "ParametricHighlights", "ParametricShadows", "ParametricLights", "ParametricDarks",
          "ParametricShadowSplit", "ParametricMidtoneSplit", "ParametricHighlightSplit")
MODEL = "personal-develop.json"


def vector(frame, visual):
    # Use wall time, independent of the computer's current time zone.
    moment = datetime.fromisoformat(frame["captured_at"]).replace(tzinfo=None)
    seconds = (moment - datetime(2000, 1, 1)).total_seconds()
    iso = math.log2(float(frame["iso"]))
    stop = math.log2(float(frame["aperture"])) * 2
    speed = -math.log2(shutter_seconds(frame["shutter"]))
    wb = 1e6 / float(frame["as_shot_temp"])
    tint = float(frame["as_shot_tint"] or 0)
    focal = math.log2(max(1, float(frame.get("focal") or 1)))
    return np.asarray([seconds, stop+speed-iso, wb, tint, iso, stop, speed, focal,
                       *visual, *np.log2(np.maximum(visual[1:6], .005))], dtype=float)


def scene_distance(x, bank):
    # Compare capture conditions and color as well as subject and background
    # brightness. Each region contributes once regardless of pixel count.
    z = bank - x
    dist = np.log1p(abs(z[:, 0])/18)**2
    dist += np.sum((z[:, 1:8]/[1.15, 24, 7, 3, 2, 3, 2])**2, axis=1)
    dist += np.mean((z[:, 9:19]/.135)**2, axis=1)
    dist += np.mean((z[:, 19:29]/.22)**2, axis=1)
    dist += np.mean((z[:, 38:44]/.055)**2, axis=1)
    return dist


def neighbors(x, bank, y, lighting=None, measured=None):
    dist = scene_distance(x, bank)
    if lighting is not None and measured is not None:
        # Match face brightness and color without requiring a face on every frame.
        diff = measured - lighting
        valid = np.isfinite(diff).all(axis=1)
        if valid.sum() >= 5:
            dist[valid] += np.sum((diff[valid, 8:10]/[.08, .035])**2, axis=1)
            dist[valid] += np.sum((diff[valid, 1:4]/.15)**2, axis=1)
            dist[~valid] = np.inf
    ids = dist.argsort()[:7]
    weights = (dist[ids]+.35)**-2
    values = y[ids]
    return np.average(values, weights=weights, axis=0)


def train_head(x, y):
    import lightgbm as lgb
    return lgb.train(dict(num_leaves=12, min_data_in_leaf=7, num_threads=2,
                          learning_rate=.065, objective="regression", lambda_l2=1.,
                          verbosity=-1, seed=113, force_col_wise=True),
                     lgb.Dataset(x, label=y), num_boost_round=100)


def offsets(x, name):
    # Fit both absolute settings and residuals against simple physical
    # baselines. Log luminance and EV change roughly linearly with stops.
    if name == "Exposure2012":
        return (0., .25*x[..., 1], .35*x[..., 1]-.3*x[..., -3], -.7*x[..., -2])
    if name == "Tint":
        return (x[..., 3],)
    return (0.,)


def portable_offsets(x, name):
    if name == "Temperature":
        # Blend absolute Kelvin with the correction to camera white balance.
        return (0., 5e5/x[..., 2], 1e6/x[..., 2])
    if name == "CropAngle":
        # Unreliable edges should not dictate a frame's rotation.
        return (0., -.5*x[..., 46], -.8*x[..., 46]*x[..., 47])
    return offsets(x, name)


def sample(text, visual, signals):
    from .xmp import parse_xmp_sliders, personal_finish
    from .training_edits import Edit

    values = text.values if isinstance(text, Edit) else parse_xmp_sliders(text)
    if values.get("ConvertToGrayscale", "").lower() == "true" or not signals.get("camera"):
        return None
    try:
        x = vector(signals, visual)
        y = [float(values[k]) if k in values else None for k in TARGETS]
        if not np.isfinite(x).all() or any(v is not None and not math.isfinite(v) for v in y):
            return None
        margins = None
        if y[-1] and .2 < abs(y[-1]) < 5 and values.get("HasCrop") == "True":
            a, b, c, d = (float(values.get("Crop"+k, -1)) for k in ("Left", "Top", "Right", "Bottom"))
            if 0 <= a < .12 and 0 <= b < .12 and abs(a+c-1)+abs(b+d-1) < .001:
                margins = [a/abs(y[-1]), b/abs(y[-1])]
        return dict(camera=signals["camera"], x=x.tolist(), y=y, margins=margins,
                    finish=text.finish if isinstance(text, Edit) else personal_finish(text, values))
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None


PORTRAIT_TARGETS = ("Exposure2012", "Temperature", "Tint", "Contrast2012",
                    "Highlights2012", "Shadows2012", "Texture", "Clarity2012")


def portrait_vector(x, lighting):
    return np.concatenate((x, lighting, (lighting[2]-x[11], lighting[2]-x[16])))


def portrait_offsets(features, name):
    if name == "Exposure2012":
        light = np.log2(features[..., -11]+.02)
        return (0., -light, -light+.25*features[..., 1])
    if name == "Temperature":
        cast = features[..., -5]
        return (0., -1200*cast, -2500*cast, -3500*cast)
    if name == "Tint":
        # Learn how much of a green cast on the subject survives camera
        # white balance. Keep the absolute head first for older profiles.
        green = features[..., -4]
        return (0., features[..., 3], 75*green, features[..., 3]+45*green)
    return (0.,)


def fit_portrait(valid, x, y, transferable):
    ids = [i for i, r in enumerate(valid) if r.get("lighting") is not None]
    if len(ids) < 80:
        return {}
    features = np.array([portrait_vector(x[i], valid[i]["lighting"]) for i in ids])
    models = {}
    for name in PORTRAIT_TARGETS:
        target = y[ids, TARGETS.index(name)]
        ok = np.isfinite(target)
        if ok.sum() < 80:
            continue
        for start in range(2 if transferable else 1):
            key = ("portable/" if start else "session/")+name
            models[key] = [train_head(features[ok, start:], target[ok]-base).model_to_string()
                           for base in portrait_offsets(features[ok], name)]
            if name == "Temperature" and start:
                # Compensate relative to as-shot WB in reciprocal kelvin.
                # Equal shifts here have similar effects under daylight and tungsten.
                usable = ok & (target >= 2000) & (target <= 50000)
                if usable.sum() >= 80:
                    residual = 1e6/target[usable] - features[usable, 2]
                    models["portable/MiredShift"] = [
                        train_head(features[usable, 1:], residual).model_to_string()]
    return models


def finished_light_bounds(samples):
    """A broad per-profile range, never a single complexion or face target."""
    rows = [r["finished_light"] for r in samples if r.get("finished_light") is not None]
    if len(rows) < 30:
        return None
    return np.percentile(np.asarray(rows)[:, [2, 8, 9]], [10, 90], axis=0).tolist()


def fit(folder, samples):
    valid = [r for r in samples if r]
    if len(valid) < 80:
        return None
    cameras = sorted({r["camera"] for r in valid})
    camera = [cameras.index(r["camera"]) for r in valid]
    x = np.array([r["x"] for r in valid])
    xx = np.column_stack([x, camera])
    y = np.array([r["y"] for r in valid], dtype=float)
    models = {}
    for j, name in enumerate(TARGETS):
        ok = np.isfinite(y[:, j])
        if ok.sum() >= max(60, .8*len(x)):
            models[name] = [train_head(xx[ok], y[ok, j]-base).model_to_string()
                            for base in offsets(x[ok], name)]
    if "Exposure2012" not in models:
        return None
    finish = {}
    for key in (*STATIC, "look", "curves"):
        counts = Counter(json.dumps(r["finish"][key], sort_keys=True)
                         for r in valid if key in r["finish"])
        threshold = .85 if key in ("look", "GrainAmount") else .95
        if key == "look" and len(counts) == 1:
            # Some Lightroom versions use unsupported extra fields. Only
            # reuse an allowlisted look with no competing validated recipe.
            threshold = .80
        if counts and counts.most_common(1)[0][1] >= threshold*len(valid):
            finish[key] = json.loads(counts.most_common(1)[0][0])
    # Learn the Adobe sidecar's centered margins separately for each
    # direction of rotation. Never infer a manual composition or location.
    margins = {}
    for sign in (-1, 1):
        observed = [r["margins"] for r in valid if r.get("margins") and r["y"][-1]*sign > 0]
        if len(observed) >= 30:
            margins[str(sign)] = np.median(observed, axis=0).tolist()
            # Fit the change in margin per degree without learning the crop
            # position. Sparse ranges fall back to the old constant rate.
            knots = []
            for lo, hi in zip((0, .5, 1, 1.5, 2, 3), (.5, 1, 1.5, 2, 3, 5)):
                group = [[r["y"][-1]*sign, *r["margins"]] for r in valid
                         if r.get("margins") and lo < r["y"][-1]*sign <= hi]
                if len(group) >= 12:
                    knots.append(np.median(group, axis=0).tolist())
            if len(knots) >= 3:
                margins["curve"+str(sign)] = knots
    # With several distinct sessions we can learn a full recipe without
    # using capture time. A single session only supports portable softness.
    _, counts = np.unique(x[:, 0] // 86400, return_counts=True)
    transferable = len(x) >= 240 and (counts >= 30).sum() >= 3
    portable = {}
    for name in (TARGETS if transferable else DETAIL[:2]):
        target = y[:, TARGETS.index(name)]
        ok = np.isfinite(target)
        if name in models:
            portable[name] = [train_head(xx[ok, 1:], target[ok]-prior).model_to_string()
                              for prior in portable_offsets(x[ok], name)]
    portrait = fit_portrait(valid, x, y, transferable)
    payload = dict(limits=bright_limits(valid, cameras), portable=portable, margins=margins,
                   finished_light=finished_light_bounds(valid),
                   cameras=cameras, camera=camera, x=x.tolist(), y=[r["y"] for r in valid], portrait=portrait,
                   lighting=[r.get("lighting") for r in valid], models=models, finish=finish)
    (folder / MODEL).write_text(json.dumps(payload, allow_nan=False))
    return dict(version=2, rows=len(valid), controls=list(models), portable=list(portable),
                portraits=sum(r.get("lighting") is not None for r in valid))


class DevelopProfile:
    @classmethod
    def load(cls, brain):
        if not (getattr(brain, "manifest", None) or {}).get("personal_develop"):
            return None
        path = brain.dir / MODEL
        if path.is_file() and not path.is_symlink():
            try:
                return cls(json.loads(path.read_text()))
            except (OSError, KeyError, TypeError, ValueError):
                # An incomplete optional extension must not disable the base profile.
                return None
        return None

    def __init__(self, payload):
        import lightgbm as lgb
        self.cameras = payload["cameras"]
        self.camera = np.array(payload["camera"])
        self.x = np.array(payload["x"])
        self.y = np.array(payload["y"], dtype=float)
        self.finish = payload["finish"]
        self.margins = payload["margins"]
        self.limits = payload.get("limits", {})
        self.finished_light = payload.get("finished_light")
        portable = payload.get("portable") or {k: [s] for k, s in payload.get("softness", {}).items()}
        self.portable = {k: [lgb.Booster(model_str=s) for s in group] for k, group in portable.items()}
        self.lighting = np.array([v or [np.nan]*11 for v in payload["lighting"]]) if payload.get("lighting") else None
        self.portrait = {k: [lgb.Booster(model_str=s) for s in group]
                         for k, group in payload.get("portrait", {}).items()}
        self.models = {k: [lgb.Booster(model_str=s) for s in group]
                       for k, group in payload["models"].items()}

    def predict(self, frame):
        if frame.get("camera") not in self.cameras or not frame.get("preview_path"):
            return None
        try:
            # Import already baked EXIF orientation into the catalog preview.
            # Only the original embedded preview used in training needs rotation.
            visual = describe(Path(frame["preview_path"]))
            x = vector(frame, visual)
        except (KeyError, OSError, TypeError, ArithmeticError, ValueError, cv2.error):
            return None
        if not np.isfinite(x).all():
            return None
        camera = self.cameras.index(frame["camera"])
        lighting = portrait_light_features(frame["preview_path"]) if self.portrait else None
        prediction = self.estimate(x, camera, lighting)
        if prediction and lighting is not None:
            self.adjust_portrait(prediction["sliders"], x, camera, lighting)
        if prediction and prediction["angle"] is not None:
            prediction["angle"] = refine_roll(prediction["angle"], visual[-6:])
        if prediction and prediction["angle"] is not None:
            self.session_finish(prediction, x, camera, lighting)
            prediction["confirmed_roll"] = confirmed_roll(prediction["angle"], visual[-6:])
        limits = self.limits.get(frame["camera"])
        if (prediction and "Exposure2012" in prediction["sliders"] and limits
                and frame.get("path") and visual[3] > .5 and visual[8] >= .8*visual[3]):
            previous = prediction["sliders"]["Exposure2012"]
            protect_bright(prediction, raw_level(frame["path"]), limits, lighting, visual[3])
            # In an unusually bright frame the local neighbors describe a
            # different exposure. Blend towards the photographer's measured
            # detail and tone choices at the corrected exposure.
            sliders = prediction["sliders"]
            ev = sliders["Exposure2012"]
            weight = min(1., previous-ev)
            if weight > 0:
                nearby = np.argsort(abs(self.y[:, 0]-ev))[:5]
                for name in ("Texture", "Clarity2012", "Highlights2012", "Contrast2012", "Shadows2012"):
                    observed = self.y[nearby, TARGETS.index(name)]
                    if name in sliders and np.isfinite(observed).all():
                        sliders[name] = round((1-weight)*sliders[name]+weight*float(np.median(observed)))
        if prediction and lighting is not None:
            self.balance_softness(prediction["sliders"], camera)
        if (prediction and getattr(self, "finished_light", None) and
                np.count_nonzero((self.camera == camera) & (abs(self.x[:, 0]-x[0]) < 1800)) < 5):
            prediction["finished_light"] = self.finished_light
        return prediction

    def session_finish(self, prediction, x, camera, lighting=None):
        """Recover repeated settings in closely matched light without copying a composition."""
        local = (self.camera == camera) & (abs(self.x[:, 0]-x[0]) < 1800)
        if local.sum() < 5:
            return
        bank = self.y[local]
        distance = scene_distance(x, self.x[local])
        nearest = distance.argsort()[:3]
        nearby = bank[nearest]
        # Do not invent tilt when a photographer usually leaves these
        # frames level and the axes are weak or disagree.
        if (np.mean(bank[:, -1] == 0) >= .5 and (abs(nearby[:, -1]) < .05).sum() >= 2
                and max(x[47], x[49], x[51]) < .65):
            prediction["angle"] = 0.
        first, second, _ = distance[nearest]
        if first > 4.:
            return
        sliders = prediction["sliders"]
        # Only use a nearby exposure in a matching burst. Reject a changed
        # shutter/aperture, a change in background brightness or a face
        # moving from sun to shade. Never transfer a neighbor's angle.
        match = nearest[0]
        source = self.x[local][match]
        face_match = True
        if lighting is not None and self.lighting is not None:
            prior = self.lighting[local][match, 2]
            face_match = not np.isfinite(prior) or abs(lighting[2]-prior) < .08
        if (face_match and first < 2 and abs(source[0]-x[0]) <= 15 and abs(source[1]-x[1]) < .15
                and abs(source[11]-x[11]) < .06 and np.isfinite(nearby[0, 0])
                and "Exposure2012" in sliders):
            weight = .75 / (1+.2*first)
            delta = np.clip(nearby[0, 0]-sliders["Exposure2012"], -.8, .8)
            sliders["Exposure2012"] += float(weight*delta)
        for key in ("Temperature", "Tint", "Texture", "Clarity2012", "Whites2012",
                    "Blacks2012", "Highlights2012", "Shadows2012", "Contrast2012"):
            values = nearby[:, TARGETS.index(key)]
            if key not in sliders or not np.isfinite(values).all():
                continue
            tolerance = 150 if key == "Temperature" else 2
            if second <= 6 and abs(values[0]-values[1]) <= tolerance:
                strength, target = .95, np.mean(values[:2])
            elif first < 2 and second > 2*first:
                strength, target = .8-.15*first, values[0]
            else:
                continue
            sliders[key] = round(float(sliders[key]+strength*(target-sliders[key])))

    def balance_softness(self, sliders, camera):
        """Keep linked negative detail controls inside this camera's observed range."""
        if any(sliders.get(key, 0) >= 0 for key in DETAIL[:2]):
            return
        pairs = self.y[self.camera == camera][:, [TARGETS.index(k) for k in DETAIL[:2]]]
        pairs = pairs[np.isfinite(pairs).all(axis=1)]
        if (len(pairs) < 80 or (pairs < 0).all(axis=1).mean() < .9
                or np.min(pairs.std(axis=0)) < .5 or np.corrcoef(pairs.T)[0, 1] < .75):
            return
        # A noisy face measurement should not push both controls past
        # the strongest smoothing seen in comparable portraits.
        low, high = np.percentile(pairs, [2, 98], axis=0)
        texture, clarity = np.clip([sliders[key] for key in DETAIL[:2]], low, high)
        gap = np.percentile(pairs[:, 1]-pairs[:, 0], [5, 95])
        delta = (clarity-texture-np.clip(clarity-texture, *gap))/2
        for key, value in zip(DETAIL, np.clip([texture+delta, clarity-delta], low, high)):
            sliders[key] = min(-1, round(float(value)))

    def adjust_portrait(self, sliders, x, camera, lighting):
        local = (self.camera == camera) & (abs(self.x[:, 0]-x[0]) < 1800)
        start = int(local.sum() < 5)
        features = portrait_vector(x, lighting)
        for name in PORTRAIT_TARGETS:
            key = ("portable/" if start else "session/")+name
            if name not in sliders or key not in self.portrait:
                continue
            scores = [model.predict(features[None, start:], num_threads=1)[0]+offset
                      for model, offset in zip(self.portrait[key], portrait_offsets(features, name))]
            # Keep some ambient-light evidence, especially for color under
            # mixed lighting. Isolated faces should not set the entire grade.
            blend = {"Exposure2012": .92, "Temperature": .7, "Tint": .2}.get(name, .45)
            if not start:
                blend = {"Texture": .3, "Clarity2012": .3, "Tint": .3}.get(name, blend)
            else:
                blend = {"Tint": .45, "Contrast2012": .7, "Shadows2012": .7,
                         "Texture": .25, "Clarity2012": .2}.get(name, blend)
                # On a new shoot, use the face model for shade and color
                # casts when the ambient signal describes a different light.
                backlight = np.clip((x[11]-lighting[2]-.15)/.2, 0., 1.)
                cool = np.clip((.5-lighting[8])/.2, 0., 1.)
                cast = np.clip((-lighting[9]-.1)/.12, 0., 1.)
                if name in ("Texture", "Clarity2012"):
                    blend += (.8-blend)*cool
                elif name == "Temperature":
                    blend += (.9-blend)*max(cool, cast, backlight)
                elif name == "Exposure2012":
                    blend += (1.-blend)*backlight
            estimate = np.mean(scores)
            if start and name == "Temperature" and self.portrait.get("portable/MiredShift"):
                head = self.portrait["portable/MiredShift"][0]
                shift = head.predict(features[None, 1:], num_threads=1)[0]
                reciprocal = 1e6/max(20., x[2]+shift)
                # Bound the influence of the second estimate in colored stage light.
                estimate += .4*np.clip(reciprocal-estimate, -850., 850.)
            value = (1-blend)*sliders[name] + blend*estimate
            sliders[name] = float(value) if name == "Exposure2012" else round(float(value))

    def estimate(self, x, camera, lighting=None):
        # Only use the time-dependent heads inside a well sampled session.
        # A new shoot uses only heads trained without absolute timestamps.
        local = (self.camera == camera) & (abs(self.x[:, 0]-x[0]) < 1800)
        xx = np.append(x, camera)[None, :]
        if local.sum() < 5:
            return self.transfer(x, xx, camera)
        values = {}
        for j, name in enumerate(TARGETS):
            ok = local & np.isfinite(self.y[:, j])
            if name not in self.models or ok.sum() < 5:
                continue
            bank = self.x[ok]
            # Buffered holdouts favor nearby edits for tone and skin texture.
            # Camera roll is frame-specific even in a burst.
            weight = {"Exposure2012": .4, "Temperature": .35, "Tint": .6,
                      "Contrast2012": .55, "Highlights2012": .55, "Shadows2012": .4,
                      "Texture": .55, "Clarity2012": .6, "SaturationAdjustmentGreen": .75,
                      "SaturationAdjustmentYellow": .75, "Sharpness": .75,
                      "CropAngle": 0.}.get(name, .25)
            if lighting is not None and "session/"+name in self.portrait:
                # Nearby edits offer a stronger guide to the desired finish
                # when the lighting model can also check subject brightness.
                weight = {"Temperature": .7, "Tint": .7, "Texture": .7,
                          "Clarity2012": .7}.get(name, weight)
            preds = []
            for model, offset, prior in zip(self.models[name], offsets(x, name), offsets(bank, name)):
                tree = model.predict(xx, num_threads=1)[0]
                face = lighting if name in ("Texture", "Clarity2012") else None
                measured = self.lighting[ok] if face is not None and self.lighting is not None else None
                near = neighbors(x, bank, self.y[ok, j]-prior, face, measured)
                preds.append(offset + tree*(1-weight) + near*weight)
            value = np.clip(np.mean(preds), self.y[ok, j].min(), self.y[ok, j].max())
            values[name] = float(value) if name in ("Exposure2012", "CropAngle") else round(float(value))
        return self.recipe(values, local)

    def transfer(self, x, xx, camera):
        same = self.camera == camera
        if not self.portable or same.sum() < 30:
            return None
        values = {}
        for name, heads in self.portable.items():
            target = self.y[same, TARGETS.index(name)]
            available = target[np.isfinite(target)]
            if len(available) < 30:
                continue
            estimates = [m.predict(xx[:, 1:], num_threads=1)[0] + offset
                         for m, offset in zip(heads, portable_offsets(x, name))]
            value = np.clip(np.mean(estimates), available.min(), available.max())
            values[name] = float(value) if name in ("Exposure2012", "CropAngle") else round(float(value))
        if "Exposure2012" not in values:
            return dict(sliders=values, finish={}, angle=None, shadow_limit=0.)
        return self.recipe(values, same)

    def recipe(self, values, local):
        finish = dict(self.finish)
        for name in DETAIL[2:]:
            if name in values:
                finish[name] = values.pop(name)
        angle = values.pop("CropAngle", None)
        if angle and self.margins:
            finish["margins"] = self.margins
        # Use the camera's demonstrated range for conservative shadow recovery.
        shadow = self.y[local, TARGETS.index("Shadows2012")]
        limit = float(np.percentile(shadow, 90)) if np.isfinite(shadow).all() else 0.
        return dict(sliders=values, finish=finish, angle=angle, shadow_limit=min(65., limit))


def centered_margins(margins, angle):
    rates = margins.get("1" if angle > 0 else "-1")
    if not rates or not .05 <= abs(angle) <= 4:
        return {}
    curve = margins.get("curve1" if angle > 0 else "curve-1")
    if curve:
        degrees, horizontal, vertical = np.asarray(curve).T
        rates = [float(np.interp(abs(angle), degrees, axis)) for axis in (horizontal, vertical)]
    left, top = (min(.10, max(0., rate*abs(angle))) for rate in rates)
    return dict(CropLeft=left, CropRight=1-left, CropTop=top, CropBottom=1-top)


def raw_level(path):
    """Measure midtone stops from a sparse grid of green sensor samples."""
    import rawpy

    try:
        with rawpy.imread(str(path)) as raw:
            if raw.raw_pattern is None or raw.raw_pattern.shape != (2, 2):
                return None
            green = np.argwhere(raw.raw_pattern == 1)
            if not len(green):
                return None
            y, x = green[0]
            black = raw.black_level_per_channel[1]
            if raw.white_level <= black:
                return None
            grid = raw.raw_image_visible[y::16, x::16].astype("f")
            grid = np.maximum((grid - black) / (raw.white_level - black), 0)
            return float(np.mean(np.log2(np.percentile(grid, [25, 50]) + .0005)))
    except (OSError, ValueError, rawpy.LibRawError):
        return None


def bright_limits(valid, cameras):
    limits = {}
    for camera in cameras:
        pairs = [(r["level"], r["y"][0]) for r in valid if r["camera"] == camera
                 and r.get("level") is not None and r["y"][0] is not None]
        if len(pairs) >= 100:
            top = sorted(pairs)[-math.ceil(len(pairs)*.05):]
            limits[camera] = [top[-1][0], float(np.median([level+ev for level, ev in top]))]
    return limits


def protect_bright(prediction, level, limits, lighting=None, median=None):
    if level is None or level <= limits[0]:
        return
    values = prediction["sliders"]
    # Once the frame is brighter than the training envelope, a tree cannot
    # extrapolate. Preserve the median edited level in the brightest 5%.
    ev = values["Exposure2012"]
    weight = min(1., (level-limits[0])/.5)
    if lighting is not None and median is not None:
        # A bright sky or white dress can dominate the sensor median.
        # Retain protection for split sunlight and genuinely bright faces.
        separation = np.clip((median-lighting[2]-.15)/.25, 0., 1.)
        shade = np.clip((.7-lighting[3])/.14, 0., 1.)
        weight *= 1.-float(separation*shade)
    values["Exposure2012"] = ev - weight*min(1.5, max(0., ev+level-limits[1]))


def portrait_light_features(path, orientation=1):
    """Aggregate lighting measurements only. Never persist a face crop or landmarks."""
    from .faces import _yunet_faces
    from .raw_decode import orient_image
    try:
        with Image.open(path) as src:
            src.draft("RGB", (720, 480))
            im = orient_image(src.convert("RGB"), orientation)
            im.thumbnail((768, 768))
            pixels = np.array(im)
        faces = _yunet_faces(pixels) or []
    except (OSError, ValueError, cv2.error):
        return None
    if not faces:
        return None
    height, width = pixels.shape[:2]
    features = []
    for face in sorted(faces, key=lambda f: f.bbox[2]*f.bbox[3], reverse=True)[:5]:
        x, y, w, h = face.bbox
        if w*width < 18 or h*height < 18:
            continue
        # Interior only. Reduce the effect of hair and the brighter background.
        roi = pixels[max(0, int((y+.18*h)*height)):int((y+.85*h)*height),
                     max(0, int((x+.18*w)*width)):int((x+.82*w)*width)]
        if roi.size < 90:
            continue
        rgb = roi.reshape(-1, 3).astype(float)/255
        lum = rgb @ np.array([.2126, .7152, .0722])
        lo, mid, hi = np.percentile(lum, [20, 55, 90])
        skin = rgb[(lum >= lo) & (lum <= hi)]
        r, g, b = np.median(skin, axis=0)
        features.append([w*h, lo, mid, hi, hi-lo, r, g, b, (r-b)/(g+.1),
                         (g-(r+b)*.5)/(g+.1), float(np.mean(rgb[:, 0] > .97))])
    if not features:
        return None
    return np.average(features, weights=np.sqrt(np.array(features)[:, 0]), axis=0).tolist()


def confirmed_roll(predicted, geometry):
    """Fallback when the scene has broken lines but no continuous horizon.

    Geometry features use clockwise angles. Require either consistent
    horizontal and vertical families or a dominant axis, plus a plausible
    residual after the profile's correction. Never infer a turn from time.
    """
    peak, vote, horizontal, h_vote, vertical, v_vote = geometry
    if not (.6 <= abs(predicted) <= 4 and vote >= .27 and predicted*peak < 0):
        return None
    both = min(h_vote, v_vote) >= .25 and abs(horizontal-vertical) < .65
    strong = max(h_vote, v_vote) >= .55 and min(h_vote, v_vote) < .4
    if not (both or strong) or abs(predicted + peak) > 1.:
        return None
    # Reduce perspective bias for a single line family. Two perpendicular
    # axes that agree are a better estimate of the actual camera rotation.
    return round(float((predicted-peak)/2 if both else .85*predicted), 2)


def refine_roll(predicted, geometry):
    """Trust the measured roll only when long lines provide strong evidence."""
    peak, confidence, horizontal, h_vote, vertical, v_vote = geometry
    agreement = min(h_vote, v_vote) > .3 and abs(horizontal-vertical) < .6
    if v_vote > .5 and h_vote < .3:
        return .6*predicted - .4*vertical
    weight = .7 if agreement else .49 * min(.65, max(0., confidence-.23)*2)
    return (1-weight)*predicted - weight*peak
