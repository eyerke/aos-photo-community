"""Private JPEG receipts. Neutral, AI, and Lightroom slider renders.

These files are client photos. The output directory is outside the git
repo and outside the preview artifact store. Nothing here is committed.

Each JPEG goes through render_export_jpeg: half-size linear demosaic,
apply_develop, sRGB JPEG, long side 1500, quality 90.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from aos_engine.exporting import RECEIPT_LONG_SIDE, RECEIPT_QUALITY, neutral_sliders, render_export_jpeg
from aos_engine.ground_truth import CATALOGS, _copy_catalog, _holdout, _read_catalog, _staged_index, testdata_root
from aos_engine.pipeline import srgb_icc
from aos_engine.service import Engine
from aos_engine.train import KEY_SLIDERS

PRIVATE_RAWS = Path(os.environ.get("AOS_PRIVATE_RAWS") or "tests/fixtures/raws-private")
RECEIPT_ROOT = Path(os.environ.get("AOS_RECEIPT_ROOT") or "/tmp/aos-photo-receipts")
WORK = Path(os.environ.get("AOS_RECEIPT_WORK", "/tmp/aos-receipt-work"))


def _round_dir() -> Path:
    explicit = os.environ.get("AOS_RECEIPT_ROUND")
    if explicit:
        dest = RECEIPT_ROOT / explicit
        dest.mkdir(parents=True, exist_ok=True)
        return dest
    RECEIPT_ROOT.mkdir(parents=True, exist_ok=True)
    numbers = []
    for child in RECEIPT_ROOT.iterdir():
        if child.is_dir() and child.name.startswith("round-") and child.name.split("-", 1)[1].isdigit():
            numbers.append(int(child.name.split("-", 1)[1]))
    dest = RECEIPT_ROOT / f"round-{(max(numbers) + 1) if numbers else 1}"
    dest.mkdir(parents=True)
    return dest


def _link_raws(files: list[Path], folder: Path) -> None:
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for src in files:
        dest = folder / src.name
        dest.symlink_to(src)


def holdout_frames(root: Path | None = None, per_shoot: int = 2) -> dict[str, list[dict]]:
    """Staged holdout frames that have catalog sliders. Skips the XMP walk."""
    root = root or testdata_root()
    staged = _staged_index(root)
    picked: dict[str, list[dict]] = {}
    for name, rel in CATALOGS:
        catalog = root / rel
        shoot_dir = {
            "sample_wedding": root / "sample_wedding/Raw",
            "sample_portrait": root / "sample_portrait/raw",
            "sample_shoot": root / "sample_shoot/raw",
        }[name]
        if not catalog.exists():
            picked[name] = []
            continue
        rows, _summary = _read_catalog(_copy_catalog(catalog), name, staged, {})
        chosen = []
        seen: set[str] = set()
        for row in rows:
            path = row.get("staged_path")
            if not path or not row.get("sliders") or not _holdout(row["split_key"]):
                continue
            staged_path = Path(path)
            try:
                staged_path.resolve().relative_to(shoot_dir.resolve())
            except ValueError:
                continue
            key = staged_path.name.lower()
            if key in seen:
                continue
            seen.add(key)
            chosen.append(row)
            if len(chosen) >= per_shoot:
                break
        picked[name] = chosen
    return picked


def _fmt(name: str, value: float) -> str:
    if name == "Temperature":
        return str(int(round(value)))
    if name == "Exposure2012":
        return f"{value:+.2f}"
    return str(int(round(value)))


def _slider_block(title: str, sliders: dict | None) -> list[str]:
    lines = [f"### {title}"]
    if not sliders:
        lines.append("None. This file has no slider row in the staged catalogs or XMP.")
        return lines
    for name in KEY_SLIDERS:
        if name not in sliders:
            continue
        lines.append(f"- {name}: {_fmt(name, float(sliders[name]))}")
    return lines


def _contact_sheet(folder: Path, rows: list[dict]) -> Path:
    """App render on the left, the same renderer with Lightroom sliders on the right."""
    cells: list[tuple[Path | None, str]] = []
    for row in rows:
        ai = row["files"].get("ai")
        lr = row["files"].get("lr")
        cells.append((Path(ai) if ai else None, f"{row['filename']}  app"))
        if lr and Path(lr).exists():
            cells.append((Path(lr), f"{row['filename']}  lightroom sliders"))
        else:
            cells.append((None, f"{row['filename']}  no catalog sliders"))
    dest = folder / "side-by-side.jpg"
    if not any(path and path.exists() for path, _label in cells):
        Image.new("RGB", (640, 120), (18, 18, 20)).save(dest, quality=90, icc_profile=srgb_icc())
        return dest
    thumb_w = 360
    label_h = 28
    thumbs = []
    for path, label in cells:
        if path and path.exists():
            image = Image.open(path).convert("RGB")
            scale = thumb_w / image.width
            thumb = image.resize((thumb_w, max(1, int(image.height * scale))), Image.Resampling.LANCZOS)
        else:
            thumb = Image.new("RGB", (thumb_w, int(thumb_w * 2 / 3)), (28, 28, 30))
        thumbs.append((thumb, label))
    height = max(thumb.height for thumb, _label in thumbs) + label_h
    columns = 2
    width = thumb_w * columns
    rows_n = (len(thumbs) + columns - 1) // columns
    sheet = Image.new("RGB", (width, height * rows_n), (11, 11, 12))
    draw = ImageDraw.Draw(sheet)
    for index, (thumb, label) in enumerate(thumbs):
        x = (index % columns) * thumb_w
        y = (index // columns) * height
        sheet.paste(thumb, (x, y + label_h))
        draw.text((x + 8, y + 6), label, fill=(242, 240, 236))
    sheet.save(dest, quality=90, optimize=True, icc_profile=srgb_icc())
    return dest


def _render_group(engine: Engine, folder: Path, name: str, lr_by_name: dict[str, dict], out_dir: Path) -> list[dict]:
    from .sony_white import render_values

    out_dir.mkdir(parents=True, exist_ok=True)
    job = engine.create_job("import", None)
    imported = engine.import_folder(str(folder), name, job["id"])
    engine.finish_job(job["id"], imported)
    shoot_id = imported["shoot_id"]
    job = engine.create_job("edit", shoot_id)
    engine.edit(shoot_id, "ey", None, job["id"])
    engine.finish_job(job["id"], {"shoot_id": shoot_id})
    written = []
    for frame in engine.list_frames(shoot_id):
        pred = engine.prediction(frame["id"]) or {}
        app_sliders = {row["name"]: row["value"] for row in pred.get("sliders") or []}
        as_shot = float(frame.get("as_shot_temp") or 5500)
        as_tint = float(frame.get("as_shot_tint") or 0)
        stem = Path(frame["filename"]).stem
        base = out_dir / f"{stem}_base.jpg"
        ai = out_dir / f"{stem}_ai.jpg"
        render_export_jpeg(Path(frame["path"]), base, neutral_sliders(as_shot, as_tint), as_shot_temp=as_shot, as_shot_tint=as_tint)
        render_export_jpeg(Path(frame["path"]), ai, render_values(frame["id"], pred.get("sliders"), app_sliders),
                           as_shot_temp=as_shot, as_shot_tint=as_tint)
        lr = lr_by_name.get(frame["filename"].lower())
        lr_path = None
        if lr:
            lr_path = out_dir / f"{stem}_lr.jpg"
            render_export_jpeg(Path(frame["path"]), lr_path, lr, as_shot_temp=as_shot, as_shot_tint=as_tint)
        files = {"base": str(base), "ai": str(ai)}
        if lr_path:
            files["lr"] = str(lr_path)
        written.append(
            {
                "filename": frame["filename"],
                "camera": frame.get("camera"),
                "model": pred.get("model_version"),
                "as_shot_temp": as_shot,
                "app_sliders": app_sliders,
                "lr_sliders": lr,
                "long_side": RECEIPT_LONG_SIDE,
                "quality": RECEIPT_QUALITY,
                "files": files,
            }
        )
    _contact_sheet(out_dir, written)
    return written


def _private_files() -> list[Path]:
    if not PRIVATE_RAWS.is_dir():
        return []
    return sorted(path for path in PRIVATE_RAWS.iterdir() if path.suffix.lower() == ".arw" and not path.name.startswith("."))


def build() -> dict:
    os.environ.setdefault("AOS_BRAIN_DIR", "/tmp/aos-personal-brain")
    dest = _round_dir()
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    engine = Engine(WORK / "data")
    groups = []
    private = _private_files()
    if private:
        folder = WORK / "src" / "raws-private"
        _link_raws(private, folder)
        groups.append(("raws-private", folder, {}))
    holdouts = holdout_frames() if testdata_root().exists() else {}
    for name, rows in holdouts.items():
        files = [Path(row["staged_path"]) for row in rows if row.get("staged_path")]
        if not files:
            groups.append((name, None, {}))
            continue
        folder = WORK / "src" / name
        _link_raws(files, folder)
        lr = {Path(row["filename"]).name.lower(): row["sliders"] for row in rows}
        groups.append((name, folder, lr))

    report_groups = []
    readme = [
        "# JPEG receipts",
        "",
        "Private client photos. This directory is not in git and not in the preview.",
        "",
        "Each JPEG is the app export pipeline: `render_linear` (half-size linear demosaic, float resize, camera WB) → `apply_develop` → `export_image`.",
        f"Long side {RECEIPT_LONG_SIDE}px. Quality {RECEIPT_QUALITY}. sRGB ICC profile.",
        "",
        "`apply_develop` runs the per-camera fitted base curve (baseline EV, then a monotonic LUT matched to the Sony JPEG), then white-point and black-point controls and Temperature/Tint gains relative to as-shot. There is no 3x3 color matrix. The curve replaces the gamma-2.2 encode. These files are not Lightroom exports.",
        "",
        "- `*_base.jpg` is a neutral decode (camera white balance, zero tone and color).",
        "- `*_ai.jpg` is the app's AI slider edit (the values the edit pass stores).",
        "- `*_lr.jpg` is the photographer's Lightroom catalog slider values through the same renderer. Omitted when this drop has no slider row for that file.",
        "- `side-by-side.jpg` places the app render on the left and the Lightroom-slider render on the right. It is a contact sheet, not a 1500px frame.",
        "",
    ]
    for name, folder, lr in groups:
        if folder is None:
            readme.append(f"## {name}")
            readme.append("No staged holdout frame with catalog sliders.")
            readme.append("")
            report_groups.append({"group": name, "frames": []})
            continue
        print(f"rendering {name}", flush=True)
        frames = _render_group(engine, folder, name, lr, dest / name)
        readme.append(f"## {name}")
        readme.append(f"{len(frames)} frame(s).")
        readme.append("")
        for frame in frames:
            readme.append(f"## {frame['filename']}")
            readme.append(f"Model: {frame['model']}. As-shot temperature: {int(round(frame['as_shot_temp']))}.")
            readme.extend(_slider_block("App sliders", frame["app_sliders"]))
            readme.extend(_slider_block("Lightroom sliders", frame["lr_sliders"]))
            readme.append("")
        report_groups.append(
            {
                "group": name,
                "frames": [
                    {
                        "filename": frame["filename"],
                        "model": frame["model"],
                        "app_sliders": frame["app_sliders"],
                        "lr_sliders": frame["lr_sliders"],
                        "files": {key: Path(value).name for key, value in frame["files"].items()},
                    }
                    for frame in frames
                ],
            }
        )
    (dest / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")
    summary = {"dir": str(dest), "groups": report_groups, "long_side": RECEIPT_LONG_SIDE, "quality": RECEIPT_QUALITY, "color": "sRGB"}
    (dest / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({"dir": str(dest), "groups": [row["group"] for row in report_groups]}), flush=True)
    return summary


def record_blink_patch(record: dict) -> None:
    """Append one blink-fix receipt. No catalog names, no pixels."""
    destination = os.environ.get("AOS_RECEIPT_ROOT")
    if not destination:
        return  # The local catalog audit is authoritative. File receipts are opt-in.
    root = Path(destination)
    root.mkdir(parents=True, exist_ok=True)
    path = root / "blink-patches.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str) + "\n")


if __name__ == "__main__":
    build()
