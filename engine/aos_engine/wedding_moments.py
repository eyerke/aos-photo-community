"""Optional local CLIP wedding evidence. No downloader or access to original files."""

from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

REVISION = "6b7c523703ae26e39be4b03774966f8571c7f523"
FILES = {
    "vision_model.onnx": "fd6e1402a588279d1723c7534d4bcba5bc0b14b47dfab0e46f8c47b8270d7d40",
    "text_model.onnx": "3f6571f5bad13a97c469c1622e1cfc4d9aef78b79fdbfcff804ca357bfada8cc",
    "merges.txt": "9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a",
    "vocab.json": "5047b556ce86ccaf6aa22b3ffccfc52d391ea4accdab9c2f2407da5b742d4363",
}
# Two descriptions per visual concept. Generic competitors let the model abstain.
PROMPTS = {
    "Rings": ("close up of wedding rings", "wedding bands and a ring box"),
    "Personal details": ("wedding shoes and accessories", "wedding invitation stationery and jewelry"),
    "Flowers": ("a close up of a bridal bouquet", "arrangements of wedding flowers"),
    "Attire": ("a wedding dress hanging up", "a suit or bridal gown on a hanger"),
    "Hair and makeup": ("a makeup artist getting a bride ready", "a bride having her hair done"),
    "Getting dressed": ("helping a bride get dressed", "people fastening a wedding dress"),
    "Suit details": ("pinning a boutonniere to a suit", "a groom adjusting his tie or cufflinks"),
    "Venue": ("the outside of a wedding venue", "an establishing photograph of a building"),
    "Reception details": ("a decorated wedding reception table", "wedding decorations and place settings"),
    "First look": ("a groom turning to see his bride", "a bride approaching a groom from behind"),
    "Embrace": ("wedding guests hugging", "a candid emotional embrace at a wedding"),
    "Couple": ("a posed wedding portrait of a couple", "newlyweds posing together"),
    "Portrait": ("a bridal portrait of one person", "one person posing for a wedding portrait"),
    "Group": ("a posed family group photo", "a wedding party standing in a row facing the camera"),
    "Processional": ("walking down the wedding aisle", "a wedding processional between seated guests"),
    "Ceremony": ("a wedding ceremony with an officiant", "a couple exchanging vows at the altar"),
    "Hands and rings": ("close up of hands exchanging rings", "a couple holding hands during their vows"),
    "Kiss": ("a bride and groom kissing", "a wedding couple sharing a kiss"),
    "Signing": ("signing a wedding register", "a person writing with a pen in a guest book"),
    "Guests": ("candid wedding guests chatting", "people socializing at a wedding"),
    "Reaction": ("laughing wedding guests reacting", "wedding guests looking emotional or crying"),
    "Toast": ("a wedding guest giving a speech with a microphone", "someone raising a glass for a toast"),
    "Cake": ("a close up of the wedding cake", "a couple cutting their wedding cake"),
    "Dance together": ("two people slow dancing", "a couple sharing a first dance"),
    "Dance floor": ("guests dancing at a party", "a crowded dance floor at a wedding reception"),
    "Send off": ("people holding sparklers in a line", "a couple walking through a wedding send off"),
    "Other": ("an ordinary snapshot", "an empty floor or a blurry photo"),
}
# Do not promote a generic scene or a posed repeat as a missing event.
EVENTS = set(PROMPTS) - {"Other", "Guests", "Group", "Couple", "Portrait", "Venue",
                         "Reception details", "Flowers", "Personal details", "Dance floor"}


def model_dir(engine):
    return engine.root / "models" / "wedding-moments"


def verify(folder):
    for file, expected in FILES.items():
        path = folder / file
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("Install the local wedding model first.")
        with path.open("rb") as f:
            digest = hashlib.sha256()
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError("Wedding model checksum mismatch.")


def tokens(folder, texts):
    """CLIP BPE restricted to the bundled lowercase English prompt vocabulary."""
    vocab = json.loads((folder / "vocab.json").read_bytes())
    merges = (folder / "merges.txt").read_text().splitlines()[1:]
    ranks = {tuple(row.split()): i for i, row in enumerate(merges)}
    batch = np.zeros((len(texts), 77), dtype=np.int64)
    for i, text in enumerate(texts):
        if not re.fullmatch("[a-z ]+", text):
            raise ValueError("Unsupported prompt")
        ids = [49406]
        for word in text.split():
            parts = list(word)
            parts[-1] += "</w>"
            while len(parts) > 1:
                pair = min(zip(parts, parts[1:]), key=lambda p: ranks.get(p, float("inf")))
                if pair not in ranks:
                    break
                result = []
                j = 0
                while j < len(parts):
                    if tuple(parts[j:j+2]) == pair:
                        result.append("".join(pair))
                        j += 2
                    else:
                        result.append(parts[j])
                        j += 1
                parts = result
            ids.extend(vocab[t] for t in parts)
        ids.append(49407)
        batch[i, :len(ids)] = ids
    return batch


def unit(rows):
    norm = np.linalg.norm(rows, axis=-1, keepdims=True)
    if not np.isfinite(norm).all() or (norm < 1e-8).any():
        raise ValueError("Missing model features")
    return rows / norm


class Model:
    def __init__(self, folder):
        import onnxruntime as ort
        verify(folder)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3

        def session(name):
            return ort.InferenceSession(str(folder / name), opts, providers=["CPUExecutionProvider"])

        text = session("text_model.onnx")
        ids = tokens(folder, [s for pair in PROMPTS.values() for s in pair])
        encoded = text.run(["text_embeds"], {"input_ids": ids})[0]
        self.labels = unit(unit(encoded).reshape(len(PROMPTS), 2, -1).mean(axis=1))
        del text
        self.vision = session("vision_model.onnx")

    def scores(self, path):
        with Image.open(path) as source:
            rgb = ImageOps.exif_transpose(source).convert("RGB")
            view = ImageOps.fit(rgb, (224, 224), Image.Resampling.BICUBIC)
        pixels = np.asarray(view, np.float32) / 255
        pixels -= (0.48145466, 0.4578275, 0.40821073)
        pixels /= (0.26862954, 0.26130258, 0.27577711)
        embedding = self.vision.run(["image_embeds"], {"pixel_values": pixels.transpose(2, 0, 1)[None]})[0]
        return (self.labels @ unit(embedding)[0]).tolist()


def clock(value):
    try:
        dt = datetime.fromisoformat(value).replace(tzinfo=None)
        return (dt - datetime.min).total_seconds()
    except (TypeError, ValueError):
        return None


def annotate(signals, scores, clocks):
    """Independent visual support first. Time neighbors can corroborate, never invent."""
    labels = list(PROMPTS)
    evidence = defaultdict(list)
    for fid, values in scores.items():
        order = np.argsort(values)
        name = labels[order[-1]]
        best = values[order[-1]]
        gap = best - values[order[-2]]
        signals[fid].update(moment=None, support="uncertain")
        if name == "Other" or best < .245 or gap < .006:
            continue
        evidence[name].append((fid, best, gap))
    for name, candidates in evidence.items():
        ticks = sorted(clocks[fid] for fid, _, _ in candidates if clocks.get(fid) is not None)
        for fid, score, gap in candidates:
            t = clocks.get(fid)
            nearby = t is not None and bisect_right(ticks, t+45) - bisect_left(ticks, t-45) > 1
            if (nearby and score >= .255) or (gap >= .018 and score >= .265):
                signals[fid].update(moment=name, support="sequence" if nearby else "single")


def select(frames, eligible, required, selected, warnings, times, signals):
    """Recover unrepresented event sequences using only redundant representatives."""
    by_id = {f["id"]: f for f in frames}
    clocks = {i: clock(f.get("captured_at")) for i, f in by_id.items()}
    usable = {f["id"] for f in eligible if f["id"] not in warnings and not f.get("blur")}
    usable = {i for i in usable if clocks[i] is not None and i in signals
              and not signals[i]["texture"] and not signals[i]["soft"]}
    original = set(selected)
    protected = set(required)
    by_label = defaultdict(list)
    for i, f in by_id.items():
        label = signals.get(i, {}).get("moment")
        if label and clocks[i] is not None and (i in usable or i in original):
            by_label[label].append(i)
    # Treat multiple views of a continuous action as one opportunity. Split on
    # a pause or after three minutes so a recurring event can appear again.
    episodes = {}
    for label, ids in by_label.items():
        previous = None
        for i in sorted(ids, key=lambda k: (clocks[k], k)):
            t = clocks[i]
            if previous is None or t - previous > 45 or t - start >= 180:
                start = t
            episodes[i] = label, start
            previous = t
    candidates = defaultdict(list)
    for i in usable - original:
        if i in episodes and episodes[i][0] in EVENTS:
            candidates[episodes[i]].append(i)

    def candidate_key(i):
        f = by_id[i]
        return (signals[i]["support"] != "sequence", f.get("eyes") != "open",
                -f["cull_score"], f["filename"], i)

    def review_only(i):
        # Preserve intentional night photography for human review. Do not
        # automatically spend a slot on an almost invisible subject.
        from .features import FEATURE_NAMES
        f = by_id[i]
        values = f.get("features_json") or []
        if f.get("exposure_badge") in ("underexposed", "overexposed"):
            return True
        if len(values) < 4:
            return True
        mid, high = (values[FEATURE_NAMES.index(k)] for k in ("p50", "p95"))
        return mid < .10 and high < .40

    represented = {episodes[i] for i in selected if i in episodes}
    missing = sorted((min(ids, key=lambda i: (review_only(i), candidate_key(i))) for ep, ids in candidates.items()
                      if ep not in represented), key=candidate_key)
    # Spend scarce coverage slots across event types before repeating them.
    # Keep existing technical ordering within each type.
    frequency = Counter(episodes[i][0] for i in selected if i in episodes)
    order = Counter()
    priority = {}
    for i in missing:
        label = episodes[i][0]
        priority[i] = order[label], frequency[label], candidate_key(i)
        order[label] += 1
    missing.sort(key=priority.get)
    # Prefer a redundant same-scene view. Never release a sole period or lock.
    kept = set(selected)
    periods = Counter(times[i] for i in selected)
    clusters = defaultdict(list)
    for i in (original & usable) - protected:
        scene = by_id[i].get("scene_id")
        if scene not in (None, "") and i in episodes:
            clusters[scene, episodes[i]].append(i)
    donors = []
    for ids in clusters.values():
        if len(ids) < 2:
            continue
        anchor = min(ids, key=candidate_key)
        for i in ids:
            if i != anchor and abs(clocks[i] - clocks[anchor]) <= 8:
                donors.append(i)
    donors.sort(key=candidate_key, reverse=True)
    added, removed = [], []
    budget = min(40, len(original) // 40)
    # A fine scene segmentation can give every chosen frame a unique ID.
    # Consider a middle view only if both sides remain, each within 15s of
    # the same episode, and the incoming scene was entirely unrepresented.
    occupied = {by_id[i].get("scene_id") for i in original}
    runs = defaultdict(list)
    for i in (original & usable) - protected:
        if i in episodes and signals[i]["support"] == "sequence":
            runs[episodes[i]].append(i)
    brackets = []
    for ids in runs.values():
        ids.sort(key=lambda i: (clocks[i], i))
        for left, mid, right in zip(ids, ids[1:], ids[2:]):
            # A wider group or a cutaway can be the point of a sequence.
            a, b, c = (signals[k].get("faces", 0) for k in (left, mid, right))
            if not b or b > min(a, c):
                continue
            if (0 < clocks[mid] - clocks[left] <= 15 and 0 < clocks[right] - clocks[mid] <= 15
                    and candidate_key(mid) > min(candidate_key(left), candidate_key(right))):
                brackets.append((mid, left, right))
    brackets.sort(key=lambda entry: candidate_key(entry[0]), reverse=True)
    anchors = set()
    for i in missing:
        if len(added) >= budget:
            break
        if signals[i]["support"] != "sequence" or review_only(i):
            continue
        donor = next((j for j in donors if j in kept and j not in anchors and periods[times[j]] > 1), None)
        if donor is not None:
            donors.remove(donor)
        else:
            scene = by_id[i].get("scene_id")
            if scene is None or scene in occupied:
                continue
            bracket = next(((j, l, r) for j, l, r in brackets
                            if j in kept and j not in anchors and l in kept and r in kept
                            and periods[times[j]] > 1), None)
            if bracket is None:
                continue
            donor, left, right = bracket
            anchors.update((left, right))
            occupied.add(scene)
        removed.append(donor)
        added.append(i)
        periods[times[donor]] -= 1
        periods[times[i]] += 1
        kept.remove(donor)
        kept.add(i)
    result = [i for i in selected if i in kept] + added
    observed = Counter(signals.get(i, {}).get("moment") for i in result)
    unknown = observed.pop(None, 0)
    summary = dict(moments=dict(observed), unclassified=unknown, restored=len(added),
                   uncovered=len(missing)-len(added), measured=sum("support" in signals.get(i, {}) for i in by_id))
    labels = {i: signals[i]["moment"] for i in by_id if signals.get(i, {}).get("moment")}
    summary["coverage"] = coverage(labels, len(by_id), result)
    return result, {"labels": labels, "summary": summary, "moment_added": added, "moment_removed": removed,
                    "moment_outside": [i for i in missing if i not in kept]}


def contextualize(signals, clocks):
    """Suppress ambiguous ceremony/exit guesses. Never turn a neighbor into a speech."""
    ticks = defaultdict(list)
    for fid, signal in signals.items():
        if clocks.get(fid) is not None and signal.get("moment"):
            ticks[signal["moment"]].append(clocks[fid])
    for values in ticks.values():
        values.sort()

    def nearby(label, radius):
        values = ticks[label]
        return bisect_right(values, t + radius) - bisect_left(values, t - radius)

    for fid, signal in signals.items():
        t = clocks.get(fid)
        if t is None:
            continue
        label = signal.get("moment")
        if label == "Ceremony":
            # An arch, a formal pose or a head table can all look like vows.
            reception = nearby("Toast", 120) >= 2 or nearby("Dance together", 120) >= 2
            ritual = nearby("Hands and rings", 600) or (
                nearby("Processional", 420) >= 3 and nearby("Ceremony", 90) >= 5
            )
            if reception or not ritual:
                signal.update(moment=None, support="uncertain")
        elif label == "Send off" and nearby("Processional", 120) >= 2:
            signal.update(moment=None, support="uncertain")


# One primary label per frame. A group need not be related, and a reception
# detail is counted as a detail rather than being counted twice.
CATEGORIES = {
    "Details": ("Rings", "Personal details", "Flowers", "Attire", "Suit details", "Reception details"),
    "Setting": ("Venue",),
    "Getting ready": ("Hair and makeup", "Getting dressed"),
    "First look": ("First look",),
    "Portraits": ("Couple", "Portrait"),
    "Group portraits": ("Group",),
    "Ceremony": ("Processional", "Ceremony", "Hands and rings", "Kiss", "Signing"),
    "Candid moments": ("Embrace", "Guests", "Reaction"),
    "Reception": ("Toast", "Cake", "Dance together", "Dance floor"),
    "Send-off": ("Send off",),
}


def coverage(labels, total, selected=None):
    """Count cached evidence, including unmeasured frames in the denominator."""
    category = {name: key for key, names in CATEGORIES.items() for name in names}
    rows = {name: {"shoot": 0} for name in (*CATEGORIES, "Unclear")}
    rows["Unclear"]["shoot"] = total - len(labels)
    for label in labels.values():
        rows[category.get(label, "Unclear")]["shoot"] += 1
    if selected is not None:
        for row in rows.values():
            row["shortlist"] = 0
        for fid in selected:
            rows[category.get(labels.get(fid), "Unclear")]["shortlist"] += 1
    return rows
