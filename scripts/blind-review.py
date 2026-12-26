"""Build a local masked JPEG review. Keep the answer key outside the reviewer folder."""
import argparse
import hashlib
import tempfile
import json
import math
from pathlib import Path
import secrets
import shutil
import io

from PIL import Image, ImageCms, ImageOps


def stratum_label(value):
    return value.strip() if isinstance(value, str) and value.strip() else "unknown"


def face_targets(data):
    result = []
    for face in data.get("faces", []):
        if not face.get("main"):
            continue
        x, y, w, h = map(float, face["bbox"])
        if not all(map(math.isfinite, (x, y, w, h))) or min(w, h) <= 0 or max(w, h) > 1:
            raise ValueError("Face coordinates must be normalized")
        # Vision may estimate the full face of a subject cropped by the frame edge.
        right, bottom = min(1, x+w), min(1, y+h)
        left, top = max(0, x), max(0, y)
        if right > left and bottom > top:
            result.append(([left, top, right-left, bottom-top], stratum_label(face.get("skin_tone"))))
    return result


def display_image(path):
    """Decode once into a common display space. Never pass input metadata through."""
    with Image.open(path) as image:
        if image.format != "JPEG":
            raise ValueError("Expected JPEG")
        rgb = ImageOps.exif_transpose(image)
        icc = image.info.get("icc_profile")
        if icc:
            profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            if rgb.mode == "L" and profile.profile.xcolor_space.strip() == "RGB":
                rgb = rgb.convert("RGB")
            rgb = ImageCms.profileToProfile(rgb, profile,
                                            ImageCms.createProfile("sRGB"), outputMode="RGB")
        elif image.getexif().get(34665) and image.getexif().get_ifd(34665).get(40961) == 2:
            raise ValueError("Adobe RGB requires an embedded profile")
        else:
            rgb = rgb.convert("RGB")
        rgb.info.clear()
        return rgb


def build(a, b, output, cohort=None, faces=None, shoots=None, reviewers=1):
    if type(reviewers) is not int or not 1 <= reviewers <= 20:
        raise ValueError("Choose between 1 and 20 reviewers")
    if reviewers > 1 and shoots is None:
        raise ValueError("A review panel requires frozen shoot IDs")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "kit"
        _build(a, b, staged, cohort, faces, shoots)
        if reviewers > 1:
            _panel(staged, reviewers)
        staged.rename(output)


def render_bytes(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular JPEG file")
    raw = path.read_bytes()
    return raw, hashlib.sha256(raw).hexdigest()


def shuffled_sides(names):
    rng = secrets.SystemRandom()
    rng.shuffle(names)
    sides = ["A", "B"] * (len(names) // 2)
    if len(names) % 2:
        sides.append(rng.choice(["A", "B"]))
    rng.shuffle(sides)
    return sides


def viewer(folder, session, boxes):
    template = Path(__file__).with_name("blind-review.html").read_text()
    template = template.replace("__FACES__", json.dumps(boxes))
    (folder / "index.html").write_text(template.replace("__COUNT__", str(len(boxes))).replace("__SESSION__", session))


def _panel(root, reviewers):
    """All reviewers see the same decoded pixels. Only the local key joins their votes."""
    path = root / "key.json"
    key = json.loads(path.read_text())
    source = root / "Review-01"
    (root / "Review").rename(source)
    panel = [{"session": key["session"], "order": [p["pair"] for p in key["pairs"]],
              "sides": [p["candidate"] for p in key["pairs"]]}]
    for number in range(2, reviewers + 1):
        folder = root / f"Review-{number:02d}"
        folder.mkdir()
        order = list(key["pairs"])
        sides = shuffled_sides(order)
        session = secrets.token_hex(8)
        for i, (pair, side) in enumerate(zip(order, sides), 1):
            for letter in ("A", "B"):
                old = letter if side == pair["candidate"] else ("B" if letter == "A" else "A")
                shutil.copyfile(source / f"{pair['pair']}-{old}.png", folder / f"{i}-{letter}.png")
        viewer(folder, session, [pair["boxes"] for pair in order])
        panel.append({"session": session, "order": [p["pair"] for p in order], "sides": sides})
    key["panel"] = panel
    path.write_text(json.dumps(key, indent=2))


def _build(a, b, output, cohort, faces, shoots):
    # The frozen cohort keeps failed renders in the denominator even if both sides failed.
    expected = set(cohort) if cohort is not None else {p.name for folder in (a, b) for p in folder.glob("*.jpg")}
    if cohort is not None and (not isinstance(cohort, list) or len(expected) != len(cohort)):
        raise ValueError("Expected a list of unique filenames")
    if not expected or any(Path(n).name != n or not n.endswith(".jpg") for n in expected):
        raise ValueError("Supply JPEG filenames without paths")
    if shoots is not None:
        if (cohort is None or not isinstance(shoots, dict) or shoots.keys() != expected
                or any(not isinstance(v, str) or not v.strip() or v != v.strip() for v in shoots.values())):
            raise ValueError("Supply a frozen cohort and one shoot ID per expected file")
    names, failures, targets = [], [], {}
    annotations = {}
    for name in sorted(expected):
        source = (faces or {}).get(name, {})
        people = face_targets(source)
        targets[name] = [box for box, _ in people]
        strata = {field: stratum_label(source.get(field)) for field in ("lighting", "skin_tone", "group_size")}
        strata["visible_faces"] = str(len(people)) if "faces" in source else "unknown"
        annotations[name] = dict(strata=strata, face_tones=[tone for _, tone in people])
        sizes = {}
        digests = annotations[name]["render_sha256"] = {}
        for label, folder in (("candidate", a), ("reference", b)):
            try:
                raw, digests[label] = render_bytes(folder / name)
                with display_image(io.BytesIO(raw)) as image:
                    sizes[label] = image.size
            except (ValueError, OSError, ImageCms.PyCMSError):
                pass
        if len(sizes) != 2 or len(set(sizes.values())) != 1:
            if cohort is None:
                raise ValueError(f"Missing, unreadable or mismatched JPEG for {name}")
            failures.append(dict(file=name, failed=sorted({"candidate","reference"} - sizes.keys()) or ["dimensions"]))
            continue
        names.append(name)
    if not names:
        raise ValueError(f"No comparable pairs among {len(expected)} expected files")
    sides = shuffled_sides(names)
    output.mkdir()
    review = output / "Review"
    review.mkdir()
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    key = []
    for index, (name, side) in enumerate(zip(names, sides), start=1):
        for letter in ("A", "B"):
            folder, label = (a, "candidate") if side == letter else (b, "reference")
            raw, digest = render_bytes(folder / name)
            if digest != annotations[name]["render_sha256"][label]:
                raise ValueError(f"Render changed while masking {name}")
            with display_image(io.BytesIO(raw)) as image:
                image.save(review / f"{index}-{letter}.png", icc_profile=profile, compress_level=2)
        key.append(dict(pair=index, file=name, candidate=side, face_count=len(targets[name]), boxes=targets[name],
                        **annotations[name]))
    code = secrets.token_hex(8)
    private = dict(session=code, pairs=key, failures=failures, expected=len(expected))
    if failures:
        private["failed_annotations"] = {row["file"]: annotations[row["file"]] for row in failures}
    if shoots is not None:
        private["shoots"] = shoots
    (output / "key.json").write_text(json.dumps(private, indent=2))
    viewer(review, code, [targets[n] for n in names])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("candidate", "reference", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--cohort", type=Path, help="Frozen JSON list of expected JPEG filenames")
    parser.add_argument("--faces", type=Path, help="Source face boxes keyed by filename")
    parser.add_argument("--shoots", type=Path, help="Map every frozen filename to a private shoot ID")
    parser.add_argument("--reviewers", type=int, default=1, help="Create separate masked sessions with a shared private key")
    args = parser.parse_args()
    cohort = json.loads(args.cohort.read_text()) if args.cohort else None
    if cohort is not None and (not isinstance(cohort, list) or len(set(cohort)) != len(cohort)):
        parser.error("Expected a list of unique filenames")
    build(args.candidate, args.reference, args.output, cohort,
          json.loads(args.faces.read_text()) if args.faces else None,
          json.loads(args.shoots.read_text()) if args.shoots else None, args.reviewers)
