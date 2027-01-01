"""Versioned, render-only calibration for indoor Sony ARWs.

The model's as-shot temperature is a feature estimate. It can run in the
opposite direction to the actual sensor gains under tungsten. Keep model
inputs and the Adobe recipe intact. Use the RAW's own neutral references
to correct the native preview and pixel exports of new starter edits.
"""

from pathlib import Path
from subprocess import TimeoutExpired

import cv2
import numpy as np

from . import raw_decode
from .ciraw import ciraw_available

KEY = "sony_white_v1"
_BODIES = {"ILCE-7RM2": 1.0, "ILCE-7M3": 0.60}


def supported(brain, preset):
    from .brains import shipped_brain_dir

    return (
        preset == "ey"
        and brain.version == "lgbm-personal-catalog-1.227.0"
        and getattr(brain, "dir", None) == shipped_brain_dir()
        and not ciraw_available()
    )


def _neutral(tags, kelvin):
    values = raw_decode._numbers(tags.get(f"SR2SubIFD:WB_RGBLevels{kelvin}K"))
    if len(values) != 3 or not all(0 < value <= 65535 for value in values):
        raise ValueError("Missing Sony reference")
    return np.array(values) / values[1]


def _measure(frame, path, temp, tint):
    import rawpy

    from .training_edits import local_file

    if not local_file(path):
        return None
    identity = raw_decode.file_identity(path)
    if frame.get("file_size") and identity[2] != frame["file_size"]:
        return None
    tags = raw_decode.read_exif(path)
    if tags.get("IFD0:Model") != frame["camera"] or tags.get("ExifTool:Error"):
        return None
    low, high = _neutral(tags, 3200), _neutral(tags, 4500)
    if not (1.2 < low[0] < high[0] < 2.6 and 1.4 < high[2] < low[2] < 3.2):
        return None
    # Read only the header. Match the basis and gains used by _render_rawpy.
    try:
        with rawpy.RawPy() as raw:
            raw.open_file(str(path))
            camera = raw_decode.camera_to_srgb_matrix(raw.rgb_xyz_matrix)
            recorded = raw_decode._as_shot_wb_gains(raw.camera_whitebalance)
    except rawpy.LibRawError:
        return None
    if camera is None or raw_decode.file_identity(path) != identity:
        return None
    r, g, g2, b = frame["wb_rggb"]
    if not (g > 0 and g == g2 and np.allclose(recorded, [r / g, 1, b / g], atol=0.002)):
        return None
    if not (1.4 < recorded[0] < 2.9 and 1.25 < recorded[2] < 3.2):
        return None
    # Under mixed light the existing render may already be close. Leave it
    # alone when blue is inside the camera's own indoor reference interval,
    # then fade in over a 10% departure to avoid a jump between frames.
    departure = max(1 - recorded[2] / high[2], recorded[2] / low[2] - 1)
    if departure <= 0:
        return None
    # Interpolate gain ratios in reciprocal temperature. Approximate the
    # tint axis symmetrically about green. This is a bounded preview fit.
    t = (1 / 3200 - 1 / temp) / (1 / 3200 - 1 / 4500)
    target = low * (high / low) ** t
    target[[0, 2]] *= np.exp(0.004 * tint)
    ratio = target / recorded
    if np.min(ratio) < 0.55 or np.max(ratio) > 1.95:
        return None
    return camera @ np.diag(ratio) @ np.linalg.inv(camera), min(1, departure / 0.10)


def freeze(frame, rows):
    """Attach only a bounded relative transform. No paths or full EXIF."""
    from .pipeline import _wb_gains

    body = frame.get("camera")
    path = Path(frame.get("path") or "")
    if (
        body not in _BODIES
        or path.suffix.lower() != ".arw"
        or frame.get("preview_only")
        or frame.get("blink_patch")
        or not frame.get("wb_rggb")
        or not rows
        or rows[0].get("finish_color")
        or rows[0].get("personal_finish")
    ):
        return
    white = {r["name"]: r for r in rows if r["name"] in ("Temperature", "Tint")}
    if len(white) != 2 or any(
        row.get("source") not in ("preset", "intensity")
        or row.get("locked")
        or row.get("override") is not None
        for row in white.values()
    ):
        return
    try:
        temp = float(white["Temperature"]["predicted"])
        tint = float(white["Tint"]["predicted"])
        as_shot = float(frame["as_shot_temp"])
        as_tint = float(frame["as_shot_tint"])
        if not (3200 < temp < 4150 and 0 <= tint <= 40 and 4900 <= as_shot <= 9000):
            return
        measurement = _measure(frame, path, temp, tint)
        if measurement is None:
            return
        native, confidence = measurement
        # Fade at the measured range edges. A full swap on the A7 III
        # overshoots toward yellow. Keep part of its original transform.
        weight = confidence * min(1, (temp - 3200) / 150, (4150 - temp) / 500)
        amount = weight * _BODIES[body]
        original = _wb_gains(as_shot, temp, as_tint, tint)
        delta = amount * (native / original[:, None] - np.eye(3))
        # Rebalancing warm channels through the starter curve also brightens
        # midtones. Bound the compensation to 0.15 EV and taper it out when
        # lifting a dark frame. Use the prediction, never the live exposure.
        exposure = next(
            (float(r["predicted"]) for r in rows if r["name"] == "Exposure2012"), 0
        )
        headroom = min(1, max(0, (1.75 - exposure) / 0.5))
        gain = 2 ** (-0.15 * weight * headroom)
        delta = (np.eye(3) + delta) * gain - np.eye(3)
        if np.max(np.abs(delta)) <= 0.65:
            rows[0][KEY] = {
                "frame": frame["id"],
                "body": body,
                "anchor": temp,
                "as_shot": as_shot,
                "delta": delta.round(8).tolist(),
            }
    except (
        OSError,
        RuntimeError,
        TimeoutExpired,
        KeyError,
        TypeError,
        ValueError,
        ArithmeticError,
        np.linalg.LinAlgError,
    ):
        # The normal render must remain available for cached or offline RAWs.
        return


def render_values(frame_id, rows, values=None):
    """Only pixel renderers see the stamp. Leave model and XMP inputs scalar."""
    if values is None:
        values = {row["name"]: row["value"] for row in rows}
    stamp = rows[0].get(KEY) if rows else None
    if (
        isinstance(stamp, dict)
        and stamp.get("frame") == frame_id
        and not any(row.get("source") == "xmp" for row in rows)
    ):
        return {**values, KEY: stamp}
    return values


def transform(pixels, values, body):
    """Precondition a strip before ordinary WB. Fade to identity at as-shot."""
    stamp = values.get(KEY)
    if (
        not isinstance(stamp, dict)
        or body not in _BODIES
        or stamp.get("body") != body
        or ciraw_available()
    ):
        return pixels
    try:
        neutral = float(stamp["as_shot"])
        anchor = float(stamp["anchor"])
        temp = float(values["Temperature"])
        delta = np.asarray(stamp["delta"], dtype=np.float32)
        # Temperature is rounded to hundredths when the look is at zero.
        if not (
            3200 < anchor < 4150
            and 4900 <= neutral <= 9000
            and 1000 <= temp < neutral - 0.01
            and delta.shape == (3, 3)
            and np.max(np.abs(delta)) <= 0.65
        ):
            return pixels
        weight = min(1.0, (neutral - temp) / (neutral - anchor))
        return cv2.transform(
            pixels, np.eye(3, dtype=np.float32) + np.float32(weight) * delta
        )
    except (KeyError, ValueError, OverflowError, TypeError):
        return pixels
