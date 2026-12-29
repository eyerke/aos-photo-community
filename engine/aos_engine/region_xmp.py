"""Editable mask definitions for the local region profile.

Apple Vision provides the Studio Y matte. A compatible Adobe reader needs to
compute its own AI selections. Never store bitmap data or coordinates here.
"""
from __future__ import annotations

import math
import uuid
from xml.etree import ElementTree as ET

from .xmp import _description, _descriptions, _q, _register, _serialize, apply_develop

_PREFIX = "Studio Y · "
_ROLES = {"Subject": "subject", "Background": "background", "Face skin": "face"}
_RED = {"red_hue": "HueAdjustmentRed", "red_sat": "SaturationAdjustmentRed"}
_LOCAL = ("MaskGroupBasedCorrections", "CircularGradientBasedCorrections",
          "GradientBasedCorrections", "PaintBasedCorrections")


def _set(element, **kwargs):
    for k, v in kwargs.items():
        element.set(_q("crs", k), str(v))


def _valid(settings):
    from .region_profile import KEYS, LIMITS
    return set(settings) == set(KEYS) and all(
        math.isfinite(settings[k]) and abs(settings[k]) <= limit
        for k, limit in zip(KEYS, LIMITS))


def write_regions(text, settings):
    """Only augment a fresh prediction without local corrections or red mixer edits."""
    if not _valid(settings):
        raise ValueError("Invalid portrait controls")
    if not any(settings.values()):
        return text
    _register(text)
    root = ET.fromstring(text)
    for desc in _descriptions(root):
        if any(desc.find(_q("crs", k)) is not None or _q("crs", k) in desc.attrib
               for k in (*_LOCAL, *_RED.values())):
            raise ValueError("Existing masks and red mixer edits must be preserved")
    text = apply_develop(text, {tag: int(settings[k]) for k, tag in _RED.items()})
    root = ET.fromstring(text)
    desc = _description(root)
    desc.set(_q("aos", "Regions"), "1")
    groups = ET.SubElement(desc, _q("crs", _LOCAL[0]))
    seq = ET.SubElement(groups, _q("rdf", "Seq"))
    for role, key in _ROLES.items():
        li = ET.SubElement(seq, _q("rdf", "li"))
        node = ET.SubElement(li, _q("rdf", "Description"))
        _set(node, What="Correction", CorrectionAmount="1", CorrectionActive="true",
             CorrectionName=_PREFIX+role, CorrectionSyncID=uuid.uuid4().hex.upper(),
             LocalExposure2012=f"{settings[key]/4:+.6f}")
        if key == "face":
            _set(node, LocalTemperature=f"{settings['temperature']/100:+.5f}",
                 LocalTint=f"{settings['tint']/100:+.5f}")
        masks = ET.SubElement(node, _q("crs", "CorrectionMasks"))
        components = ET.SubElement(masks, _q("rdf", "Seq"))
        part = ET.SubElement(components, _q("rdf", "li"))
        _set(part, What="Mask/Image", MaskActive="true", MaskName=role, MaskBlendMode="0",
             MaskInverted="true" if key == "background" else "false",
             MaskSyncID=uuid.uuid4().hex.upper(), MaskValue="1", MaskVersion="1",
             MaskSubType="3" if key == "face" else "1", ReferencePoint="0.500000 0.500000",
             ErrorReason="0")
        if key == "face":
            _set(part, MaskSubCategoryID="2")
    return _serialize(root)


def read_regions(text):
    """Accept only our simple, intact, single-component corrections."""
    def attr(node, key):
        return node.get(_q("crs", key), "")
    desc = _description(ET.fromstring(text))
    if desc.get(_q("aos", "Regions")) != "1":
        return None
    groups = desc.find(_q("crs", _LOCAL[0]))
    if groups is None:
        return None
    try:
        result = {k: int(attr(desc, tag)) for k, tag in _RED.items()}
        for node in groups.iter(_q("rdf", "Description")):
            name = attr(node, "CorrectionName")
            if not name.startswith(_PREFIX):
                continue
            key = _ROLES.get(name[len(_PREFIX):])
            items = list(node.iter(_q("rdf", "li")))
            if not key or key in result or len(items) != 1 or attr(node, "What") != "Correction":
                return None
            item = items[0]
            if (attr(item, "What") != "Mask/Image" or attr(item, "MaskBlendMode") != "0"
                    or attr(item, "MaskSubType") != ("3" if key == "face" else "1")
                    or attr(item, "MaskSubCategoryID") != ("2" if key == "face" else "")
                    or attr(item, "MaskInverted") != ("true" if key == "background" else "false")):
                return None
            amount = float(attr(node, "CorrectionAmount")) * float(attr(item, "MaskValue"))
            if not 0 <= amount <= 2:
                return None
            if attr(node, "CorrectionActive") != "true" or attr(item, "MaskActive") != "true":
                amount = 0.
            result[key] = float(attr(node, "LocalExposure2012")) * 4 * amount
            if key == "face":
                for param in ("Temperature", "Tint"):
                    result[param.lower()] = round(float(attr(node, "Local"+param))*100*amount, 6)
    except (ValueError, OverflowError):
        return None
    return result if _valid(result) else None
