"""Read-only delivery checks on rendered previews. No originals are decoded."""
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from statistics import median

import numpy as np
from PIL import Image


@lru_cache(maxsize=8192)
def _measure(path: Path, modified_ns: int, size: int):
    # mtime and size invalidate the cache after an edit. Only numbers are retained.
    return _measure_image(path)


def _measure_image(source):
    with Image.open(source) as im:
        im.draft("RGB", (160, 160))
        im.thumbnail((320, 320))
        pixels = np.asarray(im.convert("RGB"), dtype=np.float32)
    y = pixels @ np.array([.2126, .7152, .0722], dtype=np.float32)
    return (round(float(np.mean(y >= 250)) * 100, 2),
            round(float(np.mean(y <= 5)) * 100, 2),
            round(float(np.median(y)), 1))


def proof_sheet(engine, shoot_id):
    rows = []
    bursts = defaultdict(list)
    paths = {r["frame_id"]: r["after_path"] for r in engine.db.query(
        "SELECT frame_id, after_path FROM predictions WHERE shoot_id=?", (shoot_id,))}
    for frame in engine.list_frames(shoot_id):
        fid = frame["id"]
        issues = []
        row = dict(id=fid, filename=frame["filename"], pick=frame.get("pick"),
                   issues=issues, blocked=None, rendered=False, highlights=None, shadows=None)
        rows.append(row)
        if not Path(frame["path"]).is_file():
            row["blocked"] = "Original offline"
        elif frame.get("preview_only"):
            row["blocked"] = "Preview only"
        elif fid not in paths:
            row["blocked"] = "Needs an edit"
        if frame.get("blink_patch"):
            issues.append("Review eye repair")
            if fid in paths:
                paths[fid] = (engine.review_prediction(fid) or {}).get("after_path")
                if not paths[fid] and not row["blocked"]:
                    row["blocked"] = "Repair unavailable"
        elif frame.get("eyes") in {"closed", "partial"}:
            issues.append("Check eyes")
        if frame.get("misfire"):
            issues.append("Possible misfire")
        try:
            if paths.get(fid):
                path = Path(paths[fid])
                stat = path.stat()
                hi, lo, mid = _measure(path, stat.st_mtime_ns, stat.st_size)
            elif row["blocked"]:
                continue
            else:
                data = engine.pending_review_bytes(shoot_id, fid)
                if not data:
                    issues.append("No edited preview")
                    continue
                hi, lo, mid = _measure_image(BytesIO(data))
        except (OSError, ValueError, Image.DecompressionBombError):
            issues.append("Preview unavailable")
            continue
        row.update(rendered=True, highlights=hi, shadows=lo, brightness=mid)
        if hi >= 2:
            issues.append(f"{hi:g}% near white")
        if lo >= 8:
            issues.append(f"{lo:g}% near black")
        if frame.get("group_id"):
            bursts[frame["group_id"]].append(row)
    for group in bursts.values():
        if len(group) < 3:
            continue
        center = median(r["brightness"] for r in group)
        spread = median(abs(r["brightness"] - center) for r in group)
        for row in group:
            diff = row["brightness"] - center
            if abs(diff) > max(30, 3 * spread):
                row["issues"].append("Brighter than burst" if diff > 0 else "Darker than burst")
    return {"frames": rows}
