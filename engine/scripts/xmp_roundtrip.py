"""Semantic round-trip of catalog XMP sidecars.

Reads the private drop when it is mounted. Writes a report under artifacts.
Does not copy sidecars into the repo and does not render photographs.
"""

from __future__ import annotations

import json
from pathlib import Path

from aos_engine.ground_truth import testdata_root
from aos_engine.xmp import rewrite_xmp, semantic_diff

REPORT = Path("/opt/cursor/artifacts/xmp-roundtrip.json")


def _flags(text: str) -> dict[str, bool]:
    return {
        "rating": "xmp:Rating" in text,
        "orientation": "tiff:Orientation" in text,
        "history": "xmpMM:History" in text,
        "label": "xmp:Label" in text,
        "pick": "xmpDM:pick" in text or "xmpDM:Pick" in text,
        "crs": "crs:" in text,
        "mask": "MaskGroup" in text,
        "tone_curve": "ToneCurve" in text,
    }


def main() -> None:
    root = testdata_root()
    files = sorted(root.rglob("*.xmp")) if root and root.exists() else []
    passed = 0
    byte_identical = 0
    failures = []
    present = {key: 0 for key in ("rating", "orientation", "history", "label", "pick", "crs", "mask", "tone_curve")}
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for key, hit in _flags(text).items():
            if hit:
                present[key] += 1
        try:
            rewritten = rewrite_xmp(text)
        except Exception as exc:
            failures.append({"file": path.name, "error": str(exc)[:300]})
            continue
        if rewritten == text:
            byte_identical += 1
        diffs = semantic_diff(text, rewritten)
        if diffs:
            failures.append({"file": path.name, "diffs": diffs})
        else:
            passed += 1
    report = {
        "root_present": bool(root and root.exists()),
        "files": len(files),
        "semantic_pass": passed,
        "semantic_fail": len(failures),
        "pass_rate": None if not files else round(passed / len(files), 6),
        "byte_identical": byte_identical,
        "tags_present": present,
        "byte_note": (
            "A foreign sidecar is not byte-identical after rewrite. "
            "Namespace declarations move onto the root and whitespace follows the parser. "
            "Semantic equality is the pass test: every element, attribute, and text node."
        ),
        "catalog_note": (
            "These sidecars store camera metadata, xmp:Rating, tiff:Orientation, and xmpMM:History. "
            "Develop sliders, tone curves, HSL, crop, local masks, color labels, and the pick flag "
            "are not in this drop. Those fields are covered by tests/fixtures/xmp/foreign-sidecar.xmp."
        ),
        "failures": failures[:30],
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("files", "semantic_pass", "semantic_fail", "pass_rate", "byte_identical", "tags_present")}, indent=2))


if __name__ == "__main__":
    main()
