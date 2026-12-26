"""Score two equal-size selections against independent photographer labels."""
import argparse
from collections import Counter
import json
from pathlib import Path


def unique(items, name):
    if not isinstance(items, list) or not items or not all(isinstance(v, str) and v.strip() for v in items):
        raise ValueError(f"Expected nonempty photo IDs in {name}")
    if len(set(items)) != len(items):
        raise ValueError(f"Duplicate photo in {name}")
    return set(items)


def score(labels, candidate, reference):
    ids = unique([row["id"] for row in labels], "labels")
    values = {row["id"]: row["label"] for row in labels}
    if set(values.values()) - {"must", "acceptable", "reject"}:
        raise ValueError("Every photo needs a must, acceptable or reject label")
    must = {name for name in ids if values[name] == "must"}
    reject = {name for name in ids if values[name] == "reject"}
    if not must or not reject:
        raise ValueError("Include must-keep and rejected photos")
    moments = {}
    for row in labels:
        moment = row.get("moment")
        if moment is not None:
            if not isinstance(moment, str) or not moment.strip():
                raise ValueError("Use a nonempty name for each required moment")
            moments.setdefault(moment, set()).add(row["id"])
    if any(not choices - reject for choices in moments.values()):
        raise ValueError("Every required moment needs a usable frame")
    selections = {"candidate": unique(candidate, "candidate"), "reference": unique(reference, "reference")}
    if len(candidate) != len(reference):
        raise ValueError("Compare equal delivery counts. Do not truncate ratings or break ties after scoring.")
    results = {"frames":len(ids), "labels":dict(Counter(values.values())), "required_moments":len(moments),
               "delivered_per_system":len(candidate)}
    for system, picks in selections.items():
        if picks - ids:
            raise ValueError(f"Unlabeled selection in {system}")
        missed = sorted(key for key, choices in moments.items() if not (choices - reject) & picks)
        results[system] = {
            "must_recall":len(must & picks) / len(must),
            "missed_must":sorted(must - picks),
            "false_keeps":len(picks & reject),
            "rejected_deliveries":sorted(picks & reject),
            "missed_moments":missed,
        }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("labels", "candidate", "reference"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(score(*(json.loads(file.read_text()) for file in
                             (args.labels, args.candidate, args.reference))), indent=2))
