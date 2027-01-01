"""Local story selection. Never mutates capture flags, predictions or source files."""

import ctypes
import hashlib
import json
import os
import re
import sys
import threading
from collections import Counter
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .adobe_proxy import working_preview

from .look_library import features
from .portrait_desk import _replace

LOCK = threading.RLock()


@lru_cache(maxsize=1)
def classifier():
    folder = Path(
        getattr(
            sys,
            "_MEIPASS",
            Path(__file__).resolve().parents[2]
            / "src-tauri/resources/engine/_internal",
        )
    )
    return load_classifier(folder)


def load_classifier(folder):
    try:
        fn = ctypes.CDLL(str(folder / "libStudioScene.dylib")).studio_scene
        fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        fn.restype = ctypes.c_int
        return fn
    except (OSError, AttributeError):
        return None


def describe(path):
    fn = classifier()
    buf = ctypes.create_string_buffer(4096)
    tags = {"faces": 0, "tags": [], "area": 0.0}
    if fn and fn(os.fsencode(path), buf, len(buf)) == 0:
        tags = json.loads(buf.value)
        tags["vision"] = True
    with Image.open(path) as file:
        rgb = ImageOps.exif_transpose(file).convert("RGB")
        sample = features(rgb)
        pixels = np.asarray(rgb.convert("L").resize((9, 8)), dtype=np.int16)
    bits = np.packbits(pixels[:, 1:] > pixels[:, :-1])
    return dict(**tags, **sample, pattern=bits.tobytes().hex())


def chapter(item, *, diversity=False):
    tags = set(item["tags"])
    faces = item["faces"]
    if tags & {
        "dance",
        "dancing",
        "guitar",
        "musician",
        "musical_instrument",
        "concert",
        "band",
        "party",
        "performance",
    }:
        return "Celebration"
    if faces == 0 and tags & {
        "decoration",
        "flower",
        "bouquet",
        "ring",
        "cake",
        "jewelry",
        "table",
        "food",
        "flower_arrangement",
        "shoe",
        "vase",
    }:
        return "Details"
    if (
        faces == 0
        and tags
        and (
            tags
            & {
                "outdoor",
                "indoor",
                "building",
                "architecture",
                "church",
                "sky",
                "land",
                "landscape",
                "structure",
            }
        )
    ):
        return "Setting"
    # Vision often emits celebration, ceremony and wedding together for a
    # gown anywhere in the day. Require a second, independent scene cue.
    ceremony_context = tags & {
        "arch",
        "altar",
        "aisle",
        "chapel",
        "church",
        "pew",
        "podium",
        "officiant",
    } or {"bench", "interior_room"}.issubset(tags)
    if not diversity and ceremony_context and tags & {"ceremony", "wedding"}:
        return "Ceremony"
    if faces >= 4:
        return "Together"
    if 1 <= faces <= 3 and item["area"] > 0.009:
        return "Portraits"
    # A wedding cue remains useful for visual variety even when there is
    # insufficient evidence to name the specific event in the UI.
    if diversity and tags & {"ceremony", "wedding"}:
        return "Wedding"
    return "Moments"


def paths(engine, frame, *, refresh=True):
    pred = engine.db.query_one(
        "SELECT after_path FROM predictions WHERE frame_id=? AND shoot_id=?",
        (frame["id"], frame["shoot_id"]),
    )
    if refresh and pred and not pred["after_path"]:
        pred = engine.review_prediction(frame["id"])
        if not pred or not pred.get("after_path"):
            raise ValueError("The current edit needs a fresh preview.")
    for p in [pred["after_path"]] if pred else [working_preview(frame.get("preview_path"))]:
        if not p:
            continue
        file = Path(p).resolve()
        if file.is_relative_to(engine.root.resolve()) and file.is_file():
            return file
    raise ValueError("Wait for this photo to finish rendering.")


def scored(frame, data, order):
    score = (frame.get("rating") or 0) * 0.22 + (0.4 if frame.get("pick") == 1 else 0.0)
    score -= (
        1.45 * bool(frame.get("blur"))
        + 1.6 * (frame.get("eyes") == "closed")
        + 1.2 * bool(frame.get("duplicate_of"))
    )
    score -= 2.4 * max(0, data["high"] - 0.09) + max(0, 0.14 - data["light"])
    score += min(0.35, data["contrast"]) + min(0.32, data["area"] * 12)
    return {
        "id": frame["id"],
        "filename": frame["filename"],
        "time": frame.get("captured_at"),
        "group": frame.get("group_id"),
        "scene": frame.get("scene_id"),
        "order": order,
        "role": chapter(data),
        "variety": chapter(data, diversity=True),
        "score": round(score, 4),
        "pattern": data["pattern"],
        "tags": data["tags"][:7],
        "vision": data.get("vision", False),
    }


def sequence(candidates, count):
    """Use equal-time-order neighborhoods, reward complementary shots, penalize repeats."""
    if type(count) != int or not 1 <= count <= 100 or not candidates:
        raise ValueError("Choose 1–100 photos from a shoot with usable previews.")
    count = min(count, len(candidates))
    roles, groups, scenes = Counter(), Counter(), Counter()
    chosen = []
    for i in range(count):
        a = i * len(candidates) // count
        b = (i + 1) * len(candidates) // count
        near = candidates[a:b]

        def merit(item, i=i, near=near):
            role = item.get("variety", item["role"])
            repeated = min(
                (
                    (int(item["pattern"], 16) ^ int(last["pattern"], 16)).bit_count()
                    for last in chosen[-6:]
                ),
                default=64,
            )
            penalty = 1.9 * (item["group"] and groups[item["group"]] or 0)
            penalty += 0.3 * (item["scene"] and scenes[item["scene"]] or 0)
            penalty += max(0, 12 - repeated) * 0.16
            bonus = 0.9 / (1 + roles[role]) + 0.45 * bool(
                chosen and chosen[-1].get("variety", chosen[-1]["role"]) != role
            )
            if i == count - 1 and count > 3:
                bonus += (
                    0.65
                    * (item["order"] - near[0]["order"])
                    / max(1, near[-1]["order"] - near[0]["order"])
                )
            if i == 0 and role == "Setting":
                bonus += 1.5
            return item["score"] + bonus - penalty

        winner = max(near, key=merit)
        roles[winner.get("variety", winner["role"])] += 1
        groups[winner["group"]] += 1
        scenes[winner["scene"]] += 1
        chosen.append(winner)
    return chosen


def storage(engine, sid):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", sid) or not engine.db.query_one(
        "SELECT id FROM shoots WHERE id=?", (sid,)
    ):
        raise ValueError("Reopen this shoot.")
    folder = engine.root / "Stories" / sid
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def read(engine, sid):
    path = storage(engine, sid) / "story.json"
    with LOCK:
        return (
            json.loads(path.read_bytes())
            if path.is_file()
            else {"version": 0, "frames": []}
        )


def verify_group(engine, sid, members, source, version):
    """An explicit subset may shrink a live selection, never grow beyond it."""
    if source is None and version is None:
        return
    from . import shortlist_incoming

    if version is None and shortlist_incoming.is_incoming(source):
        with engine.db.transaction() as conn:
            return shortlist_incoming.verify(conn, sid, members, source)
    if not members or source not in ("story", "shortlist", "stars"):
        raise ValueError("Review the selected photos again.")
    if source == "story":
        state = read(engine, sid)
        if type(version) is not int or version != state["version"]:
            raise ValueError("Your story changed. Review it again.")
        allowed = set(state.get("selected", []))
    else:
        if version is not None:
            raise ValueError("Review this selection again.")
        field, value = ("pick", 1) if source == "shortlist" else ("rating", 5)
        allowed = {
            r["id"]
            for r in engine.db.query(
                f"SELECT id FROM frames WHERE shoot_id=? AND {field}=?", (sid, value)
            )
        }
    if not set(members).issubset(allowed):
        raise ValueError("Those photos are no longer in the set. Review it again.")


def bind_proofs(engine, sid, version, label, by_frame):
    """Internal review import. Bind one complete edition without replacing catalog previews."""
    state = read(engine, sid)
    candidates = state.get("candidates", [])
    if not candidates or version != state["version"] or not label:
        raise ValueError("Reopen the story before attaching proofs.")
    if {row["id"] for row in candidates} != set(by_frame):
        raise ValueError("A proof is required for each eligible frame.")
    folder = storage(engine, sid)
    for row in candidates:
        data = by_frame[row["id"]].read_bytes()
        with Image.open(BytesIO(data)) as image:
            if image.format != "JPEG" or max(image.size) > 4096:
                raise ValueError("Expected a review JPEG.")
            image.verify()
        key = hashlib.sha256(data).hexdigest()
        _replace(folder / f"proof-{key}.jpg", data)
        row["proof"] = key
    with LOCK:
        if read(engine, sid)["version"] != version:
            raise ValueError("The story changed during proof import.")
        state.update(version=version + 1, edition=label)
        _replace(folder / "story.json", json.dumps(state).encode())


def proof(engine, sid, fid, key):
    state = read(engine, sid)
    if not re.fullmatch("[a-f0-9]{64}", key) or not any(
        row["id"] == fid and row.get("proof") == key
        for row in state.get("candidates", [])
    ):
        raise ValueError("Reopen the story for the current proof.")
    path = storage(engine, sid) / f"proof-{key}.jpg"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Proof unavailable.")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != key:
        raise ValueError("Proof changed.")
    return data


def decorate(state):
    byid = {f["id"]: f for f in state.get("candidates", [])}
    chosen = set(state.get("selected", []))
    swaps = {new for _, new in state.get("choices", [])}
    result = []
    for key in state.get("selected", []):
        item = byid[key]
        others = sorted(
            (v for k, v in byid.items() if k not in chosen),
            key=lambda f: abs(f["order"] - item["order"]),
        )[:6]
        result.append(dict(item, alternates=others, swapped=key in swaps))
    return {
        "frames": result,
        "edition": state.get("edition"),
        "version": state["version"],
        "canUndo": bool(state.get("history")),
        "seen": state.get("seen", 0),
        "eligible": len(byid),
        "vision": state.get("vision", 0),
        "missing": state.get("missing", 0),
        "feedback": len(state.get("choices", [])),
    }


def cached(folder, p):
    stamp = p.stat()
    thumb = hashlib.sha256(
        f"{p}:{stamp.st_size}:{stamp.st_mtime_ns}".encode()
    ).hexdigest()
    cache = folder / (thumb + ".json")
    if cache.exists():
        analysis = json.loads(cache.read_bytes())
    else:
        analysis = describe(p)
        _replace(cache, json.dumps(analysis).encode())
    return analysis


def curate(engine, sid, count, version, progress=None, preview_for=None):
    folder = storage(engine, sid)
    if read(engine, sid)["version"] != version:
        raise ValueError("Story changed. Reopen it before rebuilding.")
    rows = engine.list_frames(sid, include_embeddings=False)
    rows.sort(
        key=lambda f: (
            not f.get("captured_at"),
            f.get("captured_at") or "",
            f["filename"],
            f["id"],
        )
    )
    candidates = []
    missing = 0
    for i, f in enumerate(rows):
        if progress:
            progress(i, len(rows))
        if f.get("misfire") or f.get("pick") == -1:
            continue
        try:
            p = preview_for(f) if preview_for else paths(engine, f)
            analysis = cached(folder, p)
            candidates.append(scored(f, analysis, i))
        except (ValueError, OSError):
            missing += 1
    if progress:
        progress(len(rows), len(rows))
    with LOCK:
        if read(engine, sid)["version"] != version:
            raise ValueError("Story changed while processing.")
        selected = [f["id"] for f in sequence(candidates, count)]
        state = {
            "version": version + 1,
            "selected": selected,
            "candidates": candidates,
            "history": [],
            "choices": [],
            "seen": len(rows),
            "missing": missing,
            "vision": sum(f["vision"] for f in candidates),
        }
        _replace(folder / "story.json", json.dumps(state).encode())
        return decorate(state)


def revise(engine, sid, version, old, new):
    with LOCK:
        state = read(engine, sid)
        if version != state["version"] or not state.get("selected"):
            raise ValueError("Reopen this story before changing it.")
        selected = state["selected"]
        if old == "undo" and state["history"]:
            state["selected"] = state["history"].pop()
            state["choices"].pop()
        else:
            ids = {f["id"]: f for f in state["candidates"]}
            if old not in selected or new not in ids or new in selected:
                raise ValueError("Choose a different photo in this shoot.")
            frame = engine.get_frame(new)
            if (
                not frame
                or frame["shoot_id"] != sid
                or frame.get("pick") == -1
                or frame.get("misfire")
            ):
                raise ValueError("That photo is no longer available.")
            state["history"] = (state["history"] + [selected[:]])[-60:]
            state["choices"].append([old, new])
            selected[selected.index(old)] = new
            selected.sort(key=lambda key: ids[key]["order"])
        state["version"] += 1
        _replace(storage(engine, sid) / "story.json", json.dumps(state).encode())
        return decorate(state)
