"""Scene tools share the review guard, revision, source and Lightroom lock."""
import base64
from collections import OrderedDict
from threading import Lock
import time
import uuid
from xml.etree import ElementTree as ET

from fastapi import HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from aos_engine import scene_studio as studio, scene_previews as previews, scene_feedback as feedback
from aos_engine.catalog import CatalogError
from aos_engine.portrait_desk import _sheet


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    raw: str
    moves: dict[str, float] = Field(max_length=8)
    revision: str


class Save(BaseModel):
    token: str
    revision: str
    selected: list[str] = Field(min_length=1, max_length=18)


class Scan(BaseModel):
    revision: str
    catalog: str | None = None


class Trial(BaseModel):
    revision: str
    job: str
    index: int = Field(ge=0)


def register_scenes(router, desk, engine, spawn, change, exporting, checked):
    plans = OrderedDict()
    plan_lock = Lock()

    def record(key, raw):
        rows = _sheet(desk.folder(key))[0]['records']
        row = next((r for r in rows if r['raw'] == raw), None)
        if not row:
            raise HTTPException(404, "This photo is no longer in the review.")
        return row

    @router.get('/{key}/scenes')
    def scenes(key: str):
        with checked("Check the source files and reopen the review."):
            review = desk.open(key)
            profile = _sheet(desk.folder(key))[0]["profile"]
            groups = studio.groups(review["records"])
            previews.trim(desk.reviews/".scene-previews")
            return dict(groups=[[r["raw"] for r in g] for g in groups],
                        lessons=feedback.lessons(desk, profile), revision=review["revision"],
                        exported=bool((studio.lr.status(desk, key) or {}).get("state") == "ready"))

    @router.get('/{key}/scenes/{raw}/tile')
    def tile(key: str, raw: str):
        with checked("Reconnect this photo and check its saved edit."):
            data = previews.fetch(desk, key, record(key, raw))
            return Response(data, media_type='image/webp', headers={'Cache-Control': 'private, no-store'})

    @router.get('/{key}/scenes/{raw}/measure')
    def measure(key: str, raw: str):
        with checked("Couldn’t inspect this photo. Check the original."):
            return studio.study(desk, key, record(key, raw))

    def check_revision(key, revision):
        if exporting(key) or revision != _sheet(desk.folder(key))[1]:
            raise HTTPException(409, "The review is busy or has changed. Reopen it before continuing.")

    @router.post('/{key}/scenes/render')
    def render(key: str, body: Change):
        with checked("Couldn’t render this adjustment. Check the saved XMP and original."):
            with change:
                check_revision(key, body.revision)
                record(key, body.raw)
            data = studio.render(desk, key, body.raw, body.moves)
            return {"image": base64.b64encode(data).decode('ascii')}

    @router.post('/{key}/scenes/match')
    def match(key: str, body: Change):
        with checked("Can’t apply those settings to this frame. Check its decisions and XMP."):
            with change:
                check_revision(key, body.revision)
                record(key, body.raw)
            edits = studio.plan(desk, key, body.raw, body.moves)
            if not edits:
                raise HTTPException(409, "No change to save. Try a different adjustment.")
            stamps = studio.identities(desk, key, edits)
            token = uuid.uuid4().hex
            with plan_lock:
                plans[token] = key, body.revision, edits, time.monotonic(), stamps
                while len(plans) > 32:
                    plans.popitem(last=False)
            return dict(token=token, edits=edits)

    @router.post('/{key}/scenes/save')
    def save(key: str, body: Save):
        with change, checked("Couldn’t create a review. Check the disk and reopen your batch."):
            check_revision(key, body.revision)
            with plan_lock:
                entry = plans.get(body.token)
            if (not entry or entry[:2] != (key, body.revision) or time.monotonic()-entry[3] > 1800
                    or len(set(body.selected)) != len(body.selected) or not set(body.selected) <= entry[2].keys()):
                raise HTTPException(409, "Preview these changes again before saving.")
            result = studio.save(desk, key, body.revision,
                                 {r: entry[2][r] for r in body.selected},
                                 {r: entry[4][r] for r in body.selected})
            with plan_lock:
                plans.pop(body.token, None)
            return result

    @router.post('/{key}/scenes/feedback')
    def inspect(key: str, body: Scan):
        with change, checked("Open the review used for Finish in Lightroom."):
            check_revision(key, body.revision)
            if (studio.lr.status(desk, key) or {}).get("state") != "ready":
                raise HTTPException(409, "Use Finish in Lightroom first so there’s a verified starting point.")

            def process(job):
                last = 0

                def progress(value, message):
                    nonlocal last
                    now = time.monotonic()
                    if now-last >= .2:
                        if engine.is_cancelled(job):
                            raise ValueError("Cancelled")
                        engine.update_job(job, progress=value, message=message)
                        last = now

                try:
                    report = feedback.scan(desk, key, body.revision, body.catalog, progress)
                    return dict(report, review=key, revision=body.revision)
                except CatalogError as exc:
                    raise ValueError(exc.message) from exc
                except (ValueError, KeyError, OSError, TypeError, ET.ParseError) as exc:
                    raise ValueError("Check the original folder, export and saved metadata, then try again.") from exc

            return spawn("scene-feedback", None, process)

    @router.post('/{key}/scenes/trial')
    def trial(key: str, body: Trial):
        with change, checked("Check the scan and try again."):
            check_revision(key, body.revision)
            job = engine.get_job(body.job)
            result = (job or {}).get("result") or {}
            if (not job or job["kind"] != "scene-feedback" or job['status'] != 'done' or result.get('review') != key
                    or result.get('revision') != body.revision or body.index >= len(result.get('offers', []))):
                raise HTTPException(409, "Scan the returned edits again.")
            item = dict(result['offers'][body.index])
            if 'improved' not in item:
                raise HTTPException(409, "Rescan to check each validation scene.")
            if result.get('input') in ('Catalog', 'XMP'):
                item['input'] = result['input']
            saved = feedback.remember(desk, key, body.revision, item, result["receipt"])
            return dict(item, id=saved)
