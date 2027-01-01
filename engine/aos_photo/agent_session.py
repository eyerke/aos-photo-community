"""Revocable access with one active shoot. Only app-authorized callers can accept a proposal."""

import base64
import json
import secrets
import sys
import threading
import time
from collections import Counter
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

from fastapi import Depends, Header, HTTPException
from PIL import Image, ImageOps

from aos_engine import (
    studio_detail,
    studio_find,
    studio_mcp,
    studio_sight,
    studio_story,
)
from aos_engine.config import engine_port
from aos_engine.portrait_desk import _replace
from aos_engine.studio_edits import LIMITS

from . import agent_receipts, cull_session, studio_actions

TONE_KEY = "Rendered preview percentages at 0–3 and 252–255. RGB requires all three channels. This cannot establish RAW clipping or identify a subject."


def compare_recipes(changes, sid, fid, args, *, details=False):
    """Hold the same catalog state for both dry runs. Never replace a pending edit."""
    different = sorted(
        k
        for k in args.get("a", {}).keys() | args.get("b", {}).keys()
        if args["a"].get(k, 0) != args["b"].get(k, 0)
    )
    if "a" in args and not different:
        raise ValueError("Use distinct recipes.")
    engine = changes.e
    if not engine._preview_lock.acquire(blocking=False):
        raise ValueError("Busy")
    try:
        story = args.get("view") == "story"
        raw = (
            studio_detail.story_image(engine, sid, fid)
            if story
            else studio_story.paths(
                engine, engine.get_frame(fid), refresh=False
            ).read_bytes()
        )
        recipes = {k: args[k] for k in ("a", "b") if k in args}
        data, effective = studio_detail.versions(changes, sid, fid, recipes, raw)
    finally:
        engine._preview_lock.release()
    metrics, regions, images, differences = {}, {}, [], {}
    tracked = None
    for key, raw in data.items():
        image = studio_detail.oriented(raw)
        metrics[key] = studio_detail.measure(image)["meter"]
        if details:
            if key == "current":
                baseline = image
                tracked = studio_sight.report(image)
            else:
                studio_sight.track(tracked, baseline, image, key)
        if "area" in args:
            sample = studio_detail.cut(image, args["area"])
            if key == "current":
                original = image.copy()
                base_crop = sample
            else:
                studio_detail.aligned(original, image)
                differences[key] = studio_detail.pixel_change(base_crop, sample)
            regions[key] = studio_detail.measure(sample)
            # Never expose finer spatial detail than the approved 768px preview.
            image.thumbnail((768, 768))
            images.append(
                studio_detail.photo(studio_detail.cut(image, args["area"]), 448)
            )
        else:
            images.append(small_jpeg(raw))
    result = {
        "photo": args["photo"],
        "order": list(data),
        "unit": TONE_KEY,
        "meter": metrics,
        "applied": False,
        "_images": images,
    }
    if regions:
        result.update(
            area=args["area"],
            region=regions,
            view="saved proof" if story else "catalog",
        )
    if tracked is not None:
        result.update(details=tracked, detailUnit=studio_sight.UNIT, view="catalog")
    if differences:
        result.update(
            areaChange=differences,
            changeUnit="Each crop vs current. Mean absolute channel difference (0–255) and percent of pixels moving at least 4 levels in any channel. Null for unequal sizes. Small shifts can be compression noise. This does not measure quality.",
        )
    if different:
        applied = sorted(
            k for k in different if effective["a"].get(k) != effective["b"].get(k)
        )
        result.update(
            changedControls=applied,
            singleVariable=len(applied) == 1,
            effective=effective,
        )
    return result


@contextmanager
def checked():
    try:
        yield
    except (KeyError, ValueError, RuntimeError, TypeError, OSError):
        raise HTTPException(409, "Preview or inspection unavailable.") from None


def small_jpeg(data, edge=768):
    with Image.open(BytesIO(data)) as source:
        small = ImageOps.exif_transpose(source).convert("RGB")
        small.thumbnail((edge, edge))
        small.info.clear()
        stream = BytesIO()
        small.save(stream, "JPEG", quality=78)
        return base64.b64encode(stream.getvalue()).decode()


def catalog_preview(engine, frame, view):
    """Use the editor's current saved proof without starting a RAW job from MCP."""
    from aos_engine import adobe_develop

    fid = frame["id"]
    display = adobe_develop.preview(engine, fid, cached_only=True)
    if display:
        try:
            proof = small_jpeg(Path(display).read_bytes())
        except (OSError, ValueError):
            display = None
    if view == "renderers" and not display:
        raise ValueError("No current display proof")
    if not display or view == "renderers":
        try:
            data = studio_story.paths(engine, frame, refresh=False).read_bytes()
        except ValueError:
            data = engine.pending_review_bytes(frame["shoot_id"], fid)
            if not data:
                raise
        native = small_jpeg(data)
    if display and adobe_develop.preview(engine, fid, cached_only=True) != display:
        raise ValueError("Saved edit changed")
    if view == "renderers":
        from aos_engine.studio_sequence import renderer_difference

        delta = renderer_difference(base64.b64decode(native), base64.b64decode(proof))
        return {"view": view, "order": ["native", "Adobe display"],
                "displayDifference": delta, "_images": [native, proof]}
    return {"view": "catalog", "renderer": "Adobe display" if display else "catalog fallback",
            "_images": [proof if display else native]}


def register_agents(app, guard, workflow, changes, color_checks):
    engine = app.state.engine
    file = engine.root / "Studio session.json"
    lock = threading.RLock()
    session = {}
    args = (
        ["--mcp"]
        if getattr(sys, "frozen", False)
        else ["-I", str(Path(studio_mcp.__file__).resolve())]
    )
    # Use the same catalog even when the external client starts with a clean
    # environment. Session credentials are never part of this configuration.
    config = {
        "mcpServers": {
            "studio-y-photo": {
                "command": sys.executable,
                "args": args,
                "env": {"AOS_DATA_DIR": str(engine.root.resolve())},
            }
        }
    }

    def activate(shoot, details, previews, library, scope=None):
        # Keep numeric deadlines for existing in-flight gallery checks.
        info = {
            "until": 253402300799 if library else int(time.time()) + 1800,
            "ticket": secrets.token_urlsafe(),
            "port": engine_port(),
        }
        if library:
            info.update(library=library, scope=scope or secrets.token_hex(16),
                        shoot=shoot, details=details, previews=details and previews,
                        catalog=(engine.root / "app.db").stat().st_ino)
        _replace(file, json.dumps(info).encode())
        session.clear()
        session.update(info, shoot=shoot, details=details, previews=details and previews,
                       generation=secrets.token_hex(16), pending=[], used=0,
                       by_frame={}, handles={}, shoots={})

    # Only resume an explicit grant in this catalog. Never restore handles or approvals.
    try:
        saved = studio_mcp._read_session(file)
        if (isinstance(saved.get("library"), str) and len(saved["library"]) == 32
                and isinstance(saved.get("scope"), str) and len(saved["scope"]) == 32
                and saved.get("catalog") == (engine.root / "app.db").stat().st_ino
                and isinstance(saved.get("shoot"), str) and engine.get_shoot(saved["shoot"])):
            activate(saved["shoot"], saved.get("details") is True,
                     saved.get("previews") is True, saved["library"], saved["scope"])
    except (OSError, ValueError, RecursionError):
        pass

    def live():
        if session.get("until", 0) <= time.time():
            session.clear()
        return bool(session)

    @app.get("/studio/agents", dependencies=[Depends(guard)])
    def state():
        with lock:
            if not live():
                return {"active": False, "config": config, "pending": []}
            return {
                "active": True,
                "config": config,
                "shoot": session["shoot"],
                "until": session["until"],
                "library": bool(session.get("library")),
                "shootName": (engine.db.query_one("SELECT name FROM shoots WHERE id=?", (session["shoot"],)) or {}).get("name") if session.get("library") else None,
                "pending": session["pending"],
                "used": session["used"],
                "details": session["details"],
                "previews": session["previews"],
            }

    @app.post("/studio/agents")
    def manage(body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        with lock:
            action = body.get("action")
            if (
                action == "connect"
                and body.get("confirm") is True
                and engine.get_shoot(body.get("shoot"))
            ):
                library = secrets.token_hex(16) if body.get("library") is True else None
                activate(body["shoot"], body.get("details") is True,
                         body.get("previews") is True, library)
            elif action == "disconnect":
                file.unlink(missing_ok=True)
                session.clear()
            elif (
                action == "review" and live() and session["shoot"] == body.get("shoot")
            ):
                item = next(
                    (p for p in session["pending"] if p["id"] == body.get("id")), None
                )
                if not item:
                    raise HTTPException(409, "Proposal expired or already reviewed.")
                receipt = agent_receipts.transition(engine, session, item["id"], review=True)
                if receipt and item["intent"] == "starter":
                    item["starterReceipt"] = receipt
                if item["intent"] in ("burstChoice", "shortlistPreview", "cull", "flagAdditions"):
                    with checked():
                        item = cull_session.accept(engine, session, item)
                    if not live():
                        raise HTTPException(409, "Proposal expired.")
                if item["intent"] == "gallerySet":
                    from . import gallery_session

                    with checked():
                        item = gallery_session.accept(engine, session, item)
                if item.get("mode") == "lightroomProof":
                    session["xmpReview"] = item["id"]
                if item.get("mode") == "lightroomColor":
                    session["colorReview"] = item["id"]
                if item["intent"] == "colorSet":
                    session["colorSetReview"] = (item["id"], item["scope"])
                session["pending"] = [
                    p for p in session["pending"] if p["id"] != item["id"]
                ]
                return item
            elif action == "dismiss" and live():
                agent_receipts.transition(engine, session, body.get("id"), review=False)
                session["pending"] = [
                    p for p in session["pending"] if p["id"] != body.get("id")
                ]
            else:
                raise HTTPException(409, "Check the shoot and session.")
            return state()

    @app.get("/studio/desktop-tools", dependencies=[Depends(guard)])
    def desktop_tools():
        with lock:
            if not live():
                return {"active": False}
            return {"active": True, "shoot": session["shoot"], "generation": session["generation"]}

    @app.post("/studio/desktop-tools", dependencies=[Depends(guard)])
    def desktop_call(body: dict):
        # Bind even zero-argument proposals to the same revocable connection.
        with lock:
            if (not live() or body.get("confirm") is not True or body.get("shoot") != session["shoot"]
                    or body.get("generation") != session["generation"]):
                raise HTTPException(409, "Reconnect this shoot and request a new proposal.")
            args = body.get("arguments")
            if not studio_mcp.valid(body.get("name"), args):
                raise HTTPException(400, "Check tool parameters.")
            args = args.copy()
            if args.get("photo") == "0" * 24:
                fid = body.get("frame")
                if not isinstance(fid, str) or not engine.db.query_one(
                        "SELECT id FROM frames WHERE shoot_id=? AND id=?", (session["shoot"], fid)):
                    raise HTTPException(409, "Choose a photo in this shoot.")
                handle = session["by_frame"].setdefault(fid, secrets.token_hex(12))
                session["handles"][handle] = fid
                args["photo"] = handle
            ticket = session["ticket"]
        return tool({"name":body["name"], "arguments":args}, ticket)

    @app.post("/studio-agent")
    def tool(body: dict, x_studio_session: str = Header(default="")):
        with lock:
            if (
                not live()
                or not x_studio_session.isascii()
                or not secrets.compare_digest(x_studio_session, session["ticket"])
            ):
                raise HTTPException(403, "Session unavailable.")
            name, args = body.get("name"), body.get("arguments")
            if not studio_mcp.valid(name, args) or (not session.get("library") and session["used"] >= 300):
                raise HTTPException(
                    400, "Check tool parameters or start a new session."
                )
            session["used"] += 1
            sid = session["shoot"]
            if name in ("list_shoots", "select_shoot"):
                if not session.get("library"):
                    raise HTTPException(403, "Library access required.")
                if name == "list_shoots":
                    rows = engine.db.query(
                        "SELECT id,name,frame_count FROM shoots ORDER BY created_at DESC,id DESC"
                    )
                    return {"shoots": [
                        {"shoot": session["shoots"].setdefault(row["id"], secrets.token_hex(12)),
                         "name": row["name"], "total": row["frame_count"], "active": row["id"] == sid}
                        for row in rows
                    ]}
                target = next((key for key, handle in session["shoots"].items()
                               if handle == args["shoot"]), None)
                if not target or not engine.get_shoot(target):
                    raise HTTPException(409, "Refresh the shoot list.")
                if target != sid:
                    if session["pending"] or session.get("gallery", {}).get("status") == "running":
                        raise HTTPException(409, "Finish current reviews first.")
                    activate(target, session["details"], session["previews"], session["library"])
                return {"active": args["shoot"], "scope": session["scope"]}
            if not engine.get_shoot(sid):
                raise HTTPException(409, "Shoot unavailable.")
            if name in ("gallery_status", "cancel_gallery"):
                from . import gallery_session

                return gallery_session.read(
                    session, args, cancel=name == "cancel_gallery"
                )
            if name == "shoot_summary":
                rows = engine.db.query(
                    "SELECT camera,lens,pick FROM frames WHERE shoot_id=?", (sid,)
                )
                pairs = Counter((r["camera"], r["lens"]) for r in rows)
                return {
                    "total": len(rows),
                    "shortlist": sum(r["pick"] == 1 for r in rows),
                    "combinations": [
                        {"camera": a, "lens": b, "count": n}
                        for (a, b), n in pairs.most_common(24)
                    ],
                    "edited": engine.db.query_one(
                        "SELECT count(*) AS n FROM predictions WHERE shoot_id=?", (sid,)
                    )["n"],
                }
            if name == "story_coverage":
                story = studio_story.read(engine, sid)
                selected = set(story.get("selected", []))
                return {
                    "count": len(selected),
                    "roles": Counter(
                        f["role"]
                        for f in story.get("candidates", [])
                        if f["id"] in selected
                    ),
                }
            if name == "workflow_status":
                return {"status": workflow.state()["status"]}
            if name == "session_status":
                return {
                    "details": session["details"],
                    "previews": session["previews"],
                    "expires": None if session.get("library") else session["until"],
                    "remaining": None if session.get("library") else 300 - session["used"],
                    "pending": len(session["pending"]),
                }

            def photo_handle(fid):
                handle = session["by_frame"].setdefault(fid, secrets.token_hex(12))
                session["handles"][handle] = fid
                return handle

            if name == "lightroom_readiness":
                with checked():
                    result = studio_actions.readiness(engine, sid, args["scope"])
                examples = result.pop("checkFirst")
                if session["details"]:
                    result["checkFirst"] = [photo_handle(fid) for fid in examples]
                    request = session.get("colorSetReview")
                    if session["previews"] and request and request[1] == args["scope"]:
                        sample = color_checks.shared(sid, args["scope"], request[0], photo_handle)
                        if sample:
                            result["colorSample"] = sample
                else:
                    result.pop("faceBrushes", None)
                    result.pop("lightroomColor", None)
                    result.pop("colorReview", None)
                if not live():
                    raise HTTPException(403, "Session expired.")
                return result
            if name == "list_photos":
                if not session["details"]:
                    raise HTTPException(403, "Enable photo details in Studio.")
                scope = args["selection"]
                rows = engine.db.query(
                    """SELECT id,rating,pick,misfire,camera,lens,iso,focal,
                   EXISTS(SELECT 1 FROM predictions p WHERE p.frame_id=f.id AND p.shoot_id=f.shoot_id) AS edited
                   FROM frames f WHERE shoot_id=? ORDER BY sort_index,filename,id""",
                    (sid,),
                )
                saved = studio_story.read(engine, sid)
                positions = {
                    fid: i + 1 for i, fid in enumerate(saved.get("selected", []))
                }
                roles = {r["id"]: r["role"] for r in saved.get("candidates", [])}
                if scope == "story":
                    rows = sorted(
                        (r for r in rows if r["id"] in positions),
                        key=lambda r: positions[r["id"]],
                    )
                elif scope != "shoot":
                    rows = [
                        r
                        for r in rows
                        if {
                            "stars": r["rating"] == 5,
                            "shortlist": r["pick"] == 1,
                            "edited": bool(r["edited"]),
                            "unedited": not r["edited"]
                            and r["pick"] != -1
                            and not r["misfire"],
                            "rejected": r["pick"] == -1,
                        }[scope]
                    ]
                start = args["offset"]
                end = start + args["limit"]
                result = []
                for row in rows[start:end]:
                    fid = row.pop("id")
                    handle = photo_handle(fid)
                    result.append(
                        dict(
                            row,
                            photo=handle,
                            storyPosition=positions.get(fid),
                            estimatedRole=roles.get(fid),
                        )
                    )
                return {
                    "total": len(rows),
                    "nextOffset": end if end < len(rows) else None,
                    "photos": result,
                }

            def resolve(handle):
                target = session["handles"].get(handle)
                if (
                    not session["details"]
                    or not target
                    or not engine.db.query_one(
                        "SELECT 1 FROM frames WHERE id=? AND shoot_id=?", (target, sid)
                    )
                ):
                    raise HTTPException(403, "Refresh photo handles.")
                return target

            batch = None
            if name == "batch_status":
                if not session["details"]:
                    raise HTTPException(403, "Enable photo details first.")
                result = agent_receipts.status(engine, session, args["batch"])
                if not live():
                    raise HTTPException(403, "Session expired.")
                return result
            if name == "prepare_shoot" or name in studio_mcp.BATCH_TOOLS:
                from . import agent_batches

                if not session["details"]:
                    raise HTTPException(403, "Enable photo details first.")
                if name == "prepare_shoot":
                    return agent_batches.prepare(engine, sid, session, args["scope"], photo_handle)
                batch = args["batch"]
                name = studio_mcp.BATCH_TOOLS[name][0]
                args = agent_batches.expand(engine, sid, session, name, args, photo_handle, resolve)
                if not studio_mcp.valid(name, args):
                    raise HTTPException(409, "Check batch options.")

            # Only recipe proposals created by this session carry a revision.
            # The revision never authorizes Studio's separate review action.
            replacing = None
            if name in ("pending_edits", "revise_pending_edit"):
                if not session["details"]:
                    raise HTTPException(403, "Enable photo details first.")
                drafts = [p for p in session["pending"] if "editRevision" in p]
                if name == "pending_edits":
                    return {
                        "edits": [
                            {
                                "revision": p["editRevision"],
                                "photos": [session["by_frame"][key] for key in p["group"]],
                                "changes": p["changes"],
                            }
                            for p in drafts
                        ],
                        "applied": False,
                    }
                replacing = next(
                    (p for p in drafts if p["editRevision"] == args["revision"]), None
                )
                if replacing is None or replacing["changes"] == args["changes"]:
                    raise HTTPException(409, "Refresh the pending edit before revising.")
                # Reuse all current membership, rejection and edit checks.
                args = {
                    "photos": [session["by_frame"][key] for key in replacing["group"]],
                    "changes": args["changes"],
                }
                name = "propose_recipe"
            if name in cull_session.TOOLS:
                with checked():
                    result = cull_session.call(
                        engine, session, name, args, photo_handle, resolve, small_jpeg
                    )
                if not live():
                    raise HTTPException(403, "Session expired.")
                return result
            fid = resolve(args["photo"]) if "photo" in args else None
            if "control" in args and (
                abs(args["delta"]) > LIMITS.get(args["control"], 0)
                or (args["control"] != "match" and not args["delta"])
            ):
                raise HTTPException(409, "Check adjustment limits.")
            operation = None
            if name == "propose_lightroom_sample":
                if not session["previews"]:
                    raise HTTPException(403, "Enable details and previews in Studio.")
                operation = {"intent": "colorSet", "scope": args["scope"]}
            if name in ("measure_gallery_fix", "measure_group_face"):
                from aos_engine import studio_light_set

                from . import gallery_session

                def still_connected():
                    if not live():
                        raise HTTPException(403, "Session expired.")

                with checked():
                    if name == "measure_group_face":
                        care = "faceDim" if args["topic"] in ("white", "red") else "face"
                        args = {**args, "care": care}
                    group_report = gallery_session.project(engine, session, args)
                    result = studio_light_set.measure(
                        changes,
                        sid,
                        group_report,
                        fid,
                        still_connected,
                        binding=(args["review"], args["photo"]),
                        region=args.get("region"),
                    )
                still_connected()
                return {**args, **result}
            if name == "propose_gallery_fixes":
                from . import gallery_session

                with checked():
                    operation = gallery_session.propose(engine, session, args)
            if name in ("preview_highlight_detail", "study_local_highlights"):
                from aos_engine import studio_fabric, studio_highlights

                def require_preview():
                    if not live() or not session["previews"]:
                        raise HTTPException(403, "Enable previews in Studio.")

                require_preview()
                with checked():
                    local_study = name == "study_local_highlights"
                    compare = studio_fabric.compare if local_study else studio_highlights.compare
                    report = compare(
                        changes, sid, fid, args["area"], check=require_preview, images=local_study
                    )
                require_preview()
                return {"photo": args["photo"], **report}
            if name == "critique_recipe":
                from aos_engine import studio_critique

                if not session["previews"]:
                    raise HTTPException(403, "Enable previews in Studio.")
                with checked():
                    report = studio_critique.agent(changes, sid, fid, args["changes"])
                if not live():
                    raise HTTPException(403, "Session expired.")
                return {"photo": args["photo"], **report}
            if name in (
                "white_balance_source",
                "preview_white_balance",
                "propose_white_balance",
                "propose_lightroom_color",
                "propose_lightroom_proof",
            ):
                from aos_engine import (
                    studio_balance,
                    studio_color_proof,
                    studio_xmp_proof,
                )

                if not session["previews"]:
                    raise HTTPException(403, "Enable previews in Studio.")
                with checked():
                    if name == "preview_white_balance":
                        result = studio_balance.compare(
                            changes,
                            sid,
                            fid,
                            args["version"],
                            args["points"],
                            external=True,
                        )
                    else:
                        result = studio_balance.source(changes, sid, fid, 768)
                if not live():
                    raise HTTPException(403, "Session expired.")
                if name == "white_balance_source":
                    proof = studio_xmp_proof.shared_reading(
                        changes, session.get("xmpReview"), sid, fid, result["version"]
                    )
                    reading = studio_color_proof.shared_reading(
                        changes, session.get("colorReview"), sid, fid, result["version"]
                    )
                    if not live():
                        raise HTTPException(403, "Session expired.")
                    return {
                        **({"plannedXmp": proof} if proof else {}),
                        **({"lightroomComparison": reading} if reading else {}),
                        "lightroomColor": studio_color_proof.status(engine, fid),
                        "photo": args["photo"],
                        "version": result["version"],
                        "_images": [result["image"]],
                        "note": studio_balance.NOTE,
                    }
                if name == "preview_white_balance":
                    return {
                        **result,
                        "photo": args["photo"],
                        "applied": False,
                        "note": studio_balance.NOTE,
                    }
                if result["version"] != args["version"]:
                    raise HTTPException(409, studio_balance.CHANGED)
                operation = {"intent": "balance", "balanceVersion": args["version"]}
                if name == "propose_lightroom_proof":
                    with checked():
                        studio_xmp_proof._plan(changes, sid, fid)
                    operation["mode"] = "lightroomProof"
                elif name == "propose_lightroom_color":
                    if studio_color_proof.status(engine, fid) != "available":
                        raise HTTPException(
                            409, "No color comparison is available for this photo."
                        )
                    operation["mode"] = "lightroomColor"
                else:
                    operation["points"] = args["points"]
            if "photos" in args:
                group = [session["handles"].get(handle) for handle in args["photos"]]
                if not session["details"] or not all(group):
                    raise HTTPException(403, "Refresh photo handles.")
                wanted = set(group)
                rows = {
                    r["id"]: r
                    for r in engine.db.query(
                        """SELECT f.id,f.camera,f.pick,f.misfire,f.inbound_json,p.frame_id AS edited
                    FROM frames f LEFT JOIN predictions p ON f.id=p.frame_id AND p.shoot_id=f.shoot_id WHERE f.shoot_id=?""",
                        (sid,),
                    )
                    if r["id"] in wanted
                }
                if len(rows) != len(group):
                    raise HTTPException(403, "Refresh photo handles.")
                rejected = {
                    key
                    for key, row in rows.items()
                    if row["pick"] == -1 or row["misfire"]
                }
                edits = {key for key, row in rows.items() if row["edited"]}
                if name == "audit_gallery":
                    from . import gallery_session

                    return gallery_session.start(
                        engine, session, lock, group, args["photos"]
                    )
                if name in ("find_related_photos", "propose_related_review"):
                    from aos_engine import studio_moments

                    if not session["previews"]:
                        raise HTTPException(403, "Enable previews in Studio.")
                    handles = dict(zip(group, args["photos"]))
                    by_handle = dict(zip(args["photos"], group))
                    if not set(args["like"] + args["avoid"]) <= by_handle.keys():
                        raise HTTPException(409, "Choose examples from this selection.")
                    spec = {
                        "frame": fid,
                        "scope": "group",
                        "group": group,
                        "mode": args["mode"],
                        "other": args["camera"] == "different",
                        "like": [by_handle[x] for x in args["like"]],
                        "avoid": [by_handle[x] for x in args["avoid"]],
                    }
                    with checked():
                        found = studio_moments.search(engine, sid, **spec)
                    if not live():
                        raise HTTPException(403, "Session expired.")
                    if name == "find_related_photos":
                        return {
                            "photo": args["photo"],
                            "applied": False,
                            **{
                                k: found[k]
                                for k in (
                                    "mode",
                                    "total",
                                    "compared",
                                    "matches",
                                    "excluded",
                                    "unavailable",
                                    "untimed",
                                    "outside",
                                    "cameraFiltered",
                                )
                            },
                            "items": [
                                {
                                    "photo": handles[x["id"]],
                                    "seconds": x["seconds"],
                                    "otherCamera": x["otherCamera"],
                                    "edited": x["edited"],
                                }
                                for x in found["items"]
                            ],
                        }
                    if not found["matches"]:
                        raise HTTPException(409, "No close matches to review.")
                    operation = {"intent": "related", "target": fid, **spec}
                if name in (
                    "audit_lighting",
                    "preview_lighting",
                    "audit_face_light",
                    "preview_face_light",
                ):
                    from aos_engine import studio_sequence

                    if not session["previews"]:
                        raise HTTPException(403, "Photo previews are disabled.")

                    def check_live(*_):
                        if not live():
                            raise HTTPException(403, "Session expired.")

                    if name in ("audit_face_light", "preview_face_light"):
                        from aos_engine import studio_face_light as light

                        refresh = args.get("view") == "catalogRefresh"
                        if refresh and (len(group) > 12 or edits != wanted or rejected):
                            raise HTTPException(
                                409, "Choose up to 12 edited photos you are keeping."
                            )
                        observed = set()
                        with checked():
                            report = light.scan(
                                engine,
                                sid,
                                "story" if args.get("view") == "story" else "shoot",
                                args["mode"],
                                group,
                                check_live,
                                refresh=refresh,
                                observe=lambda key, *_: observed.add(key),
                            )
                            if name == "preview_face_light":
                                if not report["checks"]:
                                    raise ValueError("No current cue.")
                                trial = light.resolve(
                                    changes,
                                    sid,
                                    report,
                                    report["checks"][0],
                                    {"action": "try", "method": args["method"]},
                                    agent=True,
                                    progress=check_live,
                                )
                                check_live()
                                return dict(
                                    trial,
                                    photo=args["photos"][0],
                                    unit=light.NOTE,
                                    order=["current", "trial"],
                                    applied=False,
                                    localOnly=trial["control"] == "subject",
                                )
                            handles = dict(zip(group, args["photos"]))
                            # A local decision and its undo receipt never leave Studio.
                            # Related photos must be in this exact authorized request.
                            cues = report["checks"]
                            if report["missing"] and args.get("view") == "catalog":
                                report["retryPhotos"] = [
                                    handles[key]
                                    for key in group
                                    if key in edits
                                    and key not in rejected
                                    and key not in observed
                                ]
                            report["kept"] = [
                                handles[row["id"]] for row in cues if row["kept"]
                            ]
                            report["checks"] = [
                                dict(
                                    {
                                        k: row[k]
                                        for k in (
                                            "source",
                                            "editable",
                                            "kind",
                                            "reason",
                                            "position",
                                            "faces",
                                            "otherAreas",
                                            "reading",
                                            "surround",
                                        )
                                    },
                                    photo=handles[row["id"]],
                                    similar=[
                                        handles[cues[j]["id"]]
                                        for j in row["similar"]
                                        if not cues[j]["kept"]
                                    ],
                                )
                                for row in cues
                                if not row["kept"]
                            ]
                            check_live()
                            report.pop("scope")
                            return dict(report, unit=light.NOTE, applied=False)

                    if name == "preview_lighting":
                        with checked():
                            trial = studio_sequence.agent_preview(
                                changes, sid, group, args["axis"], check_live
                            )
                            originals = trial.pop("_originals")
                            trial.pop("render")
                            trial.pop("slot")
                            images = [
                                small_jpeg(originals[group[0]], edge=576),
                                small_jpeg(
                                    base64.b64decode(trial.pop("image")), edge=576
                                ),
                            ]
                            images.extend(
                                small_jpeg(originals[key], edge=576)
                                for key in group[1:]
                            )
                        check_live()
                        return {
                            **trial,
                            "_images": images,
                            "photo": args["photos"][0],
                            "references": args["photos"][1:],
                            "order": ["current", "trial", *args["photos"][1:]],
                            "unit": studio_sequence.NOTE + " " + TONE_KEY,
                            "detailUnit": studio_sight.UNIT,
                            "applied": False,
                        }

                    handles = dict(zip(group, args["photos"]))
                    with checked():
                        report = studio_sequence.scan(
                            engine,
                            sid,
                            "story" if args["view"] == "story" else "shoot",
                            group,
                            check_live,
                        )
                    for item in report["checks"]:
                        item["frames"] = [
                            {
                                "photo": handles[f["id"]],
                                "source": f["source"],
                                "editable": f["editable"],
                            }
                            for f in item["frames"]
                        ]
                    check_live()
                    report.pop("scope")
                    return dict(
                        **report,
                        view=args["view"],
                        unit=studio_sequence.NOTE,
                        applied=False,
                    )
                if name == "locate_details":
                    if not session["previews"]:
                        raise HTTPException(403, "Photo previews are disabled.")
                    results, missing = [], []
                    for handle, key in zip(args["photos"], group):
                        if not live():
                            raise HTTPException(403, "Session expired.")
                        try:
                            raw = (
                                studio_detail.story_image(engine, sid, key)
                                if args["view"] == "story"
                                else studio_story.paths(
                                    engine, engine.get_frame(key), refresh=False
                                ).read_bytes()
                            )
                            image = studio_detail.oriented(raw)
                            report = studio_sight.report(image)
                            results.append(
                                {
                                    "photo": handle,
                                    "whole": studio_detail.measure(image),
                                    **report,
                                }
                            )
                        except (KeyError, ValueError, RuntimeError, OSError):
                            missing.append(handle)
                    if not live():
                        raise HTTPException(403, "Session expired.")
                    return {
                        "photos": results,
                        "unavailable": missing,
                        "view": args["view"],
                        "unit": TONE_KEY,
                        "detailUnit": studio_sight.UNIT,
                        "applied": False,
                    }
                if name == "audit_recipe":
                    from aos_engine import studio_proofs

                    if not session["previews"]:
                        raise HTTPException(403, "Enable previews in Studio.")
                    results, missing = [], []
                    for handle, key in zip(args["photos"], group):
                        if not live():
                            raise HTTPException(403, "Session expired.")
                        if (
                            key in rejected
                            or key not in edits
                            or rows[key]["inbound_json"]
                        ):
                            missing.append(handle)
                            continue
                        try:
                            results.append(
                                {
                                    "photo": handle,
                                    **studio_proofs.audit(
                                        changes, sid, key, args["changes"]
                                    ),
                                }
                            )
                        except (OSError, ValueError, KeyError, RuntimeError):
                            missing.append(handle)
                    if not live():
                        raise HTTPException(403, "Session expired.")
                    return {
                        "total": len(group),
                        "photos": results,
                        "unavailable": missing,
                        "review": [r["photo"] for r in results if r["reasons"]],
                        "unit": TONE_KEY,
                        "applied": False,
                    }
                if name == "audit_tones":
                    results = []
                    missing = []
                    for handle, key in zip(args["photos"], group):
                        try:
                            info = studio_find.inspect(engine, sid, key, refresh=False)
                        except (KeyError, ValueError, RuntimeError, OSError):
                            missing.append(handle)
                            continue
                        results.append(
                            {
                                "photo": handle,
                                "meter": studio_find.limits(info),
                                "source": "catalog edit"
                                if key in edits
                                else "camera preview",
                            }
                        )
                    if not live():
                        raise HTTPException(403, "Session expired.")
                    return {
                        "total": len(group),
                        "unit": TONE_KEY,
                        "photos": results,
                        "unavailable": missing,
                    }
                if name == "audit_selection":
                    return {
                        "total": len(rows),
                        "rejected": len(rejected),
                        "edited": len(edits),
                        "eligibleForFirstEdit": sum(
                            key not in edits
                            and key not in rejected
                            and not row["inbound_json"]
                            for key, row in rows.items()
                        ),
                        "imported": sum(bool(r["inbound_json"]) for r in rows.values()),
                        "cameras": Counter(
                            r["camera"] or "Unknown" for r in rows.values()
                        ),
                    }
                if name == "compare_photos":
                    if not session["previews"]:
                        raise HTTPException(403, "Enable previews in Studio.")
                    with checked():
                        images = [
                            small_jpeg(
                                studio_story.paths(
                                    engine, engine.get_frame(key)
                                ).read_bytes(),
                                448,
                            )
                            for key in group
                        ]
                    return {
                        "photos": args["photos"],
                        "view": "catalog",
                        "_images": images,
                    }
                if rejected and name != "propose_related_review":
                    raise HTTPException(409, "Choose photos you are keeping.")
                if (
                    name
                    in ("propose_recipe", "propose_set_match", "propose_selection_edit")
                    and edits != wanted
                ):
                    raise HTTPException(409, "Choose edited photos first.")
                if name == "propose_face_light_set":
                    if not session["previews"]:
                        raise HTTPException(403, "Enable previews in Studio.")
                    if edits != wanted:
                        raise HTTPException(409, "Choose edited photos first.")
                    from aos_engine.studio_people import BRUSH_MODES

                    brush = {"faceBrush": "face", "faceDim": "faceDim"}.get(args["mode"])
                    operation = {
                        "intent": "faceSet",
                        "scope": "group",
                        "group": group,
                        "mode": BRUSH_MODES[brush] if brush else args["mode"],
                        **({"care": brush} if brush else {}),
                    }
                if name == "propose_first_edits":
                    if edits or any(row["inbound_json"] for row in rows.values()):
                        raise HTTPException(
                            409, "Choose unedited photos without imported adjustments."
                        )
                    operation = {
                        "intent": "starter",
                        "scope": "group",
                        "group": group,
                        "reviewSet": True,
                    }
                if name in ("propose_recipe", "propose_selection_edit"):
                    amounts = args.get("changes")
                    if name == "propose_selection_edit":
                        from aos_engine.studio_language import selection_changes

                        if any(row["inbound_json"] for row in rows.values()):
                            raise HTTPException(
                                409, "Choose photos without imported edits."
                            )
                        with checked():
                            amounts = selection_changes(args["request"])
                    operation = {
                        "intent": "adjust",
                        "changes": amounts,
                        "scope": "group",
                        "group": group,
                        "reviewSet": True,
                    }
                if name == "propose_profile_set":
                    from aos_engine import studio_profiles

                    with checked():
                        profile = studio_profiles.title(args["profile"])
                    operation = {
                        "intent": "profiles",
                        "mode": "use",
                        "name": profile,
                        "scope": "group",
                        "group": group,
                        "strength": args["strength"],
                    }
                if name == "propose_set_match":
                    reference = resolve(args["reference"])
                    if reference in wanted or not engine.prediction(reference):
                        raise HTTPException(409, "Choose a different edited reference.")
                    operation = {
                        "intent": "adjust",
                        "control": "reference",
                        "scope": "group",
                        "group": group,
                        "referenceFrame": reference,
                        "strength": args["strength"],
                        "reviewSet": True,
                    }
                if name == "propose_layout":
                    from .studio_layout import Layout

                    with checked():
                        settings = {
                            k: v
                            for k, v in args.items()
                            if k not in ("photos", "paper")
                        }
                        paper = "#111111" if args["paper"] == "black" else "#ffffff"
                        Layout(**settings, background=paper, photos=group)
                    operation = {
                        "intent": "layout",
                        "group": group,
                        "canvas": dict(settings, background=paper),
                    }
            if name == "preview_recipe":
                operation = {
                    "intent": "adjust",
                    "scope": "frame",
                    "changes": args["changes"],
                }
            if name == "propose_history":
                operation = {"intent": "history"}
            if name == "propose_create_profile":
                from aos_engine import studio_profiles

                frame = engine.get_frame(fid)
                if not frame or frame["pick"] == -1 or frame.get("misfire") or not engine.prediction(fid):
                    raise HTTPException(409, "Choose an edited sample.")
                with checked():
                    profile = studio_profiles.title(args["profile"])
                operation = {"intent": "profiles", "mode": "create", "name": profile, "scope": "frame"}
            if name == "propose_profile":
                from aos_engine import studio_profiles

                with checked():
                    profile = studio_profiles.title(args["profile"])
                operation = {"intent": "profiles", "mode": "use", "name": profile}
            if name == "propose_finish_copy":
                if not (
                    args["noise"]
                    or args["skin"]
                    or (args["filter"] != "none" and args["amount"])
                ):
                    raise HTTPException(409, "Choose an adjustment.")
                operation = {
                    "intent": "point",
                    "scope": "frame",
                    "control": "psd" if args["format"] == "psd" else "filter",
                    "finishCopy": {k: v for k, v in args.items() if k != "photo"},
                }
            if name == "propose_delivery":
                from .studio_delivery import snapshot

                if 0 < args["long_edge"] < 64:
                    raise HTTPException(
                        409, "Choose a long edge of at least 64 pixels."
                    )
                with checked():
                    snapshot(engine, sid, "group", None, group)
                operation = {
                    "intent": "delivery",
                    "scope": "group",
                    "group": group,
                    "delivery": {
                        "template": args["prefix"].strip() + "-{seq:03d}",
                        "preset": "archive" if args["format"] == "tiff" else "print",
                        "start": args["start"],
                        "edge": args["long_edge"] or None,
                    },
                }
            if name == "suggest_next":
                from aos_engine.studio_advice import advice

                with checked():
                    return advice(engine, sid, fid)
            if name in ("preview_request", "propose_request"):
                from aos_engine.studio_planner import everyday
                from aos_engine.studio_profiles import command

                operation = command(args["request"]) or everyday(args["request"])
                draft = (
                    name == "propose_request"
                    and operation
                    and (
                        (
                            operation["intent"] == "profiles"
                            and operation.get("mode") == "create"
                        )
                        or (
                            operation["intent"] == "delivery"
                            and operation.get("scope") == "frame"
                        )
                        or operation["intent"] == "layout"
                    )
                    and engine.prediction(fid)
                )
                if draft:
                    operation["scope"] = "frame"
                if (
                    not operation
                    or (
                        not draft and operation.get("intent") not in ("adjust", "point")
                    )
                    or operation.get("scope") != "frame"
                ):
                    raise HTTPException(409, "Ask for one clear change to this photo.")
            if name in ("preview_match", "propose_match"):
                source = resolve(args["reference"])
                if source == fid or not engine.prediction(source):
                    raise HTTPException(409, "Select a different edited reference.")
                operation = {
                    "intent": "adjust",
                    "control": "reference",
                    "scope": "frame",
                    "referenceFrame": source,
                    "strength": args["strength"],
                }
            if name == "propose_group_match":
                source = resolve(args["reference"])
                if not engine.prediction(source):
                    raise HTTPException(409, "Choose an edited reference.")
                operation = {
                    "intent": "group",
                    "referenceFrame": source,
                    "strength": args["strength"],
                    "section": args["section"],
                }
            if name == "inspect_photo":
                with checked():
                    from aos_engine import (
                        studio_color_proof,
                        studio_face_fill,
                        studio_lineage,
                    )

                    info = studio_find.inspect(engine, sid, fid)
                    pred = engine.prediction(fid) or {}
                    return {
                        "photo": args["photo"],
                        "lightroomColor": studio_color_proof.saved(fid, pred),
                        "faceBrush": studio_face_fill.handoff(
                            pred.get("local"), readings=session["previews"]
                        ),
                        "meter": {
                            "unit": TONE_KEY,
                            **studio_find.limits(info),
                        },
                        **{
                            key: info[key]
                            for key in [
                                "iso",
                                "shutter",
                                "aperture",
                                "camera",
                                "lens",
                                "focal",
                                "rating",
                                "dark",
                                "bright",
                            ]
                        },
                        "history": studio_lineage.overview(
                            changes, sid, fid, external=True
                        ),
                        "settings": {
                            r["name"]: r["value"]
                            for r in pred.get("sliders", [])
                            if r["name"] in LIMITS
                        },
                    }
            if name in (
                "photo_preview",
                "preview_adjustment",
                "preview_request",
                "preview_recipe",
                "compare_recipes",
                "inspect_area",
                "compare_area",
                "compare_details",
                "preview_match",
            ):
                if not session["previews"]:
                    raise HTTPException(403, "Photo previews are disabled.")
                with checked():
                    if name in (
                        "compare_recipes",
                        "compare_area",
                        "inspect_area",
                        "compare_details",
                    ):
                        result = compare_recipes(
                            changes, sid, fid, args, details=name == "compare_details"
                        )
                        if not live():
                            raise HTTPException(403, "Session expired.")
                        return result
                    if args.get("view") == "story":
                        state = studio_story.read(engine, sid)
                        if fid not in state.get("selected", []):
                            raise ValueError("Not in this story")
                        item = next(
                            (
                                f
                                for f in state["candidates"]
                                if f["id"] == fid and f.get("proof")
                            ),
                            None,
                        )
                        if item:
                            return {
                                "photo": args["photo"],
                                "view": "saved proof",
                                "_images": [
                                    small_jpeg(
                                        studio_story.proof(
                                            engine, sid, fid, item["proof"]
                                        )
                                    )
                                ],
                            }
                    if name == "photo_preview":
                        result = catalog_preview(engine, engine.get_frame(fid), args["view"])
                        if not live():
                            raise HTTPException(403, "Session expired.")
                        return {"photo": args["photo"], **result}
                    path = studio_story.paths(engine, engine.get_frame(fid))
                    images = [small_jpeg(path.read_bytes())]
                    if operation:
                        if operation["intent"] != "adjust":
                            raise ValueError("Interactive tool")
                        data = changes.preview(
                            sid, dict(operation, frame=fid), dry=True
                        )
                        images.append(small_jpeg(base64.b64decode(data["proof"])))
                        return {
                            "order": ["current", "proposed"],
                            "photo": args["photo"],
                            "_images": images,
                        }
                    if name == "preview_adjustment":
                        data = changes.preview(
                            sid,
                            {
                                "frame": fid,
                                "scope": "frame",
                                "control": args["control"],
                                "delta": args["delta"],
                            },
                            dry=True,
                        )
                        images.append(small_jpeg(base64.b64decode(data["proof"])))
                        return {
                            "photo": args["photo"],
                            "order": ["current", "proposed"],
                            "before": data["before"],
                            "after": data["after"],
                            "_images": images,
                        }
                    return {
                        "photo": args["photo"],
                        "view": "catalog",
                        "_images": images,
                    }
            if replacing is None and len(session["pending"]) >= 8:
                raise HTTPException(409, "Review pending proposals.")
            proposal = dict(args)
            if fid:
                proposal.pop("photo")
                proposal["target"] = fid
            if name == "propose_swap":
                other = resolve(args["replacement"])
                saved = studio_story.read(engine, sid)
                if (
                    fid not in saved.get("selected", [])
                    or other in saved["selected"]
                    or not any(r["id"] == other for r in saved["candidates"])
                ):
                    raise HTTPException(409, "Check the two photos.")
                proposal.update(replacement=other, version=saved["version"])
            if operation:
                item = dict(operation, id=secrets.token_hex(10), target=fid)
            else:
                item = dict(
                    id=secrets.token_hex(10),
                    intent=studio_mcp.INTENTS[name],
                    **proposal,
                )
            if name in ("propose_recipe", "propose_selection_edit"):
                if not live():
                    raise HTTPException(403, "Session expired.")
                item["editRevision"] = secrets.token_hex(12)
                if replacing is not None:
                    if any(row["inbound_json"] for row in rows.values()):
                        raise HTTPException(409, "Choose photos without imported edits.")
                    item["revised"] = True
                    session["pending"][session["pending"].index(replacing)] = item
                    return {
                        "revision": item["editRevision"],
                        "count": len(item["group"]),
                        "queued": True,
                        "applied": False,
                    }
            if batch:
                if not live():
                    raise HTTPException(403, "Session expired.")
                agent_receipts.queue(engine, sid, session, batch, item, body["name"])
                del session["batches"][batch]
                session["pending"].append(item)
                return {"queued": True, "applied": False, "count": len(group)}
            session["pending"].append(item)
            if name == "propose_gallery_fixes":
                return {
                    "queued": True,
                    "applied": False,
                    "count": len(item["group"]),
                    "topic": item["topic"],
                    "care": item["care"],
                }
            return {"queued": True, "applied": False}
