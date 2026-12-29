"""Offline paired comparison. Only the score step reads held-out Lightroom labels."""
import argparse
import csv
import secrets
import xml.etree.ElementTree as ET
import hashlib
import json
import math
from pathlib import Path
import shutil
from statistics import mean, median
from tempfile import TemporaryDirectory

from .raw_decode import content_hash, RAW_SUFFIXES
from .training_edits import local_file, read_sidecar
from .xmp import parse_xmp_sliders, find_sidecar

CONTROLS = ("Exposure2012", "Temperature", "Tint", "Texture", "Clarity2012",
            "Highlights2012", "Shadows2012", "CropAngle")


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


def predict(held, output, training=None):
    from .service import Engine
    from .brains import shipped_brain_dir
    held, output = held.resolve(), output.resolve()
    training = training.resolve() if training else None
    if output.is_relative_to(held) or (training and output.is_relative_to(training)):
        raise ValueError("Choose a new output directory outside the source folders.")
    testing = _split(training, held)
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
        for arm in (["default", "personal"] if training else ["default"]):
            version = shipped
            if arm == "personal":
                trained = engine.train_personal_style(str(training))
                version = trained["version"]
                lock["training_rows"] = trained["rows"]
            job = engine.create_job("edit", sid)
            result = engine.edit(sid, "ey", None, job["id"], profile_version=version)
            engine.finish_job(job["id"], result)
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
            lock["arms"][arm] = {"version": version, "hashes": hashes}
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
    """Randomize the two arms for local visual review without revealing target edits."""
    from .xmp import NAMESPACES, _description, _register, _serialize
    _, testing, packets = _verified(held, output, receipt)
    if set(packets) != {"default", "personal"}:
        raise ValueError("Blind comparisons require both editing profiles.")
    root = output/"review"
    root.mkdir(mode=0o700)
    for side in ("A", "B"):
        (root/side).mkdir()
    mapping = {}
    _register()
    private = "{"+NAMESPACES["aos"]+"}"
    with (root/"choices.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["image", "prefer", "deliver_A", "deliver_B"])
        for name in testing:
            arms = ["default", "personal"]
            if secrets.randbits(1):
                arms.reverse()
            mapping[name] = arms
            for side, arm in zip(("A", "B"), arms):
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
            writer.writerow([name, "", "", ""])
    data = json.dumps(mapping, sort_keys=True).encode()
    (output/"private-order.json").write_bytes(data)
    return _digest(data)


def tally(output, receipt):
    key = (output/"private-order.json").read_bytes()
    if receipt != _digest(key):
        raise ValueError("Ballot key changed.")
    mapping = json.loads(key)
    summary = {"default": 0, "personal": 0, "tie": 0, "neither": 0,
               "deliver_default": 0, "deliver_personal": 0}
    with (output/"review"/"choices.csv").open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            arms = mapping.pop(row.get("image"), None)
            preference = (row.get("prefer") or "").strip().lower()
            votes = [(row.get("deliver_"+side) or "").strip().lower() for side in "AB"]
            if not arms or preference not in ("a", "b", "tie", "neither") or not set(votes) <= {"yes", "no"}:
                raise ValueError("Check for missing, invalid or repeated votes.")
            summary[arms["ab".index(preference)] if preference in ("a", "b") else preference] += 1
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
        else:
            cmd.add_argument("--receipt", required=True)
    args = parser.parse_args()
    if args.mode == "predict":
        print(predict(args.held, args.output, args.training))
    elif args.mode == "blind":
        print(blind(args.held, args.output, args.receipt))
    elif args.mode == "tally":
        print(json.dumps(tally(args.output, args.receipt), indent=2))
    else:
        print(json.dumps(score(args.held, args.output, args.receipt), indent=2))


if __name__ == "__main__":
    main()
