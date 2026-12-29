"""One allowlist for global controls in Lightroom masters and returned sidecars."""
from dataclasses import dataclass
from pathlib import Path
import math

from . import xmp
from .develop_text import parse_develop_text
from .personal_develop import STATIC, TARGETS
from .presets import RANGES

CROP = tuple("Crop"+edge for edge in ("Top", "Right", "Left", "Bottom"))
FIELDS = frozenset((*TARGETS, *STATIC, *CROP, "HasCrop", "WhiteBalance", "CustomTemperature",
                    "CustomTint", "HasSettings", "ConvertToGrayscale", "PresetType"))
MAX_SIZE = 8 * 1024 * 1024


@dataclass(frozen=True)
class Edit:
    values: dict
    finish: dict
    local_adjustments: bool


def _normalize(props, structures, text=None):
    if ("PresetType" in props or "PresetType" in structures or
            str(props.get("HasSettings", True)).lower() in ("false", "0") or
            str(props.get("ConvertToGrayscale", False)).lower() not in ("false", "0") or
            structures.intersection(FIELDS)):
        raise ValueError("Expected a finished color edit")
    wb = str(props.get("WhiteBalance", "")).casefold()
    if wb == "as shot":
        props.pop("Temperature", None)
        props.pop("Tint", None)
    elif wb == "custom":
        for name in ("Temperature", "Tint"):
            if "Custom"+name in props:
                props.setdefault(name, props["Custom"+name])
    values = {}
    for name in (*TARGETS, *STATIC, *CROP):
        if name not in props:
            continue
        if isinstance(props[name], bool):
            raise ValueError("Expected a number")
        v = float(props[name])
        bounds = (-100, 100) if name.startswith(("Parametric", "SaturationAdjustment")) else (0, 100)
        if name == "CropAngle":
            bounds = (-45, 45)
        elif name == "Sharpness":
            bounds = (0, 150)
        elif name in CROP:
            bounds = (0, 1)
        lo, hi = RANGES.get(name, bounds)
        if not math.isfinite(v) or not lo <= v <= hi:
            raise ValueError("Invalid develop setting")
        values[name] = v
    if not ({"Exposure2012", "Temperature"} & values.keys()) or not any(
            values.get(k) for k in TARGETS if k != "Sharpness"):
        raise ValueError("Insufficient edit evidence")
    if "HasCrop" in props:
        values["HasCrop"] = str(str(props["HasCrop"]).lower() in ("true", "1"))
    if text is not None:
        finish = xmp.personal_finish(text, {**values, "CameraProfile": props.get("CameraProfile")})
    else:
        from .catalog_review import _curve_points
        finish = {k: values[k] for k in STATIC if k in values}
        for key in xmp.TONE_CURVES:
            if key in props:
                flat = _curve_points(props[key].strip().removesuffix(",").split(","))
                finish.setdefault("curves", {})[key] = xmp._curve_points(zip(flat[::2], flat[1::2]))
    local = any(any(s in key.lower() for s in ("mask", "correction", "retouch", "paint"))
                for key in structures)
    return Edit(values, finish, local)


def from_catalog(text):
    tables = set()
    props = parse_develop_text(text, populated_tables=tables, capture_tables=frozenset(xmp.TONE_CURVES),
                               check_fields=FIELDS)
    return _normalize(props, tables)


def from_xmp(text, *, prediction_id=None):
    if len(text) > MAX_SIZE or "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("Unsupported sidecar")
    structures = set()
    fields = xmp._properties(text, structures=structures)
    if fields.get(("aos", "PredictionId")) != prediction_id:
        raise ValueError("Studio Y predictions need matching approval.")
    props = {k: v for (ns, k), v in fields.items() if ns == "crs"}
    return _normalize(props, structures, text)


def local_file(path: Path):
    return not path.is_symlink() and path.is_file() and not getattr(path.stat(), "st_flags", 0) & 0x40000000


def read_sidecar(path: Path, *, prediction_id=None):
    if not local_file(path) or path.stat().st_size > MAX_SIZE:
        raise ValueError("Expected a local sidecar")
    alternate = path.with_suffix(".XMP" if path.suffix == ".xmp" else ".xmp")
    if alternate.exists() and not alternate.samefile(path):
        raise ValueError("Multiple matching sidecars")
    with path.open("rb") as f:
        data = f.read(MAX_SIZE+1)
    if len(data) > MAX_SIZE:
        raise ValueError("Oversized sidecar")
    return from_xmp(data.decode("utf-8-sig"), prediction_id=prediction_id), data
