"""Read-only Lightroom catalog inventory. §4.3, §5.1.

The original .lrcat is checksummed, copied into datasets/, and the copy is
opened read-only. A lock file refuses the open (E-CAT-02).
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path

from aos_engine.config import pairing_target

INVENTORY_SQL = """
SELECT i.id_local, i.captureTime, i.rating, i.pick, i.fileFormat,
       rf.absolutePath, fo.pathFromRoot, lf.baseName, lf.extension,
       cm.value AS camera, ln.value AS lens,
       ds.text AS develop_text, ds.processVersion, ds.whiteBalance
FROM Adobe_images i
JOIN AgLibraryFile lf ON lf.id_local = i.rootFile
JOIN AgLibraryFolder fo ON fo.id_local = lf.folder
JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
LEFT JOIN AgHarvestedExifMetadata e ON e.image = i.id_local
LEFT JOIN AgInternedExifCameraModel cm ON cm.id_local = e.cameraModelRef
LEFT JOIN AgInternedExifLens ln ON ln.id_local = e.lensRef
LEFT JOIN Adobe_imageDevelopSettings ds ON ds.image = i.id_local
"""


class CatalogError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _lock_path(catalog: Path) -> Path:
    return Path(str(catalog) + ".lock")


def inventory(catalog_path: str, datasets_dir: Path) -> dict:
    src = Path(catalog_path)
    if not src.exists():
        raise CatalogError("E-CAT-01", "Can't find that Lightroom catalog. It may have moved or been renamed.")
    if _lock_path(src).exists():
        raise CatalogError("E-CAT-02", "Lightroom has this catalog open. Quit Lightroom, then try again.")
    before = _sha256(src)
    digest = hashlib.sha256(str(src.resolve()).encode()).hexdigest()[:16]
    dest_dir = datasets_dir / digest
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    after = _sha256(src)
    if before != after:
        raise CatalogError("E-CAT-03", "The catalog changed while it was being copied.")
    uri = f"file:{dest}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        rows = [dict(row) for row in conn.execute(INVENTORY_SQL)]
        total = conn.execute("SELECT COUNT(*) FROM Adobe_images").fetchone()[0]
    except sqlite3.Error as exc:
        raise CatalogError("E-CAT-03", f"Couldn't read catalog entries. {exc}") from exc
    finally:
        try:
            conn.close()
        except Exception:
            pass
    if len(rows) != total:
        raise CatalogError("E-CAT-03", f"Couldn't read {total - len(rows)} catalog entries. Training can't start until they're resolved.")

    def tally(key: str) -> list[dict]:
        counts: dict[str, int] = {}
        for row in rows:
            label = row.get(key) or "Unknown"
            counts[str(label)] = counts.get(str(label), 0) + 1
        return [{"label": label, "count": count} for label, count in sorted(counts.items(), key=lambda item: -item[1])]

    years: dict[str, int] = {}
    online = offline = missing = 0
    hand = untouched = 0
    for row in rows:
        capture = row.get("captureTime") or ""
        year = capture[:4] if len(capture) >= 4 else "Unknown"
        years[year] = years.get(year, 0) + 1
        root = row.get("absolutePath") or ""
        folder = row.get("pathFromRoot") or ""
        name = f"{row.get('baseName')}.{row.get('extension')}"
        full = Path(root) / folder / name
        if full.exists():
            online += 1
        else:
            missing += 1
        if row.get("develop_text"):
            hand += 1
        else:
            untouched += 1
    volumes: list[dict] = []
    seen_volumes: set[str] = set()
    for row in rows:
        root = row.get("absolutePath") or ""
        parts = [part for part in root.split("/") if part]
        name = parts[1] if len(parts) >= 2 and parts[0] == "Volumes" else (parts[0] if parts else root)
        full = Path(root)
        if full.exists() or not name or name in seen_volumes:
            continue
        seen_volumes.add(name)
        volumes.append({"name": name, "status": "Volume offline"})
    paired = online
    rate = (paired / hand) if hand else 0.0
    target = pairing_target()
    return {
        "catalog_id": digest,
        "catalog_path": str(src),
        "copy_path": str(dest),
        "lr_lock_present": False,
        "rows_total": total,
        "rows_parsed": len(rows),
        "by_body": [{"body": item["label"], "count": item["count"]} for item in tally("camera")],
        "by_lens": [{"lens": item["label"], "count": item["count"]} for item in tally("lens")],
        "by_year": [{"year": int(year) if year.isdigit() else year, "count": count} for year, count in sorted(years.items())],
        "by_process_version": [{"pv": item["label"], "count": item["count"]} for item in tally("processVersion")],
        "edit_types": {"hand": hand, "third_party_ai": 0, "untouched": untouched},
        "shoots": len({(row.get("pathFromRoot") or "") for row in rows}),
        "originals": {"online": online, "offline_smart_preview": offline, "missing": missing},
        "volumes": volumes,
        "pairing": {"paired": paired, "edits": hand, "rate": round(rate, 4)},
        "pairing_target": target,
        "pairing_below_target": rate < target,
        "pairing_gate": False,
        "checksum_before": before,
        "checksum_after": after,
        "checksums_match": before == after,
    }
