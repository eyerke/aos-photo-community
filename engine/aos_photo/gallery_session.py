"""One transient read-only review per authorized MCP connection."""

import secrets
import threading
import time

from fastapi import HTTPException

from aos_engine import studio_gallery


def _summarize(report, handles):
    faces = report["faces"]
    nearby = report["nearby"]
    groups = {"attention": [], "pairs": [], "kept": []}
    for row in report["rows"]:
        item = {"photo": handles[row["id"]]}
        group = "attention"
        if "nearby" in row:
            check = nearby["checks"][row["nearby"]]
            item["comparison"] = {
                "photos": [handles[f["id"]] for f in check["frames"]],
                "axis": check["axis"],
                "pairOnly": check["pair"],
                "support": check["support"],
                "difference": check["difference"],
                "compared": check["neighbors"],
            }
            if check["pair"] and "face" not in row:
                group = "pairs"
        if "face" in row:
            cue = faces["checks"][row["face"]]
            item["face"] = {
                key: cue[key] for key in ("reason", "faces", "source", "editable")
            }
            if cue["kept"]:
                group = "kept"
        groups[group].append(item)
    # Keep style separate from lighting corrections. A photographer may
    # intentionally insert a monochrome frame in a color sequence.
    kept = {row["photo"] for row in groups["kept"]}
    drift = report.get("regionDrift", {})
    for key, field in (("region", "regionDrift"), ("context", "context")):
        groups[key] = [
            {"photo": handles[c["frames"][0]],
             "references": [handles[f] for f in c["frames"][1:]],
             "axis": c["axis"], "difference": c["difference"], "support": c["support"]}
            for c in report.get(field, {}).get("checks", [])
            if handles[c["frames"][0]] not in kept
        ]
    groups["anchors"] = [
        dict(photo=handles[a["anchor"]], members=[handles[k] for k in a["members"]],
             stable=a["stable"], held=a.get("held", 0), checks=[
                 dict(photo=handles[c["id"]], axis=c["axis"], difference=c["difference"])
                 for c in a["checks"]])
        for a in report.get("anchors", [])
        if not any(handles[k] in kept for k in a["members"])
    ]
    groups["style"] = [
        {"photo": handles[fid], "references": [handles[a], handles[b]],
         "appearance": "monochrome between color edits"}
        for fid, a, b in nearby.get("styleBreaks", [])
        if handles[fid] not in kept
    ]
    groups["consensus"] = sorted(
        (item for item in groups["attention"]
         if "comparison" in item and not item["comparison"]["pairOnly"]),
        key=lambda item: (-item["comparison"]["support"],
                          -abs(item["comparison"]["difference"])),
    )
    # These are overlapping filters on active evidence, not extra photos.
    topics = {
        k: [] for k in ("black", "white", "red", "backlight", "light", "warmth", "tint")
    }
    for item in groups["attention"] + groups["pairs"]:
        if "face" in item:
            topics[item["face"]["reason"]].append(item)
        if "comparison" in item:
            topics[item["comparison"]["axis"]].append(item)
    for key in ("unedited", "incomplete"):
        groups[key] = [{"photo": handles[fid]} for fid in report[key]]
    summary = {
        "total": report["total"],
        "skipped": report["total"] - report["eligible"],
        "read": report["read"],
        "anchorCoverage": sum(len(a["members"]) for a in groups["anchors"]),
        "anchorHeld": sum(a["held"] for a in groups["anchors"]),
        "anchorChecks": sum(len(a["checks"]) for a in groups["anchors"]),
        "contextCompared": report.get("context", {}).get("compared", 0),
        "regionCompared": drift.get("compared", 0),
        "faceMeasured": faces["measured"],
        "faceUnavailable": faces["unavailable"],
        "compared": nearby["compared"],
        "unmatched": report["unmatched"],
        "topics": {k: len(v) for k, v in topics.items() if v},
        "counts": {k: len(v) for k, v in groups.items()},
        "guidance": (
            "Review uses local catalog or story previews. For edited catalog photos check photo_preview "
            "with view renderers when cached before attributing a color shift to settings. "
            "Anchors are examples of local lighting, not exposure targets. Verify faces and intent. "
            "Held shifts lack agreement on aligned pixels. Do not propose fixes for them. "
            "Context uses similar scenes and image quartiles, not aligned pixels. Review only. "
            "Region compares one estimated face area in aligned frames with at least two references. "
            "Identity is unknown. Verify visually. Region and style are review only. "
            "Consensus overlaps attention. Signed differences are first minus references in approximate "
            "display Lab (light L*, tint a*, warmth b*), not slider values. Style is visual only and may be intentional. "
            "Snapshot only. Incomplete and unedited can overlap review rows. No finding does not prove quality. "
            "Preserve kept light. Verify the region before a face trial. For a pair ask which side to change. "
            "Recheck the current photos before proposing anything."
        ),
    }
    return summary, {**groups, **topics}


def start(engine, session, lock, ids, photos):
    # Called under the same lock as connect/disconnect. The worker never holds
    # that lock while opening a preview or running computer vision.
    if not session["previews"]:
        raise HTTPException(403, "Enable previews in Studio.")
    if session.get("gallery", {}).get("status") == "running":
        raise HTTPException(409, "Wait for the current gallery or cancel it.")
    sid = session["shoot"]
    handles = dict(zip(ids, photos))
    task = {"review": secrets.token_hex(12), "status": "running", "total": len(ids)}

    def active():
        return (
            session.get("gallery") is task
            and task["status"] == "running"
            and session["until"] > time.time()
        )

    def tick(phase, done, total):
        with lock:
            if not active():
                raise ValueError("Review ended.")
            task.update(phase=("faces", "nearby")[phase], checked=done, total=total)

    def run():
        try:
            tick(0, 0, len(ids))
            report = studio_gallery.scan(engine, sid, "shoot", ids, tick)
            result = _summarize(report, handles)
        except Exception:  # noqa: BLE001 - background task must return a sanitized failure
            # Do not disclose paths, database exceptions or expired session state.
            with lock:
                if active():
                    task.update(status="failed")
            return
        with lock:
            if active():
                task.update(status="done", result=result, snapshot=report)

    session["gallery"] = task
    try:
        threading.Thread(target=run, name="Studio gallery", daemon=True).start()
    except RuntimeError:
        del session["gallery"]
        raise HTTPException(409, "Cannot start gallery review.") from None
    session["pending"] = [p for p in session["pending"] if p["intent"] != "gallerySet"]
    return {k: task[k] for k in ("review", "status", "total")}


def read(session, args, cancel=False):
    task = session.get("gallery")
    if not session["previews"] or not task or task["review"] != args["review"]:
        raise HTTPException(403, "Review unavailable.")
    if cancel and task["status"] == "running":
        task.update(status="cancelled")
    if task["status"] != "done" or cancel:
        return {
            key: task[key]
            for key in ("review", "status", "total", "phase", "checked")
            if key in task
        }
    summary, groups = task["result"]
    rows = groups[args["section"]]
    offset = args["offset"]
    end = offset + 20
    return {
        "review": task["review"],
        "status": "done",
        **summary,
        "section": args["section"],
        "rows": rows[offset:end],
        "nextOffset": end if end < len(rows) else None,
    }


def project(engine, session, args):
    task = session.get("gallery")
    if (
        not session["previews"]
        or not task
        or task["review"] != args["review"]
        or task["status"] != "done"
        or session["until"] <= time.time()
    ):
        raise HTTPException(403, "Review unavailable.")
    return studio_gallery.corrections(
        engine, session["shoot"], task["snapshot"], args["topic"], args["care"]
    )


def propose(engine, session, args):
    projection = project(engine, session, args)
    return {
        "intent": "gallerySet",
        "scope": "group",
        "group": [item["id"] for item in projection["checks"]],
        **args,
    }


def accept(engine, session, item):
    """Only the authenticated app can materialize a review. No approvals carry over."""
    projection = project(engine, session, item)
    if [cue["id"] for cue in projection["checks"]] != item["group"]:
        raise ValueError("Lighting decisions changed.")
    # Each preview will check the original stamp, version and render again.
    key = studio_gallery.open_corrections(engine, session["shoot"], projection)
    return {**item, "job": key}
