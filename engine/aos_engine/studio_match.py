"""Ephemeral reference matching. No network, training, or changes to the reference."""

import base64
import math
from io import BytesIO

import numpy as np
from PIL import Image

from . import look_library


def read(body, library):
    amount = body.get("strength", 75)
    if type(amount) != int or not 1 <= amount <= 100:
        raise ValueError("Choose a strength from 1 to 100.")
    if body.get("referenceId"):
        data = library.image(body["referenceId"])
    else:
        text = body.get("image")
        if not isinstance(text, str) or len(text) > 6_000_000:
            raise ValueError("Choose a smaller photo.")
        data = base64.b64decode(text, validate=True)
    try:
        clean, _ = look_library.preview_image(data)
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise ValueError("Choose a clear JPEG, PNG or WebP photograph.") from None
    with Image.open(BytesIO(clean)) as file:
        return signature(file), amount / 100


def signature(photo):
    # Use the distribution of luminance rather than matching pixels across
    # different compositions. Estimate white balance on low-chroma midtones.
    image = photo.convert("RGB")
    image.thumbnail((260, 260))
    x = np.asarray(image, dtype=float).reshape(-1, 3) / 255
    y = x @ np.array([0.2126, 0.7152, 0.0722])
    c = np.ptp(x, axis=1)
    mask = (c < 0.18) & (y > 0.18) & (y < 0.86)
    valid = np.sum(mask) > max(100, len(y) * 0.035)
    r, g, b = np.median(x[mask], axis=0) if valid else [0, 0, 0]
    low, mid, high = np.quantile(y, [0.1, 0.5, 0.9])
    return {
        "mid": float(mid),
        "lo": float(low),
        "hi": float(high),
        "chroma": float(np.quantile(c, 0.65)),
        "warm": float(r - b),
        "tint": float((r + b) * 0.5 - g),
        "neutral": bool(valid),
        "mono": float(np.mean(c)) < 0.017,
    }


def estimate(source, reference, strength, *, light_only=False):
    a, b = source, reference
    if not light_only and a["mono"] != b["mono"]:
        raise ValueError("Choose two color photos or two black and white photos.")
    difference = b["mid"] - a["mid"]
    weak = abs(difference) > 0.42 or b["hi"] - b["lo"] < 0.14 or a["hi"] - a["lo"] < 0.1
    mix = strength * (0.45 if weak else 1)

    def amount(value, cap):
        return round(max(-cap, min(cap, value)) * mix)

    lift = math.log2((b["mid"] + 0.09) / (a["mid"] + 0.09)) * 0.74
    if a["hi"] > 0.93:
        lift = min(lift, 0.16)
    result = {
        "Exposure2012": round(max(-0.55, min(0.55, lift)) * mix, 2),
        "Contrast2012": amount(((b["hi"] - b["lo"]) - (a["hi"] - a["lo"])) * 55, 16),
        "Shadows2012": amount((b["lo"] - a["lo"] - 0.35 * difference) * 110, 24),
        "Highlights2012": amount((b["hi"] - a["hi"] - 0.48 * difference) * 95, 24),
    }
    if not light_only and not a["mono"]:
        result["Vibrance"] = amount((b["chroma"] - a["chroma"]) * 85, 16)
        if a["neutral"] and b["neutral"]:
            result["Temperature"] = amount((b["warm"] - a["warm"]) * 4200, 500)
            result["Tint"] = amount((b["tint"] - a["tint"]) * 100, 7)
    return {k: v for k, v in result.items() if v}, weak
