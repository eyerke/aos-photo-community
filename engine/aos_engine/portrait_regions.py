"""Local person matte and face skin for the optional region profile.

Apple Vision receives an upright in-memory preview. Do not embed the matte,
the preview, or any person identifiers in profiles or sidecars.
"""
from __future__ import annotations

import functools
import cv2
import numpy as np

from .local_masks import skin_mask


@functools.lru_cache(maxsize=1)
def _vision():
    try:
        import objc
        import Quartz as q
        objc.loadBundle("Vision", {}, bundle_path="/System/Library/Frameworks/Vision.framework",
                        scan_classes=False)
        handler = objc.lookUpClass("VNImageRequestHandler")
        request = objc.lookUpClass("VNGeneratePersonSegmentationRequest")
    except (ImportError, OSError, AttributeError, LookupError) as exc:
        raise RuntimeError("Portrait regions require Apple Vision and Quartz") from exc
    return objc, q, handler, request


def person_matte(preview):
    """Return a soft matte in the same upright coordinates as the preview."""
    if preview.ndim != 3 or preview.shape[-1] != 3 or preview.dtype != np.uint8:
        raise ValueError("Expected upright byte RGB")
    h, w = preview.shape[:2]
    objc, q, handler, request = _vision()
    with objc.autorelease_pool():
        data = cv2.cvtColor(preview, cv2.COLOR_RGB2RGBA).tobytes()
        image = q.CIImage.imageWithBitmapData_bytesPerRow_size_format_colorSpace_(
            q.NSData.dataWithBytes_length_(data, len(data)), w*4, (w, h), q.kCIFormatRGBA8,
            q.CGColorSpaceCreateDeviceRGB())
        req = request.alloc().init()
        req.setQualityLevel_(0)  # accurate
        req.setOutputPixelFormat_(q.kCVPixelFormatType_OneComponent8)
        run = handler.alloc().initWithCIImage_options_(image, {})
        if not run.performRequests_error_([req], objc.NULL) or not req.results():
            raise RuntimeError("Person segmentation failed")
        buf = req.results()[0].pixelBuffer()
        if q.CVPixelBufferGetPixelFormatType(buf) != q.kCVPixelFormatType_OneComponent8:
            raise RuntimeError("Unexpected person mask format")
        if q.CVPixelBufferLockBaseAddress(buf, 1) != 0:
            raise RuntimeError("Could not read person mask")
        try:
            rows, stride = q.CVPixelBufferGetHeight(buf), q.CVPixelBufferGetBytesPerRow(buf)
            width = q.CVPixelBufferGetWidth(buf)
            raw = q.CVPixelBufferGetBaseAddress(buf).as_buffer(rows*stride)
            mask = np.frombuffer(raw, np.uint8).reshape(rows, stride)[:, :width].copy()
        finally:
            q.CVPixelBufferUnlockBaseAddress(buf, 1)
    mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(mask.astype(np.float32)/255, (0, 0), 1.15)


def regions(preview, boxes, person=None):
    """Skin is nested in the subject. No fallback to other warm objects."""
    if person is None:
        person = person_matte(preview)
    if (person.shape != preview.shape[:2] or not np.isfinite(person).all()
            or person.min() < 0 or person.max() > 1.00001):
        raise ValueError("Invalid person matte")
    person = np.clip(person, 0., 1.).astype(np.float32)
    faces = [{"bbox": list(b)} for b in boxes if len(b) == 4 and np.isfinite(b).all()
             and min(b[2:]) > 0 and max(b) <= 1 and min(b) >= 0]
    skin = skin_mask(preview, faces) * person if faces else np.zeros_like(person)
    return person, skin


def preview_regions(image, boxes):
    h, w = image.shape[:2]
    scale = 480/max(h, w)
    reduced = cv2.resize(image, (max(1, round(w*scale)), max(1, round(h*scale))),
                         interpolation=cv2.INTER_AREA)
    preview = np.rint(np.clip(reduced, 0., 1.)*255).astype(np.uint8)
    return preview, regions(preview, boxes)
