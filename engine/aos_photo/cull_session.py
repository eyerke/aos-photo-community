"""One-shoot culling tools. Agents may inspect and propose, never change flags."""

import json
import secrets
from pathlib import Path

from fastapi import HTTPException

from aos_engine import clock_gaps, shortlist, shortlist_alternates, shortlist_audit

TOOLS = {
    "prepare_story_cull",
    "prepare_wedding_cull",
    "cull_status",
    "propose_cull",
    "check_capture_times",
    "preview_shortlist",
    "preview_shortlist_percent",
    "shortlist_page",
    "protect_shortlist",
    "audit_cull",
    "cull_audit_page",
    "propose_flag_additions",
    "propose_flag_exchange",
    "propose_shortlist",
    "list_bursts",
    "burst_alternatives",
    "compare_burst",
    "propose_burst_choice",
}
STALE = "Run a fresh review in the current session."
BUSY = "Wait for the current shoot task to finish."


def status(engine, sid, session=None):
    rows = engine.db.query(
        """SELECT id,pick,cull_score,locked_manual,group_id,eyes,misfire,label,blur,duplicate_of
           FROM frames WHERE shoot_id=?""",
        (sid,),
    )
    latest = engine.db.query_one(
        """SELECT id,status FROM jobs WHERE shoot_id=? AND kind IN ('cull','studio-cull')
           ORDER BY created_at DESC,rowid DESC LIMIT 1""",
        (sid,),
    )
    last = engine.db.query_one(
        """SELECT result_json FROM jobs WHERE shoot_id=? AND kind IN ('cull','studio-cull','workflow')
                               AND status='done' ORDER BY updated_at DESC,rowid DESC LIMIT 1""",
        (sid,),
    )
    model = {"ranker": "unrecorded", "dinov2Frames": None}
    if last:
        try:
            record = json.loads(last["result_json"] or "{}")
        except ValueError:
            record = None
        report = record.get("culling_model") if isinstance(record, dict) else None
        if (
            isinstance(report, dict)
            and report.get("ranker") in ("LightGBM LambdaRank", "unavailable")
            and type(report.get("dinov2_onnx")) is int
            and report["dinov2_onnx"] >= 0
        ):
            model = {"ranker": report["ranker"], "dinov2Frames": report["dinov2_onnx"]}
    total = len(rows)
    scored = sum(r["cull_score"] is not None for r in rows)
    result = {
        "total": total,
        "scored": scored,
        "unscored": total - scored,
        "flagged": sum(r["pick"] == 1 for r in rows),
        "rejected": sum(r["pick"] == -1 for r in rows),
        "locked": sum(bool(r["locked_manual"]) for r in rows),
        "review": sum(r["label"] == "Yellow" for r in rows),
        "groups": len({r["group_id"] for r in rows if r["group_id"]}),
        "eyesUncertain": sum(r["eyes"] == "cant_tell" for r in rows),
        "busy": _busy(engine, sid),
        "lastCullRequest": latest["status"]
        if latest
        and latest["status"] in ("queued", "running", "done", "cancelled", "error")
        else "unrecorded",
        "lastCompletedCull": model,
    }
    if scored and not result["busy"]:
        # Keep the status call metadata-only. Secondary eye warnings count too.
        by_id = {row["id"]: row for row in rows}
        for face in engine.db.query(
            "SELECT frame_id,eye_open FROM faces WHERE shoot_id=?", (sid,)
        ):
            if face["frame_id"] in by_id:
                by_id[face["frame_id"]].setdefault("faces", []).append(
                    {"eye_open_score": face["eye_open"]}
                )
        result["target"] = shortlist.target_guide(rows)
    if session is not None:
        # A reviewed proposal is not evidence that a new job has run. Give
        # agents a session-local marker, never the catalog job ID.
        if latest and session.get("cullJob") != latest["id"]:
            session["cullJob"] = latest["id"]
            session["cullRun"] = secrets.token_hex(12)
        result["lastCullRun"] = session.get("cullRun") if latest else None
    return result


def _busy(engine, sid):
    return bool(
        engine.db.query_one(
            "SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('queued','running')",
            (sid,),
        )
    )


def _shortlist(engine, sid, options, from_revision=None):
    if _busy(engine, sid):
        raise HTTPException(409, BUSY)
    return engine.select_top(
        sid,
        options["count"],
        preview=True,
        exact=options["method"] != "variety",
        spread=options["method"] in ("timeline", "personal"),
        personal=options["method"] == "personal",
        story=options["method"] in ("story", "wedding"),
        wedding=options["method"] == "wedding",
        avoid_blinks=options["eyes"] == "avoid-warnings",
        must_keep=options.get("mustKeep"),
        from_revision=from_revision,
    )


def _page(rows, args, project):
    start = args["offset"]
    end = start + args["limit"]
    return {
        "total": len(rows),
        "nextOffset": end if end < len(rows) else None,
        "items": [project(row) for row in rows[start:end]],
    }


def _queue(session, item):
    if not any(
        {k: v for k, v in prior.items() if k != "id"} == item
        for prior in session["pending"]
    ):
        if len(session["pending"]) >= 8:
            raise HTTPException(409, "Review pending proposals.")
        session["pending"].append({"id": secrets.token_hex(10), **item})
    return {"queued": True, "applied": False}


def _options(engine, sid, session, args, from_revision=None):
    if args["method"] in ("story", "wedding") and not (session["details"] and session["previews"]):
        raise HTTPException(403, "Enable details and previews for Story.")
    if args["method"] in ("variety", "personal") and not session["details"]:
        # Do not run new analysis on unembedded previews for a summary session.
        raise HTTPException(403, "Enable photo details in Studio.")
    if "percent" in args:
        total = engine.db.query_one(
            "SELECT COUNT(*) AS n FROM frames WHERE shoot_id=?", (sid,)
        )["n"]
        args = dict(args, count=shortlist.percent_count(total, args["percent"]))
    data = _shortlist(engine, sid, args, from_revision)
    if "percent" in args and data["frame_count"] != total:
        raise HTTPException(409, STALE)
    token = secrets.token_hex(12)
    previews = session.setdefault("shortlists", {})
    if len(previews) >= 8:
        del previews[next(iter(previews))]
    previews[token] = (args, data["revision"])
    timeline = data["timeline"]
    # Never echo the internal options. They can contain catalog identities.
    summary = {k: args[k] for k in ("count", "percent", "method", "eyes") if k in args}
    if session["details"]:
        summary["fiveStarOutside"] = len(
            set(data["five_star_ids"]) - set(data["selected_ids"])
        )
    if keep := data["must_keep"]:
        summary["mustKeep"] = {
            "source": args["mustKeep"]["source"],
            "required": len(keep["ids"]),
            "recovered": len(keep["recovered_ids"]),
            "displaced": len(keep["displaced_ids"]),
            "extra": len(keep["extra_ids"]),
            "eyeWarnings": len(keep["warning_ids"]),
            "duplicatesOrMisfires": len(keep["exception_ids"]),
        }
    return dict(
        review=token,
        **summary,
        selected=data["selected"],
        capacity=data["capacity"],
        **({"personal": data["personal"]} if "personal" in data else {}),
        **({"wedding": data["wedding"]["summary"]} if "wedding" in data else {}),
        **({"story": data["story"]} if "story" in data else {}),
        sameCount=data["same_count"],
        total=data["frame_count"],
        added=len(data["added_ids"]),
        removed=len(data["removed_ids"]),
        protected=data["locked"],
        eyeWarnings=len(data["warning_ids"]),
        missingScenes=data["missing_scenes"],
        timeline={k: timeline[k] for k in ("periods", "covered", "untimed")},
        applied=False,
    )


def _pair_plan(engine, sid, anchor, alternate, choice):
    # Scope Studio to these two frame identities, even when different cards
    # reuse filenames. The app verifies the narrower revision again on open.
    return shortlist_alternates.review(
        engine.db,
        sid,
        {
            "action": "preview",
            "frame": anchor,
            "partner": {"id": alternate, "intent": choice},
        },
    )


def accept(engine, session, item):
    sid = session["shoot"]
    if _busy(engine, sid):
        raise HTTPException(409, BUSY)
    if item["intent"] == "cull":
        return item
    if item["intent"] == "flagAdditions":
        report = shortlist_audit.audit(
            engine,
            sid,
            expected=item["cullRevision"],
            additions=item["additions"],
            exchange="exchangeApproval" in item,
        )
        if (
            "exchangeApproval" in item
            and report["approval"] != item["exchangeApproval"]
        ):
            raise HTTPException(409, STALE)
        return item
    if item["intent"] == "burstChoice":
        data = _pair_plan(
            engine, sid, item["target"], item["replacement"], item["mode"]
        )
    else:
        data = _shortlist(engine, sid, item["options"])
    if data["revision"] != item["cullRevision"]:
        raise HTTPException(409, STALE)
    return item


def call(engine, session, name, args, handle, resolve, jpeg):
    sid = session["shoot"]
    if name == "cull_status":
        return status(engine, sid, session)
    if _busy(engine, sid):
        raise HTTPException(409, BUSY)
    if name in ("prepare_story_cull", "prepare_wedding_cull"):
        import time
        from aos_engine import story_cull

        if not (session["details"] and session["previews"]):
            raise HTTPException(403, "Enable photo details and previews.")
        generation = session["generation"]
        return story_cull.prepare(engine, sid, lambda: (
            session.get("generation") == generation and session.get("until", 0) > time.time()
        ), wedding=name == "prepare_wedding_cull")
    if name == "audit_cull":
        data = shortlist_audit.audit(engine, sid)
        if session.get("auditRevision") != data["revision"]:
            session["auditReview"] = secrets.token_hex(12)
            session["auditRevision"] = data["revision"]
        return dict(data["summary"], review=session["auditReview"], applied=False)
    if name in ("cull_audit_page", "propose_flag_additions", "propose_flag_exchange"):
        if not session["details"]:
            raise HTTPException(403, "Enable photo details in Studio.")
        if session.get("auditReview") != args["review"]:
            raise HTTPException(409, STALE)
        revision = session["auditRevision"]
        if name != "cull_audit_page":
            exchange = name == "propose_flag_exchange"
            ids = [resolve(h) for h in args["photos"]]
            report = shortlist_audit.audit(
                engine, sid, expected=revision, additions=ids, exchange=exchange
            )
            return dict(
                _queue(
                    session,
                    {
                        "intent": "flagAdditions",
                        "scope": "shoot",
                        "additions": ids,
                        **(
                            {"exchangeApproval": report["approval"]} if exchange else {}
                        ),
                        "cullRevision": revision,
                    },
                ),
                before=report["before"],
                after=report["after"],
                **(
                    {
                        "leaving": [handle(fid) for fid in report["leaving"]],
                        "retained": [handle(fid) for fid in report["retained"]],
                    }
                    if exchange
                    else {}
                ),
            )
        data = shortlist_audit.audit(engine, sid, expected=revision)
        rows = [
            row
            for row in data["items"]
            if args["selection"] == "all" or args["selection"] in row["reasons"]
        ]

        def project(row):
            return dict(
                {k: v for k, v in row.items() if k != "id"}, photo=handle(row["id"])
            )

        return _page(rows, args, project)
    if name == "propose_cull":
        return _queue(session, {"intent": "cull", "scope": "shoot"})
    if name == "check_capture_times":
        report = clock_gaps.report(engine.db, sid)
        return {
            "warnings": len(report["issues"]),
            "patterns": [
                {
                    "seconds": issue["seconds"],
                    "pairs": len(issue["pairs"]),
                    "bodyIdentified": issue["identified"],
                }
                for issue in report["issues"][:20]
            ],
            "applied": False,
        }
    if name in ("preview_shortlist", "preview_shortlist_percent"):
        return _options(engine, sid, session, args)
    if name in ("shortlist_page", "propose_shortlist", "protect_shortlist"):
        record = session.get("shortlists", {}).get(args["review"])
        if not record:
            raise HTTPException(409, STALE)
        options, revision = record
        if name != "propose_shortlist" and not session["details"]:
            raise HTTPException(403, "Enable photo details in Studio.")
        if name == "protect_shortlist":
            if "mustKeep" in options:
                raise HTTPException(409, STALE)
            keep = {"source": args["source"]}
            if args["source"] == "photos":
                keep["photos"] = [resolve(h) for h in args["photos"]]
            return _options(
                engine, sid, session, dict(options, mustKeep=keep), revision
            )
        data = _shortlist(engine, sid, options)
        if data["revision"] != revision:
            raise HTTPException(409, STALE)
        if name == "propose_shortlist":
            return _queue(
                session,
                {
                    "intent": "shortlistPreview",
                    "scope": "shoot",
                    "count": options["count"],
                    "options": options,
                    "cullRevision": revision,
                },
            )
        selection = args["selection"]
        protected = set(data["locked_ids"])
        warnings = set(data["warning_ids"])
        uncertainty = None
        if selection == "personal_review":
            if "personal" not in data:
                raise HTTPException(409, "Preview Personal timeline first.")
            rows = data["personal_review"]
            warnings = set(data["personal_warnings"])
        elif selection in ("moment_added", "moment_removed", "moment_outside"):
            if "wedding" not in data:
                raise HTTPException(409, "Preview Wedding moments first.")
            rows = data["wedding"][selection]
        elif selection == "five_star_outside":
            rows = sorted(set(data["five_star_ids"]) - set(data["selected_ids"]))
        elif selection in ("required", "recovered", "displaced", "extra"):
            keep = data["must_keep"]
            if not keep:
                raise HTTPException(409, "Use protect_shortlist first.")
            rows = keep["ids" if selection == "required" else selection + "_ids"]
        elif selection in ("score_only", "timeline_only"):
            changes = data["differences"]
            if not changes:
                raise HTTPException(
                    409, "Preview an exact shortlist with multiple capture periods."
                )
            rows = changes[selection]
            warnings = set(changes["warning_ids"])
            uncertainty = set(changes["uncertain_ids"])
        else:
            field = {
                "proposed": "selected_ids",
                "added": "added_ids",
                "removed": "removed_ids",
            }[selection]
            rows = data[field]
        signals = None
        if options["method"] in ("story", "wedding"):
            from aos_engine import story_cull
            _, signals, _ = story_cull.read(engine, sid, options["method"] == "wedding")
        return _page(
            rows,
            args,
            lambda x: {
                "photo": handle(x),
                "protected": x in protected,
                **({"subject": signals.get(x)} if signals is not None else {}),
                "selectedEyeWarning": x in warnings,
                **(
                    {"eyesUncertain": x in uncertainty}
                    if uncertainty is not None
                    else {}
                ),
            },
        )
    if not session["details"]:
        raise HTTPException(403, "Enable photo details in Studio.")
    if name == "compare_burst" and not session["previews"]:
        raise HTTPException(403, "Enable photo previews in Studio.")
    plan = shortlist_alternates.review(engine.db, sid, {"action": "preview"})
    photos = plan["photos"]
    groups = {p["id"]: p["options"] for p in plan["pairs"]}
    if name == "list_bursts":
        if session.get("burstRevision") != plan["revision"]:
            session["burstRevision"] = plan["revision"]
            session["burstReview"] = secrets.token_hex(12)

        # Filter alternatives, not just the first capture of each burst.
        # Keep the review bound to the whole set for subsequent paging.
        def included(anchor, option):
            if args["filter"] == "long":
                return len(groups[anchor]) >= 4
            if args["filter"] == "eyes":
                return option["reason"] == "eyes"
            if args["filter"] == "groups":
                c = option["comparison"]
                return max(c["current"], c["alternative"]) > 1
            return True

        hits = {
            a: [o for o in options if included(a, o)] for a, options in groups.items()
        }
        rows = [a for a in groups if hits[a]]
        return dict(
            _page(
                rows,
                args,
                lambda a: {
                    "photo": handle(a),
                    "eyes": photos[a]["eyes"],
                    "count": len(groups[a]),
                    "matchingCount": len(hits[a]),
                    "firstAlternative": handle(hits[a][0]["id"]),
                    "comparison": hits[a][0]["comparison"],
                    "reason": hits[a][0]["reason"],
                },
            ),
            review=session["burstReview"],
            flagged=plan["flagged"],
        )
    if args["review"] != session.get("burstReview") or plan["revision"] != session.get(
        "burstRevision"
    ):
        raise HTTPException(409, STALE)
    anchor = resolve(args["photo"])
    if anchor not in groups:
        raise HTTPException(409, STALE)
    if name == "burst_alternatives":

        def option(row):
            photo = photos[row["id"]]
            return {
                "alternative": handle(row["id"]),
                "reason": row["reason"],
                "eyes": photo["eyes"],
                "soft": photo["soft"],
                "similar": photo["similar"],
                "matchedFace": bool(row["match"]),
                "comparison": row["comparison"],
            }

        return _page(groups[anchor], args, option)
    other = resolve(args["alternative"])
    selected = next((o for o in groups[anchor] if o["id"] == other), None)
    if not selected:
        raise HTTPException(409, STALE)
    if name == "compare_burst":
        images = []
        for fid in (anchor, other):
            row = engine.db.query_one(
                "SELECT preview_path FROM frames WHERE id=? AND shoot_id=?", (fid, sid)
            )
            path = Path(row["preview_path"])
            if (
                path.is_symlink()
                or path.name != fid + ".jpg"
                or not path.resolve().is_relative_to(
                    engine.root.resolve() / "previews" / sid
                )
            ):
                raise ValueError("Preview unavailable")
            images.append(jpeg(path.read_bytes()))
        if (
            shortlist_alternates.review(engine.db, sid, {"action": "preview"})[
                "revision"
            ]
            != plan["revision"]
        ):
            raise HTTPException(409, STALE)
        return {
            "order": ["current", "alternative"],
            "comparison": selected["comparison"],
            "reason": selected["reason"],
            "view": "original",
            "_images": images,
        }
    if name != "propose_burst_choice":
        raise HTTPException(400, "Unknown culling tool.")
    chosen = _pair_plan(engine, sid, anchor, other, args["choice"])
    if (
        shortlist_alternates.review(engine.db, sid, {"action": "preview"})["revision"]
        != plan["revision"]
    ):
        raise HTTPException(409, STALE)
    adding = args["choice"] == "both"
    return dict(
        _queue(
            session,
            {
                "intent": "burstChoice",
                "target": anchor,
                "replacement": other,
                "mode": args["choice"],
                "cullRevision": chosen["revision"],
            },
        ),
        comparison=selected["comparison"],
        reason=selected["reason"],
        flaggedBefore=plan["flagged"],
        flaggedAfter=plan["flagged"] + int(adding),
    )
