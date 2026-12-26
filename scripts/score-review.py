"""Decode masked scene and face votes without treating faces as independent scenes."""
import argparse
import json
import math
from pathlib import Path


def choice(vote, side):
    if vote in ("A", "B"):
        return "candidate" if vote == side else "reference"
    if vote in (None, "Tie", "Neither usable"):
        return {None: "missing", "Tie": "tie", "Neither usable": "unusable"}[vote]
    raise ValueError("Unrecognized vote")


def summarize(results, *, interval=False):
    totals = dict(candidate=0, reference=0, tie=0, unusable=0, missing=0)
    for row in results:
        totals[row["choice"]] += 1
    n = totals["candidate"] + totals["reference"]
    report = {"totals": totals, "decisive": n, "expected": len(results)}
    if n:
        p = totals["candidate"] / n
        report["candidate_share"] = p
        if interval:
            z = 1.96
            center = p + z*z/(2*n)
            radius = z * math.sqrt((p*(1-p) + z*z/(4*n))/n)
            report["wilson_95"] = [max(0, (center-radius)/(1+z*z/n)), min(1, (center+radius)/(1+z*z/n))]
    return report


def score_shoots(shoots, scenes, failures):
    """Give each complete shoot at most one decisive result."""
    files = {row["file"] for row in scenes + failures}
    if (not isinstance(shoots, dict) or shoots.keys() != files
            or any(not isinstance(value, str) or not value.strip() or value != value.strip()
                   for value in shoots.values())):
        raise ValueError("Supply one shoot ID per expected file, including failed renders")
    groups = {name: [] for name in sorted(set(shoots.values()))}
    for row in scenes:
        groups[shoots[row["file"]]].append(row)
    failed = {shoots[row["file"]] for row in failures}
    results = []
    for name, rows in groups.items():
        totals = summarize(rows)["totals"]
        margin = totals["candidate"] - totals["reference"]
        if name in failed or totals["missing"]:
            outcome = "missing"
        elif margin:
            outcome = "candidate" if margin > 0 else "reference"
        elif totals["unusable"] == len(rows):
            outcome = "unusable"
        else:
            outcome = "tie"
        results.append({"shoot": name, "choice": outcome, "scene_votes": totals,
                        "render_failure": name in failed})
    complete = all(row["choice"] != "missing" for row in results)
    return {**summarize(results, interval=complete), "complete": complete, "results": results}


def score(key, ballot):
    if "panel" in key:
        raise ValueError("Use score_panel with all assigned reviewer sessions")
    pairs, votes = key["pairs"], ballot["votes"]
    failures = key.get("failures", [])
    expected = key.get("expected", len(pairs))
    names = [p["file"] for p in pairs + failures]
    if (not pairs or len(names) != expected or len(set(names)) != expected
            or {p["pair"] for p in pairs} != set(range(1, len(pairs)+1))
            or any(p["candidate"] not in ("A", "B") or type(p.get("face_count", 0)) is not int
                   or not 0 <= p.get("face_count", 0) <= 1000 for p in pairs)):
        raise ValueError("Invalid review key")
    face_votes = ballot.get("faceVotes", {})
    ids = {str(p["pair"]) for p in pairs}
    face_ids = {f"{p['pair']}:{i+1}" for p in pairs for i in range(p.get("face_count", 0))}
    if (key["session"] != ballot["session"] or ballot["total"] != len(pairs)
            or not isinstance(votes, dict) or set(votes) - ids
            or not isinstance(face_votes, dict) or set(face_votes) - face_ids):
        raise ValueError("Ballot does not match this review")
    scenes, faces, groups = [], [], {}
    tone_groups = {}

    def record(annotation, scene, people, failed=False):
        tones = annotation.get("face_tones", ["unknown"] * len(people))
        if (not isinstance(tones, list) or len(tones) != len(people)
                or any(not isinstance(t, str) or not t.strip() for t in tones)):
            raise ValueError("Expected a tone label or unknown for each face")
        for tone, person in zip(tones, people):
            observed, unavailable = tone_groups.setdefault(tone, ([], []))
            (unavailable if failed else observed).append(person)
        for field, value in annotation.get("strata", {}).items():
            group = groups.setdefault(field, {}).setdefault(value, ([], [], [], []))
            offset = 2 if failed else 0
            group[offset].append(scene)
            group[offset + 1].extend(people)

    for pair in pairs:
        number, side = pair["pair"], pair["candidate"]
        scene = {"file": pair["file"], "choice": choice(votes.get(str(number)), side)}
        people = [{"file": pair["file"], "face": i+1,
                   "choice": choice(face_votes.get(f"{number}:{i+1}"), side)}
                  for i in range(pair.get("face_count", 0))]
        scenes.append(scene)
        faces.extend(people)
        record(pair, scene, people)
    unavailable_faces = []
    for failure in failures:
        annotation = key.get("failed_annotations", {}).get(failure["file"], {})
        people = [{"file": failure["file"], "face": i+1} for i in range(len(annotation.get("face_tones", [])))]
        unavailable_faces.extend(people)
        record(annotation, failure, people, failed=True)

    def coverage(rows, failed):
        return {**summarize(rows), "expected": len(rows) + len(failed), "render_failures": len(failed)}

    complete = not failures and all(row["choice"] != "missing" for row in scenes + faces)
    report = summarize(scenes, interval="shoots" not in key and complete)
    report["complete"] = complete
    if "shoots" in key:
        by_shoot = score_shoots(key["shoots"], scenes, failures)
        if not complete:
            by_shoot.pop("wilson_95", None)
        report["by_shoot"] = by_shoot
        # Numeric benchmarks only. A key cannot establish reviewer independence.
        report["shoot_thresholds"] = {
            "share_at_least_60_percent": by_shoot["candidate_share"] >= .6
                if complete and by_shoot["decisive"] else None,
            "lower_95_above_half": by_shoot["wilson_95"][0] > .5
                if "wilson_95" in by_shoot else None,
        }
    strata = {field: {value: {"scenes": coverage(s, lost_s), "faces": coverage(f, lost_f)}
                      for value, (s, f, lost_s, lost_f) in rows.items()} for field, rows in groups.items()}
    return {**report, "expected": expected, "render_failures": failures, "results": scenes,
            "faces": {**coverage(faces, unavailable_faces), "results": faces},
            "by_face_tone": {tone: coverage(*rows) for tone, rows in tone_groups.items()},
            "strata": strata}


def score_panel(key, ballots):
    """Require all assigned sessions, then count each scene once per shoot."""
    base = dict(key)
    panel = base.pop("panel", [])
    if not 2 <= len(panel) <= 20 or "shoots" not in key:
        raise ValueError("A panel requires assigned reviewers and shoot IDs")
    by_id = {row["pair"]: row for row in base["pairs"]}
    assigned = {entry["session"] for entry in panel}
    submitted = {ballot["session"]: ballot for ballot in ballots}
    if (len(assigned) != len(panel) or len(submitted) != len(ballots)
            or submitted.keys() != assigned or base["session"] != panel[0]["session"]):
        raise ValueError("Supply exactly one ballot per assigned reviewer")
    votes = {}
    reviewers = []
    for index, entry in enumerate(panel, 1):
        order, sides = entry["order"], entry["sides"]
        if (any(type(n) is not int for n in order) or set(order) != by_id.keys()
                or len(order) != len(by_id) or len(order) != len(sides)):
            raise ValueError("Invalid panel order")
        pairs = [dict(by_id[n], pair=i, candidate=side) for i, (n, side) in enumerate(zip(order, sides), 1)]
        if index == 1 and pairs != base["pairs"]:
            raise ValueError("Invalid primary assignment")
        member = dict(base, session=entry["session"], pairs=pairs)
        report = score(member, submitted[entry["session"]])
        reviewers.append(dict(reviewer=index, scenes=report["totals"], faces=report["faces"]["totals"]))
        for row in report["results"] + report["faces"]["results"]:
            votes.setdefault((row["file"], row.get("face")), []).append(row)

    aggregate = dict(session=base["session"], total=len(by_id), votes={}, faceVotes={})
    disputes = []
    for pair in base["pairs"]:
        for face in range(pair["face_count"] + 1):
            rows = votes[pair["file"], face or None]
            totals = summarize(rows)["totals"]
            majority = next((option for option, count in totals.items() if count * 2 > len(panel)), None)
            # Do not infer a complete panel from an early majority.
            if totals["missing"]:
                majority = "missing"
            if majority is None or totals.get(majority, 0) != len(panel):
                disputes.append(dict(file=pair["file"], face=face or None, votes=totals,
                                     outcome=majority or "split"))
            if majority == "missing":
                continue
            side = pair["candidate"]
            encoded = {"candidate": side, "reference": "B" if side == "A" else "A",
                       "tie": "Tie", "unusable": "Neither usable", None: "Tie"}[majority]
            number = str(pair["pair"])
            if face:
                aggregate["faceVotes"][f"{number}:{face}"] = encoded
            else:
                aggregate["votes"][number] = encoded
    result = score(base, aggregate)
    complete = result["complete"]
    result["panel"] = dict(reviewers=reviewers, complete=complete, disagreements=disputes,
                           splits=sum(row["outcome"] == "split" for row in disputes))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", type=Path)
    parser.add_argument("ballots", type=Path, nargs="+")
    args = parser.parse_args()
    key = json.loads(args.key.read_text())
    ballots = [json.loads(path.read_text()) for path in args.ballots]
    if "panel" in key:
        result = score_panel(key, ballots)
    elif len(ballots) == 1:
        result = score(key, ballots[0])
    else:
        parser.error("Multiple ballots require a panel key")
    print(json.dumps(result, indent=2))
