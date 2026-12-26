"""Measure authenticated, warm search on 100k synthetic catalog entries."""
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))


def main():
    with TemporaryDirectory(prefix="aos-finder-") as folder:
        os.environ.update(AOS_DATA_DIR=folder, AOS_ENGINE_TOKEN="benchmark")
        from fastapi.testclient import TestClient
        from aos_photo.server import create_app

        app = create_app(Path(folder))
        db = app.state.engine.db
        db.executemany("INSERT INTO shoots(id,name,path,status,created_at) VALUES (?,?,?,'edited',?)",
                       [(str(i), f"Wedding {i}", "/example", f"2026-{i:03}") for i in range(100)])
        db.executemany("""INSERT INTO frames(id,shoot_id,filename,path,sort_index,rating,pick,camera,lens,
                       keywords,captured_at) VALUES (?,?,?,'/example',?,?,?,'ILCE-7M3','FE 85mm',
                       '["portrait","outdoor"]','2026-12-01T10:00:00')""",
                       ((str(i), str(i // 1000), f"DSC_{i:05}.ARW", i, i % 6, i % 3 - 1)
                        for i in range(100000)))
        db.executemany("INSERT INTO catalog_keywords(frame_id,words) VALUES (?,?)",
                       ((str(i), '["Family formals","Reception"]') for i in range(0,100000,2)))
        with TestClient(app) as client:
            for filters, count in [({}, 100000), ({"text":"DSC_00010"}, 1),
                                   ({"text":"portrait 85mm","offset":96000}, 100000),
                                   ({"text":"family formals"}, 50000), ({"text":"absent"}, 0), ({"flag":"picked","stars":5}, 16666)]:
                timings = []
                for _ in range(21):
                    start = perf_counter()
                    res = client.post("/library/photos", json=filters, headers={"Authorization":"Bearer benchmark"})
                    res.raise_for_status()
                    assert res.json()["total"] == count
                    timings.append((perf_counter() - start) * 1000)
                warm = sorted(timings[1:])
                print(filters, f"median {median(warm):.1f} ms, p95 {warm[18]:.1f} ms", flush=True)


if __name__ == "__main__":
    main()
