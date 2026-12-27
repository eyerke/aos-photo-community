"""Local training from a closed Lightroom Classic catalog. No XMP writes."""
from contextlib import closing
from pathlib import Path
import hashlib
import math
import sqlite3

from .catalog import closed_catalog_stamp
from .develop_text import parse_develop_text
from .raw_decode import RAW_SUFFIXES, content_hash, file_identity
from .train import KEY_SLIDERS, pack_features, load_booster


def scan(path):
    src, stamp = closed_catalog_stamp(str(path))
    items = {}
    skipped = 0
    with closing(sqlite3.connect(src.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        cols = {row["name"] for row in db.execute("PRAGMA table_info(Adobe_images)")}
        masters = "AND i.masterImage IS NULL" if "masterImage" in cols else ""
        for row in db.execute("""
            SELECT r.absolutePath, f.pathFromRoot, l.baseName, l.extension, d.text
            FROM Adobe_images i JOIN AgLibraryFile l ON i.rootFile=l.id_local
            JOIN AgLibraryFolder f ON f.id_local=l.folder
            JOIN AgLibraryRootFolder r ON r.id_local=f.rootFolder
            JOIN Adobe_imageDevelopSettings d ON d.image=i.id_local
            WHERE length(d.text) BETWEEN 1 AND 4000000 """ + masters):
            try:
                root = Path(row["absolutePath"])
                folder = Path(row["pathFromRoot"] or "")
                name = row["baseName"]+"."+row["extension"]
                raw = root / folder / name
                if (not root.is_absolute() or folder.is_absolute() or ".." in raw.parts
                        or Path(name).name != name or name.startswith(".") or raw.suffix.lower() not in RAW_SUFFIXES
                        or raw.is_symlink() or not raw.is_file() or getattr(raw.stat(), "st_flags", 0) & 0x40000000):
                    skipped += 1
                    continue
                parsed = parse_develop_text(row["text"], check_fields=frozenset(KEY_SLIDERS))
                values = {k: float(parsed[k]) for k in KEY_SLIDERS if k in parsed}
                if (not all(math.isfinite(v) for v in values.values())
                        or abs(values.get("Exposure2012", 0)) > 5
                        or any(abs(v) > 100 for k,v in values.items() if k not in ("Exposure2012","Temperature","Tint"))
                        or abs(values.get("Tint", 0)) > 150):
                    raise ValueError
                if parsed.get("WhiteBalance") == "As Shot" or not 2000 <= values.get("Temperature", 0) <= 50000:
                    values.pop("Temperature", None)
                    values.pop("Tint", None)
                if not any(values.values()) or not {"Exposure2012","Temperature"}.intersection(values):
                    raise ValueError
                if raw in items:
                    items[raw] = None
                else:
                    items[raw] = (values, file_identity(raw))
            except (ValueError, TypeError, OSError, OverflowError):
                skipped += 1
    rows = sorted((p, *value) for p, value in items.items() if value)
    if closed_catalog_stamp(str(src))[1] != stamp:
        raise ValueError("Catalog changed during inspection. Check again.")
    counts = {}
    for raw, _, _ in rows:
        folder = str(raw.parent)
        counts[folder] = counts.get(folder, 0) + 1
    revision = hashlib.sha256(repr((stamp, rows)).encode()).hexdigest()
    return {"revision":revision,"eligible":len(rows),"skipped":skipped+len(items)-len(rows),
            "folders":[{"path":key,"count":n} for key,n in counts.items()]}, rows


def build(path, preview, revision, holdout, progress=None):
    from .personal_style import _features, _values
    report, items = scan(path)
    if revision != report["revision"]:
        raise ValueError("The catalog or originals changed. Check the catalog again.")
    preview.mkdir(parents=True)
    seen = set()
    training, validation = [], []
    # Give the held-out folder priority so duplicate originals never reach both sets.
    for index, (raw, values, identity) in enumerate(sorted(items, key=lambda row: str(row[0].parent) != holdout)):
        if progress and index % max(1,len(items)//100)==0:
            progress(.1+.7*index/len(items), f"Reading local RAWs · {index+1} of {len(items)}")
        if raw.is_symlink() or file_identity(raw) != identity:
            raise ValueError("A training original changed.")
        digest = content_hash(raw)
        if digest in seen:
            continue
        features, signals, temp, tint, pixels = _features(raw, preview, {})
        if file_identity(raw) != identity:
            raise ValueError("A training original changed.")
        if not pixels:
            continue
        seen.add(digest)
        target = validation if str(raw.parent) == holdout else training
        target.append(dict(features=pack_features(features, [], [], signals), sliders=_values(values,temp,tint),
                           group="personal", relevance=0, pixels_available=True, engine_features=features,
                           signals=signals, catalog="personal", measured=list(values)))
    if scan(path)[0]["revision"] != revision:
        raise ValueError("The catalog or originals changed during training. Check again.")
    if holdout and not validation:
        raise ValueError("Choose an available folder for validation.")
    return training, validation, len(items)-len(seen)


def score(dest, rows):
    import numpy as np
    import json
    from .train import personal_scene_features
    if not rows:
        return {}
    scene_sliders = json.loads((dest / "manifest.json").read_text()).get("personal_scene_sliders", ())
    result = {}
    for name in ("Exposure2012","Temperature","Tint"):
        subset = [row for row in rows if name in row["measured"]]
        if subset:
            actual = np.array([row["sliders"][name] for row in subset])
            features = [r["features"] for r in subset]
            if name in scene_sliders:
                features = [personal_scene_features(row) for row in features]
            predicted = load_booster(dest / (name+".txt")).predict(np.stack(features))
            result[name] = {"count":len(subset),"mae":round(float(np.mean(np.abs(actual-predicted))),3)}
    return result
