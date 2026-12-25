"""Rebuild delivered grades and exact Sony bursts from EXIF metadata.

No pixels. A delivered JPEG matches one ARW: nearest capture time within
one second, same camera model, and on a tie the Selected file wins over a
rejects-folder file. Burst ids use that same clock plus SequenceNumber.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

# A reject this far from a JPEG cannot be the delivered frame.
MATCH_WINDOW_S = 1.0
# A continuous sequence may span a slightly longer gap than a bare time join.
SEQUENCE_WINDOW_S = 2.0

# Smaller is better, and smaller than the 1-second clock step, so nearness
# wins and this only breaks an equal time.
ROLE_PENALTY = {"selected": 0.0, "raw": 0.001, "other": 0.002, "reject": 0.003}


def parse_capture_time(subsec: str | None, date: str | None = None) -> datetime | None:
    """Sony's SubSecDateTimeOriginal in this export is a full timestamp.

    A7 III rows carry a numeric offset. A7R II rows often have only
    DateTimeOriginal and no offset; those are treated as UTC so two such
    clocks still compare. A missing value stays missing.
    """
    text = (subsec or "").strip() or (date or "").strip()
    if not text:
        return None
    # 2026:09:04 11:59:09-05:00 -> 2026-09-04 11:59:09-05:00
    if len(text) >= 10 and text[4] == ":" and text[7] == ":":
        text = text[:4] + "-" + text[5:7] + "-" + text[8:]
    aware = len(text) > 19 and text[-6] in "+-" and text[-3] == ":"
    try:
        if aware:
            return datetime.strptime(text, "%Y-%m-%d %H:%M:%S%z")
        return datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def folder_role(path: str) -> str:
    """Selected is checked first. It lives under the rejects directory."""
    text = (path or "").replace("\\", "/").casefold()
    if "/selected/" in text or text.endswith("/selected"):
        return "selected"
    if "reject" in text:
        return "reject"
    if "/raw/" in text or text.endswith("/raw"):
        return "raw"
    return "other"


def _penalty(role: str) -> float:
    return ROLE_PENALTY.get(role, ROLE_PENALTY["other"])


def match_delivered(
    jpegs: Sequence[dict],
    arws: Sequence[dict],
    *,
    window_s: float = MATCH_WINDOW_S,
) -> list[tuple[int, int]]:
    """One JPEG, one ARW. Returns pairs of indexes.

    ``time`` is a datetime or None. ``model`` must be equal and non-empty.
    ``role`` is the ARW folder role used only as a tie break.
    """
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    if not jpegs or not arws:
        return []
    big = 1.0e6
    cost = np.full((len(jpegs), len(arws)), big, dtype=np.float64)
    for j_index, jpeg in enumerate(jpegs):
        j_time = jpeg.get("time")
        j_model = (jpeg.get("model") or "").strip()
        if j_time is None or not j_model:
            continue
        for a_index, arw in enumerate(arws):
            if (arw.get("model") or "").strip() != j_model:
                continue
            a_time = arw.get("time")
            if a_time is None:
                continue
            delta = abs((a_time - j_time).total_seconds())
            if delta > window_s:
                continue
            # Index epsilon keeps the choice stable when two files tie.
            cost[j_index, a_index] = delta + _penalty(str(arw.get("role") or "")) + a_index * 1.0e-9
    rows, cols = linear_sum_assignment(cost)
    pairs = []
    for row, col in zip(rows.tolist(), cols.tolist(), strict=True):
        if cost[row, col] >= big / 2:
            continue
        pairs.append((int(row), int(col)))
    return pairs


def file_grades(arws: Sequence[dict], delivered: set[int]) -> list[int]:
    """3 delivered, 2 selected, 0 reject. Grade 1 is applied after grouping."""
    grades = []
    for index, arw in enumerate(arws):
        if index in delivered or arw.get("role") == "raw":
            grades.append(3)
        elif arw.get("role") == "selected":
            grades.append(2)
        else:
            grades.append(0)
    return grades


def collapse_copies(rows: Sequence[dict]) -> list[dict]:
    """Drop a second file of the same exposure.

    Same shoot, model, stem, timestamp, and shutter count is a folder copy.
    The higher grade stays. Different times stay, even when the file number repeats.
    """
    best: dict[tuple, dict] = {}
    order: list[tuple] = []
    for row in rows:
        key = (
            row.get("shoot"),
            row.get("model"),
            row.get("stem"),
            row.get("time_key"),
            row.get("shutter"),
        )
        current = best.get(key)
        if current is None:
            best[key] = row
            order.append(key)
            continue
        if int(row.get("grade") or 0) > int(current.get("grade") or 0):
            best[key] = row
    return [best[key] for key in order]


def _sequence_step(prev: dict, curr: dict) -> bool:
    try:
        prev_n = int(prev.get("sequence") or 0)
        curr_n = int(curr.get("sequence") or 0)
        prev_mode = int(prev.get("release") or 0)
        curr_mode = int(curr.get("release") or 0)
    except (TypeError, ValueError):
        return False
    return prev_mode == 1 and curr_mode == 1 and curr_n == prev_n + 1 and curr_n > 0


def burst_ids(rows: Sequence[dict]) -> list[str]:
    """Group ids aligned with ``rows``.

    Inside one shoot and one camera, sort by capture time. Join the previous
    frame when the gap is at most 1s, or when the Sony sequence number steps
    by one and the gap is at most 2s. A frame with no time is its own burst.
    """
    labels = [""] * len(rows)
    buckets: dict[tuple, list[int]] = {}
    for index, row in enumerate(rows):
        buckets.setdefault((str(row.get("shoot") or ""), str(row.get("model") or "")), []).append(index)
    next_id = 1
    for indexes in buckets.values():
        ordered = sorted(
            indexes,
            key=lambda index: (
                rows[index].get("time") is None,
                rows[index].get("time") or datetime.min.replace(tzinfo=timezone.utc),
                str(rows[index].get("path") or ""),
            ),
        )
        start = 0
        while start < len(ordered):
            block = [ordered[start]]
            prev_i = ordered[start]
            cursor = start + 1
            while cursor < len(ordered):
                prev = rows[prev_i]
                curr = rows[ordered[cursor]]
                prev_t = prev.get("time")
                curr_t = curr.get("time")
                if prev_t is None or curr_t is None:
                    break
                delta = (curr_t - prev_t).total_seconds()
                joined = 0 <= delta <= MATCH_WINDOW_S or (
                    _sequence_step(prev, curr) and 0 <= delta <= SEQUENCE_WINDOW_S
                )
                if not joined:
                    break
                block.append(ordered[cursor])
                prev_i = ordered[cursor]
                cursor += 1
            group = f"b{next_id:05d}"
            next_id += 1
            for index in block:
                labels[index] = group
            start = cursor
    return labels


def mark_unpicked(grades: Sequence[int], groups: Sequence[str]) -> list[int]:
    """Grade 1: not a pick, inside a burst that has a delivered or selected frame.

    A burst of only rejects stays 0. Delivered (3) and selected (2) stay put.
    """
    if len(grades) != len(groups):
        raise ValueError("grades and groups must be the same length")
    picked = {group for grade, group in zip(grades, groups, strict=True) if int(grade) >= 2}
    out = []
    for grade, group in zip(grades, groups, strict=True):
        if int(grade) == 0 and group in picked:
            out.append(1)
        else:
            out.append(int(grade))
    return out


def focus_xy(text: str | None) -> tuple[float, float, float]:
    """FocusLocation is ``width height x y``. Returns x, y, and distance from center.

    Missing or unusable values are 0.5, 0.5, 0 so a centered focus is the default.
    """
    parts = (text or "").split()
    if len(parts) < 4:
        return 0.5, 0.5, 0.0
    try:
        width, height, x, y = (float(part) for part in parts[:4])
    except ValueError:
        return 0.5, 0.5, 0.0
    if width <= 0 or height <= 0:
        return 0.5, 0.5, 0.0
    fx = min(1.0, max(0.0, x / width))
    fy = min(1.0, max(0.0, y / height))
    return fx, fy, ((fx - 0.5) ** 2 + (fy - 0.5) ** 2) ** 0.5


# Columns a Mac preview pass must fill. EXIF and burst position are not in this list.
IMAGE_FEATURE_NAMES = (
    "mean_luma",
    "p5",
    "p50",
    "p95",
    "clip_hi",
    "clip_lo",
    "saturation",
    "preview_sharpness",
    "rg",
    "bg",
    "scene_contrast",
    "sharpness_score",
    "blur",
    "eyes_closed",
    "dinov2",
    "duplicate",
    "dino_nn",
)

def burst_position(rows: Sequence[dict], groups: Sequence[str]) -> None:
    """Write burst index, size, and seconds from the burst start onto each row."""
    if len(rows) != len(groups):
        raise ValueError("rows and groups must be the same length")
    members: dict[str, list[int]] = {}
    for index, group in enumerate(groups):
        members.setdefault(group, []).append(index)
    for indexes in members.values():
        ordered = sorted(
            indexes,
            key=lambda index: (
                rows[index].get("time") is None,
                rows[index].get("time") or datetime.min.replace(tzinfo=timezone.utc),
                str(rows[index].get("path") or ""),
            ),
        )
        start = rows[ordered[0]].get("time")
        size = len(ordered)
        for position, index in enumerate(ordered):
            moment = rows[index].get("time")
            rows[index]["burst_index"] = position
            rows[index]["burst_size"] = size
            if start is not None and moment is not None:
                rows[index]["burst_dt"] = (moment - start).total_seconds()
            else:
                rows[index]["burst_dt"] = 0.0


def exif_feature_matrix(rows: Sequence[dict]) -> "np.ndarray":
    """EXIF plus burst position. No sharpness, face, or DINOv2."""
    import math

    import numpy as np

    matrix = np.zeros((len(rows), len(EXIF_FEATURE_NAMES)), dtype=np.float64)
    for index, row in enumerate(rows):
        iso = float(row.get("iso") or 0)
        aperture = float(row.get("aperture") or 0)
        # shutter_s is seconds. `shutter` alone is the camera's frame counter.
        if row.get("shutter_s") not in (None, ""):
            shutter = float(row.get("shutter_s") or 0)
        else:
            shutter = float(row.get("shutter") or 0)
        focal = float(row.get("focal") or 0)
        ev = 0.0
        if aperture > 0 and shutter > 0 and iso > 0:
            ev = math.log2((aperture * aperture) / shutter) - math.log2(iso / 100.0)
        moment = row.get("time")
        hour = 0.0 if moment is None else (moment.hour + moment.minute / 60.0) / 24.0
        fx, fy, center = focus_xy(row.get("focus"))
        size = max(1, int(row.get("burst_size") or 1))
        position = int(row.get("burst_index") or 0)
        model = (row.get("model") or "").casefold()
        values = [
            math.log2(iso) / 12.0 if iso > 0 else 0.0,
            aperture / 16.0,
            math.log2(shutter) / 20.0 if shutter > 0 else 0.0,
            focal / 200.0,
            ev / 15.0,
            hour,
            fx,
            fy,
            center,
            float(row.get("focus_mode") or 0) / 4.0,
            1.0 if int(row.get("release") or 0) == 1 else 0.0,
            float(row.get("sequence") or 0) / 10.0,
            0.0 if size <= 1 else position / float(size - 1),
            math.log2(size) / 6.0,
            1.0 if position == 0 else 0.0,
            1.0 if position == size - 1 else 0.0,
            float(row.get("burst_dt") or 0) / 2.0,
            1.0 if "7m3" in model or "7 iii" in model else 0.0,
            1.0 if "7rm2" in model or "7r ii" in model else 0.0,
        ]
        matrix[index] = values
    return matrix


EXIF_FEATURE_NAMES = (
    "log_iso",
    "aperture_n",
    "log_shutter",
    "focal_n",
    "ev_n",
    "hour",
    "focus_x",
    "focus_y",
    "focus_center",
    "focus_mode_n",
    "release_continuous",
    "sequence_n",
    "burst_pos",
    "burst_size_n",
    "burst_first",
    "burst_last",
    "burst_dt",
    "camera_a7iii",
    "camera_a7rii",
)
