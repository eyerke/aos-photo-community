"""Read Lightroom develop settings from matching local final JPEGs."""
from collections import defaultdict
import math
from pathlib import Path

from PIL import Image

from .raw_decode import content_hash, file_identity, is_frame_file
from .train import KEY_SLIDERS, pack_features
from .xmp import parse_xmp_sliders


def read_final(jpeg: Path, raw: Path, signals: dict) -> dict:
    # EXIF Saturation can say Normal while Camera Raw Saturation is -5.
    # Only the Camera Raw namespace is a develop label.
    with Image.open(jpeg) as photo:
        if photo.format != "JPEG":
            raise ValueError("Expected a JPEG")
        tags = photo.getexif()
        stamp = tags.get_ifd(34665).get(36867) or ""
        camera = tags.get(272) or ""
        settings = parse_xmp_sliders(photo.info.get("xmp", b"").decode("utf-8-sig"))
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
    return values


def build(folder: Path, preview: Path, progress=None):
    from .personal_style import _features
    from .finish_color import sample

    preview.mkdir(parents=True, exist_ok=True)
    originals, finals = defaultdict(list), defaultdict(list)
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or any(p.startswith(".") for p in path.relative_to(folder).parts):
            continue
        if is_frame_file(path):
            originals[path.stem.casefold()].append(path)
        elif path.suffix.lower() in {".jpeg", ".jpg"} and path.is_file():
            finals[path.stem.casefold()].append(path)
    rows, seen = [], set()
    total = sum(map(len, originals.values()))
    for index, (stem, raws) in enumerate(originals.items()):
        if progress:
            progress(.05 + .74 * index / len(originals), f"Checking final edits · {index+1} of {len(originals)}")
        if len(raws) != 1 or len(finals[stem]) != 1:
            continue
        raw, jpeg = raws[0], finals[stem][0]
        try:
            before = file_identity(raw), file_identity(jpeg)
            digest = content_hash(raw)
            if digest in seen:
                continue
            features, signals, _, _, pixels = _features(raw, preview, {})
            if not pixels:
                continue
            sliders = read_final(jpeg, raw, signals)
            colors = sample(raw, jpeg, sliders, signals)
            if before != (file_identity(raw), file_identity(jpeg)):
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError, Image.DecompressionBombError):
            continue
        seen.add(digest)
        signals["mean_luma"] = features[0]
        rows.append(dict(features=pack_features(features, [], [], signals), sliders=sliders,
                         group="personal", colors=colors, relevance=0, pixels_available=True,
                         engine_features=features, signals=signals, catalog="personal"))
    return rows, total-len(rows)
