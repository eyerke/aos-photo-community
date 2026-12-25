"""Lightroom XMP tone-curve round-trip on top of the engine sidecar writer.

RAW files are never opened for write. Curves travel as crs:ToneCurvePV2012
and the Red, Green, and Blue sequences.
"""

from __future__ import annotations

from pathlib import Path

from aos_engine.xmp import parse_tone_curves, read_lightroom_sidecar
from aos_photo.curves import CURVE_NAMES, curves_from_xmp_map, curves_to_xmp_points, is_identity, normalize_curves


def read_curves(path: Path | str) -> dict[str, list[list[int]]]:
    path = Path(path)
    if not path.is_file():
        return curves_from_xmp_map(None)
    text = path.read_text(encoding="utf-8", errors="replace")
    return curves_from_xmp_map(parse_tone_curves(text))


def attach_curves(sliders: dict, curves: dict | None) -> dict:
    """Copy slider values and add tone-curve sequences when they are not identity."""
    payload = dict(sliders)
    normalized = normalize_curves(curves)
    if is_identity(normalized):
        return payload
    payload.update(curves_to_xmp_points(normalized))
    return payload


def sidecar_payload(path: Path | str) -> dict | None:
    parsed = read_lightroom_sidecar(Path(path))
    if parsed is None:
        return None
    parsed["curves"] = read_curves(path)
    return parsed


def curves_equal(left: dict | None, right: dict | None) -> bool:
    a = normalize_curves(left)
    b = normalize_curves(right)
    return all(a[name] == b[name] for name in CURVE_NAMES)
