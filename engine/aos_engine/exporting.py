"""JPEG and TIFF export with metadata copied from the raw via ExifTool. §1.2.

The rendered pixels are the approximate pipeline, not Adobe's. EXIF identity
(camera, lens, time) is copied from the raw. Develop settings are not written
into the JPEG; they live in the XMP sidecar.

Receipt JPEGs stay on the review demosaic: half-size linear, develop sliders,
sRGB JPEG at quality 90, long side 1500. The write-screen JPEG and TIFF export
is a separate full-resolution decode.

Writes land on a sibling ``.tmp`` file, then atomic publication. A cancel or error
never leaves a half-written JPEG or TIFF at the destination.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from aos_engine import xmp

from aos_engine.pipeline import EXPORT_SOFTWARE, _atomic_image_path, apply_develop, save_jpeg, save_tiff, srgb_icc

RECEIPT_LONG_SIDE = 1500
RECEIPT_QUALITY = 90


def neutral_sliders(as_shot_temp: float = 5500.0, as_shot_tint: float = 0.0) -> dict:
    """Camera white balance, zero tone and color. The before render."""
    return {
        "Exposure2012": 0.0,
        "Contrast2012": 0.0,
        "Highlights2012": 0.0,
        "Shadows2012": 0.0,
        "Whites2012": 0.0,
        "Blacks2012": 0.0,
        "Vibrance": 0.0,
        "Saturation": 0.0,
        "Temperature": float(as_shot_temp),
        "Tint": float(as_shot_tint),
    }


def render_export_jpeg(
    raw_path: Path,
    dest: Path,
    sliders: dict,
    *,
    as_shot_temp: float = 5500.0,
    as_shot_tint: float = 0.0,
    long_side: int = RECEIPT_LONG_SIDE,
    quality: int = RECEIPT_QUALITY,
) -> Path:
    """Decode, apply develop sliders, and write an sRGB JPEG. Same code as export."""
    from aos_engine.raw_decode import JPEG_SUFFIXES, camera_model, render_linear

    linear = render_linear(Path(raw_path), long_side=long_side)
    developed = apply_develop(
        linear,
        sliders,
        as_shot_temp,
        as_shot_tint,
        camera="JPEG" if Path(raw_path).suffix.lower() in JPEG_SUFFIXES else camera_model(Path(raw_path)),
    )
    try:
        return export_image(developed, Path(raw_path), Path(dest), "jpeg", quality=quality)
    finally:
        del linear, developed


def publish_unique(tmp: Path, dest: Path, before_link=None) -> Path:
    """Publish a completed sibling file without replacing any existing name."""
    candidate = dest
    index = 1
    while True:
        # A paired export can decline an occupied sidecar stem before linking.
        if before_link is not None and (os.path.lexists(candidate) or before_link(tmp, candidate) is False):
            index += 1
            candidate = dest.with_name(f"{dest.stem}-{index}{dest.suffix}")
            continue
        try:
            os.link(tmp, candidate)
            return candidate
        except FileExistsError:
            index += 1
            candidate = dest.with_name(f"{dest.stem}-{index}{dest.suffix}")


@dataclass(frozen=True)
class DeliveryMetadata:
    include_source: bool = True
    packet: bytes = b""
    override_artist: bool = False
    override_rights: bool = False


def delivery_metadata(body: dict) -> DeliveryMetadata:
    """Build a new packet from approved fields only. Never import a working sidecar."""
    source = body.get("include_source_metadata", True)
    if not isinstance(source, bool):
        raise ValueError("Choose whether to include source metadata.")
    values = xmp.validate_iptc(body.get("iptc", {}))
    if not values:
        return DeliveryMetadata(source)
    if "keywords" in values and not any(k.strip() for k in values["keywords"].split(",")):
        raise ValueError("Enter at least one keyword or clear the field.")
    packet = xmp.publication_packet(values)
    return DeliveryMetadata(source, packet, "creator" in values, "rights" in values)


def export_image(
    linear: np.ndarray,
    raw_path: Path,
    dest: Path,
    fmt: str,
    *,
    quality: int = 92,
    max_bytes: int | None = None,
    tiff_profile: bytes | None = None,
    metadata: DeliveryMetadata = DeliveryMetadata(),
    preserve_existing: bool = False,
    before_link=None,
) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fmt = fmt.lower()
    if tiff_profile and fmt not in {"tiff", "tif"}:
        raise ValueError("Custom color profiles require TIFF output.")
    if fmt in {"jpg", "jpeg"}:
        if dest.suffix.lower() not in {".jpg", ".jpeg"}:
            dest = dest.with_suffix(".jpg")
        writer = lambda path: save_jpeg(linear, path, quality=quality)
    elif fmt in {"tif", "tiff"}:
        if dest.suffix.lower() not in {".tif", ".tiff"}:
            dest = dest.with_suffix(".tif")
        writer = lambda path: save_tiff(linear, path, profile=tiff_profile)
    else:
        raise ValueError(f"unsupported export format: {fmt}")
    tmp = _atomic_image_path(dest)
    try:
        writer(tmp)
        _copy_metadata(Path(raw_path), tmp, tiff_profile, metadata)
        if max_bytes and fmt in {"jpg", "jpeg"} and tmp.stat().st_size > max_bytes:
            # Re-encode from the developed pixels. Every candidate includes final EXIF and ICC.
            lo, hi = 70, quality - 1
            best = None
            while lo <= hi:
                q = (lo + hi) // 2
                save_jpeg(linear, tmp, quality=q)
                _copy_metadata(Path(raw_path), tmp, tiff_profile, metadata)
                if tmp.stat().st_size <= max_bytes:
                    best = q
                    lo = q + 1
                else:
                    hi = q - 1
            if best is None:
                raise ValueError("JPEG exceeds the limit. Reduce dimensions or raise the file size limit.")
            if best != q:
                save_jpeg(linear, tmp, quality=best)
                _copy_metadata(Path(raw_path), tmp, tiff_profile, metadata)
            if tmp.stat().st_size > max_bytes:
                raise ValueError("JPEG exceeds the file size limit.")
        if preserve_existing:
            return publish_unique(tmp, dest, before_link)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def _copy_metadata(raw_path: Path, dest: Path, profile: bytes | None, metadata: DeliveryMetadata) -> None:
    # Always retain the output color space and rendered orientation.
    with tempfile.NamedTemporaryFile(suffix=".icc") as icc:
        icc.write(profile or srgb_icc())
        icc.flush()
        tags = ["exiftool", "-overwrite_original"]
        if metadata.include_source:
            tags.extend(["-TagsFromFile", str(raw_path),
                         "-EXIF:Make", "-EXIF:Model", "-EXIF:LensModel", "-EXIF:DateTimeOriginal",
                         "-EXIF:ExposureTime", "-EXIF:FNumber", "-EXIF:ISO", "-EXIF:ISOSpeedRatings",
                         "-EXIF:PhotographicSensitivity", "-EXIF:FocalLength"])
            if not metadata.override_artist:
                tags.append("-EXIF:Artist")
            if not metadata.override_rights:
                tags.append("-EXIF:Copyright")
        if metadata.packet:
            tags.append("-XMP<=-")
        tags.extend(["-EXIF:Orientation#=1", f"-Software={EXPORT_SOFTWARE}",
                     f"-icc_profile<={icc.name}", str(dest)])
        result = subprocess.run(tags, input=metadata.packet, capture_output=True, timeout=60)
        if result.returncode:
            raise OSError("Unable to write image metadata: " + result.stderr.decode(errors="replace")[:250])
    # ExifTool can return success with a warning about a skipped tag.
    if metadata.packet:
        with Image.open(dest) as image:
            embedded = image.tag_v2.get(700) if image.format == "TIFF" else image.info.get("xmp")
            if not embedded or metadata.packet not in embedded:
                raise OSError("Could not verify the embedded IPTC fields.")
