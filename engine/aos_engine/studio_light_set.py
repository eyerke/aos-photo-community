"""Individually rendered, explicitly selected face-lighting changes for one undo."""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from pathlib import Path
from types import SimpleNamespace

from . import studio_camera_raw as adobe
from . import studio_detail, studio_people
from . import studio_face_light as light
from . import studio_light_review as decisions
from . import studio_sequence as sequence

# Standard mode uses portable sliders. Face mode requires an editable
# Camera Raw brush and never falls back to a whole-photo change.
STEPS = {
    "shade": (
        ("Shadows2012", 10),
        ("Shadows2012", 20),
        ("Shadows2012", 32),
        ("Exposure2012", 0.16),
    ),
    "bright": light.STEPS["bright"],
}
EXPIRED = "A lighting preview expired. Compare the photos again."
CHANGED = "The selection, photo or lighting decision changed. Nothing was applied. Check again."
MAX_SELECTED = 60
PREVIEW_WAIT = 1.5


def _check(item):
    if not item["editable"] or item["source"] != "edit":
        raise ValueError("This photo needs an editable catalog version.")


def _face(area):
    # Match the exact local detection, never an unstable position in the list.
    return hashlib.sha256(json.dumps(area, sort_keys=True).encode()).hexdigest()[:24]


def _proof(changes, sid, report, item, current, boxes, before, progress=None):
    """Recheck the winning render at the same coordinates without approving it."""
    fid = item["id"]
    grade = changes._read_grade(sid, fid)
    if report.get("care") in studio_people.BRUSH_MODES:
        from . import studio_face_fill

        if item["kind"] != studio_people.BRUSH_MODES[report["care"]]:
            raise ValueError("Check the direction of the face adjustment.")
        return grade, studio_face_fill.search(
            changes, sid, item, current, boxes, before, progress
        )
    choices = light._search(
        changes,
        sid,
        fid,
        item,
        current,
        boxes,
        before,
        progress,
        steps=STEPS[item["kind"]],
        sliders_only=True,
        guard_highlights=report.get("care") == "highlights",
    )
    return grade, choices[:1]


def _verify(changes, sid, report, item, grade, proof, boxes, before, position):
    light.snapshot(changes.e, sid, report, item)
    if grade != changes._read_grade(sid, item["id"]) or decisions.receipt(
        changes.e, sid, item
    ):
        raise ValueError(CHANGED)
    trial = studio_detail.oriented(proof)
    outside = light.surround(trial, boxes)
    readings = []
    for i, (box, old) in enumerate(zip(boxes, before)):
        new = light.read(trial, box)
        # A mild lift can improve the reading while leaving a face in shadow.
        # Recheck both directions even when the original scan was shade-only.
        cue = light.risks([new], outside, "all", [box])
        readings.append(
            {
                "target": i == position,
                "before": old["median"],
                "after": new["median"],
                "remaining": cue[3] if cue else None,
            }
        )
    return trial, readings


def _regions(item, report, boxes, before, binding):
    # A region only points to this detection on this reviewed photo. It is
    # neither an identity nor a handle that can follow a person across shots.
    result = []
    for i, (box, reading) in enumerate(zip(boxes, before)):
        cue = light.risks([reading], item["surround"], report["mode"], [box])
        region = {
            "faceNumber": i + 1,
            "centerPct": [
                round((box[a] + box[b]) * 50)
                for a, b in (("left", "right"), ("top", "bottom"))
            ],
            "cue": cue[3] if cue else None,
        }
        if (
            binding
            and len(boxes) > 1
            and cue
            and cue[3] == report["topic"]
            and cue[2] == item["kind"]
        ):
            payload = json.dumps(
                [*binding, item["stamp"], report["topic"], i, _face(box)]
            )
            region["region"] = hashlib.sha256(payload.encode()).hexdigest()[:24]
        result.append(region)
    return result


def _advice(result):
    target = next(r for r in result["faces"] if r["target"])
    if not result["eligibleForReview"]:
        return "Keep the current light. This trial didn’t pass the preview checks."
    if result["control"] != "faceFill":
        return "This changes the whole photo. Compare the other faces and background before choosing."
    if result["change"] < 0:
        return (
            "Check the remaining brightness warning. " if target["remaining"] else ""
        ) + (
            "The brush reduces exposure on one face. Inspect the edges and any lost detail."
        )
    if result.get("highlightLimited"):
        change = "smaller brush" if result.get("narrow") else "lighter touch"
        warning = "The face is still in shadow. " if target["remaining"] else ""
        return (
            f"{warning}The original brush risked losing bright detail. "
            f"Compare this {change} with the current edit before applying."
        )
    if not target["remaining"]:
        return "The warning cleared in Studio. Compare Gentle with the original before adding more light."
    if "moreLight" not in result:
        return "The face is still in shadow. Check the original before trying a stronger change."
    stronger = result["moreLight"]
    other = next(r for r in stronger["faces"] if r["target"])
    if stronger.get("newClips"):
        return "Check the brightest colors on this face before choosing More light."
    if other["remaining"]:
        return "Both previews still show shadow here. Check whether the lighting is intentional."
    return "Only More light cleared the warning. Compare both previews before choosing."


def measure(changes, sid, report, fid, progress, *, binding=None, region=None):
    """Read-only agent path. No images, filenames, approval tickets or job writes."""
    item = next((x for x in report["checks"] if x["id"] == fid), None)
    if not item or item["reason"] != report["topic"]:
        raise ValueError("Choose a photo from this group.")
    _check(item)
    e = changes.e
    if not e._preview_lock.acquire(blocking=False):
        raise ValueError("Preview busy.")
    try:
        current = studio_detail.oriented(light.snapshot(e, sid, report, item))
        boxes, before, pos, _, _ = light.checked_region(current, report, item)
        if decisions.receipt(e, sid, item):
            raise ValueError(CHANGED)
        regions = _regions(item, report, boxes, before, binding)
        target = item
        if region is not None:
            matches = [
                i for i, row in enumerate(regions) if row.get("region") == region
            ]
            if len(matches) != 1 or report.get("care") not in studio_people.BRUSH_MODES:
                raise ValueError("Check the face areas on this photo again.")
            pos = matches[0]
            target = dict(item, position=pos, reason=report["topic"])
        grade, proofs = _proof(
            changes, sid, report, target, current, boxes, before, progress
        )

        def measured(choice):
            _, proof, info = choice
            _, readings = _verify(
                changes, sid, report, item, grade, proof, boxes, before, pos
            )
            return {
                "scope": "face brush"
                if info["control"] == "faceFill"
                else "whole photo",
                **{
                    k: info[k]
                    for k in (
                        "spill",
                        "newClips",
                        "narrow",
                        "highlightLimited",
                        "recoveryTested",
                        "recoveryHeld",
                    )
                    if k in info
                },
                "faces": [{**reading, **r} for reading, r in zip(readings, regions)],
                "control": info["control"],
                "change": info["effective"],
                "tested": info["tested"],
                "eligibleForReview": info["preferred"],
                "caution": info["caution"],
                "protection": info.get("protection"),
            }

        result = {
            "applied": False,
            "unit": "median preview brightness 0–255 in each estimated face area",
            **measured(proofs[0]),
        }
        if len(proofs) > 1:
            result["moreLight"] = measured(proofs[1])
        result["guidance"] = _advice(result)
        result["renderer"] = (
            "Studio preview only. Adobe may render the base and lift differently."
        )
        result["targetFace"] = pos + 1
        if region is not None:
            # Re-check the complete layout in case a non-primary area changed.
            current = studio_detail.oriented(light.snapshot(e, sid, report, item))
            verified, readings, *_ = light.checked_region(current, report, item)
            if verified != boxes or readings != before:
                raise ValueError(CHANGED)
        return result
    finally:
        e._preview_lock.release()


def _option(changes, sid, job, index, report, item, face):
    e = changes.e
    fid = item["id"]
    _check(item)
    raw = light.snapshot(e, sid, report, item)
    current = studio_detail.oriented(raw)
    boxes, before, position, reason, area = light.checked_region(current, report, item)
    if decisions.receipt(e, sid, item):
        raise ValueError("You kept this light. Check again to refresh the list.")
    keys = [_face(box) for box in boxes]
    if face is not None:
        if face not in keys:
            raise ValueError("That face area changed. Check again.")
        position = keys.index(face)
        area = boxes[position]
    # Opening another comparison for this frame revokes the previous preview,
    # even when this particular person has no lighting issue.
    table = changes.light_options
    now = time.monotonic()
    for old, trial in list(table.items()):
        if trial["until"] <= now or (trial["job"] == job and trial["index"] == index):
            del table[old]
    # The user can choose a smaller face explicitly. The detector's automatic
    # prominence threshold still applies when nominating the original cue.
    evidence = light.brush_target(
        [before[position]],
        item["surround"],
        report["mode"],
        [area],
        report.get("care") in studio_people.BRUSH_MODES and report["scope"] == "photo",
    )
    result = {
        "name": e.get_frame(fid)["filename"],
        "index": index,
        "id": fid,
        "current": studio_detail.photo(current, 920),
        "crop": light._crop(current, area),
        "reading": before[position],
        "face": keys[position],
        "areas": [
            {"key": k, "crop": studio_detail.photo(studio_detail.cut(current, b), 112)}
            for k, b in zip(keys, boxes)
        ]
        if len(boxes) > 1
        else [],
        "reason": evidence[3] if evidence else None,
    }
    if "topic" in report and evidence and evidence[3] != report["topic"]:
        return dict(
            result,
            unavailable="This face has a different lighting issue. Check it separately.",
        )
    if not evidence:
        return dict(result, unavailable="No clear lighting issue in this area.")
    _, _, kind, reason = evidence
    try:
        grade, proofs = _proof(
            changes,
            sid,
            report,
            dict(item, position=position, reason=reason, kind=kind),
            current,
            boxes,
            before,
        )
    except ValueError as exc:
        # A locked/manual slider or an unrenderable preview is not evidence
        # that the current edit is ideal. Let the photographer retry.
        return dict(result, unavailable=str(exc))

    # Prepare both previews before issuing either ticket. A failure in the
    # second verification cannot leave a new actionable preview behind.
    variants = []
    for recipe, proof, info in proofs:
        trial, readings = _verify(
            changes, sid, report, item, grade, proof, boxes, before, position
        )
        regions = [
            dict(
                region,
                preview=studio_detail.photo(studio_detail.cut(trial, box), 112),
                **reading,
            )
            for region, box, reading in zip(result["areas"], boxes, readings)
        ]
        preview = dict(
            info,
            image=studio_detail.photo(trial, 920),
            crop=light._crop(trial, area),
            remaining=readings[position]["remaining"],
        )
        if "fill" in recipe:
            from . import studio_face_fill

            preview["mask"] = studio_face_fill.overlay(changes, sid, recipe, trial.size)
        variants.append({"trial": preview, "areas": regions})

    source = None
    if report.get("care") in studio_people.BRUSH_MODES:
        try:
            source = adobe.revision(Path(e.get_frame(fid)["path"]))
        except (OSError, ValueError):
            # Studio previews still work without a local proprietary RAW.
            pass
    for variant, (recipe, proof, info) in zip(variants, proofs):
        if not info["preferred"]:
            continue
        key = secrets.token_hex(20)
        if len(table) >= 512:
            del table[next(iter(table))]
        table[key] = {
            "sid": sid,
            "job": job,
            "index": index,
            "until": now + 1200,
            "faces": keys,
            "face": keys[position],
            "recipe": recipe,
            "grade": grade,
            "render": hashlib.sha256(proof).hexdigest(),
            "gain": info["after"]["median"] - before[position]["median"],
        }
        variant["ticket"] = key
        if "fill" in recipe and source:
            table[key]["source"] = source
            variant["canProof"] = True
    result.update(variants[0])
    if len(variants) > 1:
        result["moreLight"] = variants[1]
    return result


def _apply(changes, sid, report, body):
    e = changes.e
    selected = body.get("selected")
    if (
        body.get("confirm") is not True
        or not isinstance(selected, list)
        or not 1 <= len(selected) <= MAX_SELECTED
    ):
        raise ValueError("Confirm between 1 and 60 individually reviewed photos.")
    approved = []
    seen = set()
    for choice in selected:
        if not isinstance(choice, dict) or set(choice) not in (
            {"index", "ticket"},
            {"index", "ticket", "face"},
        ):
            raise ValueError(EXPIRED)
        key, i = choice["ticket"], choice["index"]
        option = changes.light_options.get(key) if isinstance(key, str) else None
        if (
            not option
            or option["sid"] != sid
            or option["job"] != body["job"]
            or (len(option["faces"]) > 1 and choice.get("face") != option["face"])
            or ("face" in choice and choice["face"] != option["face"])
            or type(i) is not int
            or i != option["index"]
            or option["until"] <= time.monotonic()
            or not 0 <= i < len(report["checks"])
        ):
            raise ValueError(EXPIRED)
        item = report["checks"][i]
        _check(item)
        fid = item["id"]
        if fid in seen or option["recipe"]["frame"] != fid:
            raise ValueError(EXPIRED)
        seen.add(fid)
        approved.append((item, option))
    plan = []
    for item, option in approved:
        current = studio_detail.oriented(light.snapshot(e, sid, report, item))
        boxes, *_ = light.checked_region(current, report, item)
        if [_face(area) for area in boxes] != option["faces"]:
            raise ValueError(CHANGED)
        if decisions.receipt(e, sid, item):
            raise ValueError(CHANGED)
        if "proofBase" in option:
            frame = e.get_frame(item["id"])
            base = e.write_xmp(sid, delivery_frame=frame).get("text")
            if (
                not base
                or hashlib.sha256(base.encode()).digest() != option["proofBase"]
                or adobe.revision(Path(frame["path"])) != option["source"]
            ):
                raise ValueError(CHANGED)
        if "fill" in option["recipe"]:
            from . import studio_face_fill

            plan.append(
                studio_face_fill.plan(changes, sid, option["recipe"], option["render"])
            )
        else:
            changes.preview(
                sid, option["recipe"], dry=True, expected=option["render"], collect=plan
            )
            plan[-1]["label"] = "Face lighting · reviewed"

    def verify(conn):
        # Check all members under the same write transaction as lineage, edits
        # and undo. A concurrent change to any one source cancels the whole set.
        live = SimpleNamespace(db=decisions._Reader(conn), root=e.root)
        studio_people.verify(live, sid, report)
        rows = {
            r["id"]: r for r in sequence._rows(live, sid, report["scope"], list(seen))
        }
        for update, (item, option) in zip(plan, approved):
            fid = item["id"]
            if "fill" in option["recipe"]:
                from . import studio_proofs

                update["brushBase"] = studio_proofs._state(changes, live.db, sid, fid)[
                    1
                ]
            # Another app can touch the file while later photos are rendering.
            # Re-read the source at commit, including for the first member.
            if "source" in option:
                current = conn.execute(
                    "SELECT path FROM frames WHERE id=? AND shoot_id=?", (fid, sid)
                ).fetchone()
                if not current or adobe.revision(Path(current[0])) != option["source"]:
                    raise ValueError(CHANGED)
            if (
                fid not in rows
                or sequence._sample(live, rows[fid])[1] != item["version"]
                or decisions.receipt(live, sid, item)
                or option["grade"] != changes._read_grade(sid, fid)
            ):
                raise ValueError(CHANGED)

    token = secrets.token_hex(20)
    changes._write(sid, plan, token, False, False, verify=verify)
    # Revoke sibling strengths as well. Undo must not revive an unused choice.
    for key, entry in list(changes.light_options.items()):
        if entry["sid"] == sid and entry["recipe"]["frame"] in seen:
            del changes.light_options[key]
    return {
        "count": len(plan),
        "token": token,
        "frames": [p["frame"] for p in plan],
        **({"softened": True} if report.get("care") == "faceDim" else {}),
    }


def _proof_inputs(changes, sid, body, *, expected=None, publish=None):
    from . import studio_face_fill as fill

    e = changes.e
    if not e._preview_lock.acquire(timeout=PREVIEW_WAIT):
        raise ValueError("Preview busy. Try again in a moment.")
    try:
        report, item = sequence.completed(e, sid, body)
        studio_people.verify(e, sid, report)
        option = changes.light_options.get(body["ticket"])
        fid = item["id"]
        if (
            not option
            or report.get("care") not in studio_people.BRUSH_MODES
            or report["scope"] == "story"
            or option["sid"] != sid
            or option["job"] != body["job"]
            or option["index"] != body["index"]
            or option["face"] != body["face"]
            or option["until"] <= time.monotonic()
            or option["recipe"]["frame"] != fid
            or "fill" not in option["recipe"]
            or "adobe" in option["recipe"]["fill"]
            or ("match" in body and body["match"] != option.get("matchKey"))
        ):
            raise ValueError(EXPIRED)
        _check(item)
        frame = e.get_frame(fid)
        raw = Path(frame["path"])
        revision = adobe.revision(raw)
        if option.get("source") != revision:
            raise ValueError(CHANGED)
        current = studio_detail.oriented(light.snapshot(e, sid, report, item))
        boxes, *_ = light.checked_region(current, report, item)
        if (
            [_face(box) for box in boxes] != option["faces"]
            or changes._read_grade(sid, fid) != option["grade"]
            or decisions.receipt(e, sid, item)
        ):
            raise ValueError(CHANGED)
        fill.plan(changes, sid, option["recipe"], option["render"])
        # delivery_frame returns the Lightroom packet in memory, before write_sidecar.
        baseline = e.write_xmp(sid, delivery_frame=frame).get("text")
        if not baseline:
            raise ValueError("Check the Lightroom output for this photo first.")
        if adobe.revision(raw) != revision or option["until"] <= time.monotonic():
            raise ValueError(CHANGED)
        inputs = (
            (
                raw,
                revision,
                baseline,
                option["recipe"]["fill"],
                frame.get("orientation") or 1,
            ),
            boxes,
            option["faces"].index(option["face"]),
            option["gain"],
        )
        if expected is not None and inputs != expected:
            raise ValueError(CHANGED)
        if "match" in body and hashlib.sha256(baseline.encode()).digest() != option.get(
            "proofBase"
        ):
            raise ValueError(CHANGED)
        if publish:
            option["proofBase"] = hashlib.sha256(baseline.encode()).digest()
            publish(option)
        return inputs, option.get("observation")
    except OSError:
        raise ValueError(
            "Check the original and its Lightroom settings first."
        ) from None
    finally:
        e._preview_lock.release()


def _camera_raw(changes, sid, body):
    fields = {"job", "index", "action", "ticket", "face", "confirm"}
    if (
        set(body) not in (fields, fields | {"match"})
        or body["confirm"] is not True
        or not all(
            isinstance(body[k], str) and body[k]
            for k in set(body) - {"index", "confirm"}
        )
    ):
        raise ValueError("Confirm this face preview in Studio first.")

    inputs, observed = _proof_inputs(changes, sid, body)
    raw, revision, baseline, brush, orientation = inputs[0]
    response = {
        "ticket": body["ticket"],
        "baseline": hashlib.sha256(
            json.dumps([revision, baseline, body["face"]]).encode()
        ).hexdigest(),
    }
    # Never hold the editor lock across a permission prompt or Photoshop call.
    if "match" in body:
        if not observed:
            raise ValueError(EXPIRED)

        def check():
            _proof_inputs(changes, sid, body, expected=inputs)

        try:
            result, receipt, attempts = adobe.match(inputs, observed, check)
        except adobe.NoMatch as exc:

            def completed(option):
                option.pop("matchKey", None)
                option.pop("observation", None)

            _proof_inputs(changes, sid, body, expected=inputs, publish=completed)
            return {**response, "unavailable": str(exc)}
        adjusted = {**brush, "adobe": receipt}

        def publish(option):
            # Both options retain the same native proof. Only an explicit
            # choice of this second ticket can change the XMP brush strength.
            table = changes.light_options
            if len(table) >= 512:
                # Keep this photo's original and alternate strength usable.
                # Expire the oldest unrelated preview as for a new lightOption.
                oldest = next(
                    (
                        key
                        for key, row in table.items()
                        if (row["job"], row["index"])
                        != (option["job"], option["index"])
                    ),
                    None,
                )
                if oldest is None:
                    raise ValueError("Reopen this photo to refresh the previews.")
                del table[oldest]
            key = secrets.token_hex(20)
            table[key] = {
                **{
                    k: v
                    for k, v in option.items()
                    if k not in ("matchKey", "observation")
                },
                "recipe": {**option["recipe"], "fill": adjusted},
            }
            response.update(
                matchedTicket=key, xmpEV=receipt["stops100"] / 100, attempts=attempts
            )
    else:
        from . import studio_face_fill as fill

        proposed = fill.sidecar(baseline, {fill.KEY: brush}, orientation)
        pair = adobe.render(raw, revision, baseline, proposed)
        result = adobe.compare(pair, *inputs[1:])
        observation = adobe.observation(pair, result)

        def publish(option):
            option.pop("matchKey", None)
            option.pop("observation", None)
            if observation:
                response["matchKey"] = option["matchKey"] = secrets.token_hex(20)
                option["observation"] = observation

    _proof_inputs(changes, sid, body, expected=inputs, publish=publish)
    return {**response, **result}


def request(changes, sid, body):
    if body["action"] == "cameraRaw":
        return _camera_raw(changes, sid, body)
    if body["action"] == "applyLights":
        choices = body.get("selected")
        if (
            not isinstance(choices, list)
            or not choices
            or not isinstance(choices[0], dict)
        ):
            raise ValueError("Select the changes to apply.")
        body = {**body, "index": choices[0].get("index")}
    report, item = sequence.completed(changes.e, sid, body)
    studio_people.verify(changes.e, sid, report)
    if report["scope"] == "photo" and (
        report.get("care") not in studio_people.BRUSH_MODES
        or report["mode"] != studio_people.BRUSH_MODES[report["care"]]
        or report["total"] != 1
        or len(report["checks"]) != 1
    ):
        raise ValueError("Open the photo again and ask for face light.")
    if report.get("mode") not in light.MODES or report["scope"] == "story":
        raise ValueError("Run a face lighting check on catalog edits first.")
    e = changes.e
    # Opening a just-restored frame may still be regenerating its preview.
    # Only wait for a read. Never queue an approval behind another change.
    timeout = PREVIEW_WAIT if body["action"] == "lightOption" else 0
    if not e._preview_lock.acquire(timeout=timeout):
        raise ValueError("Preview busy. Try again in a moment.")
    try:
        if body["action"] == "lightOption":
            return _option(
                changes, sid, body["job"], body["index"], report, item, body.get("face")
            )
        return _apply(changes, sid, report, body)
    finally:
        e._preview_lock.release()
