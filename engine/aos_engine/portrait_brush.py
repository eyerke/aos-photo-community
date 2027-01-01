"""Feathered light and color dabs that render without Adobe regenerating AI masks.

Strokes use upright coordinates and optional local color controls. Camera Raw measures the
brush radius relative to the long sensor edge. Keep face detection local.
"""
import math
import cv2
import numpy as np
import uuid
from xml.etree import ElementTree as ET

from .subject_finish import _orient, _crs
from .xmp import _q, _description, _descriptions, _register, _serialize

TITLE = "Studio Y · Light brush "
TAGS = ("MaskGroupBasedCorrections", "CircularGradientBasedCorrections",
        "GradientBasedCorrections", "PaintBasedCorrections")


NAMES = ("Face", "Subject", "Background", "Clothing", "Sky", "Foliage")
COLOR = ("LocalTemperature", "LocalTint", "LocalSaturation")
# An individually approved Studio correction uses its own name and bounds.
# Profile brushes keep their existing validation and combined exposure cap.
RECOVERY = "Recovery"
RECOVERY_STOPS = (0.68, 0.88, 1.12)


def _recovery(brushes):
    if len(brushes) != 1:
        return False
    name, points, radius, ev, *color = brushes[0]
    return (name == RECOVERY and not color and len(points) == 3
            and ev in RECOVERY_STOPS and all(_valid(x, y, radius, 0) for x, y in points))


def _valid_color(values):
    return len(values) in (0, 3) and all(math.isfinite(v) and abs(v) <= 25 for v in values)


def write(text, brushes, orientation):
    if not brushes:
        return text
    _register(text)
    root = ET.fromstring(text)
    if any(desc.find(_q("crs", k)) is not None or _q("crs", k) in desc.attrib
           for desc in _descriptions(root) for k in TAGS):
        raise ValueError("Preserve existing local corrections")
    group = ET.SubElement(_description(root), _q("crs", TAGS[0]))
    seq = ET.SubElement(group, _q("rdf", "Seq"))
    if len(brushes) > 24 or orientation not in range(1, 9):
        raise ValueError("Invalid brush group")
    recovery = _recovery(brushes)
    if recovery:
        _description(root).set(_q("aos", "StudioFaceFill"), "1")
    for i, (name, points, radius, ev, *color) in enumerate(brushes, 1):
        if not recovery and (name not in NAMES or not 1 <= len(points) <= 2500
                or not _valid_color(color) or not all(_valid(x,y,radius,ev) for x,y in points)):
            raise ValueError("Invalid exposure brush")
        li = ET.SubElement(seq, _q("rdf", "li"))
        correction = ET.SubElement(li, _q("rdf", "Description"))
        _crs(correction, What="Correction", CorrectionActive="true", CorrectionAmount="1",
             CorrectionName=TITLE+name+" "+str(i), CorrectionSyncID=uuid.uuid4().hex.upper(),
             LocalExposure2012=f"{ev/4:+.6f}")
        if color:
            _crs(correction, **{k: f"{value/100:+.6f}" for k, value in zip(COLOR, color)})
        masks = ET.SubElement(correction, _q("crs", "CorrectionMasks"))
        elements = ET.SubElement(masks, _q("rdf", "Seq"))
        li = ET.SubElement(elements, _q("rdf", "li"))
        dab = ET.SubElement(li, _q("rdf", "Description"))
        _crs(dab, What="Mask/Paint", MaskActive="true", MaskInverted="false",
             MaskBlendMode="0", MaskSyncID=uuid.uuid4().hex.upper(), MaskValue="1",
             Flow="1", CenterWeight="0.3", Radius=f"{radius:.8f}")
        path = ET.SubElement(ET.SubElement(dab, _q("crs", "Dabs")), _q("rdf", "Seq"))
        for u, v in points:
            x, y, _, _ = _orient((u, v, 0, 0), {6: 8, 8: 6}.get(orientation, orientation))
            ET.SubElement(path, _q("rdf", "li")).text = f"M {x:.8f} {y:.8f}"
    return _serialize(root)


def _valid(x, y, radius, ev):
    return (0 < x < 1 and 0 < y < 1 and .002 <= radius <= .25
            and math.isfinite(ev) and abs(ev) <= .5)


def read(text, orientation):
    """Read only our bounded exposure corrections, never arbitrary paint paths."""
    description = _description(ET.fromstring(text))
    group = description.find(_q("crs", TAGS[0]))
    if group is None:
        return []
    result = []
    def attr(node, k):
        return node.get(_q("crs", k), "")
    def children(group):
        seq = group.find(_q("rdf", "Seq"))
        if seq is not None:
            for li in seq.findall(_q("rdf", "li")):
                yield from li.findall(_q("rdf", "Description"))
    single_fill = (description.get(_q("aos", "StudioFaceFill")) == "1"
                   and len(list(children(group))) == 1)
    for correction in children(group):
        if (not attr(correction, "CorrectionName").startswith(TITLE) or
                attr(correction, "What") != "Correction" or
                attr(correction, "CorrectionActive").lower() != "true"):
            continue
        masks = correction.find(_q("crs", "CorrectionMasks"))
        if masks is None:
            continue
        try:
            dab, = children(masks)
            if any(attr(dab, k) != v for k, v in (("What", "Mask/Paint"), ("MaskActive", "true"),
                    ("MaskInverted", "false"), ("MaskBlendMode", "0"), ("Flow", "1"),
                    ("MaskValue", "1"), ("CenterWeight", "0.3"))):
                continue
            radius = float(attr(dab, "Radius"))
            amount = float(attr(correction, "CorrectionAmount"))
            ev = float(attr(correction, "LocalExposure2012")) * 4 * amount
            color = []
            if any(_q("crs", k) in correction.attrib for k in COLOR):
                color = [float(attr(correction, k) or 0)*100*amount for k in COLOR]
            if not 0 < amount <= 2 or not _valid_color(color):
                continue
            name = attr(correction, "CorrectionName")[len(TITLE):].partition(" ")[0]
            recovery = (single_fill and name == RECOVERY and amount == 1
                        and not color and ev in RECOVERY_STOPS)
            if not recovery and name not in NAMES:
                continue
            points = []
            for point in dab.iter(_q("rdf", "li")):
                op, x, y = (point.text or "").split()
                u, v, _, _ = _orient((float(x), float(y), 0, 0), orientation)
                if (op != "M" or not _valid(u, v, radius, 0 if recovery else ev)
                        or len(points) >= (3 if recovery else 2500)):
                    raise ValueError("Invalid dab")
                points.append((u, v))
            if points and (not recovery or len(points) == 3):
                result.append((name, points, radius, ev, *color))
        except ValueError:
            continue
        if len(result) >= 24:
            break
    return result


def apply(image, brushes, skin_response=None):
    if not brushes:
        return image
    h, w = image.shape[:2]
    # The work buffer is bounded even during a full-resolution export.
    scale = min(1., 900/max(h, w))
    hh, ww = max(1, round(h*scale)), max(1, round(w*scale))
    field = np.zeros((hh, ww), np.float32)
    local = (np.zeros((hh, ww, 4), np.float32)
             if any(len(brush) == 7 for brush in brushes) else None)
    density = np.zeros_like(field) if local is not None else None
    for name, points, radius, ev, *color in brushes:
        dots = np.ones_like(field, np.uint8)
        for u, v in points:
            dots[min(int(v*hh), hh-1), min(int(u*ww), ww-1)] = 0
        distance = cv2.distanceTransform(dots, cv2.DIST_L2, 5)
        weight = np.clip((1.-distance/(radius*max(hh,ww)))/.7, 0., 1.)
        alpha = weight*weight*(3.-2.*weight)
        field += ev*alpha
        if color:
            local[:, :, :3] += alpha[..., None]*np.asarray(color, np.float32)
            if name in ('Background', 'Foliage', 'Sky') and ev < 0:
                density += ev*alpha
            if name == 'Face' and skin_response is not None:
                np.maximum(local[:, :, 3], alpha, out=local[:, :, 3])
    if local is not None:
        np.clip(local, -25., 25., out=local)
    gain = np.exp2(np.clip(field, -.6, 1.12 if _recovery(brushes) else .6)/2.2)
    out = np.empty_like(image)
    for start in range(0, h, 96):
        strip = image[start:start+96]
        y = (np.arange(start, start+len(strip), dtype=np.float32)+.5)*hh/h-.5
        x = (np.arange(w, dtype=np.float32)+.5)*ww/w-.5
        grid = np.meshgrid(x, y)
        value = cv2.remap(gain, *grid, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        developed = strip*value[..., None]
        if local is not None:
            from .portrait_color import background_gain, render
            adjustment = cv2.remap(density, *grid, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            background_gain(strip, developed, adjustment)
            color = cv2.remap(local, *grid, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            render(developed, color, skin_response)
            np.maximum(developed, 0., out=developed)
        out[start:start+len(strip)] = np.minimum(developed, np.maximum(1., strip))
    return out
