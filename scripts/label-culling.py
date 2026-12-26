"""Build a local, decision-free culling review from a frozen JPEG manifest."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import runpy
import secrets
import tempfile


def build(folder, manifest, output, exclude=()):
    if not isinstance(manifest, dict) or not manifest or output.exists():
        raise ValueError("Use a nonempty filename manifest and a new output folder")
    display = runpy.run_path(str(Path(__file__).with_name("blind-review.py")))["display_image"]
    grouped = any("shoot" in row for row in manifest.values())
    if grouped and any(not isinstance(row.get("shoot"), str) or not row["shoot"].strip()
                       or row["shoot"].strip() != row["shoot"] for row in manifest.values()):
        raise ValueError("Provide a shoot ID for every frame")
    # Prior private keys may span several tuning sets. Exact source and display
    # hashes catch renamed files and metadata-only changes respectively.
    known_bytes, known_pixels, known_urls, known_shoots = set(), set(), set(), set()
    for key in exclude:
        if not isinstance(key, dict) or not isinstance(key.get("frames"), list) or not key["frames"]:
            raise ValueError("Expected a prior culling key with frames")
        for frame in key["frames"]:
            for field, seen in (("sha256", known_bytes), ("rgb_sha256", known_pixels)):
                digest = frame.get(field)
                if not isinstance(digest, str) or len(digest) != 64 or set(digest) - set("0123456789abcdef"):
                    raise ValueError("Rebuild prior key with source and display hashes")
                seen.add(digest)
            if frame.get("url"):
                known_urls.add(frame["url"])
            if frame.get("shoot"):
                known_shoots.add(frame["shoot"])
    if known_shoots and not grouped:
        raise ValueError("Provide shoot IDs to check against previous shoots")
    session = secrets.token_hex(16)
    # Preserve the frozen order so adjacent burst frames stay together.
    rows = []
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "kit"
        review = root / "Review"
        review.mkdir(parents=True)
        for number, (name, row) in enumerate(manifest.items(), 1):
            if Path(name).name != name or not name.lower().endswith((".jpg", ".jpeg")):
                raise ValueError("Expected a JPEG filename without a path")
            source = folder / name
            if source.is_symlink() or not source.is_file():
                raise ValueError(f"Missing regular source at frame {number}")
            raw = source.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != row.get("sha256"):
                raise ValueError(f"Source changed at frame {number}")
            url = row.get("url")
            if url is not None and (not isinstance(url, str) or not url.strip() or url.strip() != url):
                raise ValueError(f"Invalid source URL at frame {number}")
            if digest in known_bytes or url in known_urls or row.get("shoot") in known_shoots:
                raise ValueError(f"Duplicate source or prior shoot at frame {number}")
            known_bytes.add(digest)
            if url:
                known_urls.add(url)
            with display(io.BytesIO(raw)) as image:
                pixels = hashlib.sha256(f"{image.width}x{image.height}:RGB:".encode() + image.tobytes()).hexdigest()
                if pixels in known_pixels:
                    raise ValueError(f"Duplicate displayed pixels at frame {number}")
                known_pixels.add(pixels)
                image.save(review / f"{number}.png", compress_level=2)
            entry = {"id": name, "sha256": digest, "rgb_sha256": pixels}
            if url:
                entry["url"] = url
            if grouped:
                entry["shoot"] = row["shoot"]
            rows.append(entry)
        (root / "key.json").write_text(json.dumps(dict(session=session, frames=rows), indent=2))
        html = Path(__file__).with_suffix(".html").read_text()
        (review / "index.html").write_text(html.replace("__COUNT__", str(len(rows))).replace("__SESSION__", session))
        root.rename(output)


def decode(key, ballot):
    frames, labels = key["frames"], ballot["labels"]
    if (key["session"] != ballot["session"] or not frames or len({f["id"] for f in frames}) != len(frames)
            or not isinstance(labels, dict) or set(labels) != {str(i+1) for i in range(len(frames))}):
        raise ValueError("Complete every frame in the matching review before scoring")
    result = []
    for index, frame in enumerate(frames, 1):
        row = labels[str(index)]
        if row.get("label") not in ("must", "acceptable", "reject") or row.get("eyes") not in ("clear", "blink", "unknown"):
            raise ValueError(f"Check label and eyes for frame {index}")
        labeled = dict(id=frame["id"], label=row["label"], eyes=row["eyes"])
        if "shoot" in frame:
            labeled["shoot"] = frame["shoot"]
        if row.get("moment"):
            labeled["moment"] = row["moment"].strip()
        result.append(labeled)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    tasks = cli.add_subparsers(dest="action", required=True)
    make = tasks.add_parser("build")
    for name in ("folder", "manifest", "output"):
        make.add_argument(name, type=Path)
    make.add_argument("--exclude-key", type=Path, action="append", default=[],
                      help="Prior label kit key to exclude from this cohort. Repeat for multiple sets.")
    read = tasks.add_parser("decode")
    read.add_argument("key", type=Path)
    read.add_argument("ballot", type=Path)
    args = cli.parse_args()
    if args.action == "build":
        build(args.folder, json.loads(args.manifest.read_text()), args.output,
              [json.loads(path.read_text()) for path in args.exclude_key])
    else:
        print(json.dumps(decode(json.loads(args.key.read_text()), json.loads(args.ballot.read_text())), indent=2))
