"""Read Lightroom develop settings from matching local final JPEGs."""
from collections import defaultdict
import math
from pathlib import Path

from PIL import Image, ImageChops

from .raw_decode import content_hash, file_identity, is_frame_file
from .train import KEY_SLIDERS, pack_features
from .xmp import parse_xmp_sliders


def _final_settings(jpeg: Path, raw: Path, signals: dict):
    # EXIF Saturation can say Normal while Camera Raw Saturation is -5.
    # Only the Camera Raw namespace is a develop label.
    with Image.open(jpeg) as photo:
        if photo.format != "JPEG":
            raise ValueError("Expected a JPEG")
        tags = photo.getexif()
        stamp = tags.get_ifd(34665).get(36867) or ""
        camera = tags.get(272) or ""
        packet = photo.info.get("xmp", b"").decode("utf-8-sig")
        settings = parse_xmp_sliders(packet)
    if settings.get("ConvertToGrayscale", "").lower() in ("true", "1"):
        raise ValueError("Monochrome variant")
    captured = stamp[:10].replace(":", "-") + "T" + stamp[11:19]
    if (settings.get("RawFileName", "").casefold() != raw.name.casefold()
            or len(stamp) < 19 or captured != signals["captured_at"][:19]
            or not camera or camera.strip().casefold() != signals["camera"].strip().casefold()):
        raise ValueError("Original identity mismatch")
    values = {key: float(settings[key]) for key in KEY_SLIDERS}
    for key, value in values.items():
        lo, hi = {"Exposure2012": (-5, 5), "Temperature": (2000, 50000),
                  "Tint": (-150, 150)}.get(key, (-100, 100))
        if not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError("Invalid develop value")
    return values, packet


def read_final(jpeg: Path, raw: Path, signals: dict) -> dict:
    return _final_settings(jpeg, raw, signals)[0]


def _source_name(path: Path) -> str | None:
    """Use the embedded name only as a lookup key. Never resolve it as a path."""
    try:
        with Image.open(path) as image:
            if image.format != "JPEG":
                return None
            settings = parse_xmp_sliders(image.info.get("xmp", b"").decode("utf-8-sig"))
            if not settings.get("RawFileName"):
                return None
            # A grayscale derivative can retain its color parent's entire
            # Camera Raw packet. Check pixels before matching by identity.
            image.draft("RGB", (96, 96))
            image.thumbnail((96, 96))
            red, green, blue = image.convert("RGB").split()
            if all(ImageChops.difference(a, b).getextrema()[1] <= 2
                   for a, b in ((red, green), (blue, green))):
                return None
        if settings.get("ConvertToGrayscale", "").lower() in ("true", "1"):
            return None
        return settings.get("RawFileName", "").casefold() or None
    except (OSError, ValueError, TypeError, AttributeError, Image.DecompressionBombError):
        return None


def build(folder: Path, preview: Path, progress=None):
    from .personal_style import _features, _develop_sample
    from .finish_color import sample

    preview.mkdir(parents=True, exist_ok=True)
    originals, finals = defaultdict(list), defaultdict(list)
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or any(p.startswith(".") for p in path.relative_to(folder).parts):
            continue
        if is_frame_file(path):
            originals[path.name.casefold()].append(path)
        elif path.suffix.lower() in {".jpeg", ".jpg"} and path.is_file():
            source = _source_name(path)
            if source:
                finals[source].append(path)
    rows, seen = [], set()
    total = sum(map(len, originals.values()))
    for index, (name, raws) in enumerate(originals.items()):
        if progress:
            progress(.05 + .74 * index / len(originals), f"Checking final edits · {index+1} of {len(originals)}")
        if len(raws) != 1 or len(finals[name]) != 1:
            continue
        raw, jpeg = raws[0], finals[name][0]
        try:
            before = file_identity(raw), file_identity(jpeg)
            digest = content_hash(raw)
            if digest in seen:
                continue
            features, signals, _, _, pixels = _features(raw, preview, {})
            if not pixels:
                continue
            sliders, packet = _final_settings(jpeg, raw, signals)
            develop = _develop_sample(packet, raw, preview, signals)
            if isinstance(develop, dict) and develop:
                from .personal_develop import portrait_light_features
                develop["finished_light"] = portrait_light_features(jpeg)
            colors = sample(raw, jpeg, sliders, signals)
            if before != (file_identity(raw), file_identity(jpeg)):
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError, Image.DecompressionBombError):
            continue
        seen.add(digest)
        signals["mean_luma"] = features[0]
        rows.append(dict(features=pack_features(features, [], [], signals), sliders=sliders,
                         group="personal", develop=develop, colors=colors, relevance=0, pixels_available=True,
                         engine_features=features, signals=signals, catalog="personal"))
    return rows, total-len(rows)
