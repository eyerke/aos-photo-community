from datetime import datetime, timedelta
import json

import pytest

from aos_engine.clock_sync import suggest_offset
from aos_engine.embeddings import DINO_DIM


def group(body, offsets, spacing=60, backend="onnx"):
    for i, offset in enumerate(offsets):
        vector = [0.0] * DINO_DIM
        vector[i] = 1.0
        stamp = datetime(2026, 1, 1) + timedelta(seconds=i * spacing + offset)
        yield {"id": body + str(i), "captured_at": stamp.isoformat(),
               "embedding_json": json.dumps({"dinov2": vector, "dinov2_backend": backend,
                                              "pixels_available": True})}


def test_clock_proposal_ignores_outlier_and_handles_midnight():
    a = list(group("A", [0]*4))
    b = list(group("B", [-91, -90, -89, 400]))
    result = suggest_offset(a, reversed(b))
    assert result["offset_seconds"] == 90
    assert [p["other"] for p in result["pairs"]] == ["B0", "B1", "B2"]
    assert suggest_offset(b, a)["offset_seconds"] == -90


@pytest.mark.parametrize("issue", ["fixture", "burst", "drift", "mixed", "repeat", "overlap", "missing"])
def test_uncertain_clocks_abstain(issue):
    spacing = 1 if issue == "burst" else 60
    a = list(group("A", [0]*3, spacing))
    b = list(group("B", [1, 10, 20] if issue == "drift" else [15]*3, spacing,
                   "fixture" if issue == "fixture" else "onnx"))
    if issue == "mixed":
        b[0]["captured_at"] += "+00:00"
    if issue == "repeat":
        b[1]["embedding_json"] = b[0]["embedding_json"]
    if issue == "overlap":
        b[1]["id"] = a[1]["id"]
    if issue == "missing":
        b[1]["embedding_json"] = None
    assert suggest_offset(a, b) is None
