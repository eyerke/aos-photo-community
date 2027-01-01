"""Read-only lighting triage over the same catalog snapshots used for review."""

import hashlib
import json

import cv2
import numpy as np

from . import studio_context, studio_face_light, studio_light_review, studio_sequence

SCOPES = ("shoot", "shortlist", "stars", "edited")


def _selection(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def merge(faces, nearby):
    """Rank the evidence, never the photographer. Pairs have no preferred side."""
    rows = {cue["id"]: {"id": cue["id"], "face": i} for i, cue in enumerate(faces)}
    for i, cue in enumerate(nearby):
        fid = cue["frames"][0]["id"]
        if cue["pair"]:
            second = cue["frames"][1]["id"]
            # Anchor the comparison to a face if possible, without changing the
            # measured direction of the difference. Never suggest fixing kept light.
            if second in rows and (
                fid not in rows or faces[rows[second]["face"]]["kept"]
            ):
                fid = second
        rows.setdefault(fid, {"id": fid})["nearby"] = i

    def priority(row):
        face, match = row.get("face"), row.get("nearby")
        if face is not None and faces[face]["kept"]:
            return 4
        if face is not None and match is not None:
            return 0
        if face is not None:
            return 1
        return 3 if nearby[match]["pair"] else 2

    return sorted(rows.values(), key=priority)


def _region_sample(row, image, box):
    """Small central patch only. No identity or demographic classification."""
    if row["time"] is None:
        return
    w = box["right"] - box["left"]
    h = box["bottom"] - box["top"]
    x, y = box["left"] + w / 2, box["top"] + h / 2
    if min(w * image.width, h * image.height) < 36:
        return
    patch = np.asarray(image.crop(((x - w * .21) * image.width, (y - h * .19) * image.height,
                                   (x + w * .21) * image.width, (y + h * .23) * image.height)))
    lab = cv2.cvtColor(patch, cv2.COLOR_RGB2Lab).astype(np.float32)
    valid = lab[(lab[:, :, 0] > 20) & (lab[:, :, 0] < 241)]
    if len(valid) < .75 * patch.shape[0] * patch.shape[1]:
        return
    return row["time"], x, y, w, h, np.median(valid, axis=0)


def _region_drift(samples, links):
    """Require two aligned references and stable position, scale and capture time."""
    checks = []
    compared = 0
    for fid, sample in samples.items():
        t, x, y, w, h, lab = sample
        votes = []
        for ref, _, corr in links.get(fid, []):
            if corr < .9 or ref not in samples:
                continue
            rt, rx, ry, rw, rh, other = samples[ref]
            if (abs(t - rt) > 15 or abs(x - rx) > w * .30 or abs(y - ry) > h * .30
                    or abs(rw / w - 1) > .20 or abs(rh / h - 1) > .20):
                continue
            votes.append((ref, lab - other, corr))
        if len(votes) < 2:
            continue
        compared += 1
        issue = studio_sequence._issue(fid, votes)
        if issue and issue["strength"] >= 1.4:
            checks.append(issue)
    return {"compared": compared, "checks": sorted(checks, key=lambda c: -c["strength"])}


def scan(e, sid, scope, ids=None, progress=None, *, refresh=False):
    if scope not in SCOPES:
        raise ValueError("Choose a catalog selection.")
    rows = studio_sequence._rows(e, sid, scope, ids)
    eligible = [f for f in rows if f["pick"] != -1 and not f["misfire"]]
    seen, matches = {}, {}
    samples = {}
    drift = {}
    context = studio_context.Context(e)

    def sample_region(row, image, box):
        sample = _region_sample(row, image, box)
        if sample is not None:
            samples[row["id"]] = sample

    def phase(p):
        return (lambda i, n: progress(p, i, n)) if progress else None

    faces = studio_face_light.scan(
        e,
        sid,
        scope,
        "all",
        ids,
        phase(0),
        refresh=refresh,
        observe_region=sample_region,
        observe=lambda fid, version, ok: seen.update({fid: (version, ok)}),
    )
    aligned = {}

    def compare_regions(links):
        aligned.update(links)
        drift.update(_region_drift(samples, links))

    nearby = studio_sequence.scan(
        e,
        sid,
        scope,
        ids,
        phase(1),
        observe_sample=context.observe,
        observe_links=compare_regions,
        observe=lambda fid, version, linked: matches.update({fid: (version, linked)}),
    )
    kept = studio_light_review.decisions(e, sid)
    if (
        rows != studio_sequence._rows(e, sid, scope, ids)
        or any(seen[k][0] != matches[k][0] for k in seen.keys() & matches.keys())
        or any(c["kept"] != kept.get((c["id"], c["stamp"])) for c in faces["checks"])
    ):
        raise ValueError(
            "The photos or lighting decisions changed. Check the gallery again."
        )

    # A detector failure, no region detected and no comparable neighbor are
    # different. None of them is a positive assessment of image quality.
    missing = []
    unedited = []
    for f in eligible:
        fid = f["id"]
        if fid not in seen or fid not in matches or not seen[fid][1]:
            missing.append(fid)
        if not f["edited"]:
            unedited.append(fid)
    excluded = set(missing) | {f["id"] for f in eligible if f["protected"]}
    excluded.update(c["id"] for c in faces["checks"] if c["kept"])
    return {
        "scope": scope,
        "selection": _selection(rows),
        "total": len(rows),
        "eligible": len(eligible),
        "read": len(seen.keys() | matches.keys()),
        "unmatched": sum(not linked for _, linked in matches.values()),
        "versions": {k: v[0] for k, v in (seen | matches).items()},
        "incomplete": missing,
        "unedited": unedited,
        "rows": merge(faces["checks"], nearby["checks"]),
        "faces": faces,
        "nearby": nearby,
        "regionDrift": drift,
        "context": context.report(),
        "anchors": studio_context.reference_sets(context, aligned, excluded),
    }


def preview(e, sid, key, fid):
    job = e.get_job(key)
    if (
        not job
        or job["shoot_id"] != sid
        or job["kind"] != "studio-gallery"
        or job["status"] != "done"
    ):
        raise ValueError("Check the gallery again.")
    report = job["result"]
    version = report["versions"].get(fid)
    if version:
        rows = studio_sequence._rows(e, sid, report["scope"], [fid])
        if rows:
            data, current = studio_sequence._sample(e, rows[0])
            if version == current:
                return data
    raise ValueError("The photo changed or was unavailable. Check the gallery again.")


def resume(e, sid, key):
    """Reopen this snapshot only. Pixel changes are checked on each image read."""
    job = e.get_job(key)
    if (
        not job
        or job["shoot_id"] != sid
        or job["kind"] != "studio-gallery"
        or job["status"] != "done"
    ):
        raise ValueError("Check the gallery again.")
    report = job["result"]
    if report.get("selection") != _selection(
        studio_sequence._rows(e, sid, report["scope"])
    ):
        raise ValueError("The selection changed. Check the gallery again.")
    kept = studio_light_review.decisions(e, sid)
    faces = report["faces"]["checks"]
    for cue in faces:
        cue["kept"] = kept.get((cue["id"], cue["stamp"]))
    report["rows"] = merge(faces, report["nearby"]["checks"])
    return report


FACE_TOPICS = ("backlight", "black", "white", "red")


def corrections(e, sid, report, topic, care):
    """Project one cue from this specific snapshot. Never search for replacements."""
    if topic not in FACE_TOPICS or care not in ("standard", "highlights", "face", "faceDim"):
        raise ValueError("Choose one face lighting issue.")
    if care == "faceDim" and topic not in ("white", "red"):
        raise ValueError("Choose bright face highlights for this brush.")
    if care in ("highlights", "face") and topic not in ("black", "backlight"):
        raise ValueError("Protect highlights when lifting shadows.")
    kept = studio_light_review.decisions(e, sid)
    incomplete = set(report["incomplete"])
    checks = []
    held = protected = missing = 0
    for row in report["rows"]:
        if "face" not in row:
            continue
        cue = report["faces"]["checks"][row["face"]]
        if cue["reason"] != topic:
            continue
        fid = cue["id"]
        if cue.get("kept") or (fid, cue["stamp"]) in kept:
            held += 1
        elif fid in incomplete:
            missing += 1
        elif not cue["editable"] or cue["source"] != "edit":
            protected += 1
        else:
            # The index space of a projected set differs from the parent.
            checks.append(
                {k: v for k, v in cue.items() if k not in ("similar", "kept")}
            )
    if not checks:
        raise ValueError(
            "No editable photos left in this group. Check the gallery again."
        )
    return {
        "scope": report["scope"],
        "mode": "all",
        "topic": topic,
        "care": care,
        "held": held,
        "protected": protected,
        "missing": missing,
        "checks": checks,
    }


def open_corrections(e, sid, projection):
    """Give only the in-app reviewer access to this exact subset and rendering policy."""
    job = e.create_job("studio-gallery-fixes", sid)["id"]
    try:
        e.finish_job(job, projection)
    except (RuntimeError, TypeError, ValueError, OSError):
        e.fail_job(job, "Reopen the gallery review.")
        raise
    return job
