"""Sony ARW decode via rawpy/LibRaw, embedded preview, and ExifTool. §4.1.

Handles lossy compressed ARW (SonyRawFileType compressed, Compression 32767),
including the A7R II 12-bit continuous-drive files and A7 III compressed files.
Raws are never modified.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image, ImageOps

JPEG_SUFFIXES = {".jpg", ".jpeg"}

def render_camera(frame: dict) -> str | None:
    """An already developed JPEG keeps its display curve, even with camera EXIF."""
    if Path(frame.get("path") or "").suffix.lower() in JPEG_SUFFIXES:
        return "JPEG"
    return frame.get("camera")


RAW_SUFFIXES = {
    ".arw",
    ".cr2",
    ".cr3",
    ".nef",
    ".nrw",
    ".raf",
    ".dng",
    ".rw2",
    ".orf",
    ".sr2",
    ".pef",
    ".srw",
    ".rwl",
    ".3fr",
    ".fff",
    ".iiq",
}


def is_frame_file(path: Path) -> bool:
    """A raw the importer should open.

    macOS AppleDouble sidecars are named ``._<original>`` and share the raw
    suffix, so a suffix check alone imports them as frames. Any hidden name
    is skipped the same way.
    """
    name = path.name
    if not name or name.startswith(".") or name.startswith("._"):
        return False
    return path.is_file() and path.suffix.lower() in RAW_SUFFIXES


PREVIEW_ONLY_SUFFIXES = {".he", ".heif"}  # Nikon HE/HE* is preview-only (§4.1).


@dataclass
class RawInfo:
    path: str
    filename: str
    file_size: int
    file_hash: str
    camera: str | None
    lens: str | None
    iso: int | None
    shutter: str | None
    aperture: float | None
    focal: float | None
    captured_at: str | None
    width: int | None
    height: int | None
    orientation: int
    compressed: bool
    sony_raw_file_type: int | None
    compression: int | None
    white_level: int | None
    white_level_subifd: int | None
    black_level: int | None
    clip_point: int | None
    wb_rggb: list[float] = field(default_factory=list)
    bit_depth: int | None = None
    preview_only: bool = False
    decode_error: str | None = None
    edge_risk: float | None = None
    clip_hi: float | None = None
    clip_lo: float | None = None
    focus_location: str | None = None
    release_mode: str | None = None
    sequence_number: int | None = None
    raw_shape: list[int] = field(default_factory=list)
    sensor_width: int | None = None
    sensor_height: int | None = None
    body_key: str | None = None
    aspect_ratio: float | None = None
    raf_ev: int = 0
    camera_level: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def content_hash(path: Path) -> str:
    """A portable full-file identity for reconnecting originals on another volume."""
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def file_hash(path: Path) -> str:
    """Hash of the first 1 MB plus size and mtime. Spec names xxh3 (§3.1);
    sha256 of the same window is used so the engine has no extra native dep.
    """
    digest = hashlib.sha256()
    size = path.stat().st_size
    with path.open("rb") as handle:
        digest.update(handle.read(1 << 20))
    digest.update(str(size).encode())
    digest.update(str(int(path.stat().st_mtime)).encode())
    return digest.hexdigest()[:32]


def file_identity(path: Path) -> tuple[int, ...]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


# Keep only the orientation and file identity, never a camera's complete EXIF.
# Each RAW review re-stats its source. Replacing or modifying it forces a read.
_orientations: OrderedDict[tuple[Path, tuple[int, ...]], int] = OrderedDict()
_orientation_lock = Lock()
_decode_pool = ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1, 6), thread_name_prefix="raw")


def _remember_orientation(path: Path, identity: tuple[int, ...], tags: dict) -> int:
    try:
        orientation = _first_int(_pick(tags, "Orientation"))
    except (ValueError, OverflowError):
        return 1
    if orientation not in range(1, 9) or _pick(tags, "Error"):
        return 1
    key = (path.absolute(), identity)
    with _orientation_lock:
        _orientations[key] = orientation
        _orientations.move_to_end(key)
        if len(_orientations) > 16384:
            _orientations.popitem(last=False)
    return orientation


def _review_orientation(path: Path) -> int:
    try:
        identity = file_identity(path)
        with _orientation_lock:
            known = _orientations.get((path.absolute(), identity))
        if known is not None:
            return known
        return _remember_orientation(path, identity, read_exif(path))
    except Exception:
        return 1


def batch_exif(paths: list[Path]) -> dict:
    """Only use exact source matches. A missing or changed file falls back to a fresh read."""
    # -fast2 omits Canon's maker notes. Keep the faster path for other
    # cameras even if an import combines CR3 and non-Canon originals.
    canon = [p for p in paths if p.suffix.lower() == ".cr3"]
    if canon and len(canon) < len(paths):
        return batch_exif(canon) | batch_exif([p for p in paths if p.suffix.lower() != ".cr3"])
    identities = {}
    for path in paths:
        try:
            identities[str(path.absolute())] = file_identity(path)
        except OSError:
            continue
    if len(identities) < 2:
        return {}
    try:
        proc = subprocess.run(["exiftool", "-j", "-G1", "-n", "-fast" if canon else "-fast2", *identities],
                              capture_output=True, timeout=60, check=False)
        rows = json.loads(proc.stdout)
        if not isinstance(rows, list):
            return {}
        result = {}
        for tags in rows:
            if not isinstance(tags, dict):
                continue
            source = tags.get("SourceFile")
            if isinstance(source, str) and source in identities and _pick(tags, "FileType") and not _pick(tags, "Error"):
                result[source] = (identities[source], tags)
                _remember_orientation(Path(source), identities[source], tags)
        return result
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def read_exif(path: Path) -> dict:
    proc = subprocess.run(
        ["exiftool", "-j", "-G1", "-n", "-fast" if path.suffix.lower() == ".cr3" else "-fast2", str(path)],
        capture_output=True,
        check=False,
        timeout=60,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:500] or "exiftool failed")
    payload = json.loads(proc.stdout.decode("utf-8"))
    if not payload:
        return {}
    return payload[0]


def _leaf(key: str) -> str:
    return key.split(":")[-1]


def _pick(tags: dict, name: str, prefer: str | None = None):
    hits = [(key, value) for key, value in tags.items() if _leaf(key) == name and value not in (None, "")]
    if prefer:
        for key, value in hits:
            if prefer in key:
                return value
    return hits[0][1] if hits else None


def _numbers(value) -> list[float]:
    if value is None:
        return []
    if isinstance(value, (int, float)):
        return [float(value)]
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(_numbers(item))
        return out
    text = str(value).replace(",", " ")
    out = []
    for part in text.split():
        try:
            out.append(float(part))
        except ValueError:
            continue
    return out


def _first_int(value) -> int | None:
    nums = _numbers(value)
    if not nums:
        return None
    return int(round(nums[0]))


def _captured_at(tags: dict) -> str | None:
    raw = _pick(tags, "DateTimeOriginal") or _pick(tags, "CreateDate")
    if not raw:
        return None
    text = str(raw).strip()
    # 2018:03:13 16:38:13 -> 2018-03-13T16:38:13
    if len(text) >= 19 and text[4] == ":":
        text = text[:4] + "-" + text[5:7] + "-" + text[8:]
        text = text.replace(" ", "T", 1)
    sub = _pick(tags, "SubSecTimeOriginal")
    if sub:
        text = f"{text}.{sub}"
    return text


def atomic_write_bytes(dest: Path, blob: bytes) -> None:
    """Write a complete file, then rename. Readers never see a partial JPEG."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        tmp.write_bytes(blob)
        os.replace(tmp, dest)
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def extract_preview(src: Path, dest: Path) -> bool:
    """Pull PreviewImage, else JpgFromRaw (§4.1). Returns True when a JPEG was written."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    for tag in ("PreviewImage", "JpgFromRaw", "ThumbnailImage"):
        proc = subprocess.run(
            ["exiftool", "-b", f"-{tag}", str(src)],
            capture_output=True,
            check=False,
            timeout=60,
        )
        blob = proc.stdout
        if proc.returncode == 0 and len(blob) > 800 and blob[:2] == b"\xff\xd8":
            atomic_write_bytes(dest, blob)
            return True
    try:
        import rawpy

        with rawpy.imread(str(src)) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG:
            atomic_write_bytes(dest, thumb.data)
            return True
    except Exception:
        return False
    return False


def orientation_transpose(orientation: int):
    """EXIF orientation to a PIL transpose. 1 and unknown values are None."""
    ops = {
        2: Image.Transpose.FLIP_LEFT_RIGHT,
        3: Image.Transpose.ROTATE_180,
        4: Image.Transpose.FLIP_TOP_BOTTOM,
        5: Image.Transpose.TRANSPOSE,
        6: Image.Transpose.ROTATE_270,
        7: Image.Transpose.TRANSVERSE,
        8: Image.Transpose.ROTATE_90,
    }
    try:
        code = int(orientation)
    except (TypeError, ValueError):
        return None
    return ops.get(code)


def orient_image(image: Image.Image, orientation: int) -> Image.Image:
    """Return a display-oriented copy. The camera JPEG in the raw is not rotated."""
    op = orientation_transpose(orientation)
    if op is None:
        return image
    return image.transpose(op)


def swaps_display_axes(orientation: int | None) -> bool:
    """True when EXIF orientation 5–8 turns a landscape raster into portrait."""
    try:
        code = int(orientation or 1)
    except (TypeError, ValueError):
        return False
    return code in {5, 6, 7, 8}


def display_size(width: int | None, height: int | None, orientation: int | None) -> tuple[int | None, int | None]:
    """Pixel size after EXIF orientation. Matches the rendered raster."""
    if not width or not height:
        return width, height
    if swaps_display_axes(orientation):
        return int(height), int(width)
    return int(width), int(height)


def aspect_ratio(width: int | None, height: int | None) -> float | None:
    if not width or not height:
        return None
    return float(width) / float(height)


def jpeg_exif_orientation(path: Path) -> int:
    try:
        with Image.open(path) as image:
            value = image.getexif().get(274)
        return int(value) if value else 1
    except Exception:
        return 1


def to_srgb_image(image: Image.Image) -> Image.Image:
    """Convert an opened image to sRGB with Little CMS, via Pillow's ImageCms.

    An embedded ICC profile (Display P3, Adobe RGB, camera JPEG) is honored.
    Untagged files are treated as sRGB. Orientation must already be applied.
    """
    icc = image.info.get("icc_profile")
    rgb = image.convert("RGB")
    if not icc:
        return rgb
    try:
        from PIL import ImageCms
        import io

        source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        dest = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
        converted = ImageCms.profileToProfile(rgb, source, dest, outputMode="RGB")
        return converted if converted is not None else rgb
    except Exception:
        return rgb


def load_display_image(path: Path) -> Image.Image:
    """Open a JPEG, PNG, or TIFF, apply EXIF orientation, and convert to sRGB."""
    with Image.open(path) as image:
        image.load()
        oriented = ImageOps.exif_transpose(image) or image
        return to_srgb_image(oriented)


def apply_exif_orientation_array(image: np.ndarray, orientation: int) -> np.ndarray:
    """Apply all eight EXIF orientations to an HxWxC raster."""
    try:
        code = int(orientation or 1)
    except (TypeError, ValueError):
        return image
    if code == 2:
        turned = image[:, ::-1]
    elif code == 3:
        turned = np.rot90(image, 2)
    elif code == 4:
        turned = image[::-1, :]
    elif code == 5:
        turned = np.transpose(image, (1, 0, 2))
    elif code == 6:
        turned = np.rot90(image, -1)
    elif code == 7:
        turned = np.rot90(np.transpose(image, (1, 0, 2)), 2)
    elif code == 8:
        turned = np.rot90(image, 1)
    else:
        return image
    return np.ascontiguousarray(turned)


def apply_libraw_flip(image: np.ndarray, flip: int) -> np.ndarray:
    """Rotate a ``user_flip=0`` raster into display orientation.

    LibRaw ``sizes.flip``: 0 none, 3 = 180°, 5 = 90° counter-clockwise,
    6 = 90° clockwise. Portrait frames stay portrait. An unknown code is
    left unchanged.
    """
    code = int(flip or 0)
    if code == 3:
        turned = np.rot90(image, 2)
    elif code == 5:
        turned = np.rot90(image, 1)
    elif code == 6:
        turned = np.rot90(image, -1)
    else:
        return image
    return np.ascontiguousarray(turned)


def libraw_flip_to_exif(flip: int) -> int:
    return {0: 1, 3: 3, 5: 8, 6: 6}.get(int(flip or 0), 1)


def camera_model(path: Path) -> str | None:
    """EXIF Model. rawpy's camera_model is empty on these Sony files."""
    try:
        tags = read_exif(path)
    except Exception:
        return None
    model = _pick(tags, "Model")
    return str(model) if model else None


def _save_display_jpeg(image: Image.Image, path: Path, quality: int) -> None:
    from aos_engine.pipeline import srgb_icc

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    rgb = image.convert("RGB")
    try:
        rgb.save(tmp, format="JPEG", quality=quality, optimize=True, icc_profile=srgb_icc())
        os.replace(tmp, path)
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def orient_preview(path: Path, orientation: int) -> None:
    """Bake display orientation into the preview JPEG and drop the EXIF tag.

    A camera JPEG that already carries its own Orientation is transposed from
    that tag. Otherwise the raw's orientation is applied. Doing both would
    rotate a portrait frame twice.
    """
    jpeg_orient = jpeg_exif_orientation(path)
    with Image.open(path) as image:
        image.load()
        rgb = to_srgb_image(ImageOps.exif_transpose(image) or image)
        # The file's own tag wins. Applying the raw orientation on top of an
        # already-transposed JPEG would turn a portrait frame twice.
        if jpeg_orient in (0, 1) and orientation not in (None, 0, 1) and orientation_transpose(orientation) is not None:
            rgb = orient_image(rgb, orientation)
        _save_display_jpeg(rgb, path, quality=90)


def _resize_display(image: Image.Image, long_side: int) -> Image.Image:
    scale = long_side / max(image.size)
    if scale >= 1:
        return image
    size = (
        max(1, int(round(image.width * scale))),
        max(1, int(round(image.height * scale))),
    )
    return image.resize(size, Image.Resampling.LANCZOS)


def resize_long_side(path: Path, long_side: int = 1024) -> None:
    image = load_display_image(path)
    _save_display_jpeg(_resize_display(image, long_side), path, quality=90)


def finalize_preview(path: Path, orientation: int, long_side: int = 1024) -> tuple[int, int]:
    """Orient, convert to sRGB, and shrink in one encode. Returns display size."""
    jpeg_orient = jpeg_exif_orientation(path)
    with Image.open(path) as image:
        image.load()
        rgb = to_srgb_image(image)
        if jpeg_orient not in (0, 1) and orientation_transpose(jpeg_orient) is not None:
            rgb = orient_image(rgb, jpeg_orient)
        elif orientation not in (None, 0, 1) and orientation_transpose(orientation) is not None:
            rgb = orient_image(rgb, orientation)
        rgb = _resize_display(rgb, long_side)
        _save_display_jpeg(rgb, path, quality=90)
        return int(rgb.size[0]), int(rgb.size[1])


def _bit_depth(raw_image: np.ndarray, black: int) -> int:
    """12-bit when ≥97% of non-black samples have the two LSBs clear (§4.1)."""
    sample = _mosaic_plane(raw_image)[::24, ::24]
    nz = sample[sample > black + 4]
    if nz.size < 64:
        return 14
    share = float(np.mean((nz.astype(np.uint16) & 3) == 0))
    return 12 if share >= 0.97 else 14


def _clip_fractions(raw_image: np.ndarray, black: int, clip_point: int) -> tuple[float, float]:
    sample = _mosaic_plane(raw_image)[::16, ::16].astype(np.int32)
    total = max(1, sample.size)
    clip_hi = float(np.mean(sample >= clip_point))
    clip_lo = float(np.mean(sample <= black + 8))
    return clip_hi, clip_lo


def _mosaic_plane(raw_image: np.ndarray) -> np.ndarray:
    """Bayer plane, or the green channel of a linear RGB raster such as LinearRaw DNG."""
    if raw_image.ndim == 3:
        return raw_image[:, :, 1] if raw_image.shape[2] >= 2 else raw_image[:, :, 0]
    return raw_image


def _edge_risk(raw_image: np.ndarray) -> float:
    """Share of 32-px blocks with max-min > 8000 and min < 1500 (§4.1)."""
    image = _mosaic_plane(raw_image)[::4, ::4].astype(np.int32)
    block = 8  # 8 * stride 4 = 32 px
    h, w = image.shape
    risky = 0
    total = 0
    for y in range(0, h - block + 1, block):
        row = image[y : y + block]
        for x in range(0, w - block + 1, block):
            tile = row[:, x : x + block]
            total += 1
            if int(tile.max()) - int(tile.min()) > 8000 and int(tile.min()) < 1500:
                risky += 1
    if total == 0:
        return 0.0
    return risky / total


def raf_exposure_offset(path: Path, tags: dict) -> int:
    """Whole-stop deviations from the common -0.72 EV RAF sensor bias.

    Only accept the two measured numeric RAF tags. ExposureCompensation
    describes the photographer's intent and must never enter this decision.
    """
    if path.suffix.lower() != ".raf":
        return 0
    bias = tags.get("RAF:RawExposureBias")
    if type(bias) not in (int, float):
        return 0
    return {-1.72: 1, 0.28: -1}.get(bias, 0)


def normalize_raf(linear: np.ndarray, offset: int | None) -> np.ndarray:
    """Scale a newly decoded buffer once, before caching or applying edits."""
    if offset in (-1, 1):
        linear *= np.float32(2.0 ** offset)
    return linear


def _white_balance_levels(tags: dict) -> list[float]:
    levels = _numbers(_pick(tags, "WB_RGGBLevels", prefer="SR2"))
    if len(levels) >= 4 or not _pick(tags, "DNGVersion"):
        return levels[:4]
    # DNG stores neutral camera coordinates, the inverse of the channel
    # multipliers. Match the RGGB scale used by the existing feature extractor.
    planes = _numbers(_pick(tags, "CFAPlaneColor"))
    neutral = _numbers(_pick(tags, "AsShotNeutral", prefer="IFD0"))
    if planes and planes != [0, 1, 2]:
        return []
    if len(neutral) != 3 or not all(np.isfinite(v) and v > 0 for v in neutral):
        return []
    red, green, blue = neutral
    gains = [green/red, 1., 1., green/blue]
    if not all(.05 <= gain <= 20 for gain in gains):
        return []
    return [1024 * gain for gain in gains]


def decode_metadata(path: Path, *, tags: dict | None = None) -> RawInfo:
    """ExifTool metadata plus a LibRaw unpack for levels, bit depth, and clip stats.

    Does not demosaic. Does not write to the raw. This Bayer read stays on
    LibRaw even when the Mac render path is CIRAWFilter, which does not
    expose the mosaic.
    """
    identity = file_identity(path)
    size = identity[2]
    if size <= 0:
        raise RuntimeError("empty file")
    if tags is None:
        tags = read_exif(path)
        _remember_orientation(path, identity, tags)
    camera = _pick(tags, "Model")
    white_sr2 = _first_int(_pick(tags, "WhiteLevel", prefer="SR2"))
    white_sub = _first_int(_pick(tags, "WhiteLevel", prefer="SubIFD"))
    black = _first_int(_pick(tags, "BlackLevel", prefer="SR2")) or 512
    compression = _first_int(_pick(tags, "Compression", prefer="SubIFD"))
    sony_type = _first_int(_pick(tags, "SonyRawFileType"))
    compressed = compression == 32767 or sony_type == 2
    # Spec: SR2 white level 15360 is the real clip; LibRaw often reports 16383.
    white = white_sr2 or white_sub or 15360
    clip_point = (white - 64) if white >= 1000 else white
    wb = _white_balance_levels(tags)
    serial = str(_pick(tags, "BodySerialNumber") or _pick(tags, "SerialNumber") or "").strip()
    info = RawInfo(
        body_key=hashlib.sha256(serial.encode()).hexdigest()[:16] if serial.strip("0") else None,
        raf_ev=raf_exposure_offset(path, tags),
        path=str(path),
        filename=path.name,
        file_size=size,
        file_hash=content_hash(path),
        camera=str(camera) if camera else None,
        lens=(str(_pick(tags, "LensModel")) if _pick(tags, "LensModel") else None),
        iso=_first_int(_pick(tags, "ISO")),
        shutter=None if _pick(tags, "ExposureTime") is None else str(_pick(tags, "ExposureTime")),
        aperture=(float(_numbers(_pick(tags, "FNumber"))[0]) if _numbers(_pick(tags, "FNumber")) else None),
        focal=(float(_numbers(_pick(tags, "FocalLength"))[0]) if _numbers(_pick(tags, "FocalLength")) else None),
        captured_at=_captured_at(tags),
        width=_first_int(_pick(tags, "ImageWidth", prefer="SubIFD")),
        height=_first_int(_pick(tags, "ImageHeight", prefer="SubIFD")),
        sensor_width=_first_int(_pick(tags, "ImageWidth", prefer="SubIFD")),
        sensor_height=_first_int(_pick(tags, "ImageHeight", prefer="SubIFD")),
        orientation=_first_int(_pick(tags, "Orientation")) or 1,
        compressed=compressed,
        sony_raw_file_type=sony_type,
        compression=compression,
        white_level=white,
        white_level_subifd=white_sub,
        black_level=black,
        clip_point=clip_point,
        wb_rggb=wb[:4],
        focus_location=(str(_pick(tags, "FocusLocation")) if _pick(tags, "FocusLocation") else None),
        release_mode=(str(_pick(tags, "ReleaseMode")) if _pick(tags, "ReleaseMode") else None),
        sequence_number=_first_int(_pick(tags, "SequenceImageNumber")),
    )
    suffix = path.suffix.lower()
    if suffix == ".cr3":
        from .level import canon_level
        info.camera_level = canon_level(tags)
    if suffix in JPEG_SUFFIXES:
        with Image.open(path) as image:
            if image.format not in {"JPEG", "MPO"}:
                raise ValueError("Invalid JPEG")
            info.sensor_width, info.sensor_height = image.size
            info.width, info.height = display_size(*image.size, info.orientation)
            info.aspect_ratio = aspect_ratio(info.width, info.height)
            image.draft("RGB", (512, 512))
            rgb = np.asarray(image.convert("RGB").resize((256, 256)))
            info.clip_hi = float((rgb.min(axis=2) >= 253).mean())
            info.clip_lo = float((rgb.max(axis=2) <= 2).mean())
        info.white_level, info.black_level, info.clip_point = 255, 0, 255
        info.compressed, info.bit_depth = True, 8
        return info
    if suffix in PREVIEW_ONLY_SUFFIXES:
        info.preview_only = True
        info.decode_error = "preview-only format"
        info.width, info.height = display_size(info.sensor_width or info.width, info.sensor_height or info.height, info.orientation)
        info.aspect_ratio = aspect_ratio(info.width, info.height)
        return info
    try:
        import rawpy

        with rawpy.imread(str(path)) as raw:
            image = raw.raw_image
            info.raw_shape = [int(image.shape[0]), int(image.shape[1])]
            info.bit_depth = _bit_depth(image, black)
            if info.clip_point:
                info.clip_hi, info.clip_lo = _clip_fractions(image, black, int(info.clip_point))
            info.edge_risk = _edge_risk(image)
            # LibRaw's visible size is the active area (A7 III 6024x4024,
            # A7R II 7968x5320). EXIF ImageWidth includes the raw border.
            visible_w = int(getattr(raw.sizes, "width", 0) or 0)
            visible_h = int(getattr(raw.sizes, "height", 0) or 0)
            flip = int(getattr(raw.sizes, "flip", 0) or 0)
            if flip and info.orientation in (None, 0, 1):
                info.orientation = libraw_flip_to_exif(flip)
            if visible_w and visible_h:
                info.sensor_width = visible_w
                info.sensor_height = visible_h
            elif not info.sensor_width:
                info.sensor_width = int(getattr(raw.sizes, "raw_width", 0) or 0) or None
                info.sensor_height = int(getattr(raw.sizes, "raw_height", 0) or 0) or None
    except Exception as exc:  # Nikon HE and anything LibRaw cannot unpack.
        info.preview_only = True
        info.decode_error = str(exc)[:300]
    info.width, info.height = display_size(info.sensor_width or info.width, info.sensor_height or info.height, info.orientation)
    info.aspect_ratio = aspect_ratio(info.width, info.height)
    return info


# dcraw xyz_rgb for sRGB (D65). Used only to build the camera 3x3.
XYZ_RGB_SRGB = np.array(
    [
        [0.412453, 0.357580, 0.180423],
        [0.212671, 0.715160, 0.072169],
        [0.019334, 0.119193, 0.950227],
    ],
    dtype=np.float64,
)


def camera_to_srgb_matrix(rgb_xyz_matrix) -> np.ndarray | None:
    """Camera RGB to sRGB. This is the 3x3 LibRaw applies for ``output_color=sRGB``.

    ``cam_rgb`` is ``cam_xyz[:3, :3] @ xyz_rgb`` with each row divided by its
    sum, and ``rgb_cam`` is the pseudoinverse. ``camera_rgb @ rgb_cam``
    (``tensordot`` on axes ``([2], [1])``) matched LibRaw sRGB to about 0.004
    linear MAE on the public A7 III frame. Returns None when the matrix is
    missing or degenerate so the caller can fall back to LibRaw's own sRGB.
    """
    try:
        cam = np.asarray(rgb_xyz_matrix, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if cam.ndim != 2 or cam.shape[0] < 3 or cam.shape[1] < 3:
        return None
    cam_xyz = cam[:3, :3]
    if not np.isfinite(cam_xyz).all() or float(np.linalg.norm(cam_xyz)) < 1e-6:
        return None
    cam_rgb = cam_xyz @ XYZ_RGB_SRGB
    row_sum = cam_rgb.sum(axis=1, keepdims=True)
    if not np.isfinite(row_sum).all() or np.any(np.abs(row_sum) < 1e-8):
        return None
    cam_rgb = cam_rgb / row_sum
    try:
        rgb_cam = np.linalg.pinv(cam_rgb)
    except np.linalg.LinAlgError:
        return None
    if not np.isfinite(rgb_cam).all():
        return None
    return rgb_cam.astype(np.float32)


def _as_shot_wb_gains(camera_whitebalance) -> np.ndarray:
    """Green-normalized as-shot multipliers from LibRaw ``camera_whitebalance``."""
    try:
        values = list(camera_whitebalance)[:3]
        wb = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError):
        return np.ones(3, dtype=np.float32)
    if wb.shape != (3,) or not np.isfinite(wb).all():
        return np.ones(3, dtype=np.float32)
    green = float(wb[1])
    if green <= 1e-6:
        return np.ones(3, dtype=np.float32)
    return (wb / green).astype(np.float32)


def _sony_linear_levels(path: Path) -> tuple[int | None, int | None]:
    """Sony ARW/SR2 clips at 15360 / 512, the levels the fitted curve used.

    Other brands keep LibRaw's own white and black so a Nikon or Canon file
    is not stretched onto the Sony clip.
    """
    suffix = Path(path).suffix.lower()
    if suffix in {".arw", ".sr2"}:
        return 15360, 512
    return None, None


def jpeg_display_pixels(path: Path, long_side: int | None = None) -> np.ndarray:
    """Display-oriented sRGB pixels before the deterministic float expansion."""
    image = load_display_image(path)
    if long_side:
        image = _resize_display(image, long_side)
    return np.asarray(image, dtype=np.uint8)


def jpeg_linear(pixels: np.ndarray) -> np.ndarray:
    from aos_engine.pipeline import srgb_to_linear

    return srgb_to_linear(pixels.astype(np.float32) / 255)


def render_scene_linear(
    path: Path,
    *,
    full_resolution: bool = False,
    long_side: int | None = 1600,
) -> np.ndarray:
    """Scene-linear sRGB before ``apply_develop``. Float32, display orientation, ≥0.

    LibRaw is the calibrated default on all platforms. AOS_RAW_BACKEND=ciraw
    opts into experimental Core Image decoding on macOS. The rawpy path applies
    as-shot white balance and the camera 3x3 itself. Half-size is the review
    preview. Export passes ``full_resolution=True`` and skips the downscale.
    """
    if Path(path).suffix.lower() in JPEG_SUFFIXES:
        return jpeg_linear(jpeg_display_pixels(Path(path), None if full_resolution else long_side))
    from aos_engine.ciraw import ciraw_available, render_ciraw

    if ciraw_available():
        try:
            return render_ciraw(Path(path), full_resolution=full_resolution, long_side=long_side)
        except (RuntimeError, ValueError, TypeError, OSError) as exc:
            import logging
            logging.getLogger(__name__).warning("Core Image decode failed, using LibRaw: %s", exc)
    linear = _render_rawpy(Path(path), half_size=not full_resolution)
    if long_side is None:
        return linear
    return _resize_linear(linear, long_side)


def render_linear(path: Path, long_side: int = 1600) -> np.ndarray:
    """Review preview. Half-size demosaic, then a float resize to ``long_side``."""
    return render_scene_linear(path, full_resolution=False, long_side=long_side)


def render_full(path: Path) -> np.ndarray:
    """Export decode. Full-resolution demosaic, no downscale."""
    return render_scene_linear(path, full_resolution=True, long_side=None)


def _review_color(rgb: np.ndarray, gains: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Convert disjoint bands with the same float32 operations as a full render."""
    linear = np.empty(rgb.shape, dtype=np.float32)
    # Keep the WB scratch space local to each worker. Output is never shared
    # between bands. A 3x3 camera matrix operates independently at each pixel.
    rows = max(1, 262144 // rgb.shape[1])

    def convert(top):
        band = slice(top, top + rows)
        work = rgb[band].astype(np.float32)
        work /= np.float32(65535)
        work *= gains
        np.maximum(work, 0, out=work)
        target = linear[band]
        np.dot(work.reshape(-1, 3), matrix.T, out=target.reshape(-1, 3))
        np.maximum(target, 0, out=target)

    for _ in _decode_pool.map(convert, range(0, rgb.shape[0], rows)):
        pass
    return linear


def _repair_sony_white(rgb, linear):
    """Suppress false magenta where *all three* camera channels hit white.

    Equal clipped sensor values multiplied by strong blue and red WB gains
    can drive green near zero in the camera matrix. There is no recoverable
    hue at this limit. Leave real colored lights and partial clipping alone.
    """
    for top in range(0, len(rgb), 128):
        part = slice(top, top+128)
        r, g, b = np.moveaxis(rgb[part], -1, 0)
        floor = np.minimum(np.minimum(r, b), g)
        mask = floor > 61000
        if not mask.any():
            continue
        target = linear[part]
        px = target[mask]
        # Blend over the shoulder to avoid a hard contour at sensor white.
        strength = np.clip((floor[mask].astype(np.float32)-61000)/4000, 0., 1.)
        rb = np.minimum(px[:, 0], px[:, 2])
        strength *= np.clip((.75*rb-px[:, 1])/.5, 0., 1.)
        strength *= np.clip((.55-px[:, 1])/.30, 0., 1.)
        target[mask] = px + strength[:, None]*(px.max(axis=1, keepdims=True)-px)


def _render_rawpy(path: Path, *, half_size: bool, retain_negative: bool = False) -> np.ndarray:
    """LibRaw with as-shot white balance in the fitted linear sRGB basis.

    Wide-gamut RAW delivery retains signed camera components separately from
    the nonnegative samples consumed by the fitted development pipeline.

    White point is ``user_sat=15360`` and black is 512, the levels the fitted
    base curve was built on. ``user_flip=0`` keeps the sensor raster, then
    the flip LibRaw reported before ``postprocess`` is applied. That call
    clears ``sizes.flip``. A missing camera matrix falls back to LibRaw's
    own sRGB and ``use_camera_wb`` for standard exports only.
    """
    import rawpy

    sat, black = _sony_linear_levels(path)
    with rawpy.imread(str(path)) as raw:
        # postprocess clears sizes.flip (a portrait Sony file goes from 5 to 0).
        flip = int(getattr(raw.sizes, "flip", 0) or 0)
        # An uncatalogued file can read orientation while LibRaw unpacks.
        check = _decode_pool.submit(_review_orientation, path) if half_size and flip in (0, 1) else None
        matrix = camera_to_srgb_matrix(getattr(raw, "rgb_xyz_matrix", None))
        gains = _as_shot_wb_gains(getattr(raw, "camera_whitebalance", None))
        common = dict(
            half_size=half_size,
            no_auto_bright=True,
            output_bps=16,
            gamma=(1, 1),
            user_flip=0,
            demosaic_algorithm=rawpy.DemosaicAlgorithm.LINEAR,
        )
        if sat is not None:
            common["user_sat"] = sat
        if black is not None:
            common["user_black"] = black
        if retain_negative and matrix is None:
            raise ValueError("Wide-gamut export requires a usable camera color matrix.")
        if matrix is None:
            rgb = raw.postprocess(use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB, **common)
            linear = np.ascontiguousarray(rgb.astype(np.float32) / 65535.0)
        else:
            # user_wb must be a list. rawpy rejects a tuple.
            rgb = raw.postprocess(
                use_camera_wb=False,
                user_wb=[1.0, 1.0, 1.0, 1.0],
                output_color=rawpy.ColorSpace.raw,
                **common,
            )
            if half_size and not retain_negative:
                linear = _review_color(rgb, gains, matrix)
            else:
                linear = np.ascontiguousarray(rgb.astype(np.float32) / 65535.0)
                linear = np.maximum(linear * gains.reshape(1, 1, 3), 0)
                linear = np.tensordot(linear, matrix, axes=([2], [1])).astype(np.float32)
                if not retain_negative:
                    linear = np.maximum(linear, 0)
            if sat is not None:
                _repair_sony_white(rgb, linear)
    oriented = apply_libraw_flip(linear, flip)
    if flip in (0, 1) and oriented is linear:
        if check is not None:
            orientation = check.result()
        else:
            try:
                tags = read_exif(path)
                orientation = _first_int(_pick(tags, "Orientation")) or 1
            except Exception:
                orientation = 1
        if orientation not in (0, 1):
            oriented = apply_exif_orientation_array(oriented, orientation)
    return oriented


def _resize_linear(linear: np.ndarray, long_side: int) -> np.ndarray:
    """Downsample in float. An 8-bit resize was quantizing the linear data."""
    height, width = linear.shape[:2]
    scale = long_side / max(height, width)
    if scale >= 1:
        return np.maximum(linear, 0)
    new_w = max(1, int(round(width * scale)))
    new_h = max(1, int(round(height * scale)))
    out = np.empty((new_h, new_w, linear.shape[2]), dtype=np.float32)

    def resize(channel):
        image = Image.fromarray(np.ascontiguousarray(linear[..., channel]), mode="F")
        resized = image.resize((new_w, new_h), Image.Resampling.BOX)
        return np.asarray(resized, dtype=np.float32)

    channels = range(linear.shape[2])
    # Limit concurrent scratch buffers on unusually large sensor rasters.
    mapper = _decode_pool.map if 1_000_000 <= height * width <= 16_000_000 else map
    for channel, plane in enumerate(mapper(resize, channels)):
        np.maximum(plane, 0, out=out[..., channel])
    return out
