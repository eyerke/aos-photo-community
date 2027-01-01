"""Review omissions in existing flags. No scoring, remote calls or inferred identities."""

from . import shortlist, shortlist_timeline

STALE = "The cull changed. Ask Studio to check for missed photos again."


def _check_idle(db, sid):
    if db.query_one(
        "SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('queued','running')",
        (sid,),
    ):
        raise ValueError(
            "Wait for the shoot to finish before checking for missed photos."
        )


def audit(
    engine,
    sid,
    *,
    expected=None,
    additions=None,
    approval=None,
    exchange=False,
    leaving=None,
    preserve=None,
):
    _check_idle(engine.db, sid)
    frames = engine.list_frames(sid, include_embeddings=False)
    if not frames:
        raise ValueError("Open a shoot with photos first.")
    selected = {f["id"] for f in frames if f["pick"] == 1}
    scored = sum(f["cull_score"] is not None for f in frames)
    if not scored or not selected:
        raise ValueError(
            "Start with a scored shoot and at least one flag. Try “How many should I keep?”"
        )
    times = shortlist_timeline.periods(frames)
    time_report = shortlist_timeline.report(times, selected)
    time_gaps = set(time_report["gaps"])
    groups = {f["group_id"] for f in frames if f["group_id"]}
    represented = {
        f["group_id"] for f in frames if f["id"] in selected and f["group_id"]
    }
    warnings = {f["id"] for f in frames if shortlist.has_eye_warning(f)}
    uncertain = {f["id"] for f in frames if shortlist.uncertain_eyes(f)}
    stars, periods, bursts = {}, {}, {}
    # A manual rejection, an unscored import or a derived copy is never
    # a rescue suggestion. Count all five-star omissions for transparency.
    missing_stars = 0
    for f in frames:
        fid, group = f["id"], f["group_id"]
        if fid in selected:
            continue
        favorite = f["rating"] == 5
        missing_stars += int(favorite)
        if (
            f["locked_manual"]
            or f["user_pick"] == -1
            or f["cull_score"] is None
            or f.get("is_retouched_copy")
            or f["misfire"]
            or f["duplicate_of"]
        ):
            continue
        if favorite:
            stars[fid] = f
        if (
            f["blur"]
            or fid in warnings
            or f.get("exposure_badge") in ("overexposed", "underexposed")
        ):
            continue
        # One existing score leader per gap, with deterministic ties.
        for index, key in (
            (periods, times[fid] if fid in time_gaps else None),
            (bursts, group if group and group not in represented else None),
        ):
            if key is not None and (
                key not in index or f["cull_score"] > index[key]["cull_score"]
            ):
                index[key] = f

    tags = {}
    for label, collection in (("stars", stars), ("time", periods), ("bursts", bursts)):
        for f in collection.values():
            tags.setdefault(f["id"], []).append(label)
    findings = [
        {
            "id": f["id"],
            "reasons": tags[f["id"]],
            "eyeWarning": f["id"] in warnings,
            "eyesUncertain": f["id"] in uncertain,
            "soft": bool(f["blur"]),
            "exposure": f.get("exposure_badge")
            if f.get("exposure_badge") in ("overexposed", "underexposed")
            else None,
        }
        for f in frames
        if f["id"] in tags
    ]
    # Bind both the evidence and eligibility to the review. A new job or
    # changed flags, ratings, scores, face measurements or groups invalidate it.
    options = ("cull-audit-v1", findings)
    revision, _ = shortlist.publish(
        engine.db, sid, frames, selected, options, True, expected
    )
    summary = {
        "total": len(frames),
        "flagged": len(selected),
        "unscored": len(frames) - scored,
        "fiveStarOutside": missing_stars,
        "gapPeriods": time_report["periods"] - time_report["covered"],
        "untimed": time_report["untimed"],
        "missingBursts": len(groups - represented),
        "ungrouped": sum(not f["group_id"] for f in frames),
        "flaggedEyeWarnings": len(warnings & selected),
        "flaggedEyesUncertain": len(uncertain & selected),
        "flaggedSoft": sum(bool(f["blur"]) for f in frames if f["id"] in selected),
        "candidates": len(findings),
        "stars": len(stars),
        "time": len(periods),
        "bursts": len(bursts),
    }
    if additions is None:
        return {"revision": revision, "summary": summary, "items": findings}
    if (
        not expected
        or not isinstance(additions, list)
        or not 1 <= len(additions) <= 250
        or any(not isinstance(i, str) or i not in tags for i in additions)
        or len(set(additions)) != len(additions)
    ):
        raise ValueError(
            "Choose up to 250 distinct suggestions from the current review."
        )
    _check_idle(engine.db, sid)
    if exchange:
        from .shortlist_exchange import exchange as preview_exchange

        return preview_exchange(
            engine,
            sid,
            revision,
            frames,
            times,
            additions,
            approval,
            leaving,
            preserve or [],
        )
    token, undo = shortlist.publish(
        engine.db,
        sid,
        frames,
        set(additions),
        ("add-flags-v1", revision),
        approval is None,
        approval,
        add_only=True,
    )
    return {
        "approval": token,
        "ids": additions,
        "before": len(selected),
        "after": len(selected) + len(additions),
        "undo": undo,
    }


def request(engine, sid, body):
    if not isinstance(body, dict):
        raise TypeError(STALE)
    action = body.get("action")
    fields = {"action", "revision", "ids"}
    if action in ("previewExchange", "applyExchange") and "preserve" in body:
        fields.add("preserve")
        ids = body["preserve"]
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 250
            or not all(isinstance(i, str) for i in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError(STALE)
    if action == "applyExchange":
        fields.add("leaving")
        if not isinstance(body.get("leaving"), list):
            raise ValueError(STALE)
    if action in ("apply", "applyExchange"):
        fields.add("approval")
        if not isinstance(body.get("approval"), str) or not body["approval"]:
            raise ValueError(STALE)
    if (
        action not in ("preview", "apply", "previewExchange", "applyExchange")
        or body.keys() != fields
        or not isinstance(body["revision"], str)
        or not isinstance(body["ids"], list)
    ):
        raise ValueError(STALE)
    try:
        return audit(
            engine,
            sid,
            expected=body["revision"],
            additions=body["ids"],
            approval=body.get("approval"),
            exchange=action in ("previewExchange", "applyExchange"),
            leaving=body.get("leaving"),
            preserve=body.get("preserve"),
        )
    except RuntimeError:
        raise ValueError(STALE) from None
