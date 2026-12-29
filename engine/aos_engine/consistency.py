"""Consistency metrics. §9.4, plus the decided D-01 score.

D-01 is 0 to 100: 100 minus the normalized mean absolute deviation of the
key tone and color sliders inside each lighting cluster (scene group).
The six §9.4 metrics are still returned on their own.
"""

from __future__ import annotations

import math

from aos_engine.train import KEY_SLIDERS, SLIDER_SPANS

# Decided formula. Not a placeholder.
D01_FORMULA = "100 - mean(MAD / slider_span) within each lighting cluster"


def _sd(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(var)


def measure(frames: list[dict], predictions: dict[str, dict], preset: dict) -> dict:
    """`predictions` maps frame id -> prediction record with sliders list."""
    exposure, contrast, temp, tint = [], [], [], []
    inside = 0
    total = 0
    outliers: list[str] = []
    for frame in frames:
        pred = predictions.get(frame["id"])
        if not pred:
            continue
        rows = {row["name"]: row for row in pred.get("sliders", [])}
        if "Exposure2012" in rows:
            exposure.append(float(rows["Exposure2012"]["value"]))
        if "Contrast2012" in rows:
            contrast.append(float(rows["Contrast2012"]["value"]))
        if "Temperature" in rows:
            temp.append(float(rows["Temperature"]["value"]))
        if "Tint" in rows:
            tint.append(float(rows["Tint"]["value"]))
        frame_out = False
        for row in pred.get("sliders", []):
            total += 1
            value = float(row["value"])
            if float(row["band_lo"]) <= value <= float(row["band_hi"]):
                inside += 1
            else:
                frame_out = True
        if frame_out:
            outliers.append(frame["id"])
    compliance = (100.0 * inside / total) if total else 0.0
    target_exp = float(preset.get("targets", {}).get("sliders", {}).get("Exposure2012", {}).get("target_median", 0.85))
    exp_median = (sum(exposure) / len(exposure)) if exposure else target_exp
    drift = abs(exp_median - target_exp)
    score, clusters = d01_score(frames, predictions)
    # Skin and neutral charts need faces / gray patches. Without a face
    # detector we report the empty states from §5.1 S7 rather than a fake spread.
    return {
        "neutral_spread": None,
        "neutral_note": "No neutral areas found.",
        "skin_chroma_spread": None,
        "skin_note": "No faces in this scene.",
        "brightness_spread": round(_sd(exposure), 2),
        "slider_spread": {
            "Exposure2012": round(_sd(exposure), 2),
            "Contrast2012": round(_sd(contrast), 2),
            "Temperature": round(_sd(temp), 1),
            "Tint": round(_sd(tint), 2),
        },
        "band_compliance_pct": round(compliance, 1),
        "cross_shoot_drift": round(drift, 2),
        "outliers": outliers,
        "consistency_score": score,
        "d01": {
            "status": "defined",
            "formula": D01_FORMULA,
            "note": "0 to 100. 100 means the key tone and color sliders match inside a lighting cluster. Clusters are the scene groups.",
            "clusters": clusters,
        },
        "groups": lighting_groups(frames, predictions),
    }


def _slider_value(pred: dict | None, name: str) -> float | None:
    if not pred:
        return None
    for row in pred.get("sliders") or []:
        if row.get("name") == name:
            try:
                return float(row["value"])
            except (TypeError, ValueError, KeyError):
                return None
    return None


def lighting_groups(frames: list[dict], predictions: dict[str, dict]) -> list[dict]:
    """Scene clusters, or burst groups when a scene id is missing."""
    buckets: dict[str, list[dict]] = {}
    for frame in frames:
        key = str(frame.get("group_id") or frame.get("scene_id") or "ungrouped")
        buckets.setdefault(key, []).append(frame)
    groups = []
    for key, members in buckets.items():
        exposures, temps, tints = [], [], []
        thumbs = []
        for frame in members:
            pred = predictions.get(frame["id"])
            exposure = _slider_value(pred, "Exposure2012")
            temp = _slider_value(pred, "Temperature")
            tint = _slider_value(pred, "Tint")
            if exposure is not None:
                exposures.append(exposure)
            if temp is not None:
                temps.append(temp)
            if tint is not None:
                tints.append(tint)
            thumbs.append(
                {
                    "id": frame["id"],
                    "filename": frame.get("filename"),
                    "exposure": exposure,
                    "temperature": temp,
                    "tint": tint,
                    "width": frame.get("width"),
                    "height": frame.get("height"),
                }
            )
        groups.append(
            {
                "id": key,
                "kind": "burst" if members[0].get("group_id") else "scene",
                "frames": thumbs,
                "count": len(members),
                "exposure_spread": round(_sd(exposures), 3),
                "temperature_spread": round(_sd(temps), 1),
                "tint_spread": round(_sd(tints), 2),
                "exposure_median": round(sorted(exposures)[len(exposures) // 2], 3) if exposures else None,
                "temperature_median": round(sorted(temps)[len(temps) // 2], 1) if temps else None,
                "tint_median": round(sorted(tints)[len(tints) // 2], 2) if tints else None,
            }
        )
    return groups


def _mad(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        median = ordered[mid]
    else:
        median = (ordered[mid - 1] + ordered[mid]) / 2
    return sum(abs(value - median) for value in values) / len(values)


def d01_score(frames: list[dict], predictions: dict[str, dict]) -> tuple[int | None, list[dict]]:
    """100 minus the normalized MAD of the key sliders, averaged across lighting clusters."""
    clusters: dict[str, list[dict]] = {}
    for frame in frames:
        pred = predictions.get(frame["id"])
        if not pred:
            continue
        key = frame.get("scene_id") or "ungrouped"
        clusters.setdefault(key, []).append(pred)
    if not clusters:
        return None, []
    weighted = 0.0
    weight = 0
    details = []
    for key, preds in clusters.items():
        norms = []
        for name in KEY_SLIDERS:
            values = []
            for pred in preds:
                rows = {row["name"]: row for row in pred.get("sliders", [])}
                if name in rows:
                    values.append(float(rows[name]["value"]))
            if values:
                norms.append(_mad(values) / SLIDER_SPANS[name])
        if not norms:
            continue
        mean_norm = sum(norms) / len(norms)
        score = max(0.0, min(100.0, 100.0 - 100.0 * mean_norm))
        details.append({"cluster": key, "frames": len(preds), "score": round(score, 2)})
        weighted += score * len(preds)
        weight += len(preds)
    if not weight:
        return None, details
    return int(round(weighted / weight)), details
