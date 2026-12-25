"""Compare the Lightroom-slider render with whatever preview pixels exist.

Previews.lrdata is not in this drop. lrcat-data is Lightroom's helper
database, not image tiles. The only JPEG in the raws is the camera's
embedded preview. That is not the photographer's Lightroom export. The numbers below
are still computed, and the report says so.

delta-E is mean CIE76. SSIM is the Wang formulation on luma with an 11px
Gaussian window.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from aos_engine.exporting import render_export_jpeg
from aos_engine.features import as_shot_temp_tint
from aos_engine.ground_truth import testdata_root
from aos_engine.pipeline import PROFILE_BASELINE_EV
from aos_engine.raw_decode import _first_int, _numbers, _pick, extract_preview, orient_image, read_exif, render_linear

REPORT_PATH = Path(os.environ.get("AOS_RENDER_REPORT", "/opt/cursor/artifacts/render-compare.json"))


def _srgb_to_linear(values: np.ndarray) -> np.ndarray:
    return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)


def _srgb_encode(linear: np.ndarray) -> np.ndarray:
    x = np.clip(linear.astype(np.float64), 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


def _lab(rgb: np.ndarray) -> np.ndarray:
    linear = _srgb_to_linear(np.clip(rgb, 0, 1))
    matrix = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ],
        dtype=np.float64,
    )
    xyz = linear @ matrix.T
    white = np.array([0.95047, 1.0, 1.08883], dtype=np.float64)
    scaled = xyz / white
    delta = 6.0 / 29.0

    def f(channel: np.ndarray) -> np.ndarray:
        return np.where(channel > delta**3, np.cbrt(channel), channel / (3 * delta**2) + 4.0 / 29.0)

    mapped = f(scaled)
    lightness = 116.0 * mapped[..., 1] - 16.0
    a = 500.0 * (mapped[..., 0] - mapped[..., 1])
    b = 200.0 * (mapped[..., 1] - mapped[..., 2])
    return np.stack([lightness, a, b], axis=-1)


def delta_e76(left: np.ndarray, right: np.ndarray) -> float:
    """Mean CIE76. Both arrays are sRGB float 0..1, same shape."""
    distance = np.linalg.norm(_lab(left) - _lab(right), axis=-1)
    return float(distance.mean())


def _gaussian(size: int = 11, sigma: float = 1.5) -> np.ndarray:
    axis = np.arange(size) - size // 2
    kernel = np.exp(-(axis**2) / (2 * sigma**2))
    return (kernel / kernel.sum()).astype(np.float64)


def _separable(image: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    pad = len(kernel) // 2
    horizontal = np.pad(image, ((0, 0), (pad, pad)), mode="reflect")
    horizontal = np.apply_along_axis(lambda row: np.convolve(row, kernel, mode="valid"), 1, horizontal)
    vertical = np.pad(horizontal, ((pad, pad), (0, 0)), mode="reflect")
    return np.apply_along_axis(lambda col: np.convolve(col, kernel, mode="valid"), 0, vertical)


def ssim_luma(left: np.ndarray, right: np.ndarray) -> float:
    """SSIM on Rec.709 luma. Arrays are sRGB float 0..1."""
    kernel = _gaussian()
    first = 0.2126 * left[..., 0] + 0.7152 * left[..., 1] + 0.0722 * left[..., 2]
    second = 0.2126 * right[..., 0] + 0.7152 * right[..., 1] + 0.0722 * right[..., 2]
    c1 = (0.01) ** 2
    c2 = (0.03) ** 2
    mu_a = _separable(first, kernel)
    mu_b = _separable(second, kernel)
    var_a = _separable(first * first, kernel) - mu_a**2
    var_b = _separable(second * second, kernel) - mu_b**2
    cov = _separable(first * second, kernel) - mu_a * mu_b
    numerator = (2 * mu_a * mu_b + c1) * (2 * cov + c2)
    denominator = (mu_a**2 + mu_b**2 + c1) * (var_a + var_b + c2)
    return float((numerator / denominator).mean())


def _load_rgb(path: Path, size: tuple[int, int]) -> np.ndarray:
    image = Image.open(path).convert("RGB").resize(size, Image.Resampling.BOX)
    return np.asarray(image, dtype=np.float64) / 255.0


def align_reference(image: Image.Image, orientation: int, target_size: tuple[int, int]) -> tuple[np.ndarray, dict]:
    """Orient the camera JPEG the way the raw render is oriented, then match aspect.

    Sony's embedded preview is the sensor raster. rawpy's postprocess rotates
    to the EXIF orientation, so a portrait frame is tall. Stretching the
    unrotated landscape JPEG onto that portrait render was the round-4
    comparison. Center-crop only when the aspects still disagree by more than 2%.
    """
    oriented = orient_image(image.convert("RGB"), orientation)
    before = oriented.size
    tw, th = target_size
    target_aspect = tw / max(th, 1)
    width, height = oriented.size
    source_aspect = width / max(height, 1)
    cropped = False
    if abs(source_aspect - target_aspect) / max(target_aspect, 1e-6) > 0.02:
        cropped = True
        if source_aspect > target_aspect:
            new_w = max(1, int(round(height * target_aspect)))
            left = max(0, (width - new_w) // 2)
            oriented = oriented.crop((left, 0, left + new_w, height))
        else:
            new_h = max(1, int(round(width / target_aspect)))
            top = max(0, (height - new_h) // 2)
            oriented = oriented.crop((0, top, width, top + new_h))
    resized = oriented.resize((tw, th), Image.Resampling.BOX)
    array = np.asarray(resized, dtype=np.float64) / 255.0
    return array, {
        "orientation": int(orientation or 1),
        "reference_size_before_align": [before[0], before[1]],
        "aspect_cropped": cropped,
    }


def _spread(rgb: np.ndarray) -> float:
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    return float(np.percentile(luma, 95) - np.percentile(luma, 5))


def preview_inventory(root: Path) -> dict:
    lrdata = [str(path) for path in root.rglob("*") if path.name.endswith(".lrdata") or path.suffix == ".lrdata"]
    lrcat_data = [str(path) for path in root.rglob("*.lrcat-data")]
    jpegs = [
        path
        for path in root.rglob("*")
        if path.suffix.lower() in {".jpg", ".jpeg"} and not path.name.startswith("._") and path.is_file()
    ]
    return {
        "previews_lrdata": lrdata,
        "lrcat_data": lrcat_data,
        "jpeg_files": len(jpegs),
        "lightroom_preview_pixels": bool(lrdata) or bool(jpegs),
    }


def _holdout_rows(root: Path) -> list[dict]:
    """Import locally to avoid a cycle if receipts imports this module later."""
    from aos_engine.receipts import holdout_frames

    rows = []
    for name, frames in holdout_frames(root).items():
        for frame in frames:
            frame = dict(frame)
            frame["shoot"] = name
            rows.append(frame)
    return rows


def compare(root: Path | None = None) -> dict:
    root = root or testdata_root()
    inventory = preview_inventory(root) if root.exists() else {"error": "testdata missing"}
    frames = []
    if root.exists():
        work = Path(tempfile.mkdtemp(prefix="aos-render-check-"))
        for row in _holdout_rows(root):
            raw = Path(row["staged_path"])
            embedded = work / f"{raw.stem}-embedded.jpg"
            rendered = work / f"{raw.stem}-lr.jpg"
            extracted = extract_preview(raw, embedded)
            tags = {}
            try:
                tags = read_exif(raw)
            except Exception:
                tags = {}
            wb = _numbers(_pick(tags, "WB_RGGBLevels")) if tags else []
            as_shot, as_tint = as_shot_temp_tint(wb[:4]) if len(wb) >= 4 else (5500.0, 0.0)
            render_export_jpeg(raw, rendered, row["sliders"], as_shot_temp=as_shot, as_shot_tint=as_tint)
            developed = _load_rgb(rendered, Image.open(rendered).size)
            record = {
                "shoot": row.get("shoot"),
                "filename": raw.name,
                "as_shot_temp": round(as_shot, 1),
                "lr_render_luma_spread": round(_spread(developed), 4),
                "lr_render_mean_luma": round(float(developed.mean()), 4),
            }
            linear = render_linear(raw, long_side=720)
            flat = _srgb_encode(np.clip(linear * np.float32(2.0**PROFILE_BASELINE_EV), 0, 1))
            record["gamma_only_luma_spread"] = round(_spread(flat), 4)
            record["curve_spread_over_gamma"] = round(
                record["lr_render_luma_spread"] / max(record["gamma_only_luma_spread"], 1e-4),
                4,
            )
            if extracted and embedded.exists():
                orientation = _first_int(_pick(tags, "Orientation")) or 1
                with Image.open(embedded) as embedded_image:
                    reference, alignment = align_reference(
                        embedded_image,
                        orientation,
                        (developed.shape[1], developed.shape[0]),
                    )
                record["reference"] = "camera-embedded-jpeg"
                record["reference_is_lightroom_export"] = False
                record["alignment"] = alignment
                record["render_size"] = [int(developed.shape[1]), int(developed.shape[0])]
                ref_luma = 0.2126 * reference[..., 0] + 0.7152 * reference[..., 1] + 0.0722 * reference[..., 2]
                dev_luma = 0.2126 * developed[..., 0] + 0.7152 * developed[..., 1] + 0.0722 * developed[..., 2]
                record["reference_mean_luma"] = round(float(ref_luma.mean()), 4)
                record["lr_render_display_luma"] = round(float(dev_luma.mean()), 4)
                record["delta_e76"] = round(delta_e76(developed, reference), 4)
                record["ssim"] = round(ssim_luma(developed, reference), 4)
            else:
                record["reference"] = None
                record["reference_is_lightroom_export"] = False
                record["delta_e76"] = None
                record["ssim"] = None
            frames.append(record)
            print(
                f"{raw.name} deltaE={record['delta_e76']} ssim={record['ssim']} spread={record['lr_render_luma_spread']}",
                flush=True,
            )
    report = {
        "note": (
            "No Lightroom preview pixels were found (no Previews.lrdata, no exported JPEG). "
            "delta-E and SSIM compare the app's LR-slider render with the camera embedded JPEG. "
            "That JPEG is the camera picture, not the photographer's Lightroom edit. "
            "The embedded JPEG is the unrotated sensor raster and has no orientation tag and no ICC profile. "
            "Round 4 stretched that landscape JPEG onto the oriented raw render, which made portrait frames look far worse than they are. "
            "This report rotates the JPEG with the raw's EXIF orientation before scoring, and center-crops only when the aspects still disagree by more than 2%. "
            "Untagged JPEG bytes are read as sRGB, which is what the render is tagged. "
            "curve_spread_over_gamma is the LR render's luma spread divided by a flat sRGB encode of the same linear file. "
            "The render's tone stage is the per-camera fitted base curve (baseline EV, then the LUT), not gamma 2.2."
        ),
        "inventory": inventory,
        "profile_baseline_ev": PROFILE_BASELINE_EV,
        "profile_baseline_note": "Approximation, not a measured Adobe BaselineExposure or Adobe Color curve.",
        "frames": frames,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    report = compare()
    print(json.dumps({"frames": len(report["frames"]), "inventory": report["inventory"], "report": str(REPORT_PATH)}, indent=2))


if __name__ == "__main__":
    main()
