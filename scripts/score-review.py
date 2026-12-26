"""Decode one masked review. Keep missing votes, ties and unusable pairs visible."""
import argparse
import json
import math
from pathlib import Path


def score(key, ballot):
    pairs, votes = key["pairs"], ballot["votes"]
    if (len({p["pair"] for p in pairs}) != len(pairs)
            or len({p["file"] for p in pairs}) != len(pairs)
            or any(p["candidate"] not in ("A", "B") for p in pairs)
            or len(pairs) + len(key.get("failures", [])) != key.get("expected", len(pairs))):
        raise ValueError("Invalid review key")
    if (key["session"] != ballot["session"] or ballot["total"] != len(pairs)
            or not isinstance(votes, dict) or set(votes) - {str(p["pair"]) for p in pairs}):
        raise ValueError("Ballot does not match this review")
    totals = dict(candidate=0, reference=0, tie=0, unusable=0, missing=0)
    results = []
    for pair in pairs:
        vote = votes.get(str(pair["pair"]))
        if vote in ("A", "B"):
            choice = "candidate" if vote == pair["candidate"] else "reference"
        elif vote in (None, "Tie", "Neither usable"):
            choice = {None: "missing", "Tie": "tie", "Neither usable": "unusable"}[vote]
        else:
            raise ValueError("Unrecognized vote")
        totals[choice] += 1
        results.append({"file": pair["file"], "choice": choice})
    n = totals["candidate"] + totals["reference"]
    report = {"totals": totals, "decisive": n, "expected": key.get("expected", len(pairs)),
              "render_failures": key.get("failures", [])}
    if n:
        p = totals["candidate"] / n
        z = 1.96
        center = p + z*z/(2*n)
        radius = z * math.sqrt((p*(1-p) + z*z/(4*n))/n)
        report.update(candidate_share=p, wilson_95=[max(0, (center-radius)/(1+z*z/n)),
                                                  min(1, (center+radius)/(1+z*z/n))])
    return {**report, "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", type=Path)
    parser.add_argument("ballot", type=Path)
    args = parser.parse_args()
    print(json.dumps(score(json.loads(args.key.read_text()), json.loads(args.ballot.read_text())), indent=2))
