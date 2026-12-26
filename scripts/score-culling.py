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


def eye_score(labels, warnings):
    """One judgment per photograph. Exclude unsure labels and report their count."""
    ids = unique([row["id"] for row in labels], "labels")
    flagged = unique(warnings, "warnings") if warnings != [] else set()
    if flagged - ids:
        raise ValueError("Unknown warning ID")
    truth = {row["id"]: row.get("eyes") for row in labels}
    if set(truth.values()) - {"clear", "blink", "unknown"}:
        raise ValueError("Label eyes for every photo before measuring warnings")
    blink = {fid for fid in ids if truth[fid] == "blink"}
    clear = {fid for fid in ids if truth[fid] == "clear"}
    known = blink | clear
    hits = len(flagged & blink)
    return {"judged": len(known), "unknown": len(ids - known), "correct_warnings": hits,
            "unjudged_warnings": len(flagged - known), "false_warnings": sorted(flagged & clear),
            "missed_blinks": sorted(blink - flagged),
            "precision": hits / len(flagged & known) if flagged & known else None,
            "recall": hits / len(blink) if blink else None}


def score(labels, candidate, reference):
    ids = unique([row["id"] for row in labels], "labels")
    values = {row["id"]: row["label"] for row in labels}
    if set(values.values()) - {"must", "acceptable", "reject"}:
        raise ValueError("Every photo needs a must, acceptable or reject label")
    must = {name for name in ids if values[name] == "must"}
    reject = {name for name in ids if values[name] == "reject"}
    if not must or not reject:
        raise ValueError("Include must-keep and rejected photos")
    grouped = any("shoot" in row for row in labels)
    shoots = {}
    moments = {}
    for row in labels:
        if grouped:
            shoot = row.get("shoot")
            if not isinstance(shoot, str) or not shoot.strip() or shoot.strip() != shoot:
                raise ValueError("Provide a shoot ID for every frame")
            shoots.setdefault(shoot, set()).add(row["id"])
        moment = row.get("moment")
        if moment is not None:
            if not isinstance(moment, str) or not moment.strip():
                raise ValueError("Use a nonempty name for each required moment")
            moments.setdefault((row.get("shoot"), moment), set()).add(row["id"])
    if any(not choices - reject for choices in moments.values()):
        raise ValueError("Every required moment needs a usable frame")
    selections = {"candidate": unique(candidate, "candidate"), "reference": unique(reference, "reference")}
    if len(candidate) != len(reference):
        raise ValueError("Compare equal delivery counts. Do not truncate ratings or break ties after scoring.")
    results = {"frames":len(ids), "labels":dict(Counter(values.values())), "required_moments":len(moments),
               "delivered_per_system":len(candidate)}
    if grouped:
        results["by_shoot"] = {name: {"frames": len(group)} for name, group in shoots.items()}
    for system, picks in selections.items():
        if picks - ids:
            raise ValueError(f"Unlabeled selection in {system}")
        missed = sorted(key for key, choices in moments.items() if not (choices - reject) & picks)
        results[system] = {
            "must_recall": len(must & picks) / len(must),
            "missed_must": sorted(must - picks),
            "false_keeps": len(picks & reject),
            "rejected_deliveries": sorted(picks & reject),
            "missed_moments": [dict(shoot=s, moment=m) if grouped else m for s, m in missed],
        }
        for name, group in shoots.items():
            report = results["by_shoot"][name]
            count = len(group & picks)
            if not count or report.setdefault("delivered_per_system", count) != count:
                raise ValueError("Compare equal nonzero delivery counts in every shoot")
            required = group & must
            report[system] = {
                "must_recall": len(required & picks) / len(required) if required else None,
                "false_keeps": len(group & picks & reject),
                "missed_moments": [m for s, m in missed if s == name],
            }
    # Distinguish untested moment coverage from an actual zero-miss result.
    moment_counts = Counter(shoot for shoot, _ in moments)
    for name, report in results.get("by_shoot", {}).items():
        report["required_moments"] = moment_counts[name]
    for report in [results, *results.get("by_shoot", {}).values()]:
        report["false_keep_delta"] = report["candidate"]["false_keeps"] - report["reference"]["false_keeps"]
        for system in selections:
            row = report[system]
            recall = row["must_recall"]
            row["recall_at_least_99_percent"] = recall >= .99 if recall is not None else None
            row["zero_missed_moments"] = not row["missed_moments"] if report["required_moments"] else None
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("labels", "candidate", "reference"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--warnings", type=Path, help="Optional candidate eye warning ID list")
    args = parser.parse_args()
    labels = json.loads(args.labels.read_text())
    result = score(labels, json.loads(args.candidate.read_text()), json.loads(args.reference.read_text()))
    if args.warnings:
        result["candidate_eyes"] = eye_score(labels, json.loads(args.warnings.read_text()))
    print(json.dumps(result, indent=2))
