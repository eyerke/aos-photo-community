"""Culling: time grouping, sharpness, exposure gates, ratings.

Eye state comes from the main face. The detector is macOS Vision when it
imports, then MediaPipe FaceLandmarker when the task file is present, then
OpenCV YuNet, then the OpenCV cascade. ``closed`` is stored as closed so ranking,
training, and the Blink chip keep working. It is a review reason and a Yellow
label, never a hard reject on its own. ``AllBlink`` marks a burst where every
frame is closed. Exposure brackets stay separate from near-duplicate rejects.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timezone

from aos_engine.features import sharpness_score


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        stamp = datetime.fromisoformat(text)
        return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp
    except (ValueError, OverflowError):
        return None


def capture_delta(later: datetime | None, earlier: datetime | None) -> float:
    """Treat an unknown clock offset as incomparable, never as the Mac's zone."""
    if later is None or earlier is None or (later.tzinfo is None) != (earlier.tzinfo is None):
        return math.inf
    return (later - earlier).total_seconds()


def _capture_order(row):
    stamp = _parse_time(row.get("captured_at"))
    return (0 if stamp is None else 1 if stamp.tzinfo is None else 2,
            stamp or datetime.min, row.get("filename") or "")


def _continuous_release(frame: dict) -> bool:
    mode = str(frame.get("release_mode") or "").casefold()
    return "continuous" in mode or "burst" in mode


def _sequence_continues(prev: dict, curr: dict) -> bool:
    """Sony continuous sequence: same release mode, image number steps by one."""
    if not _continuous_release(prev) or not _continuous_release(curr):
        return False
    if str(prev.get("release_mode") or "") != str(curr.get("release_mode") or ""):
        return False
    try:
        return int(curr.get("sequence_number")) == int(prev.get("sequence_number")) + 1
    except (TypeError, ValueError):
        return False


def _unit_vector(vector):
    import numpy as np

    array = np.asarray([] if vector is None else vector, dtype=np.float64).reshape(-1)
    norm = float(np.linalg.norm(array)) if array.size else 0.0
    if not math.isfinite(norm) or norm < 1e-8:
        return None
    return array / norm


def _cosine(left, right) -> float | None:
    import numpy as np

    if left is None or right is None or left.shape != right.shape:
        return None
    return float(np.dot(left, right))


def burst_cosine_threshold(cosines: list[float]) -> float:
    """Per-shoot DINOv2 gate. Two-component fit, else 0.90. Clamped to [0.85, 0.95]."""
    import numpy as np

    values = np.asarray(cosines, dtype=np.float64)
    values = values[np.isfinite(values)]
    if values.size < 8:
        return 0.90
    single = _gaussian_bic(values)
    mixture = _two_gaussian_fit(values)
    if mixture is None or single <= mixture["bic"]:
        return 0.90
    return float(np.clip(mixture["cut"], 0.85, 0.95))


def _log_norm_pdf(values, mean: float, var: float):
    import numpy as np

    return -0.5 * np.log(2 * np.pi * var) - 0.5 * (values - mean) ** 2 / var


def _norm_pdf(values, mean: float, var: float):
    import numpy as np

    return np.exp(-0.5 * (values - mean) ** 2 / var) / np.sqrt(2 * np.pi * var)


def _gaussian_bic(values) -> float:
    import numpy as np

    mean = float(values.mean())
    var = float(values.var()) + 1e-4
    loglik = float(np.sum(_log_norm_pdf(values, mean, var)))
    return 2 * float(np.log(values.size)) - 2 * loglik


def _two_gaussian_fit(values) -> dict | None:
    """1-d two-component mixture. The cut is where the weighted densities cross."""
    import numpy as np

    order = np.sort(values)
    mid = max(1, order.size // 2)
    means = np.array([float(order[:mid].mean()), float(order[mid:].mean())], dtype=np.float64)
    if abs(float(means[1] - means[0])) < 1e-3:
        return None
    variances = np.array([float(order[:mid].var()) + 1e-4, float(order[mid:].var()) + 1e-4])
    weights = np.array([0.5, 0.5])
    for _ in range(40):
        responsibilities = np.stack(
            [weights[k] * _norm_pdf(values, float(means[k]), float(variances[k])) for k in (0, 1)],
            axis=1,
        )
        totals = responsibilities.sum(axis=1, keepdims=True)
        totals[totals < 1e-300] = 1e-300
        responsibilities /= totals
        counts = responsibilities.sum(axis=0) + 1e-6
        weights = counts / counts.sum()
        means = (responsibilities * values[:, None]).sum(axis=0) / counts
        variances = (responsibilities * (values[:, None] - means) ** 2).sum(axis=0) / counts + 1e-4
        if not np.all(np.isfinite(means)) or float(weights.min()) < 1e-3:
            return None
    log_comp = np.stack(
        [
            np.log(weights[k] + 1e-300) + _log_norm_pdf(values, float(means[k]), float(variances[k]))
            for k in (0, 1)
        ],
        axis=1,
    )
    peak = log_comp.max(axis=1, keepdims=True)
    loglik = float(np.sum(peak.ravel() + np.log(np.exp(log_comp - peak).sum(axis=1))))
    bic = 5 * float(np.log(values.size)) - 2 * loglik
    low, high = float(means.min()), float(means.max())
    grid = np.linspace(low, high, 201)
    gap = weights[0] * _norm_pdf(grid, float(means[0]), float(variances[0]))
    gap = gap - weights[1] * _norm_pdf(grid, float(means[1]), float(variances[1]))
    cut = (low + high) / 2
    for index in range(grid.size - 1):
        if gap[index] == 0 or gap[index] * gap[index + 1] < 0:
            cut = float(grid[index])
            break
    return {"bic": bic, "cut": cut}


def grouping_windows(sensitivity: float) -> tuple[float, float, float]:
    """Burst short window, burst long window, and scene-link cutoff.

    Sensitivity 0.5 keeps the original gates: 0.7s, 2s, and distance 0.35.
    Lower keeps a moment together. Higher splits sooner. The time-only gap
    matches that direction: 3s at 0, 2s at 0.5, 1s at 1.
    """
    level = min(1.0, max(0.0, float(sensitivity)))
    if level >= 0.5:
        tighten = level - 0.5
        short, long = 0.7, max(0.7, 2.0 - tighten * 2.0)
    else:
        loosen = 0.5 - level
        short, long = 0.7 + loosen * 2.0, 2.0 + loosen * 8.0
    cutoff = 0.35 + (0.5 - level) * 0.50
    return short, long, cutoff


def cosine_gate(sensitivity: float, base: float) -> float:
    """DINOv2 burst cosine. 0.5 shifts the fitted gate by nothing.

    Below 0.5 the floor drops, so a real shoot can stay in one burst when
    consecutive frames are only a little apart. The result stays in range.
    """
    import numpy as np

    level = min(1.0, max(0.0, float(sensitivity)))
    shift = (level - 0.5) * 0.20
    floor = 0.85 - max(0.0, 0.5 - level) * 0.20
    return float(np.clip(base + shift, floor, 0.95))


def _group_by_time(frames: list[dict], sensitivity: float) -> list[dict]:
    """Time-only bursts. Used when this cull has no DINOv2 vectors."""
    burst_gap = 3.0 - min(1.0, max(0.0, float(sensitivity))) * 2.0
    ordered = sorted(frames, key=_capture_order)
    burst_i = 0
    scene_i = 0
    prev: dict | None = None
    prev_t: datetime | None = None
    for row in ordered:
        current = _parse_time(row.get("captured_at"))
        if prev is not None and _sequence_continues(prev, row):
            pass
        elif prev_t is None or current is None:
            if prev is not None:
                burst_i += 1
        else:
            delta = abs(capture_delta(current, prev_t))
            if delta > 120:
                scene_i += 1
                burst_i += 1
            elif delta > burst_gap:
                burst_i += 1
        row["group_id"] = f"B{burst_i + 1:04d}"
        row["scene_id"] = f"S{scene_i + 1:04d}"
        prev = row
        prev_t = current
    return ordered


def _scene_of_frame(times: list[datetime | None], medoids: list, burst_of_frame: list[int], cutoff: float = 0.35) -> list[int]:
    """Scene id per frame from burst medoids.

    Average linkage inside a window of eight bursts. Distance is
    `(1 - cosine) + 0.5 * min(Δt / 60, 1)`. A gap over 120 seconds stays
    infinite, so those bursts never share a scene.
    """
    import numpy as np

    burst_count = (max(burst_of_frame) + 1) if burst_of_frame else 0
    if burst_count == 0:
        return []
    members: list[list[int]] = [[] for _ in range(burst_count)]
    for frame_index, burst in enumerate(burst_of_frame):
        members[burst].append(frame_index)
    stamps: list[datetime | None] = []
    centers: list = []
    for group in members:
        stamps.append(times[group[0]])
        vectors = [medoids[index] for index in group if medoids[index] is not None]
        if not vectors:
            centers.append(None)
        else:
            centers.append(_unit_vector(np.mean(np.stack(vectors), axis=0)))
    if all(center is None for center in centers):
        scene_of_burst: list[int] = []
        scene = 0
        previous: datetime | None = None
        for stamp in stamps:
            if previous is not None and stamp is not None and abs(capture_delta(stamp, previous)) > 120:
                scene += 1
            scene_of_burst.append(scene)
            if stamp is not None:
                previous = stamp
        return [scene_of_burst[burst] for burst in burst_of_frame]

    dist = np.full((burst_count, burst_count), np.inf)
    for left in range(burst_count):
        for right in range(left + 1, min(burst_count, left + 9)):
            if stamps[left] is None or stamps[right] is None or centers[left] is None or centers[right] is None:
                continue
            delta = abs(capture_delta(stamps[right], stamps[left]))
            if delta > 120:
                continue
            cosine = _cosine(centers[left], centers[right])
            if cosine is None:
                continue
            dist[right, left] = dist[left, right] = (1.0 - cosine) + 0.5 * min(delta / 60.0, 1.0)
    parent = list(range(burst_count))
    active = np.ones(burst_count, dtype=bool)
    size = np.ones(burst_count, dtype=np.float64)
    while True:
        view = dist.copy()
        view[~active, :] = np.inf
        view[:, ~active] = np.inf
        np.fill_diagonal(view, np.inf)
        flat = int(np.argmin(view))
        best = float(view.flat[flat])
        if not np.isfinite(best) or best > cutoff:
            break
        left, right = divmod(flat, burst_count)
        if not (np.isfinite(dist[left, right]) and float(dist[left, right]) == best):
            left, right = right, left
        left_n = float(size[left])
        right_n = float(size[right])
        for other in range(burst_count):
            if other == left or other == right or not active[other]:
                continue
            left_d = float(dist[left, other])
            right_d = float(dist[right, other])
            if not np.isfinite(left_d) and not np.isfinite(right_d):
                merged = np.inf
            elif not np.isfinite(left_d):
                merged = right_d
            elif not np.isfinite(right_d):
                merged = left_d
            else:
                merged = (left_n * left_d + right_n * right_d) / (left_n + right_n)
            dist[left, other] = dist[other, left] = merged
        parent[right] = left
        active[right] = False
        size[left] = left_n + right_n
        dist[left, right] = dist[right, left] = np.inf

    def root(burst: int) -> int:
        while parent[burst] != burst:
            parent[burst] = parent[parent[burst]]
            burst = parent[burst]
        return burst

    scene_of_root: dict[int, int] = {}
    labels = []
    for burst in burst_of_frame:
        found = root(burst)
        if found not in scene_of_root:
            scene_of_root[found] = len(scene_of_root)
        labels.append(scene_of_root[found])
    return labels


def group_frames(frames: list[dict], sensitivity: float = 0.5, vectors: list | None = None) -> list[dict]:
    """Group a shoot into bursts, then scenes.

    Without DINOv2 vectors this is the time gap (3s down to 1s as sensitivity
    goes from 0 to 1) plus a Sony continuous sequence. With vectors, a burst
    also requires visual agreement: cosine at least T_b inside the short
    window, and T_b + 0.03 out to the long window. At sensitivity 0.5 those
    windows are 0.7s and 2s. T_b is fit per shoot. Sensitivity 0.5 keeps that
    fit; lower is looser and higher is tighter. Scenes are DINOv2 medoids,
    and a gap over 120s splits.
    """
    if vectors is None:
        return _group_by_time(frames, sensitivity)
    if len(vectors) != len(frames):
        raise ValueError("vectors and frames must be the same length")
    order = sorted(range(len(frames)), key=lambda index: _capture_order(frames[index]))
    ordered = [frames[index] for index in order]
    units = [_unit_vector(vectors[index]) for index in order]
    times = [_parse_time(row.get("captured_at")) for row in ordered]
    cosines: list[float] = []
    for index in range(1, len(ordered)):
        if times[index - 1] is None or times[index] is None:
            continue
        delta = abs(capture_delta(times[index], times[index - 1]))
        if delta > 2:
            continue
        cosine = _cosine(units[index - 1], units[index])
        if cosine is not None:
            cosines.append(cosine)
    short, long, cutoff = grouping_windows(sensitivity)
    threshold = cosine_gate(sensitivity, burst_cosine_threshold(cosines))
    burst_of: list[int] = []
    burst_i = 0
    for index, row in enumerate(ordered):
        if index == 0:
            burst_of.append(burst_i)
            continue
        previous = ordered[index - 1]
        if _sequence_continues(previous, row):
            burst_of.append(burst_i)
            continue
        delta = None
        if times[index - 1] is not None and times[index] is not None:
            delta = abs(capture_delta(times[index], times[index - 1]))
        cosine = _cosine(units[index - 1], units[index])
        linked = False
        if delta is not None and cosine is not None:
            if delta <= short and cosine >= threshold:
                linked = True
            elif short < delta <= long and cosine >= threshold + 0.03:
                linked = True
        elif delta is not None and cosine is None and delta <= 3.0 - min(1.0, max(0.0, float(sensitivity))) * 2.0:
            linked = True
        if not linked:
            burst_i += 1
        burst_of.append(burst_i)
    scenes = _scene_of_frame(times, units, burst_of, cutoff)
    for row, burst, scene in zip(ordered, burst_of, scenes, strict=True):
        row["group_id"] = f"B{burst + 1:04d}"
        row["scene_id"] = f"S{scene + 1:04d}"
    return ordered


def link_exact_jpegs(ordered: list[dict]) -> None:
    """Link identical files and JPEGs whose metadata changed but pixels did not."""
    from collections import Counter
    from hashlib import sha256
    from pathlib import Path
    from aos_engine.raw_decode import JPEG_SUFFIXES

    possible = [f for f in ordered if f.get("file_size") and
                Path(f.get("path") or "").suffix.lower() in JPEG_SUFFIXES]
    # Imported thumbnails are normalized to display orientation and sRGB.
    # A matching thumbnail is only a short list, never proof of equality.
    from aos_engine.raw_decode import load_display_image
    def digest(path):
        with open(path, "rb") as handle:
            result = sha256()
            for block in iter(lambda: handle.read(1 << 20), b""):
                result.update(block)
            return result.digest()

    candidates = []
    for frame in possible:
        try:
            preview = digest(frame["preview_path"]) if frame.get("preview_path") else None
        except OSError:
            preview = None
        candidates.append((frame, preview))
    sizes = Counter(f["file_size"] for f, _ in candidates)
    previews = Counter(key for _, key in candidates if key)
    originals, displayed = {}, {}
    for frame, preview in candidates:
        same_preview = previews[preview] > 1
        if not same_preview and sizes[frame["file_size"]] == 1:
            continue
        try:
            key = digest(frame["path"])
            first = originals.get(key)
            if first is None and same_preview:
                image = load_display_image(Path(frame["path"]))
                first = displayed.setdefault((image.size, sha256(image.tobytes()).digest()), frame)
            originals[key] = first or frame
        except (OSError, ValueError):
            continue
        if first is not None:
            frame["group_id"] = first["group_id"]
            frame["scene_id"] = first["scene_id"]


def link_static_repeats(ordered: list[dict], sensitivity: float) -> None:
    """Join adjacent singleton retakes of a static scene before duplicate ranking."""
    from collections import Counter
    import numpy as np
    from PIL import Image

    counts = Counter(f["group_id"] for f in ordered)
    horizon = 90 * (1 - min(1.0, max(0.0, sensitivity)))
    for left, right in zip(ordered, ordered[1:]):
        if counts[left["group_id"]] != 1 or counts[right["group_id"]] != 1:
            continue
        if any(f.get("eyes") != "no_faces" or f.get("faces") or f.get("locked_manual")
               or not f.get("preview_path") for f in (left, right)):
            continue
        a, b = (_parse_time(f.get("captured_at")) for f in (left, right))
        if not a or not b or not 0 < capture_delta(b, a) <= horizon:
            continue
        if left.get("camera") != right.get("camera") or exposure_separated(left, right):
            continue
        try:
            tiles = []
            for f in (left, right):
                with Image.open(f["preview_path"]) as photo:
                    tiles.append(np.asarray(photo.convert("L").resize((64, 64)), dtype=np.float32))
        except OSError:
            continue
        x, y = tiles
        if min(x.std(), y.std()) < 12 or np.abs(x - y).mean() > 7:
            continue
        if np.corrcoef(x.ravel(), y.ravel())[0, 1] >= 0.985:
            right["group_id"] = left["group_id"]
            right["scene_id"] = left["scene_id"]
            counts[left["group_id"]] += 1


def score_frame(frame: dict) -> dict:
    sharp = 0.0
    if frame.get("preview_path"):
        try:
            sharp = sharpness_score(frame["preview_path"])
        except OSError:
            sharp = 0.0
    frame["focus"] = round(sharp, 2)
    clip_hi = float(frame.get("clip_hi") or 0)
    clip_lo = float(frame.get("clip_lo") or 0)
    if clip_hi > 0.25:
        frame["exposure_badge"] = "overexposed"
    elif clip_lo > 0.45:
        frame["exposure_badge"] = "underexposed"
    else:
        frame["exposure_badge"] = "ok"
    # Absolute floor is calibrated per body in the spec; this threshold is a
    # starting point on embedded-preview Laplacian variance.
    frame["blur"] = 1 if sharp < 8 else 0
    # Misfire: extremely soft and badly exposed. No CLIP zero-shot in v1.
    frame["misfire"] = 1 if sharp < 3 and (clip_hi > 0.5 or clip_lo > 0.7) else 0
    # A caller that already measured faces (a test, or a second pass) keeps them.
    if frame.get("faces") is None or frame.get("eyes") in {None, "", "cant_tell"} and frame.get("preview_path"):
        from aos_engine.faces import load_preview_faces

        state, faces = load_preview_faces(frame.get("preview_path"))
        frame["faces"] = faces
        frame["eyes"] = state
    elif not frame.get("eyes"):
        frame["eyes"] = "cant_tell"
    return frame


def _frame_luma(frame: dict) -> float | None:
    raw = frame.get("mean_luma")
    if raw is None:
        signals = frame.get("signals")
        if isinstance(signals, dict):
            raw = signals.get("mean_luma")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value != value:
        return None
    return value


def _shutter_seconds(value) -> float | None:
    if value in (None, ""):
        return None
    text = str(value).strip()
    try:
        if "/" in text:
            num, den = text.split("/", 1)
            seconds = float(num) / float(den)
        else:
            seconds = float(text)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if seconds <= 0 or seconds != seconds:
        return None
    return seconds


def exposure_separated(left: dict, right: dict) -> bool:
    """True when two frames look like an exposure bracket, not a near-copy."""
    luma_left, luma_right = _frame_luma(left), _frame_luma(right)
    if luma_left is not None and luma_right is not None and abs(luma_left - luma_right) >= 0.10:
        return True
    shutter_left, shutter_right = _shutter_seconds(left.get("shutter")), _shutter_seconds(right.get("shutter"))
    if shutter_left and shutter_right:
        try:
            stops = abs(math.log2(shutter_left / shutter_right))
        except (ValueError, ZeroDivisionError):
            stops = 0.0
        same_aperture = str(left.get("aperture") or "") == str(right.get("aperture") or "")
        same_iso = str(left.get("iso") or "") == str(right.get("iso") or "")
        if stops >= 0.7 and same_aperture and same_iso:
            return True
    return False


def _burst_is_bracket(members: list[dict]) -> bool:
    lumas = [value for value in (_frame_luma(frame) for frame in members) if value is not None]
    if len(lumas) >= 2 and max(lumas) - min(lumas) >= 0.10:
        return True
    for index, left in enumerate(members):
        for right in members[index + 1 :]:
            if exposure_separated(left, right):
                return True
    return False


def _review_eye_state(face: dict) -> str:
    score = face.get("eye_open_score")
    if face.get("eyes_unmeasured") or score is None or not 0 <= float(score) <= 1:
        return "unknown"
    return "open" if float(score) >= .55 else "partial" if float(score) >= .35 else "closed"


def mark_duplicates(frames: list[dict]) -> None:
    """Flag near-copies inside a burst. The softer frame points at the other filename."""
    import numpy as np
    from PIL import Image

    def expressions(image, frame):
        # A change in a small face can be invisible in the full-frame thumbnail.
        patches = {}
        for face in frame.get("faces") or []:
            if not face.get("main") or not face.get("bbox"):
                continue
            x, y, w, h = face["bbox"]
            if min(w * image.width, h * image.height) < 32:
                continue
            area = (int((x + .15*w)*image.width), int((y + .51*h)*image.height),
                    int((x + .85*w)*image.width), int((y + .90*h)*image.height))
            crop = np.asarray(image.crop(area).resize((24, 14)), dtype=np.float32)
            patches[face.get("person_key") or face.get("face_idx")] = crop - crop.mean()
        return patches

    groups: dict[str, list[dict]] = {}
    for frame in frames:
        frame["duplicate_of"] = None
        groups.setdefault(frame.get("group_id") or "B0001", []).append(frame)
    for members in groups.values():
        if len(members) < 2:
            continue
        mouths = {}
        thumbs: list[tuple[dict, np.ndarray]] = []
        for frame in members:
            path = frame.get("preview_path")
            if not path:
                continue
            try:
                with Image.open(path) as photo:
                    gray = photo.convert("L")
                    mouths[id(frame)] = expressions(gray, frame)
                    image = gray.resize((16, 16))
            except OSError:
                continue
            pixels = np.asarray(image, dtype=np.float32)
            if frame.get("mean_luma") is None:
                frame["mean_luma"] = float(pixels.mean()) / 255.0
            thumbs.append((frame, pixels))
        # Only compare to surviving representatives. A -> B -> C must never
        # discard A when the endpoints are different compositions.
        def priority(pair):
            f = pair[0]
            locked = bool(f.get("locked_manual"))
            return (locked and f.get("pick") == 1, not f.get("misfire"), not f.get("blur"),
                    _subject_focus(f), float(f.get("focus") or 0))

        winners = []
        for frame, pixels in sorted(thumbs, key=priority, reverse=True):
            if frame.get("locked_manual") and frame.get("pick") != 1:
                continue
            for winner, reference in winners:
                if exposure_separated(frame, winner):
                    continue
                if float(np.mean(np.abs(pixels - reference))) > 8:
                    continue
                # A tiny thumbnail can hide a partner entering the frame,
                # or two people blinking on different frames of a group shot.
                def subjects(row):
                    return Counter((f.get("person_key") or f.get("face_idx"),
                             _review_eye_state(f))
                            for f in row.get("faces") or [] if f.get("main"))
                if subjects(frame) != subjects(winner):
                    continue
                # A thumbnail can hide a change of expression.
                if frame.get("faces") and winner.get("faces") and frame.get("eyes") != winner.get("eyes"):
                    continue
                a, b = mouths[id(frame)], mouths[id(winner)]
                if a.keys() != b.keys() or any(np.mean(np.abs(a[k] - b[k])) > 16 for k in a):
                    continue
                if not frame.get("locked_manual"):
                    frame["duplicate_of"] = winner.get("filename")
                break
            else:
                winners.append((frame, pixels))


def _subject_focus(frame: dict) -> float:
    """Use the softer main eyes so a sharp background cannot win a portrait."""
    values = sorted(float(face.get("eye_sharpness") or 0)
                    for face in frame.get("faces") or [] if face.get("main"))
    return values[len(values) // 4] if values else 0.0


def _burst_scores(members: list[dict]) -> dict[int, float]:
    sharp = [_subject_focus(f) for f in members]
    scores = {}
    for f, focus in zip(members, sharp):
        score = float(f.get("rank_score") or 0)
        if f.get("blur"):
            score -= 1.5
        if f.get("eyes") == "closed" and f.get("open_eye_alternate_id"):
            score -= 1.25
        if focus > 0:
            # Restrict the comparison to portraits sharing a main subject.
            keys = {a.get("person_key") for a in f["faces"] if a.get("main")} - {None}
            peers = [value for other, value in zip(members, sharp) if value > 0 and
                     any(a.get("person_key") in keys for a in other.get("faces", []) if a.get("main"))]
            if len(peers) > 1:
                score -= min(0.8, 0.25 * math.log2(max(peers) / focus))
        scores[id(f)] = score
    return scores


def assign_dino_clusters(frames: list[dict], vectors: list, threshold: float = 0.92) -> None:
    """Mark near-copies from DINOv2 cosine similarity.

    Frames with an empty embedding stay at zero. `dino_nn` is the nearest
    other frame in this set, even when it does not clear the cluster threshold.
    """
    import numpy as np

    usable: list[tuple[int, np.ndarray]] = []
    for index, vector in enumerate(vectors):
        array = np.asarray([] if vector is None else vector, dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(array)) if array.size else 0.0
        frame = frames[index]
        if norm < 1e-6:
            frame["dup_cluster_size"] = 0
            frame["dup_loser"] = 0
            frame["dino_nn"] = 0.0
            _write_cluster_signals(frame)
            continue
        usable.append((index, array / norm))
    if not usable:
        return
    matrix = np.stack([vector for _index, vector in usable])
    nearest_any = np.zeros(len(matrix), dtype=np.float32)
    parent = list(range(len(usable)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    # Bound working memory on large weddings. Keep only 256 rows of the
    # similarity matrix while forming the same transitive clusters.
    for start in range(0, len(matrix), 256):
        block = matrix[start:start + 256] @ matrix.T
        for offset, sims in enumerate(block):
            left = start + offset
            sims[left] = -1.0
            nearest_any[left] = max(0.0, float(sims.max()))
            for right in np.flatnonzero(sims[left + 1:] >= threshold) + left + 1:
                if not exposure_separated(frames[usable[left][0]], frames[usable[right][0]]):
                    union(left, int(right))
    groups: dict[int, list[int]] = {}
    for node in range(len(usable)):
        groups.setdefault(find(node), []).append(node)
    for members in groups.values():
        sharpness = []
        for member in members:
            frame = frames[usable[member][0]]
            sharp = frame.get("focus")
            if sharp is None:
                sharp = (frame.get("signals") or {}).get("sharpness") or 0
            sharpness.append(float(sharp or 0))
        best = max(sharpness) if sharpness else 0.0
        cluster = matrix[members] if len(members) > 1 else None
        for position, (member, sharp) in enumerate(zip(members, sharpness)):
            frame = frames[usable[member][0]]
            nearest = nearest_any[member]
            if cluster is not None:
                # The nearest global frame may belong to another bracket.
                sims = cluster @ matrix[member]
                sims[position] = -1.0
                nearest = float(sims.max())
            frame["dup_cluster_size"] = len(members)
            frame["dup_loser"] = 1 if len(members) > 1 and sharp < best - 1e-6 else 0
            frame["dino_nn"] = round(max(nearest, 0.0), 4)
            _write_cluster_signals(frame)


def _write_cluster_signals(frame: dict) -> None:
    signals = frame.get("signals")
    if not isinstance(signals, dict):
        return
    signals["dup_cluster_size"] = frame.get("dup_cluster_size") or 0
    signals["dup_loser"] = frame.get("dup_loser") or 0
    signals["dino_nn"] = frame.get("dino_nn") or 0.0


def detect_eyes(preview_path: str | None) -> str:
    """Eye state of the main face. ``closed`` is a reason, never a hard reject.

    No backend at all, or a preview that cannot be read, stays ``cant_tell``.
    A detector that runs and finds nobody returns ``no_faces``.
    """
    from aos_engine.faces import load_preview_faces

    state, _faces = load_preview_faces(preview_path)
    return state


def heuristic_rank_score(signals: dict) -> float:
    """Keeper score from sharpness, open eyes, exposure, and the duplicate loser.

    Higher is better. Blur, closed eyes, a bad exposure badge, and losing a
    near-duplicate cluster each subtract. ``share_main_closed`` replaces the
    binary eyes term when the face pass filled it in. ``eyes_closed`` remains
    the alias. This is not the LambdaRank model.
    """
    sharp = float(signals.get("sharpness") or 0)
    blur = 1.0 if signals.get("blur") else 0.0
    if "share_main_closed" in signals:
        eyes = float(signals.get("share_main_closed") or 0)
    else:
        eyes = 1.0 if signals.get("eyes_closed") else 0.0
    bad = 1.0 if signals.get("exposure_bad") else 0.0
    loser = 1.0 if signals.get("dup_loser") else 0.0
    return sharp - 1.5 * blur - eyes - bad - loser


def _soft_alternates(members: list[dict], bracket: bool | None = None) -> set[int]:
    """Suppress soft repeats only when a usable, selectable sharp version exists."""
    soft = {id(f) for f in members if f.get("blur") and not f.get("locked_manual")}
    if not soft or not any(f.get("group_id") for f in members):
        return set()
    sharp = [f for f in members if not (f.get("blur") or f.get("misfire") or f.get("duplicate_of"))
             and (not f.get("locked_manual") or f.get("pick") == 1)]
    if not sharp or (bracket if bracket is not None else _burst_is_bracket(members)):
        return set()

    def subjects(frame):
        # Count unrecognized people separately. A sharp blink is not a
        # substitute for the only soft frame where both partners look up.
        coverage = Counter()
        for face in frame.get("faces") or []:
            if not face.get("main"):
                continue
            person = face.get("person_key")
            state = _review_eye_state(face)
            coverage[person, "present"] += 1
            if state in {"partial", "open"}:
                coverage[person, "partial_or_better"] += 1
            if state == "open":
                coverage[person, "open"] += 1
        return coverage

    # Keep a different combination of people available for review.
    covered = [subjects(f) for f in sharp]
    suppressed = set()
    for frame in members:
        if id(frame) in soft:
            required = subjects(frame)
            if any(required <= group for group in covered):
                suppressed.add(id(frame))
    return suppressed


def pick_groups(frames: list[dict], keepers_per_group: int = 2) -> list[dict]:
    """LambdaRank order inside each burst, then blur / eyes / duplicate reasons."""
    groups: dict[str, list[dict]] = {}
    for frame in frames:
        groups.setdefault(frame.get("group_id") or "B0001", []).append(frame)
    for members in groups.values():
        scores = _burst_scores(members)
        ranked = sorted(members, key=lambda row: scores[id(row)], reverse=True)
        keep_n = max(1, int(keepers_per_group))
        bracket = _burst_is_bracket(members)
        if bracket:
            keep_n = max(keep_n, len(members))
        locked = [r for r in ranked if r.get("locked_manual") and r.get("pick") == 1]
        soft = _soft_alternates(members, bracket)
        eligible = [r for r in ranked if id(r) not in soft and not (
            r.get("duplicate_of") or r.get("misfire") or r.get("locked_manual"))]
        keeper_name = (locked or eligible or ranked)[0].get("filename") or "the selected frame"
        kept = len(locked)
        for frame in ranked:
            if frame.get("locked_manual"):
                decision = {1: "Your pick", -1: "Your rejection"}.get(frame.get("pick"), "Your manual decision")
                frame["reasons"] = list(frame.get("reasons") or []) or [f"{decision}. AI left it alone."]
                continue
            reasons: list[str] = []
            score = scores[id(frame)]
            eyes = frame.get("eyes") or "cant_tell"
            if frame.get("duplicate_of"):
                frame["rating"] = 0
                frame["pick"] = -1
                frame["label"] = "Red"
                reasons.append(f"Rejected: duplicate of {frame['duplicate_of']}")
            elif frame.get("misfire"):
                frame["rating"] = 0
                frame["pick"] = -1
                frame["label"] = "Red"
                reasons.append("Rejected: misfire")
            elif kept < keep_n and id(frame) not in soft:
                frame["pick"] = 1
                uncertain = (eyes in {"closed", "partial"}
                             or eyes == "cant_tell" and any(face.get("main") for face in frame.get("faces") or [])
                             or frame.get("exposure_badge") in {"overexposed", "underexposed"})
                frame["rating"] = 2 if frame.get("blur") else 3 if uncertain else 5
                frame["label"] = "Yellow" if frame.get("blur") or uncertain else None
                reasons.append(f"Kept: best available frame in {frame.get('group_id') or 'this burst'}")
                if bracket:
                    reasons.append("Kept: exposure bracket")
                if frame.get("blur"):
                    reasons.append("Blurred — kept as the best of a soft burst")
                kept += 1
            elif frame.get("blur"):
                frame["rating"] = 0
                frame["pick"] = -1
                frame["label"] = "Red"
                reasons.append("Rejected: blurred")
                reasons.append(f"Alternate to {keeper_name}")
            else:
                frame["rating"] = 2
                frame["pick"] = -1
                frame["label"] = "Yellow"
                reasons.append(f"Alternate to {keeper_name}")
            if frame.get("open_eye_alternate_id") and eyes == "closed":
                reasons.append("An open-eye alternative is available in this burst")
            if eyes == "closed":
                reasons.append("Eyes closed — review, not a hard reject")
                if frame["pick"] == 1:
                    frame["label"] = "Yellow"
            elif eyes == "partial":
                reasons.append("Check eyes before delivery")
            elif eyes == "cant_tell":
                reasons.append("Eyes: can't tell")
            if frame.get("all_blink"):
                reasons.append("AllBlink")
                if frame.get("pick") == 1:
                    frame["label"] = "Yellow"
            if frame.get("exposure_badge") == "overexposed":
                reasons.append("Overexposed")
            elif frame.get("exposure_badge") == "underexposed":
                reasons.append("Underexposed")
            frame["cull_score"] = round(score, 3)
            frame["reasons"] = reasons
            keywords = []
            if frame["pick"] == 1:
                keywords.append("AI|Cull|Keeper")
            elif frame["pick"] == -1:
                keywords.append("AI|Cull|Reject")
            if frame.get("blur"):
                keywords.append("AI|Reason|Blur")
            if eyes == "closed":
                keywords.append("AI|Reason|EyesClosed")
            if frame.get("duplicate_of"):
                keywords.append("AI|Reason|Duplicate")
            if frame.get("group_id"):
                keywords.append(f"AI|Group|{frame['group_id']}")
            keywords.append(f"AI|Score|{frame['cull_score']:.2f}")
            frame["keywords"] = keywords
    return frames


def scene_caps(sizes: dict[str, int], n: int) -> dict[str, int]:
    """Upper bound per scene, proportional to how many frames that scene holds.

    A scene of one frame can still contribute one photo. The bounds are a
    ceiling, so they may add up to more than ``n``.
    """
    total = sum(sizes.values())
    if n <= 0 or total <= 0:
        return {scene: 0 for scene in sizes}
    caps = {}
    for scene, count in sizes.items():
        if count <= 0:
            caps[scene] = 0
            continue
        share = int(round(n * count / total))
        caps[scene] = min(count, max(1, share))
    return caps


# Same look as a frame already chosen. Soft MMR still spreads the rest.
NEAR_DUPLICATE_COSINE = 0.92


def select_top_n(frames: list[dict], vectors: list, n: int = 100, relevance_weight: float = 0.65) -> list[str]:
    """Delivery set of up to ``n`` frames.

    Greedy MMR: relevance is the cull score, diversity is the DINOv2 cosine
    to the frames already chosen, including across scenes. A frame within
    ``NEAR_DUPLICATE_COSINE`` of a chosen frame is left out, so a burst cannot
    fill the delivery with copies of one keeper. Each scene also has a cap
    proportional to its size. The result can be shorter than ``n`` when the
    remaining frames are near-duplicates. Redistribute unfilled scene quotas last.
    """
    count = max(0, int(n))
    if count == 0 or not frames:
        return []
    if len(vectors) != len(frames):
        raise ValueError("vectors and frames must be the same length")
    units = [_unit_vector(vector) for vector in vectors]
    raw = []
    for frame in frames:
        if frame.get("cull_score") is not None:
            raw.append(float(frame["cull_score"]))
        elif frame.get("rank_score") is not None:
            raw.append(float(frame["rank_score"]))
        else:
            raw.append(float(frame.get("focus") or 0))
    low, high = min(raw), max(raw)
    span = high - low
    relevance = [1.0 if span <= 1e-9 else (score - low) / span for score in raw]
    scenes = [str(frame.get("scene_id") or "S0001") for frame in frames]
    sizes: dict[str, int] = {}
    for scene in scenes:
        sizes[scene] = sizes.get(scene, 0) + 1
    caps = scene_caps(sizes, count)
    weight = min(1.0, max(0.0, float(relevance_weight)))
    chosen: list[int] = []
    used = {scene: 0 for scene in sizes}
    skipped: set[int] = set()
    for index, frame in enumerate(frames):
        if not frame.get("locked_manual"):
            continue
        if frame.get("pick") == 1 and len(chosen) < count:
            chosen.append(index)
            used[scenes[index]] += 1
        skipped.add(index)
    # Incremental MMR. Update the maximum similarity only for newly picked
    # frames. Never allocate a second full shoot-by-shoot similarity matrix.
    import numpy as np
    buckets = {}
    for i, unit in enumerate(units):
        if unit is not None:
            buckets.setdefault(unit.size, []).append(i)
    matrices = {size: (np.asarray(idx), np.stack([units[i] for i in idx])) for size, idx in buckets.items()}
    maximum = np.full(len(frames), -np.inf)
    eligible = np.array([i not in skipped and not f.get("misfire") and not f.get("duplicate_of")
                         for i, f in enumerate(frames)], dtype=bool)
    base = weight * np.asarray(relevance)
    quotas = np.array([caps[s] - used[s] for s in scenes])
    by_scene, by_group, by_time = {}, {}, {}
    for i, f in enumerate(frames):
        by_scene.setdefault(scenes[i], []).append(i)
        if f.get("group_id"):
            by_group.setdefault(f["group_id"], []).append(i)
        if f.get("captured_at"):
            by_time.setdefault(f["captured_at"], []).append(i)
    # The quota pass must not promote a soft alternate rejected in burst review.
    for indices in by_group.values():
        if len(indices) > 1:
            soft = _soft_alternates([frames[i] for i in indices])
            for i in indices:
                if id(frames[i]) in soft:
                    eligible[i] = False
    processed = 0
    while len(chosen) < count:
        for index in chosen[processed:]:
            eligible[index] = False
            for mapping, key, penalty in ((by_group, "group_id", .35), (by_time, "captured_at", .25)):
                peers = mapping.pop(frames[index].get(key), None)
                if peers:
                    base[peers] -= penalty
            unit = units[index]
            if unit is not None:
                idx, matrix = matrices[unit.size]
                maximum[idx] = np.maximum(maximum[idx], np.einsum("ij,j->i", matrix, unit))
        processed = len(chosen)
        eligible &= maximum < NEAR_DUPLICATE_COSINE
        if not eligible.any():
            break
        pool = eligible & (quotas > 0)
        if not pool.any():
            # Other scenes ran out of unique photos. Give each remaining
            # scene one more slot before allowing a second overflow.
            quotas += 1
            pool = eligible & (quotas > 0)
            if not pool.any():
                quotas[eligible] = 1
                pool = eligible
        scores = base - (1.0 - weight) * np.where(np.isfinite(maximum), maximum, 0.0)
        scores[~pool] = -np.inf
        best = int(scores.argmax())
        ties = np.flatnonzero(scores >= scores[best] - 1e-12)
        if len(ties) > 1:
            best = max(ties.tolist(), key=raw.__getitem__)
        chosen.append(best)
        quotas[by_scene[scenes[best]]] -= 1
    return [str(frames[index].get("id")) for index in chosen]
