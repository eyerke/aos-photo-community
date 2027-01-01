"""Offline paired comparison. Only the score step reads held-out Lightroom labels."""
import argparse
import csv
import secrets
import xml.etree.ElementTree as ET
import hashlib
import json
import math
import sqlite3
from contextlib import closing
import time
from pathlib import Path
import shutil
from statistics import mean, median
from tempfile import TemporaryDirectory

from .raw_decode import content_hash, RAW_SUFFIXES
from .training_edits import local_file, read_sidecar
from .xmp import parse_xmp_sliders, find_sidecar

CONTROLS = ("Exposure2012", "Temperature", "Tint", "Texture", "Clarity2012",
            "Highlights2012", "Shadows2012", "Contrast2012", "Vibrance", "CropAngle")


def _inventory(folder):
    result, stems = {}, set()
    for raw in sorted(folder.rglob("*")):
        if raw.name.startswith(".") or raw.suffix.lower() not in RAW_SUFFIXES:
            continue
        if not local_file(raw):
            raise ValueError("Use complete local RAW files only.")
        stem = (raw.parent, raw.stem.casefold())
        if stem in stems:
            raise ValueError("Multiple originals share a sidecar name.")
        stems.add(stem)
        digest = content_hash(raw)
        if digest in result:
            raise ValueError("Repeated RAW in a pilot set.")
        result[digest] = raw
    if not result:
        raise ValueError("No local RAW originals found.")
    return result


def _split(training, held):
    testing = _inventory(held)
    if training:
        if training.is_relative_to(held) or held.is_relative_to(training):
            raise ValueError("Provide separate shoot folders.")
        if testing.keys() & _inventory(training).keys():
            raise ValueError("A validation RAW also appears in training.")
    return testing


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _probe_preferences(engine, flow, calibration, tmp, style):
    # Deliberately scripted. This exercises the approval path without implying
    # these choices are a photographer's or consulting the held-out labels.
    folder = Path(tmp)/"calibration"
    folder.mkdir()
    originals = _inventory(calibration)
    if not 2 <= len(originals) <= 6:
        raise ValueError("Choose two to six independent calibration RAWs.")
    for identity, path in originals.items():
        copy = folder/(identity.split(":")[1]+path.suffix)
        shutil.copyfile(path, copy)
        if content_hash(copy) != identity:
            raise ValueError("Calibration original changed.")
    job = engine.create_job("import")
    imported = engine.import_folder(str(folder), "Scripted calibration", job["id"])
    engine.finish_job(job["id"], imported)
    sid = imported["shoot_id"]
    frames = [f["id"] for f in engine.list_frames(sid)]
    data = dict(style=style, samples=frames, frame_ids=frames, consent=True, axis="Contrast2012")
    lo, hi = (flow.preview(sid, dict(data, mode=k)) for k in ("less", "more"))
    result = flow.preview(sid, dict(data, mode="proposal", votes={f: 1 for f in frames},
                                    less=lo["token"], more=hi["token"]))
    flow.preferences(sid, dict(action="save", approve=True, revision=0, token=result["token"]))


def _native_checks(prediction):
    from PIL import Image
    import numpy as np
    with Image.open(prediction["after_path"]) as im:
        rgb = np.asarray(im.convert("RGB"))
    return dict(metered_faces=prediction["sliders"][0].get("starter", {}).get("faces"),
                white_fraction=float(np.mean(rgb.min(axis=2) >= 254)),
                black_fraction=float(np.mean(rgb.max(axis=2) <= 1)),
                warning=prediction.get("guardrails", []))


def _approved_preference(snapshot, version, testing, model, preset):
    """Only read an explicitly selected, offline pilot snapshot. Never open a live library."""
    from .first_edit import AXES, REVISION, prefs
    path = snapshot.resolve(strict=True)
    if not local_file(path) or any(Path(str(path)+suffix).exists() for suffix in ("-wal", "-journal")):
        raise ValueError("Choose a complete, closed local pilot snapshot.")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        saved = prefs(conn)
        selected = next((v for v in saved["versions"] if v["id"] == version), None)
        if not selected or version != saved["active"]:
            raise ValueError("Choose the active, explicitly approved version.")
        if selected["engine"] != REVISION or selected["model"] != model or selected["preset"] != preset:
            raise ValueError("Use the approved version's original model and starting look.")
        source = dict(conn.execute("SELECT id,file_hash FROM frames WHERE shoot_id=?", (selected["shoot"],)))
    if (not source or not all(k and k.startswith("sha256:") for k in source.values())
            or set(testing).intersection(source.values())):
        raise ValueError("Keep the entire calibration shoot separate from the test.")
    changes = selected["changes"]
    if len(changes) != 1 or not set(changes) <= AXES.keys():
        raise ValueError("Expected a single approved preference.")
    axis, amount = next(iter(changes.items()))
    votes = [v for v in selected["evidence"] if v["vote"]]
    if (abs(amount) != AXES[axis]//2 or any(v["vote"]*amount <= 0 for v in votes)
            or any(v["frame"] not in source for v in votes)
            or len({source[v["frame"]] for v in votes}) < 2
            or len({v["group"] for v in votes if v["group"] is not None}) < 2):
        raise ValueError("Insufficient independent evidence in the approved version.")
    # Neither the manifest nor temporary library needs local photo IDs or votes.
    return dict(id=version, engine=REVISION, model=model, preset=preset, changes=changes)


def predict(held, output, training=None, *, starter_probe=None, style="natural",
            approved_snapshot=None, approved_version=None):
    from .service import Engine
    from .brains import shipped_brain_dir
    from .first_edit import FirstEdit, PREF_KEY, REVISION
    if sum(bool(v) for v in (training, starter_probe, approved_snapshot)) > 1:
        raise ValueError("Run one comparison at a time.")
    if (approved_snapshot is None) != (approved_version is None):
        raise ValueError("Specify both an approved pilot snapshot and version.")
    calibration = starter_probe.resolve() if starter_probe else None
    held, output = held.resolve(), output.resolve()
    training = training.resolve() if training else None
    if output.is_relative_to(held) or (training and output.is_relative_to(training)):
        raise ValueError("Choose a new output directory outside the source folders.")
    if calibration and output.is_relative_to(calibration):
        raise ValueError("Choose a new output directory outside the calibration folder.")
    testing = _split(training or calibration, held)
    output.mkdir(mode=0o700)
    lock = {"arms": {}, "training_rows": 0}
    with TemporaryDirectory(prefix="photo-pilot-") as tmp:
        originals = Path(tmp)/"originals"
        originals.mkdir()
        for identity, path in testing.items():
            copy = originals/(identity.split(":")[1]+path.suffix)
            shutil.copyfile(path, copy)
            if content_hash(copy) != identity:
                raise ValueError("Original changed while preparing the pilot.")
        engine = Engine(Path(tmp)/"library")
        job = engine.create_job("import")
        imported = engine.import_folder(str(originals), "Pilot", job["id"])
        engine.finish_job(job["id"], imported)
        sid = imported["shoot_id"]
        frames = engine.list_frames(sid)
        if (len(frames) != len(testing) or any(f.get("inbound_json") for f in frames)
                or {f["file_hash"] for f in frames} != set(testing)):
            raise ValueError("Import incomplete or contaminated by existing settings.")
        shipped = json.loads((shipped_brain_dir()/"manifest.json").read_text())["version"]
        arms = ["default", "personal"] if training else ["default"]
        if calibration or approved_snapshot:
            flow = FirstEdit(engine)
            if calibration:
                _probe_preferences(engine, flow, calibration, tmp, style)
                changes, version_id, third = {"Contrast2012": 6}, 1, "scripted"
            else:
                preset = engine.presets.get(style)
                approved = _approved_preference(approved_snapshot, approved_version, testing,
                                                shipped, style+"@"+preset["version"])
                changes, version_id, third = approved["changes"], approved_version, "approved"
                engine.db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)",
                                  (PREF_KEY, json.dumps(dict(active=None, revision=1, versions=[approved]))))
            lock["starter_probe"] = dict(version=REVISION, style=style, scripted=bool(calibration),
                                         changes=changes, version_id=version_id)
            arms = ["first", third, "default"]
        for arm in arms:
            version = shipped
            if arm == "personal":
                trained = engine.train_personal_style(str(training))
                version = trained["version"]
                lock["training_rows"] = trained["rows"]
            start = time.monotonic()
            if arm in ("first", "scripted", "approved"):
                ids = [f["id"] for f in frames]
                options = dict(mode="saved", version=version_id) if arm != "first" else {}
                proof = flow.preview(sid, dict(style=style, samples=ids[:6], frame_ids=ids, **options))
                plan = flow.approved(sid, dict(token=proof["token"], approve=True, frame_ids=ids))
                result = flow.apply(plan, engine.create_job("first-edit", sid)["id"])
            else:
                job = engine.create_job("edit", sid)
                result = engine.edit(sid, "ey", None, job["id"], profile_version=version)
                engine.finish_job(job["id"], result)
            elapsed = time.monotonic()-start
            checks = {}
            folder = output/arm
            folder.mkdir()
            hashes = {}
            for frame in engine.list_frames(sid):
                if engine.prediction(frame["id"])["model_version"] != version:
                    raise ValueError("Expected a new prediction for every frame.")
                data = engine.write_xmp(sid, delivery_frame=frame)["text"].encode()
                name = Path(frame["path"]).stem
                (folder/(name+".xmp")).write_bytes(data)
                hashes[name] = _digest(data)
                if calibration or approved_snapshot:
                    checks[name] = dict(camera=frame["camera"], iso=frame["iso"],
                                        faces=len(frame.get("faces", [])),
                                        **_native_checks(engine.prediction(frame["id"])))
            lock["arms"][arm] = {"version": version, "hashes": hashes}
            if calibration or approved_snapshot:
                lock["arms"][arm].update(native=checks, engine_seconds=round(elapsed, 3))
                if arm != "default":
                    flow.undo(sid, result["batch"]["token"])
    data = json.dumps(lock, sort_keys=True).encode()
    (output/"predictions.json").write_bytes(data)
    return _digest(data)


def _metrics(rows):
    report = {}
    for name in CONTROLS:
        pairs = [(actual[name], pred.get(name)) for actual, pred in rows if name in actual]
        measured = [(a, p) for a, p in pairs if p is not None]
        errors = [abs(a-p) for a, p in measured]
        report[name] = {"labels": len(pairs), "scored": len(measured)}
        if errors:
            report[name].update(mae=round(mean(errors), 3), median=round(median(errors), 3),
                                p90=round(sorted(errors)[math.ceil(.9*len(errors))-1], 3))
        if name == "CropAngle":
            tilted = [(a, p) for a, p in measured if abs(a) >= .5]
            level = [p for a, p in measured if abs(a) <= .1]
            report[name].update(tilted=len(tilted), improved=sum(abs(a-p) < abs(a) for a, p in tilted),
                                level=len(level), false_turns=sum(abs(p) >= .3 for p in level))
    return report


def _verified(held, output, receipt):
    data = (output/"predictions.json").read_bytes()
    if receipt != _digest(data):
        raise ValueError("Prediction receipt does not match.")
    lock = json.loads(data)
    testing = {key.split(":")[1]: raw for key, raw in _inventory(held).items()}
    packets = {}
    for arm, batch in lock["arms"].items():
        if batch["hashes"].keys() != testing.keys():
            raise ValueError("The validation originals changed.")
        packets[arm] = {}
        for name, digest in batch["hashes"].items():
            packet = (output/arm/(name+".xmp")).read_bytes()
            if _digest(packet) != digest:
                raise ValueError("Prediction changed after locking.")
            packets[arm][name] = packet
    return lock, testing, packets


def score(held, output, receipt):
    lock, testing, packets = _verified(held, output, receipt)
    predictions = {}
    for arm, batch in packets.items():
        predictions[arm] = {}
        for name, packet in batch.items():
            values = parse_xmp_sliders(packet.decode())
            pred = {k: float(values[k]) for k in CONTROLS if k in values}
            # Each candidate started from an untouched RAW. Omitted angle = no rotation.
            pred.setdefault("CropAngle", 0.)
            predictions[arm][name] = pred
    targets = {}
    for name, raw in testing.items():
        sidecar = find_sidecar(raw)
        if sidecar:
            try:
                targets[name] = read_sidecar(sidecar)[0].values
            except (OSError, ValueError):
                continue
    if not targets:
        raise ValueError("No usable reference edits.")
    return {"held_out": len(testing), "usable": len(targets), "training_rows": lock["training_rows"],
            "arms": {arm: _metrics([(v, pred[k]) for k, v in targets.items()])
                     for arm, pred in predictions.items()}}


def blind(held, output, receipt):
    """Blind either a paired model trial or three entire starter galleries."""
    from .xmp import NAMESPACES, _description, _register, _serialize
    _, testing, packets = _verified(held, output, receipt)
    gallery = set(packets) in ({"first", "scripted", "default"}, {"first", "approved", "default"})
    sides = "ABC" if gallery else "AB"
    if not gallery and set(packets) != {"default", "personal"}:
        raise ValueError("Blind comparisons require both editing profiles.")
    root = output/"review"
    root.mkdir(mode=0o700)
    if gallery:
        arms = sorted(packets)
        secrets.SystemRandom().shuffle(arms)
        with (root/"gallery.csv").open("x", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["side", "attention_minutes", "approved", "required_moments", "covered_moments",
                             "render_failures", "renderer", "notes"])
            for side in sides:
                writer.writerow([side] + [""]*7)
    for side in sides:
        (root/side).mkdir()
    mapping = {}
    _register()
    private = "{"+NAMESPACES["aos"]+"}"
    with (root/"choices.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        context = ["lighting", "skin_group", "quality_notes"] if gallery else []
        writer.writerow(["image", "prefer", *("deliver_"+side for side in sides), *context])
        for name in testing:
            if not gallery:
                arms = ["default", "personal"]
                if secrets.randbits(1):
                    arms.reverse()
            mapping[name] = arms
            for side, arm in zip(sides, arms):
                doc = ET.fromstring(packets[arm][name])
                for node in doc.iter():
                    for key in list(node.attrib):
                        if key.startswith(private):
                            del node.attrib[key]
                    for child in list(node):
                        if child.tag.startswith(private):
                            node.remove(child)
                _description(doc).set(private+"PredictionId", "blind-review")
                (root/side/(name+".xmp")).write_text(_serialize(doc), encoding="utf-8")
            writer.writerow([name]+[""]*(1+len(sides)+len(context)))
    data = json.dumps(mapping, sort_keys=True).encode()
    (output/"private-order.json").write_bytes(data)
    return _digest(data)


def _gallery_results(path, order, size):
    results = {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            side = row.get("side")
            try:
                if side not in ("A","B","C"):
                    raise ValueError
                arm = order["ABC".index(side)]
                minutes = float(row["attention_minutes"])
                required, covered, failures = (int(row[k]) for k in
                    ("required_moments", "covered_moments", "render_failures"))
                approved = row["approved"].strip().lower()
                renderer = row["renderer"].strip()
                if (arm in results or not math.isfinite(minutes) or minutes <= 0 or not renderer
                        or not 0 <= covered <= required or required <= 0 or not 0 <= failures <= size
                        or approved not in ("yes", "no")):
                    raise ValueError
            except (KeyError, TypeError, AttributeError, ValueError):
                raise ValueError("Missing or invalid gallery measurements.") from None
            results[arm] = dict(attention_minutes=minutes, approved=approved=="yes",
                                minutes_per_approved_gallery=minutes if approved=="yes" else None,
                                required=required, covered=covered, render_failures=failures,
                                renderer=renderer, notes=row.get("notes"))
    if len(results)!=3 or len({r["required"] for r in results.values()}) != 1:
        raise ValueError("Use the same required moments for all three galleries.")
    return results


def tally(output, receipt):
    key = (output/"private-order.json").read_bytes()
    if receipt != _digest(key):
        raise ValueError("Ballot key changed.")
    mapping = json.loads(key)
    order = next(iter(mapping.values()))
    gallery = len(order)==3
    sides = "ABC" if gallery else "AB"
    summary = {"tie": 0, "neither": 0}
    for arm in order:
        summary[arm] = summary["deliver_"+arm] = 0
    if gallery:
        summary["gallery"] = _gallery_results(output/"review"/"gallery.csv", order, len(mapping))
        summary["conditions"] = {}
    with (output/"review"/"choices.csv").open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            arms = mapping.pop(row.get("image"), None)
            preference = (row.get("prefer") or "").strip().lower()
            votes = [(row.get("deliver_"+side) or "").strip().lower() for side in sides]
            if not arms or preference not in (*sides.lower(), "tie", "neither") or not set(votes) <= {"yes", "no"}:
                raise ValueError("Check for missing, invalid or repeated votes.")
            choice = arms[sides.lower().index(preference)] if len(preference)==1 else preference
            summary[choice] += 1
            if gallery:
                condition = " / ".join((row.get(k) or "").strip() or "unknown" for k in ("lighting","skin_group"))
                group = summary["conditions"].setdefault(condition, {"n":0, "notes":[]})
                group["n"] += 1
                group[choice] = group.get(choice, 0)+1
                if row.get("quality_notes"):
                    group["notes"].append(row["quality_notes"])
            for arm, vote in zip(arms, votes):
                summary["deliver_"+arm] += int(vote == "yes")
    if mapping:
        raise ValueError("Incomplete ballot.")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(required=True, dest="mode")
    for mode in ("predict", "score", "blind", "tally"):
        cmd = subs.add_parser(mode)
        if mode != "tally":
            cmd.add_argument("--held", required=True, type=Path)
        cmd.add_argument("--output", required=True, type=Path)
        if mode == "predict":
            cmd.add_argument("--training", type=Path)
            cmd.add_argument("--look", default="natural", choices=("natural", "clean-editorial", "warm-film"))
            cmd.add_argument("--starter-probe", type=Path, help="Separate folder of 2-6 RAWs for a scripted contrast preference")
            cmd.add_argument("--approved-snapshot", type=Path, help="Closed, consented Studio Y pilot app.db snapshot")
            cmd.add_argument("--approved-version", type=int, help="Explicitly approved active preference number")
        else:
            cmd.add_argument("--receipt", required=True)
    args = parser.parse_args()
    if args.mode == "predict":
        print(predict(args.held, args.output, args.training, starter_probe=args.starter_probe, style=args.look,
                      approved_snapshot=args.approved_snapshot, approved_version=args.approved_version))
    elif args.mode == "blind":
        print(blind(args.held, args.output, args.receipt))
    elif args.mode == "tally":
        print(json.dumps(tally(args.output, args.receipt), indent=2))
    else:
        print(json.dumps(score(args.held, args.output, args.receipt), indent=2))


if __name__ == "__main__":
    main()
