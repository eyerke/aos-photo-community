import json
from datetime import datetime, timedelta

import pytest
from test_shortlist import AUTH, BASE, catalog  # noqa: F401

from aos_engine import clock_gaps, clock_sync
from aos_engine.embeddings import DINO_DIM

URL = BASE + "/clocks"
check = {"action": "check-series"}


def add_bursts(db, issue=None):
    for i in range(6):
        for j in range(2):
            n = i * 2 + j
            number = n if issue != "duplicate" or n != 11 else 10
            offset = (680 + (i % 3 - 1)) * (j if issue == "forward" else (i + j) % 2)
            time = datetime(2026, 1, 1, i) + timedelta(seconds=offset)
            vector = [0] * DINO_DIM
            vector[i + (j * 8 if issue == "different" else 0)] = 1
            embedding = json.dumps(
                {
                    "dinov2": vector,
                    "pixels_available": True,
                    "dinov2_backend": "fixture" if issue == "fixture" else "onnx",
                }
            )
            stamp = time.isoformat()
            if n == 11:
                if issue == "zone":
                    stamp += "+00:00"
                if issue == "missing":
                    stamp = None
                if issue == "malformed":
                    stamp = "yesterday"
            db.execute(
                """INSERT INTO frames(id,shoot_id,filename,path,camera,body_key,captured_at,embedding_json,is_retouched_copy)
                       VALUES(?,'s',?,'/private','Camera',?,?,?,?)""",
                (
                    "f" + str(n),
                    f"DSC{number:04}.ARW",
                    str(j) if issue == "two" else None,
                    stamp,
                    embedding,
                    int(issue == "copy" and n == 11),
                ),
            )


def test_read_only_camera_check(client, catalog, monkeypatch):  # noqa: F811
    db = catalog.db
    add_bursts(db)
    original = db.query("SELECT * FROM frames ORDER BY id")
    assert client.post(URL, json=check).status_code in (401, 403)
    assert (
        client.post(URL, headers=AUTH, json=dict(check, seconds=12)).status_code == 409
    )
    assert (
        client.post("/shoots/missing/clocks", headers=AUTH, json=check).status_code
        == 404
    )
    result = client.post(URL, headers=AUTH, json=check).json()
    assert len(result["photos"]) == 12
    assert set(result["photos"]["f0"]) == {"id", "captured_at", "filename"}
    (warning,) = result["issues"]
    assert warning["seconds"] == 680
    assert not warning["identified"]
    assert len(warning["pairs"]) == 6
    assert warning["pairs"][0] == {"a": "f0", "b": "f1", "delta": 679}
    assert clock_sync.inspect_clocks(db, "s")["warnings"] == [warning]
    assert original == db.query("SELECT * FROM frames ORDER BY id")
    db.execute("UPDATE frames SET camera='Other' WHERE id='a'")
    db.execute("UPDATE frames SET camera='Third' WHERE id='b'")
    monkeypatch.setattr(
        clock_sync, "suggest_offset", lambda *_: pytest.fail("unsafe camera shift")
    )
    inspected = clock_sync.inspect_clocks(db, "s", "Camera/", "Other/")
    assert inspected["proposal"] is None and inspected["warnings"] == [warning]
    with db.transaction() as conn:
        assert clock_gaps.inspect_series(conn, "s", {"Third/", "Other/"}) == []
    assert not db.query("SELECT * FROM clock_edits")


@pytest.mark.parametrize(
    "issue",
    [
        "forward",
        "zone",
        "missing",
        "malformed",
        "different",
        "duplicate",
        "two",
        "fixture",
        "copy",
    ],
)
def test_abstains_when_evidence_is_missing_or_ambiguous(catalog, issue):  # noqa: F811
    db = catalog.db
    add_bursts(db, issue)
    assert clock_gaps.report(db, "s") == {"issues": [], "photos": {}}


def test_repeating_forward_pauses_do_not_hide_bidirectional_jumps(catalog):  # noqa: F811
    db = catalog.db
    add_bursts(db)
    for n in range(20, 31):
        t = datetime(2026, 1, 2, 1, n)
        db.execute(
            """INSERT INTO frames(id,shoot_id,filename,path,camera,captured_at,embedding_json)
              SELECT ?,shoot_id,?,path,camera,?,embedding_json FROM frames WHERE id='f0'""",
            (str(n), f"DSC{n:04}.ARW", t.isoformat()),
        )
    (warning,) = clock_gaps.report(db, "s")["issues"]
    assert warning["seconds"] == 680
    assert len(warning["pairs"]) == 6
