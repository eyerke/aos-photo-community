"""Calibrate the previous personal finish with independent regional measurements.

Training rows are registered to approved renders. Heads use equally weighted
shoots and leave-one-shoot-out regularization. No raw pixels enter the profile.
"""
from __future__ import annotations

import cv2
import numpy as np

from .subject_finish import _infer, _tune, LUMA

VERSION = 2
KEYS = ("subject", "background", "face", "temperature", "tint", "red_hue", "red_sat")
LIMITS = np.array([.62, .45, .48, 18., 18., 16., 28.])


def _reds(rgb):
    """Smooth red sector, tapering before orange, magenta and neutrals."""
    red, green, blue = np.moveaxis(rgb, -1, 0)
    distance = red - np.minimum(green, blue)
    relative = (red - np.maximum(green, blue)) / np.maximum(.001, distance)
    hue = np.clip((relative-.35)/.52, 0., 1.)
    return hue*hue*(3.-2.*hue)*np.clip((distance-.05)/.12, 0., 1.)


def _transform(rgb, person, skin, controls):
    subject, background, face, temp, tint, hue, sat = controls
    # Work on an upright sRGB render. This approximates the local controls
    # in Studio Y. Lightroom uses its own color engine and computes its masks.
    out = rgb.copy()
    if hue or sat:
        strength = _reds(rgb)
        hsv = cv2.cvtColor(out.reshape(-1, 1, 3), cv2.COLOR_RGB2HSV).reshape(out.shape)
        hsv[..., 0] = (hsv[..., 0] + .45*hue*strength) % 360
        hsv[..., 1] = np.minimum(1., hsv[..., 1]*(1.+.009*sat*strength))
        shifted = cv2.cvtColor(hsv.reshape(-1, 1, 3), cv2.COLOR_HSV2RGB).reshape(rgb.shape)
        np.copyto(out, shifted, where=(strength > 0)[..., None])
    ev = background + (subject-background)*person + face*skin
    # Preserve specular highlights when increasing exposure.
    light = np.max(out, axis=-1)
    ev = np.minimum(0., ev) + np.maximum(0., ev)*np.clip((1.-light)/.34, 0., 1.)
    out *= np.exp2(ev[..., None]/2.2)
    if temp or tint:
        cast = np.array([temp+.5*tint, -.5*tint, -temp+.5*tint], np.float32)
        cast -= cast @ LUMA
        out += skin[..., None]*np.minimum(.003, .006*light[..., None])*cast
    return np.clip(out, 0., 1.)


def apply(image, masks, settings):
    person, skin = masks
    values = np.asarray([settings[k] for k in KEYS], np.float32)
    if not np.isfinite(values).all() or np.any(np.abs(values) > LIMITS+1e-5):
        raise ValueError("Invalid region correction")
    if not np.any(values):
        return image
    h, w = image.shape[:2]
    out = np.empty_like(image, dtype=np.float32)
    # Limit temporary memory for full-resolution images.
    for y in range(0, h, 256):
        block = np.asarray(image[y:y+256], np.float32)
        if person.shape == (h, w):
            fields = person[y:y+256], skin[y:y+256]
        else:
            sx = (np.arange(w, dtype=np.float32)+.5)*person.shape[1]/w-.5
            sy = (np.arange(y, y+len(block), dtype=np.float32)+.5)*person.shape[0]/h-.5
            xx, yy = np.meshgrid(sx, sy)
            fields = [cv2.remap(a, xx, yy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                      for a in (person, skin)]
        out[y:y+256] = _transform(block, *fields, values)
    return out


def _stats(rgb, mask):
    pixels = rgb[mask]
    if len(pixels) < 25:
        return None
    light = pixels @ LUMA
    red, green, blue = pixels.T
    return np.r_[np.percentile(light, [15, 50, 85]), (light > .92).mean(),
                 np.median(red-blue), np.median(red-green), np.mean(np.ptp(pixels, axis=1))]


def _features(preview, masks, sliders, iso):
    rgb = preview.astype(np.float32)/255.
    person, skin = masks
    if rgb.ndim != 3 or rgb.shape[-1] != 3 or min(rgb.shape[:2]) < 16 or preview.dtype != np.uint8:
        raise ValueError("Expected byte RGB preview")
    if any(a.shape != rgb.shape[:2] or not np.isfinite(a).all() for a in masks):
        raise ValueError("Invalid region fields")
    whole = _stats(rgb, np.ones(person.shape, bool))
    fg = _stats(rgb, person > .75)
    bg = _stats(rgb, person < .10)
    sk = _stats(rgb, skin > .45)
    red = _stats(rgb, (_reds(rgb) > .42) & (skin < .1))
    # Missing regions abstain instead of guessing a person or a complexion.
    if fg is None or bg is None or not .007 < person.mean() < .98:
        return {}
    face = sk if sk is not None else fg
    context = np.r_[whole, fg[:3], bg[:3], face[:3], sk is not None,
                    person.mean(), fg[1]-bg[1], face[1]-bg[2], sliders, np.log(max(50, iso))]
    if context.shape != (27,) or not np.isfinite(context).all():
        raise ValueError("Invalid regional inputs")
    result = {"subject": np.r_[context, fg[3:]], "background": np.r_[context, bg[3:]]}
    if sk is not None:
        result["face"] = np.r_[context, sk[3:], fg[4:], bg[4:]]
    if red is not None:
        result["reds"] = np.r_[context, red, fg[4:], bg[4:]]
    return result


def _lab(rgb):
    return cv2.cvtColor(np.ascontiguousarray(rgb, np.float32).reshape(-1, 1, 3),
                        cv2.COLOR_RGB2LAB).reshape(-1, 3)


def _exposure_label(light, goal):
    """Robust log ratio weighted by midtone response to exposure.

    A dark jacket can occupy most of a portrait. Its near-black pixels
    should not outweigh the smaller set of well-exposed midtones.
    """
    ratios = np.log2(goal/light)
    weights = light * np.clip((1.-light)/.34, 0., 1.)
    order = np.argsort(ratios)
    mid = np.searchsorted(weights[order].cumsum(), weights.sum()*.5)
    return np.clip(2.2*ratios[order[mid]], -.8, .9)


def _labels(d, masks):
    rgb = np.asarray(d["render"], np.float32)
    target = np.asarray(d["target"], np.float32)
    xy = np.asarray(d["xy"])
    if (rgb.ndim != 2 or rgb.shape != target.shape or len(rgb) < 500 or rgb.shape[1] != 3
            or xy.shape != (len(rgb), 2) or not all(np.isfinite(a).all() for a in (rgb, target, xy))
            or np.any(xy < 0) or np.any(xy >= 1)):
        raise ValueError("Invalid registered sample")
    u, v = (xy * masks[0].shape[::-1]).astype(int).T
    person, skin = (a[v, u] for a in masks)
    light = rgb @ LUMA
    goal = target @ LUMA
    valid = (light > .09) & (light < .90) & (goal > .06) & (goal < .97)
    labels = {}
    for name, keep, minimum in (("subject", (person > .85) & (skin < .15), 100),
                                ("background", person < .10, 150)):
        use = valid & keep
        if use.sum() >= minimum:
            labels[name] = np.array([_exposure_label(light[use], goal[use])])
    # Fit color separately from brightness, in perceptual opponent channels.
    # Estimate each control's local response using the actual preview transform.
    for name, select, indices, step in (
            ("face", (skin > .45) & valid, (3, 4), 6.),
            ("reds", (_reds(rgb) > .42) & (skin < .1) & valid, (5, 6), 8.)):
        if select.sum() < (32 if name == "face" else 55):
            continue
        x = rgb[select]
        base = _lab(x)
        delta = _lab(target[select])[:, 1:] - base[:, 1:]
        columns = []
        for k in indices:
            q = np.zeros(7, np.float32)
            q[k] = step
            sim = _transform(x, person[select], skin[select], q)
            columns.append((_lab(sim)[:, 1:]-base[:, 1:])/step)
        mat = np.stack(columns, axis=2).reshape(-1, 2)
        y = delta.ravel()
        beta = np.zeros(2)
        for _ in range(3):
            wt = 1/np.maximum(3., np.abs(y-mat@beta))
            xt = mat.T*(wt/wt.sum())
            beta = np.linalg.solve(xt@mat+.005*np.eye(2), xt@y)
        beta = np.clip(beta, -25., 25.)
        if name == "face":
            ev = _exposure_label(light[select], goal[select])
            labels[name] = np.r_[ev*30., beta]
        else:
            labels[name] = beta
    return labels


def measurements(group, sample, masks):
    vectors = _features(sample["img"], masks, sample["sliders"], sample["iso"])
    targets = _labels(sample, masks)
    return {k: (group, vectors[k], targets[k]) for k in vectors if k in targets}


def fit(rows):
    """Fit four independent regressions using shoot-balanced training rows."""
    groups = list(rows)
    heads = {k: _tune([d[k] for d in groups if k in d])
             for k in ("subject", "background", "face", "reds")}
    return dict(version=VERSION, heads=heads, pairs=sum(bool(d) for d in groups),
                shoots=len({row[0] for d in groups for row in d.values()}))


def combine(people, surroundings, *, red_boost):
    """Keep independently validated head fits, preserving the training provenance."""
    if people.get("version") != VERSION or surroundings.get("version") != 1:
        raise ValueError("Expected matched second and first generation region models")
    if not np.isfinite(red_boost) or not 0 <= red_boost <= 10:
        raise ValueError("Invalid red calibration")
    return dict(people, heads=dict(people["heads"],
                                   background=surroundings["heads"]["background"],
                                   reds=surroundings["heads"]["reds"]),
                surroundings=dict(pairs=surroundings["pairs"], shoots=surroundings["shoots"],
                                  red_boost=float(red_boost)))


def predict(model, preview, masks, sliders, iso):
    if model.get("version") not in (1, VERSION):
        raise ValueError("Unsupported regional model")
    vectors = _features(preview, masks, sliders, iso)
    values = dict.fromkeys(KEYS, 0)
    if not vectors:
        return values
    estimates = {k: _infer(model["heads"][k], x) for k, x in vectors.items()}
    person, skin = masks
    fg = _stats(preview/255., person > .75)
    bg = _stats(preview/255., person < .10)
    subject = np.clip(.8*estimates["subject"][0], -.32, .45)
    background = np.clip(.8*estimates["background"][0], -.28, .38)
    if bg[1] > .80 or bg[3] > .35:
        background = min(background, .06)
    calibration = model.get("surroundings")
    if calibration and background > 0:
        # Keep a bright sky from suppressing the lift in a dim room.
        # Measure how much of the entire background is near white.
        background *= np.clip(1.-2.5*bg[3], .30, 1.)
    elif model["version"] == 2 and background > 0:
        background *= np.clip((1.-bg[2])/.17, .25, 1.)
    if "face" in estimates:
        sk = _stats(preview/255., skin > .45)
        ev, temp, tint = estimates["face"]
        face_ev = np.clip(ev/30., -.32, .42)
        # Preserve highlights and avoid making bright faces brighter just
        # because the clothing or the rest of the room needs a lift.
        if sk[1] > .66 or sk[3] > .10:
            face_ev = min(0., face_ev)
        if sk[1] < .49 and sk[2] < .65 and bg[2]-sk[1] > .33 and fg[1] < .48:
            subject = max(subject, .17)
            face_ev = max(face_ev, .14)
        if model["version"] == 1:
            subject = np.clip(.60*subject+.40*face_ev, -.32, .46)
            values["face"] = round(float(.70*np.clip(face_ev-subject, -.35, .35)), 2)
        else:
            # The face adjustment stacks on top of the subject adjustment.
            # Subtract the actual body EV, including its final gain. A
            # well-lit face needs no automatic lift for a dark suit.
            if sk[1] > .53 and sk[1]-fg[1] > .14:
                subject = min(subject, max(.03, face_ev))
            subject = np.clip(.68*subject+.32*face_ev, -.32, .46)
            body_ev = round(float(.75*subject), 2)
            values["face"] = round(float(np.clip(.85*face_ev-body_ev, -.45, .45)), 2)
        values["temperature"] = int(np.clip(round(.75*temp), -13, 13))
        values["tint"] = int(np.clip(round(.75*tint), -13, 13))
    if "reds" in estimates:
        hue, sat = estimates["reds"]
        values["red_hue"] = int(np.clip(round(.325*hue), -6, 6))
        boost = 0.
        if calibration:
            rgb = preview.astype(np.float32)/255.
            red = (_reds(rgb) > .42) & (skin < .1)
            chroma = np.mean(np.ptp(rgb[red], axis=1))
            boost = np.clip(calibration["red_boost"], 0., 10.) * np.clip((.74-chroma)/.28, 0., 1.)
        values["red_sat"] = int(np.clip(round(1.275*sat+boost), -16, 24))
    values["subject"] = round(float(.75*subject), 2)
    values["background"] = round(float(background), 2)
    return values
