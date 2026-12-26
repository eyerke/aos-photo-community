"""Compare the two frame endpoints on isolated synthetic copies of public RAW metadata.

This measures SQLite through local HTTP response encoding, without image decode,
network transfer, browser paint or AI processing. No existing library is opened.
"""
import csv
import json
import os
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))


def main():
    with TemporaryDirectory(prefix="review-bench-") as tmp:
        os.environ.update(AOS_DATA_DIR=tmp, AOS_ENGINE_TOKEN="local-benchmark")
        from fastapi.testclient import TestClient
        from aos_photo.server import create_app

        app = create_app(Path(tmp))
        engine = app.state.engine
        job = engine.create_job("import")
        result = engine.import_folder(str(ROOT / "tests/fixtures/raws/sample-shoot"), None, job["id"])
        assert result["imported"] == 3
        db = engine.db
        samples = db.query("SELECT * FROM frames WHERE shoot_id=?", (result["shoot_id"],))
        writer = csv.writer(sys.stdout)
        writer.writerow(["frames", "default_bytes", "review_bytes", "default_median_ms", "review_median_ms"])
        with TestClient(app) as client:
            for count in (100, 3000, 10000):
                sid = f"bench{count}"
                db.execute("INSERT INTO shoots(id,name,path,status,frame_count,created_at) VALUES(?,?,?,?,?,?)",
                           (sid, sid, tmp, "culled", count, "2026-01-01"))
                columns = list(samples[0])
                rows = []
                for i in range(count):
                    row = dict(samples[i % 3], id=f"{sid}-{i}", shoot_id=sid, sort_index=i,
                               filename=f"IMG_{i:05d}.ARW", rating=i % 6, pick=i % 3 - 1,
                               group_id=str(i // 4), reasons=json.dumps(["focus"]))
                    rows.append(tuple(row[col] for col in columns))
                db.executemany(f"INSERT INTO frames ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", rows)
                db.executemany("INSERT INTO faces(frame_id,shoot_id,face_idx,bbox_json,main) VALUES(?,?,0,?,1)",
                               [(f"{sid}-{i}", sid, "[0.1,0.2,0.3,0.4]") for i in range(0, count, 2)])
                times = [[], []]
                sizes = [0, 0]
                for trial in range(4):
                    for mode in ((0, 1) if trial % 2 == 0 else (1, 0)):
                        url = f"/shoots/{sid}/frames" + ("?review=true" if mode else "")
                        start = perf_counter()
                        response = client.get(url, headers={"Authorization": "Bearer local-benchmark"})
                        elapsed = (perf_counter() - start) * 1000
                        response.raise_for_status()
                        if trial:
                            times[mode].append(elapsed)
                        else:
                            sizes[mode] = len(response.content)
                            frames = response.json()["frames"]
                            assert len(frames) == count
                            if not mode:
                                reference = frames
                            else:
                                for new, old in zip(frames, reference):
                                    assert new["id"] == old["id"]
                                    assert all(value == old[key] for key, value in new.items())
                                del reference
                writer.writerow([count, *sizes, *(round(median(t), 1) for t in times)])
                sys.stdout.flush()


if __name__ == "__main__":
    main()
