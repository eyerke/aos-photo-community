"""Named edit snapshots, per-photo history, and a local shoot quality audit.

All records live as JSON under the engine data directory. Writes are atomic.
Original RAW files are read for metadata already stored in the library; this
module never opens a RAW path for write.
"""

from __future__ import annotations

from aos_photo.color_grading import load_sidecar, save_sidecar

import csv
import io
import json
import math
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

CLOUD_EDITABLE_RATE = 0.06
CLOUD_RATE_NOTE = (
    "Estimate at $0.06/photo editable rate. Local execution is $0. "
    "This is not a bill and does not reflect any cloud invoice."
)
MAX_NAME = 80
MAX_HISTORY = 200
TACK_SHARP_MIN = 20.0
SOFT_SHARP_MAX = 8.0

SLIDER_LABELS = {
    "Exposure2012": "EV",
    "Temperature": "Temp",
    "Tint": "Tint",
    "Contrast2012": "Contrast",
    "Highlights2012": "Highlights",
    "Shadows2012": "Shadows",
    "Whites2012": "Whites",
    "Blacks2012": "Blacks",
    "Texture": "Texture",
    "Clarity2012": "Clarity",
    "Dehaze": "Dehaze",
    "Vibrance": "Vibrance",
    "Saturation": "Saturation",
    "CropAngle": "Straighten",
}

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _lock_for(path: Path) -> threading.Lock:
    key = str(path)
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


def atomic_write_json(path: Path, payload: dict) -> None:
    """Write JSON via a sibling temp file, fsync, then replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def read_json(path: Path) -> dict | None:
    path = Path(path)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def clean_name(value: object) -> str:
    name = " ".join(str(value or "").split())
    if not name:
        raise ValueError("Give this snapshot a name.")
    if len(name) > MAX_NAME:
        raise ValueError(f"Snapshot names stay at {MAX_NAME} characters or fewer.")
    return name


def _finite(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def slider_map(rows: object) -> dict[str, float]:
    out: dict[str, float] = {}
    if not isinstance(rows, list):
        return out
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "")
        value = _finite(row.get("value"))
        if name and value is not None:
            out[name] = value
    return out


def format_delta(name: str, before: object, after: object) -> str | None:
    """Format one parameter change, e.g. 'EV +0.35' or 'Temp +420K'."""
    start = _finite(before)
    end = _finite(after)
    if start is None or end is None:
        return None
    delta = end - start
    if abs(delta) < 1e-9:
        return None
    label = SLIDER_LABELS.get(name, name)
    if name == "Exposure2012":
        return f"EV {delta:+.2f}"
    if name == "Temperature":
        return f"Temp {delta:+.0f}K"
    if name == "Tint":
        return f"Tint {delta:+.0f}"
    if name == "CropAngle":
        return f"Straighten {delta:+.2f}°"
    if abs(delta) >= 10 or float(delta).is_integer():
        return f"{label} {delta:+.0f}"
    return f"{label} {delta:+.2f}"


def format_deltas(before: dict | None, after: dict | None) -> list[str]:
    left = slider_map((before or {}).get("sliders") if isinstance(before, dict) else None)
    if not left and isinstance(before, dict) and isinstance(before.get("slider_values"), dict):
        left = {str(key): float(val) for key, val in before["slider_values"].items() if _finite(val) is not None}
    right = slider_map((after or {}).get("sliders") if isinstance(after, dict) else None)
    if not right and isinstance(after, dict) and isinstance(after.get("slider_values"), dict):
        right = {str(key): float(val) for key, val in after["slider_values"].items() if _finite(val) is not None}
    names = []
    for name in list(SLIDER_LABELS) + sorted(set(left) | set(right)):
        if name not in names:
            names.append(name)
    deltas: list[str] = []
    for name in names:
        if name not in left and name not in right:
            continue
        text = format_delta(name, left.get(name, 0.0), right.get(name, 0.0))
        if text:
            deltas.append(text)
    before_flags = before or {}
    after_flags = after or {}
    if before_flags.get("rating") != after_flags.get("rating"):
        deltas.append(f"Rating {after_flags.get('rating') if after_flags.get('rating') is not None else '—'}")
    if before_flags.get("pick") != after_flags.get("pick"):
        pick = after_flags.get("pick")
        label = "Pick" if pick == 1 else "Reject" if pick == -1 else "Unflagged"
        deltas.append(label)
    if (before_flags.get("label") or None) != (after_flags.get("label") or None):
        deltas.append(f"Label {after_flags.get('label') or 'cleared'}")
    if (before_flags.get("curves") or None) != (after_flags.get("curves") or None):
        deltas.append("Tone curve")
    if before_flags.get("color") != after_flags.get("color"):
        deltas.append("Color grading")
    return deltas


def state_fingerprint(state: dict) -> str:
    payload = {
        "slider_values": state.get("slider_values") or slider_map(state.get("sliders")),
        "rating": state.get("rating"),
        "pick": state.get("pick"),
        "label": state.get("label"),
        "intensity": state.get("intensity"),
        "crop": state.get("crop") or None,
        "local": state.get("local") or None,
        "curves": state.get("curves") or None,
        "color": state.get("color"),
    }
    return json.dumps(payload, sort_keys=True, default=str)


def capture_state(engine, frame_id: str) -> dict:
    frame = engine.get_frame(frame_id)
    if not frame:
        raise KeyError(frame_id)
    pred = engine.prediction(frame_id) or {}
    sliders = pred.get("sliders") if isinstance(pred.get("sliders"), list) else []
    crop = pred.get("crop") if isinstance(pred.get("crop"), dict) and pred.get("crop") else None
    local = pred.get("local") if isinstance(pred.get("local"), dict) and pred.get("local") else None
    intensity = _finite(pred.get("intensity"))
    curves = None
    try:
        from aos_photo.routes_pro import load_curves

        curves = load_curves(engine, frame_id)
    except Exception:
        curves = None
    return {
        "frame_id": frame_id,
        "shoot_id": frame.get("shoot_id"),
        "filename": frame.get("filename"),
        "sliders": sliders,
        "slider_values": slider_map(sliders),
        "crop": crop,
        "local": local,
        "intensity": 1.0 if intensity is None else intensity,
        "curves": curves,
        "color": load_sidecar(engine.root, frame["shoot_id"], frame_id),
        "rating": frame.get("rating"),
        "pick": frame.get("pick"),
        "label": frame.get("label"),
        "user_rating": frame.get("user_rating"),
        "user_pick": frame.get("user_pick"),
    }


def apply_state(engine, frame_id: str, state: dict) -> dict:
    """Restore edit settings and flags. RAW files stay untouched."""
    frame = engine.get_frame(frame_id)
    if not frame:
        raise KeyError(frame_id)
    pred = engine.prediction(frame_id)
    if pred:
        rows = state.get("sliders")
        if isinstance(rows, list) and rows:
            engine.db.execute(
                "UPDATE predictions SET sliders_json=? WHERE frame_id=?",
                (json.dumps(rows), frame_id),
            )
        elif isinstance(state.get("slider_values"), dict):
            current = pred.get("sliders") or []
            wanted = state["slider_values"]
            for row in current:
                name = row.get("name")
                if name in wanted and _finite(wanted[name]) is not None:
                    value = float(wanted[name])
                    row["value"] = value
                    row["override"] = value
                    row["source"] = "snapshot"
            engine.db.execute(
                "UPDATE predictions SET sliders_json=? WHERE frame_id=?",
                (json.dumps(current), frame_id),
            )
        if "crop" in state:
            crop = state.get("crop") if isinstance(state.get("crop"), dict) and state.get("crop") else None
            engine.db.execute(
                "UPDATE predictions SET crop_json=? WHERE frame_id=?",
                (json.dumps(crop) if crop is not None else None, frame_id),
            )
        if "local" in state:
            local = state.get("local") if isinstance(state.get("local"), dict) and state.get("local") else None
            engine.db.execute(
                "UPDATE predictions SET local_json=? WHERE frame_id=?",
                (json.dumps(local) if local is not None else None, frame_id),
            )
        if state.get("intensity") is not None and _finite(state.get("intensity")) is not None:
            engine.db.execute(
                "UPDATE predictions SET intensity=? WHERE frame_id=?",
                (float(state["intensity"]), frame_id),
            )
        rerender = getattr(engine, "_rerender", None)
        if callable(rerender):
            rerender(frame_id)
    if isinstance(state.get("color"), dict):
        save_sidecar(engine.root, frame["shoot_id"], frame_id, state["color"])
        engine._rerender(frame_id)
    if isinstance(state.get("curves"), dict):
        try:
            from aos_photo.routes_pro import save_curves

            save_curves(engine, frame_id, state["curves"])
        except Exception:
            pass
    engine.db.execute(
        """UPDATE frames SET rating=?, user_rating=?, pick=?, user_pick=?, label=?, locked_manual=1
           WHERE id=?""",
        (
            state.get("rating"),
            state.get("user_rating", state.get("rating")),
            state.get("pick"),
            state.get("user_pick", state.get("pick")),
            state.get("label"),
            frame_id,
        ),
    )
    return capture_state(engine, frame_id)


def sharpness_bucket(frame: dict) -> str:
    focus = _finite(frame.get("focus"))
    blur = frame.get("blur")
    if blur in {1, True, "1"} or (focus is not None and focus < SOFT_SHARP_MAX):
        return "Soft/Blur"
    if focus is not None and focus >= TACK_SHARP_MIN:
        return "Tack Sharp"
    if focus is None and blur in {None, ""}:
        return "Unmeasured"
    return "Acceptable"


def _reason_text(frame: dict) -> str:
    reasons = frame.get("reasons")
    if isinstance(reasons, list):
        return " ".join(str(item) for item in reasons)
    return str(reasons or "")


def is_duplicate_reject(frame: dict) -> bool:
    if frame.get("duplicate_of"):
        return True
    return "duplicate" in _reason_text(frame).casefold()


def _eyes_bucket(frame: dict) -> str | None:
    eyes = str(frame.get("eyes") or "").strip().casefold()
    faces = frame.get("faces")
    has_faces = isinstance(faces, list) and len(faces) > 0
    if eyes in {"open", "closed"}:
        return eyes
    if has_faces:
        if any(isinstance(face, dict) and _finite(face.get("eye_open")) is not None and float(face.get("eye_open")) < 0.4 for face in faces):
            return "closed"
        return "open"
    return None


def _sd(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))


def audit_from_records(
    frames: list[dict],
    predictions: dict[str, dict] | None = None,
    *,
    shoot_id: str = "",
    shoot_name: str = "",
    consistency: dict | None = None,
) -> dict:
    """Compute the shoot audit from library metadata. No pixels are required."""
    predictions = predictions or {}
    total = len(frames)
    picked = sum(1 for frame in frames if frame.get("pick") == 1)
    rejected = sum(1 for frame in frames if frame.get("pick") == -1)
    unrated = total - picked - rejected
    duplicates = [frame for frame in frames if is_duplicate_reject(frame)]
    buckets = {"Tack Sharp": 0, "Acceptable": 0, "Soft/Blur": 0, "Unmeasured": 0}
    for frame in frames:
        buckets[sharpness_bucket(frame)] += 1

    eyes_open = 0
    eyes_closed = 0
    faces_seen = 0
    for frame in frames:
        bucket = _eyes_bucket(frame)
        if bucket is None:
            continue
        faces_seen += 1
        if bucket == "open":
            eyes_open += 1
        else:
            eyes_closed += 1

    badges = {"ok": 0, "overexposed": 0, "underexposed": 0, "unknown": 0}
    exposures: list[float] = []
    groups: dict[str, list[float]] = {}
    for frame in frames:
        badge = str(frame.get("exposure_badge") or "unknown")
        if badge not in badges:
            badge = "unknown"
        badges[badge] += 1
        pred = predictions.get(frame.get("id"))
        values = slider_map((pred or {}).get("sliders"))
        exposure = values.get("Exposure2012")
        if exposure is None:
            exposure = _finite(frame.get("exposure"))
        if exposure is not None:
            exposures.append(exposure)
            key = str(frame.get("group_id") or frame.get("scene_id") or "ungrouped")
            groups.setdefault(key, []).append(exposure)

    group_rows = []
    lighting = (consistency or {}).get("groups") if isinstance(consistency, dict) else None
    if isinstance(lighting, list) and lighting:
        for group in lighting:
            if not isinstance(group, dict):
                continue
            group_rows.append(
                {
                    "id": group.get("id"),
                    "count": group.get("count"),
                    "exposure_spread": group.get("exposure_spread"),
                    "temperature_spread": group.get("temperature_spread"),
                    "tint_spread": group.get("tint_spread"),
                }
            )
    else:
        for key, members in groups.items():
            group_rows.append(
                {
                    "id": key,
                    "count": len(members),
                    "exposure_spread": round(_sd(members), 3),
                    "temperature_spread": None,
                    "tint_spread": None,
                }
            )

    cloud_cost = round(total * CLOUD_EDITABLE_RATE, 2)
    report = {
        "shoot_id": shoot_id,
        "shoot_name": shoot_name,
        "generated_at": _now(),
        "total_frames": total,
        "picked": picked,
        "rejected": rejected,
        "unrated": unrated,
        "duplicate_burst_rejects": len(duplicates),
        "duplicate_burst_savings": len(duplicates),
        "sharpness": {
            "tack_sharp": buckets["Tack Sharp"],
            "acceptable": buckets["Acceptable"],
            "soft_blur": buckets["Soft/Blur"],
            "unmeasured": buckets["Unmeasured"],
            "buckets": {
                "Tack Sharp": buckets["Tack Sharp"],
                "Acceptable": buckets["Acceptable"],
                "Soft/Blur": buckets["Soft/Blur"],
            },
        },
        "eyes": {
            "faces_detected": faces_seen > 0,
            "frames_with_faces": faces_seen,
            "eyes_open": eyes_open,
            "blink_or_closed": eyes_closed,
        },
        "exposure": {
            "badges": badges,
            "mean": round(sum(exposures) / len(exposures), 3) if exposures else None,
            "spread": round(_sd(exposures), 3) if exposures else None,
            "lighting_groups": group_rows,
            "group_count": len(group_rows),
            "mean_group_exposure_spread": round(
                sum(float(row.get("exposure_spread") or 0) for row in group_rows) / len(group_rows),
                3,
            )
            if group_rows
            else None,
        },
        "cloud_savings": {
            "local_cost_usd": 0.0,
            "editable_rate_usd": CLOUD_EDITABLE_RATE,
            "estimated_cloud_cost_usd": cloud_cost,
            "estimated_savings_usd": cloud_cost,
            "photos": total,
            "note": CLOUD_RATE_NOTE,
            "estimate": True,
        },
        "consistency_score": (consistency or {}).get("score") if isinstance(consistency, dict) else None,
    }
    return report


def report_csv(report: dict) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["metric", "value"])
    writer.writerow(["shoot_id", report.get("shoot_id") or ""])
    writer.writerow(["shoot_name", report.get("shoot_name") or ""])
    writer.writerow(["generated_at", report.get("generated_at") or ""])
    writer.writerow(["total_frames", report.get("total_frames")])
    writer.writerow(["picked", report.get("picked")])
    writer.writerow(["rejected", report.get("rejected")])
    writer.writerow(["unrated", report.get("unrated")])
    writer.writerow(["duplicate_burst_savings", report.get("duplicate_burst_savings")])
    sharpness = report.get("sharpness") or {}
    writer.writerow(["sharpness_tack_sharp", sharpness.get("tack_sharp")])
    writer.writerow(["sharpness_acceptable", sharpness.get("acceptable")])
    writer.writerow(["sharpness_soft_blur", sharpness.get("soft_blur")])
    eyes = report.get("eyes") or {}
    writer.writerow(["eyes_open", eyes.get("eyes_open")])
    writer.writerow(["blink_or_closed", eyes.get("blink_or_closed")])
    writer.writerow(["frames_with_faces", eyes.get("frames_with_faces")])
    exposure = report.get("exposure") or {}
    writer.writerow(["exposure_mean", exposure.get("mean")])
    writer.writerow(["exposure_spread", exposure.get("spread")])
    writer.writerow(["lighting_group_count", exposure.get("group_count")])
    writer.writerow(["mean_group_exposure_spread", exposure.get("mean_group_exposure_spread")])
    savings = report.get("cloud_savings") or {}
    writer.writerow(["local_cost_usd", savings.get("local_cost_usd")])
    writer.writerow(["editable_rate_usd", savings.get("editable_rate_usd")])
    writer.writerow(["estimated_cloud_cost_usd", savings.get("estimated_cloud_cost_usd")])
    writer.writerow(["estimated_savings_usd", savings.get("estimated_savings_usd")])
    writer.writerow(["cloud_savings_note", savings.get("note")])
    writer.writerow([])
    writer.writerow(["lighting_group", "count", "exposure_spread", "temperature_spread", "tint_spread"])
    for group in exposure.get("lighting_groups") or []:
        writer.writerow(
            [
                group.get("id"),
                group.get("count"),
                group.get("exposure_spread"),
                group.get("temperature_spread"),
                group.get("tint_spread"),
            ]
        )
    return buffer.getvalue()


class SnapshotStore:
    def __init__(self, engine):
        self.engine = engine
        self.root = Path(engine.root) / "snapshots"

    def _path(self, shoot_id: str, frame_id: str) -> Path:
        return self.root / str(shoot_id) / f"{frame_id}.json"

    def _empty(self, frame: dict) -> dict:
        return {
            "frame_id": frame["id"],
            "shoot_id": frame.get("shoot_id"),
            "snapshots": [],
            "history": [],
            "cursor": -1,
        }

    def _load(self, frame: dict) -> dict:
        data = read_json(self._path(str(frame.get("shoot_id")), frame["id"]))
        if not data:
            return self._empty(frame)
        data.setdefault("snapshots", [])
        data.setdefault("history", [])
        data.setdefault("cursor", len(data["history"]) - 1)
        data["frame_id"] = frame["id"]
        data["shoot_id"] = frame.get("shoot_id")
        return data

    def _save(self, frame: dict, data: dict) -> None:
        atomic_write_json(self._path(str(frame.get("shoot_id")), frame["id"]), data)

    def _require_frame(self, frame_id: str) -> dict:
        frame = self.engine.get_frame(frame_id)
        if not frame:
            raise KeyError(frame_id)
        return frame

    def _append_history(self, data: dict, *, label: str, kind: str, state: dict, snapshot_id: str | None = None) -> dict:
        previous = None
        if data["history"]:
            previous = data["history"][-1].get("state")
        entry = {
            "id": uuid.uuid4().hex,
            "at": _now(),
            "label": label,
            "kind": kind,
            "snapshot_id": snapshot_id,
            "state": state,
            "deltas": format_deltas(previous, state) if previous else [],
        }
        # Drop redo tail when a new live change lands after undo.
        cursor = int(data.get("cursor", len(data["history"]) - 1))
        if 0 <= cursor < len(data["history"]) - 1 and kind in {"checkpoint", "snapshot", "restore"}:
            data["history"] = data["history"][: cursor + 1]
        data["history"].append(entry)
        if len(data["history"]) > MAX_HISTORY:
            data["history"] = data["history"][-MAX_HISTORY:]
        data["cursor"] = len(data["history"]) - 1
        return entry

    def _sync_current(self, frame: dict, data: dict) -> dict:
        current = capture_state(self.engine, frame["id"])
        if not data["history"]:
            self._append_history(data, label="Opened", kind="checkpoint", state=current)
            return current
        cursor = int(data.get("cursor", len(data["history"]) - 1))
        cursor = max(0, min(cursor, len(data["history"]) - 1))
        recorded = data["history"][cursor].get("state") or {}
        if state_fingerprint(current) != state_fingerprint(recorded):
            self._append_history(data, label="Current edit", kind="checkpoint", state=current)
        return current

    def list_frame(self, frame_id: str) -> dict:
        frame = self._require_frame(frame_id)
        path = self._path(str(frame.get("shoot_id")), frame_id)
        with _lock_for(path):
            data = self._load(frame)
            current = self._sync_current(frame, data)
            self._save(frame, data)
        return self._public(data, current)

    def save_snapshot(self, frame_id: str, name: object) -> dict:
        frame = self._require_frame(frame_id)
        title = clean_name(name)
        path = self._path(str(frame.get("shoot_id")), frame_id)
        with _lock_for(path):
            data = self._load(frame)
            self._sync_current(frame, data)
            current = capture_state(self.engine, frame_id)
            snapshot = {
                "id": uuid.uuid4().hex,
                "name": title,
                "created_at": _now(),
                "updated_at": _now(),
                "state": current,
            }
            data["snapshots"].append(snapshot)
            self._append_history(
                data,
                label=f"Saved {title}",
                kind="snapshot",
                state=current,
                snapshot_id=snapshot["id"],
            )
            self._save(frame, data)
        return {"snapshot": self._public_snapshot(snapshot), **self._public(data, current)}

    def rename_snapshot(self, frame_id: str, snapshot_id: str, name: object) -> dict:
        frame = self._require_frame(frame_id)
        title = clean_name(name)
        path = self._path(str(frame.get("shoot_id")), frame_id)
        with _lock_for(path):
            data = self._load(frame)
            snapshot = self._find_snapshot(data, snapshot_id)
            previous = snapshot["name"]
            snapshot["name"] = title
            snapshot["updated_at"] = _now()
            current = capture_state(self.engine, frame_id)
            self._append_history(
                data,
                label=f"Renamed {previous} to {title}",
                kind="rename",
                state=current,
                snapshot_id=snapshot_id,
            )
            self._save(frame, data)
        return {"snapshot": self._public_snapshot(snapshot), **self._public(data, current)}

    def delete_snapshot(self, frame_id: str, snapshot_id: str) -> dict:
        frame = self._require_frame(frame_id)
        path = self._path(str(frame.get("shoot_id")), frame_id)
        with _lock_for(path):
            data = self._load(frame)
            snapshot = self._find_snapshot(data, snapshot_id)
            data["snapshots"] = [item for item in data["snapshots"] if item.get("id") != snapshot_id]
            current = capture_state(self.engine, frame_id)
            self._append_history(
                data,
                label=f"Deleted {snapshot.get('name')}",
                kind="delete",
                state=current,
                snapshot_id=snapshot_id,
            )
            self._save(frame, data)
        return self._public(data, current)

    def restore_snapshot(self, frame_id: str, snapshot_id: str) -> dict:
        frame = self._require_frame(frame_id)
        path = self._path(str(frame.get("shoot_id")), frame_id)
        with _lock_for(path):
            data = self._load(frame)
            snapshot = self._find_snapshot(data, snapshot_id)
            current = capture_state(self.engine, frame_id)
            self._append_history(
                data,
                label=f"Before restore: {snapshot.get('name')}",
                kind="checkpoint",
                state=current,
            )
            restored = apply_state(self.engine, frame_id, snapshot.get("state") or {})
            self._append_history(
                data,
                label=f"Restored {snapshot.get('name')}",
                kind="restore",
                state=restored,
                snapshot_id=snapshot_id,
            )
            self._save(frame, data)
        return {"restored": True, "state": restored, **self._public(data, restored)}

    def restore_history(self, frame_id: str, entry_id: str) -> dict:
        frame = self._require_frame(frame_id)
        path = self._path(str(frame.get("shoot_id")), frame_id)
        with _lock_for(path):
            data = self._load(frame)
            entry = next((item for item in data["history"] if item.get("id") == entry_id), None)
            if not entry:
                raise KeyError(entry_id)
            current = capture_state(self.engine, frame_id)
            if state_fingerprint(current) != state_fingerprint(entry.get("state") or {}):
                self._append_history(
                    data,
                    label=f"Before restore: {entry.get('label')}",
                    kind="checkpoint",
                    state=current,
                )
                restored = apply_state(self.engine, frame_id, entry.get("state") or {})
            else:
                restored = current
            index = next(i for i, item in enumerate(data["history"]) if item.get("id") == entry_id)
            data["cursor"] = index
            self._save(frame, data)
        return {"restored": True, "state": restored, **self._public(data, restored)}

    def undo(self, frame_id: str) -> dict:
        return self._step(frame_id, -1, "Undo")

    def redo(self, frame_id: str) -> dict:
        return self._step(frame_id, 1, "Redo")

    def _step(self, frame_id: str, direction: int, label: str) -> dict:
        frame = self._require_frame(frame_id)
        path = self._path(str(frame.get("shoot_id")), frame_id)
        with _lock_for(path):
            data = self._load(frame)
            cursor = int(data.get("cursor", len(data["history"]) - 1))
            current = capture_state(self.engine, frame_id)
            recorded = (data["history"][cursor].get("state") or {}) if data["history"] and 0 <= cursor < len(data["history"]) else {}
            if data["history"] and state_fingerprint(current) != state_fingerprint(recorded):
                # A live edit after undo becomes the new tip and drops the redo tail.
                self._append_history(data, label="Current edit", kind="checkpoint", state=current)
                cursor = int(data.get("cursor", len(data["history"]) - 1))
            target = cursor + direction
            if target < 0 or target >= len(data["history"]):
                raise ValueError("Nothing to undo." if direction < 0 else "Nothing to redo.")
            entry = data["history"][target]
            restored = apply_state(self.engine, frame_id, entry.get("state") or {})
            data["cursor"] = target
            self._save(frame, data)
        public = self._public(data, restored)
        public["step"] = label
        public["state"] = restored
        return public

    def audit_shoot(self, shoot_id: str) -> dict:
        shoot = self.engine.get_shoot(shoot_id)
        if not shoot:
            raise KeyError(shoot_id)
        frames = self.engine.list_frames(shoot_id)
        predictions = self.engine.predictions_for(shoot_id)
        consistency = None
        try:
            consistency = self.engine.consistency(shoot_id)
        except Exception:
            consistency = None
        return audit_from_records(
            frames,
            predictions,
            shoot_id=shoot_id,
            shoot_name=str(shoot.get("name") or ""),
            consistency=consistency,
        )

    def _find_snapshot(self, data: dict, snapshot_id: str) -> dict:
        for item in data.get("snapshots") or []:
            if item.get("id") == snapshot_id:
                return item
        raise KeyError(snapshot_id)

    def _public_snapshot(self, snapshot: dict) -> dict:
        state = snapshot.get("state") or {}
        return {
            "id": snapshot.get("id"),
            "name": snapshot.get("name"),
            "created_at": snapshot.get("created_at"),
            "updated_at": snapshot.get("updated_at"),
            "rating": state.get("rating"),
            "pick": state.get("pick"),
            "label": state.get("label"),
            "slider_values": state.get("slider_values") or slider_map(state.get("sliders")),
        }

    def _public_history(self, entry: dict, current: bool) -> dict:
        return {
            "id": entry.get("id"),
            "at": entry.get("at"),
            "label": entry.get("label"),
            "kind": entry.get("kind"),
            "snapshot_id": entry.get("snapshot_id"),
            "deltas": entry.get("deltas") or [],
            "current": current,
        }

    def _public(self, data: dict, current: dict) -> dict:
        cursor = int(data.get("cursor", len(data.get("history") or []) - 1))
        history = data.get("history") or []
        return {
            "frame_id": data.get("frame_id"),
            "shoot_id": data.get("shoot_id"),
            "current": {
                "rating": current.get("rating"),
                "pick": current.get("pick"),
                "label": current.get("label"),
                "slider_values": current.get("slider_values") or {},
            },
            "snapshots": [self._public_snapshot(item) for item in data.get("snapshots") or []],
            "history": [
                self._public_history(item, index == cursor) for index, item in enumerate(history)
            ],
            "cursor": cursor,
            "can_undo": cursor > 0,
            "can_redo": 0 <= cursor < len(history) - 1,
        }
