"""Built-in starter preset (§6) and the on-disk preset registry.

The numbers are the spec's measured 2023 Sony hand-edit targets (§6.3, §5.2).
The residual head that sits on top of this base is a small ONNX model
(see model.py). It is not a fit on the photographer's 8,536 catalog frames — those
catalogs are not in this environment. See GAPS.md.
"""

from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path

# §5.2 Default Import preset, present on 100% of the measured frames.
BASE_PRESET: dict[str, float | str | bool] = {
    "Exposure2012": 0.40,
    "Contrast2012": 27,
    "Highlights2012": -5,
    "Shadows2012": 29,
    "Whites2012": 0,
    "Blacks2012": -8,
    "Texture": -10,
    "Clarity2012": -10,
    "Dehaze": 0,
    "Vibrance": 5,
    "Saturation": -5,
    "Sharpness": 17,
    "SharpenRadius": 1.0,
    "SharpenDetail": 25,
    "SharpenEdgeMasking": 0,
    "ColorNoiseReduction": 25,
    "GrainAmount": 10,
    "WhiteBalance": "As Shot",
    "AutoLateralCA": True,
    "LensProfileEnable": True,
    "ParametricShadows": -15,
    "ParametricHighlights": 10,
    "HueAdjustmentGreen": 0,
    "SaturationAdjustmentGreen": -5,
    "SaturationAdjustmentYellow": -4,
    "CameraProfile": "Adobe Standard",
    "Look": "Adobe Color",
}

# Sliders the spec marks as learned for EY (§5.2). Everything else stays at base.
LEARNED_SLIDERS = {
    "Exposure2012",
    "Contrast2012",
    "Shadows2012",
    "Highlights2012",
    "Blacks2012",
    "Temperature",
    "Tint",
    "CropAngle",
}

# §6.3 targets.json, EY 2023.
TARGETS = {
    "anchor_policy": "shoot_median_then_frame_offset",
    "sliders": {
        "Exposure2012": {
            "base": 0.40,
            "target_median": 0.85,
            "p10": 0.10,
            "p25": 0.40,
            "p75": 1.35,
            "p90": 1.85,
            "shoot_anchor_band": [0.55, 1.15],
            "frame_band_from_anchor": 0.60,
            "unit": "EV",
        },
        "Contrast2012": {
            "base": 27,
            "target_median": 52,
            "p10": 30,
            "p25": 39,
            "p75": 66,
            "p90": 81,
            "shoot_anchor_band": [42, 62],
            "frame_band_from_anchor": 15,
        },
        "Shadows2012": {
            "base": 29,
            "target_median": 39,
            "p10": 29,
            "p25": 29,
            "p75": 54,
            "p90": 71,
            "frame_band_from_anchor": 15,
        },
        "Highlights2012": {
            "base": -5,
            "target_median": -5,
            "p10": -31,
            "cap_compressed": -70,
            "frame_band_from_anchor": 20,
        },
        "Blacks2012": {
            "base": -8,
            "target_median": -8,
            "p10": -13,
            "frame_band_from_anchor": 8,
        },
        "Whites2012": {"base": 0, "learned": False, "frame_band_from_anchor": 10},
        "Texture": {"base": -10, "learned": False},
        "Clarity2012": {"base": -10, "learned": False},
        "Vibrance": {"base": 5, "learned": False},
        "Saturation": {"base": -5, "learned": False},
    },
    "white_balance": {
        "mode": "Custom",
        "per_body": {
            "ILCE-7M3": {
                "temp_median_K": 6052,
                "temp_p25_K": 5331,
                "temp_p75_K": 6942,
                "tint_median": 6,
                "tint_p25": 3,
                "tint_p75": 11,
            },
            "ILCE-7RM2": {
                "temp_median_K": 4891,
                "temp_p25_K": 4187,
                "temp_p75_K": 5357,
                "tint_median": 10,
                "tint_p25": 5,
                "tint_p75": 16,
            },
        },
        "intent": "neutralize-then-warm",
        "neutral_offset_mired": None,
        "neutral_offset_tint": None,
        "shoot_anchor_band_mired": 25,
        "frame_band_mired": 20,
        "frame_band_tint": 6,
    },
}

HABITS = {
    "straighten": {
        "rate": 0.17,
        "abs_median_deg": 1.14,
        "abs_p90_deg": 2.30,
        "sign_negative_share": 0.75,
        "apply_if_abs_deg_between": [0.5, 5.0],
        "min_confidence": 0.6,
    },
    "crop": {"rate": 0.42, "median_area_kept": 0.86, "aspect": "keep_original", "mode": "suggest"},
    "wb_custom_rate": 0.86,
    "bw_rate": 0.008,
    "paste_settings_rate": 0.58,
    "culling": {
        "rating_semantics": {"1": "keeper", "5": "hero/album", "unrated": "not delivered"},
        "uses_pick_flags": False,
        "uses_color_labels": False,
        "keepers_per_group": 2,
    },
}

# crs ranges the writer refuses to exceed (§10.3, summarized).
RANGES = {
    "Exposure2012": (-5.0, 5.0),
    "Contrast2012": (-100, 100),
    "Highlights2012": (-100, 100),
    "Shadows2012": (-100, 100),
    "Whites2012": (-100, 100),
    "Blacks2012": (-100, 100),
    "Texture": (-100, 100),
    "Clarity2012": (-100, 100),
    "Dehaze": (-100, 100),
    "Vibrance": (-100, 100),
    "Saturation": (-100, 100),
    "Temperature": (2000, 50000),
    "Tint": (-150, 150),
    "CropAngle": (-45.0, 45.0),
    "StraightenAngle": (-45.0, 45.0),
    "CropTop": (0.0, 1.0),
    "CropLeft": (0.0, 1.0),
    "CropBottom": (0.0, 1.0),
    "CropRight": (0.0, 1.0),
    "Orientation": (1, 8),
}

# HSL is eight hue bands, each with hue, saturation, and luminance, −100..100.
for _band in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"):
    for _kind in ("HueAdjustment", "SaturationAdjustment", "LuminanceAdjustment"):
        RANGES[f"{_kind}{_band}"] = (-100, 100)


def legal_band(name: str, lo: float, hi: float) -> tuple[float, float]:
    """Intersect a style band with the Lightroom range for that slider.

    A cool white-balance anchor can place the low end under 2000 K. The slider
    stops at the range the sidecar writer accepts.
    """
    bounds = RANGES.get(name)
    if bounds is None:
        return float(lo), float(hi)
    rlo, rhi = float(bounds[0]), float(bounds[1])
    limited_lo = max(float(lo), rlo)
    limited_hi = min(float(hi), rhi)
    if limited_lo <= limited_hi:
        return limited_lo, limited_hi
    edge = rlo if float(hi) < rlo else rhi
    return edge, edge


def builtin_ey() -> dict:
    return {
        "id": "ey",
        "name": "SP",
        "display_name": "Starter Profile",
        "version": "1.0.0",
        "parent": None,
        "author": "Studio—Y Photo",
        "grade": "Master",
        "process_version_pin": "15.4",
        "bodies": ["ILCE-7M3", "ILCE-7RM2"],
        "genres": ["wedding", "portrait"],
        "color_mode": "color",
        "status": "active",
        "signed": False,
        "synthetic_head": True,
        "training": {
            "frames": 8536,
            "shoots": 49,
            "date_range": ["2023-01-01", "2023-12-31"],
            "edit_types": ["hand"],
            "catalog_count": 11,
            "note": "Counts are the spec's measured set. This install does not contain those catalogs, so the ONNX head is a stand-in, not that fit.",
        },
        "validation": {
            "per_slider_mae": {
                "Exposure2012": 0.25,
                "Contrast2012": 10,
                "Shadows2012": 10,
                "Highlights2012": 6,
                "Blacks2012": 3,
            },
            "note": "These are the §14.3 LOSO targets, not a measurement of the stand-in head.",
        },
        "base_preset": BASE_PRESET,
        "targets": TARGETS,
        "habits": HABITS,
        "used_on_shoots": [],
        "created_at": "2026-10-22T21:00:00-05:00",
        # Sample gate copy from §6.5 / N-UPD-01. Not a retrained model.
        "update_notice": {
            "preset_id": "ey",
            "from_version": "1.0.0",
            "to_version": "1.1.0",
            "metric": "exposure error",
            "delta_pct": -8.0,
            "sample": True,
        },
    }


def natural_preset() -> dict:
    """Cold-start neutral preset (§5.4). Base only, As Shot WB."""
    base = deepcopy(BASE_PRESET)
    base["Exposure2012"] = 0.0
    base["Contrast2012"] = 0
    base["Highlights2012"] = 0
    base["Shadows2012"] = 0
    base["Whites2012"] = 0
    base["Blacks2012"] = 0
    base["Texture"] = 0
    base["Clarity2012"] = 0
    base["Vibrance"] = 0
    base["Saturation"] = 0
    return {
        "id": "natural",
        "name": "Natural",
        "display_name": "Natural",
        "version": "1.0.0",
        "parent": None,
        "author": "Studio—Y Photo",
        "grade": "Kickstart",
        "process_version_pin": "15.4",
        "bodies": ["ILCE-7M3", "ILCE-7RM2"],
        "genres": ["wedding", "portrait"],
        "color_mode": "color",
        "status": "active",
        "signed": False,
        "synthetic_head": True,
        "training": {"frames": 0, "shoots": 0},
        "validation": {"per_slider_mae": {}},
        "base_preset": base,
        "targets": deepcopy(TARGETS),
        "habits": deepcopy(HABITS),
        "used_on_shoots": [],
        "created_at": "2026-10-23T00:00:00-05:00",
        "update_notice": None,
    }


def _starter_shell(preset_id: str, name: str, base: dict, *, color_mode: str = "color", genres: list[str] | None = None) -> dict:
    """A named editorial starting look. No personal or client names."""
    return {
        "id": preset_id,
        "name": name,
        "display_name": name,
        "version": "1.0.0",
        "parent": None,
        "author": "Studio—Y Photo",
        "grade": "Kickstart",
        "process_version_pin": "15.4",
        "bodies": ["ILCE-7M3", "ILCE-7RM2"],
        "genres": genres or ["wedding", "portrait", "editorial"],
        "color_mode": color_mode,
        "status": "active",
        "signed": False,
        "synthetic_head": True,
        "training": {"frames": 0, "shoots": 0},
        "validation": {"per_slider_mae": {}},
        "base_preset": base,
        "targets": deepcopy(TARGETS),
        "habits": deepcopy(HABITS),
        "used_on_shoots": [],
        "created_at": "2026-12-22T00:00:00+00:00",
        "update_notice": None,
        "starter": True,
    }


def clean_editorial_preset() -> dict:
    """Open shadows, restrained contrast, clean color. Magazine daylight."""
    base = deepcopy(BASE_PRESET)
    base.update(
        {
            "Exposure2012": 0.25,
            "Contrast2012": 12,
            "Highlights2012": -18,
            "Shadows2012": 22,
            "Whites2012": 6,
            "Blacks2012": -4,
            "Texture": -4,
            "Clarity2012": 4,
            "Vibrance": 8,
            "Saturation": -2,
            "WhiteBalance": "As Shot",
        }
    )
    return _starter_shell("clean-editorial", "Clean Editorial", base)


def warm_film_preset() -> dict:
    """Soft contrast, warm bias, gentle fade. Print-film evening."""
    base = deepcopy(BASE_PRESET)
    base.update(
        {
            "Exposure2012": 0.15,
            "Contrast2012": 8,
            "Highlights2012": -12,
            "Shadows2012": 28,
            "Whites2012": -4,
            "Blacks2012": 8,
            "Texture": -8,
            "Clarity2012": -6,
            "Vibrance": 4,
            "Saturation": -8,
            "WhiteBalance": "Custom",
            "Temperature": 6200,
            "Tint": 8,
        }
    )
    return _starter_shell("warm-film", "Warm Film", base, genres=["wedding", "portrait", "film"])


def true_to_life_wedding_preset() -> dict:
    """Skin-faithful wedding grade. Modest lift, honest color."""
    base = deepcopy(BASE_PRESET)
    base.update(
        {
            "Exposure2012": 0.30,
            "Contrast2012": 16,
            "Highlights2012": -10,
            "Shadows2012": 18,
            "Whites2012": 2,
            "Blacks2012": -6,
            "Texture": -6,
            "Clarity2012": -4,
            "Vibrance": 6,
            "Saturation": -3,
            "WhiteBalance": "As Shot",
        }
    )
    return _starter_shell("true-to-life-wedding", "True-to-Life Wedding", base, genres=["wedding"])


def crisp_monochrome_preset() -> dict:
    """High-clarity black and white. Deep blacks, open highlights."""
    base = deepcopy(BASE_PRESET)
    base.update(
        {
            "Exposure2012": 0.10,
            "Contrast2012": 28,
            "Highlights2012": -8,
            "Shadows2012": 12,
            "Whites2012": 10,
            "Blacks2012": -16,
            "Texture": 8,
            "Clarity2012": 14,
            "Vibrance": 0,
            "Saturation": -100,
            "WhiteBalance": "As Shot",
            "ConvertToGrayscale": True,
        }
    )
    return _starter_shell("crisp-monochrome", "Crisp Monochrome", base, color_mode="bw", genres=["editorial", "portrait"])


def starter_presets() -> tuple[dict, ...]:
    return (
        clean_editorial_preset(),
        warm_film_preset(),
        true_to_life_wedding_preset(),
        crisp_monochrome_preset(),
    )


BUILTIN_IDS = {"ey", "natural", "clean-editorial", "warm-film", "true-to-life-wedding", "crisp-monochrome"}


class PresetRegistry:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._ensure_builtin()

    def _ensure_builtin(self) -> None:
        for preset in (builtin_ey(), natural_preset(), *starter_presets()):
            path = self._path(preset["id"], preset["version"])
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(preset, indent=2), encoding="utf-8")

    def _path(self, preset_id: str, version: str) -> Path:
        return self.root / preset_id / f"{version}.json"

    def list(self) -> list[dict]:
        found: list[dict] = []
        for path in sorted(self.root.glob("*/*.json")):
            found.append(json.loads(path.read_text(encoding="utf-8")))
        return found

    def get(self, preset_id: str, version: str | None = None) -> dict | None:
        versions = self.versions(preset_id)
        if not versions:
            return None
        if version is None:
            active = [item for item in versions if item.get("status") == "active"]
            return active[-1] if active else versions[-1]
        for item in versions:
            if item["version"] == version:
                return item
        return None

    def versions(self, preset_id: str) -> list[dict]:
        folder = self.root / preset_id
        if not folder.exists():
            return []
        items = []
        for path in sorted(folder.glob("*.json")):
            items.append(json.loads(path.read_text(encoding="utf-8")))
        return items

    def save(self, preset: dict) -> dict:
        path = self._path(preset["id"], preset["version"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(preset, indent=2), encoding="utf-8")
        return preset

    def duplicate(self, preset_id: str, new_id: str, new_name: str) -> dict:
        src = self.get(preset_id)
        if src is None:
            raise KeyError(preset_id)
        copy = deepcopy(src)
        copy["id"] = new_id
        copy["name"] = new_name
        copy["display_name"] = new_name
        copy["version"] = "1.0.0"
        copy["parent"] = f"{src['id']}@{src['version']}"
        copy["status"] = "active"
        copy["used_on_shoots"] = []
        copy["update_notice"] = None
        return self.save(copy)

    def save_custom(self, name: str, sliders: dict, source_id: str | None = None) -> dict:
        label = str(name or "").strip() or "Custom look"
        slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in label).strip("-") or "custom-look"
        preset_id = slug
        n = 2
        while preset_id in BUILTIN_IDS or (self.root / preset_id).exists():
            preset_id = f"{slug}-{n}"
            n += 1
        parent = self.get(source_id) if source_id else self.get("ey")
        base = deepcopy((parent or {}).get("base_preset") or BASE_PRESET)
        for key, value in (sliders or {}).items():
            if key in base or key in LEARNED_SLIDERS or key in BASE_PRESET:
                base[key] = value
        preset = _starter_shell(preset_id, label, base)
        preset["starter"] = False
        preset["custom"] = True
        preset["grade"] = "Custom"
        preset["parent"] = f"{(parent or {}).get('id', 'ey')}@{(parent or {}).get('version', '1.0.0')}"
        return self.save(preset)

    def delete(self, preset_id: str) -> dict:
        if preset_id in BUILTIN_IDS:
            raise ValueError("Built-in presets stay in the library.")
        folder = self.root / preset_id
        if not folder.exists():
            raise KeyError(preset_id)
        shutil.rmtree(folder)
        return {"id": preset_id, "deleted": True}

    def as_json(self, preset_id: str) -> dict:
        preset = self.get(preset_id)
        if preset is None:
            raise KeyError(preset_id)
        return preset

    def import_json(self, payload: dict) -> dict:
        preset = payload.get("preset") if isinstance(payload.get("preset"), dict) else payload
        if not isinstance(preset, dict) or not preset.get("base_preset"):
            raise ValueError("This preset file is damaged.")
        preset_id = str(preset.get("id") or "").strip()
        if not preset_id:
            raise ValueError("This preset file is damaged.")
        if preset_id in BUILTIN_IDS:
            preset_id = f"{preset_id}-import"
        preset = deepcopy(preset)
        preset["id"] = preset_id
        preset["custom"] = True
        preset["starter"] = False
        preset["status"] = "active"
        preset["signed"] = False
        preset.setdefault("version", "1.0.0")
        preset.setdefault("name", preset.get("display_name") or preset_id)
        preset.setdefault("display_name", preset["name"])
        preset.setdefault("targets", deepcopy(TARGETS))
        preset.setdefault("habits", deepcopy(HABITS))
        return self.save(preset)

    def export_dir(self, preset_id: str, dest: Path) -> Path:
        preset = self.get(preset_id)
        if preset is None:
            raise KeyError(preset_id)
        dest.mkdir(parents=True, exist_ok=True)
        folder = dest / f"{preset['id']}-{preset['version']}.eystyle"
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir()
        (folder / "manifest.json").write_text(
            json.dumps({k: preset[k] for k in preset if k not in {"base_preset", "targets", "habits"}}, indent=2),
            encoding="utf-8",
        )
        (folder / "base_preset.json").write_text(json.dumps(preset["base_preset"], indent=2), encoding="utf-8")
        (folder / "targets.json").write_text(json.dumps(preset["targets"], indent=2), encoding="utf-8")
        (folder / "habits.json").write_text(json.dumps(preset["habits"], indent=2), encoding="utf-8")
        (folder / "README.md").write_text(
            "Studio—Y Photo style preset. Contains no images and no client filenames (§6.1).\n",
            encoding="utf-8",
        )
        return folder
