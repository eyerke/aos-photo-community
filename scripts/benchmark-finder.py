"""Measure authenticated catalog search on 100k synthetic catalog entries."""
import argparse
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))


def resident(path):
    """Check file residency without faulting pages into RAM on macOS."""
    import ctypes
    import mmap
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_COPY) as view:
        pages = (len(view) + mmap.PAGESIZE - 1) // mmap.PAGESIZE
        flags = (ctypes.c_ubyte * pages)()
        libc = ctypes.CDLL(None, use_errno=True)
        address = ctypes.addressof(ctypes.c_char.from_buffer(view))
        if libc.mincore(ctypes.c_void_p(address), ctypes.c_size_t(len(view)), flags):
            raise OSError(ctypes.get_errno(), "mincore")
        return sum(bool(flag & 1) for flag in flags), pages


def uncached_copy(source, target):
    import fcntl
    import shutil
    with source.open("rb") as src, target.open("xb", buffering=0) as dst:
        fcntl.fcntl(dst, fcntl.F_NOCACHE, 1)
        shutil.copyfileobj(src, dst, 1024 * 1024)
        os.fsync(dst.fileno())
    if source.stat().st_size != target.stat().st_size:
        raise RuntimeError("Incomplete test database copy")


def cold_search(folder, create_app, client_type):
    import sqlite3
    from contextlib import closing

    snapshot = folder / "snapshot.db"
    with closing(sqlite3.connect(folder / "app.db")) as current, closing(sqlite3.connect(snapshot)) as copy:
        current.backup(copy)
    for filters, count in [({"text":"family formals"}, 50000),
                           ({"text":"portrait 85mm", "offset":96000}, 100000)]:
        times, startup, ready, loaded = [], [], [], []
        offset = filters.get("offset", 0)
        stride = 100000 // count
        # Shoots newest first, then frames in their original order.
        indices = [(offset + j) * stride for j in range(48)]
        expected = [str((99 - i // 1000) * 1000 + i % 1000) for i in indices]
        for _ in range(20):
            with TemporaryDirectory(dir=folder) as trial:
                root = Path(trial)
                os.environ["AOS_DATA_DIR"] = trial
                catalog = root / "app.db"
                uncached_copy(snapshot, catalog)
                initial, pages = resident(catalog)
                if initial:
                    raise RuntimeError(f"Cold start invalid, {initial} pages already resident")
                start = perf_counter()
                with client_type(create_app(root)) as client:
                    startup.append((perf_counter() - start) * 1000)
                    ready.append(resident(catalog)[0])
                    start = perf_counter()
                    res = client.post("/library/photos", json=filters, headers={"Authorization":"Bearer benchmark"})
                    res.raise_for_status()
                    result = res.json()
                    times.append((perf_counter() - start) * 1000)
                    if (result["total"] != count or result["offset"] != offset
                            or [row["id"] for row in result["items"]] != expected):
                        raise RuntimeError("Unexpected search page")
                    loaded.append(resident(catalog)[0])
                    if ready[-1] >= pages * .05 or loaded[-1] <= ready[-1]:
                        raise RuntimeError("Startup warmed the catalog or search loaded no additional pages")
            print(".", end="", flush=True)
        print(filters, f"pages {pages}, at open 0, before search {min(ready)}-{max(ready)}, "
              f"after search {min(loaded)}-{max(loaded)}, startup median {median(startup):.1f} ms, "
              f"search median {median(times):.1f} ms, p95 {sorted(times)[18]:.1f} ms", flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cold-mac", action="store_true", help="Open an uncached disposable database for every query")
    args = cli.parse_args()
    if args.cold_mac and sys.platform != "darwin":
        cli.error("--cold-mac requires macOS")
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
        if args.cold_mac:
            cold_search(Path(folder), create_app, TestClient)
            return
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
