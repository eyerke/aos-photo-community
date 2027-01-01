"""Authenticated, local-only routes for frozen portrait review."""
from contextlib import contextmanager
import csv
from datetime import datetime
from pathlib import Path
import threading
import subprocess
import sys
import time

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from aos_engine import portrait_lightroom as lightroom, portrait_versions as versions
from aos_engine.portrait_desk import PortraitDesk, _folder


class Selection(BaseModel):
    current: str | None
    name: str


class Source(BaseModel):
    source: str


class Batch(Source):
    profile: str
    name: str


class Revision(BaseModel):
    revision: str


class Decision(Revision):
    raw: str
    vote: str


class Handoff(Revision):
    confirm: str | None = None
    restore: str | None = None


@contextmanager
def checked(message):
    try:
        yield
    except (ValueError, KeyError, TypeError, AttributeError, OSError, csv.Error) as exc:
        raise HTTPException(409, detail=message) from exc


def register_portraits(app, guard, spawn):
    router = APIRouter(prefix='/portraits', dependencies=[Depends(guard)])
    engine = app.state.engine
    desk = PortraitDesk(engine.root)
    change = threading.Lock()
    job = None
    exports = {}

    def exporting(key):
        if key in exports:
            row = engine.get_job(exports[key])
            if row and row["status"] == "running":
                return exports[key]
            del exports[key]
        return None

    @router.get('/available')
    def available():
        return dict(available=desk.archive.is_dir())

    @router.get('')
    def home():
        with checked('The frozen profiles couldn’t be verified. Check the archive and try again.'):
            data = desk.summary()
            status = engine.get_job(job) if job else None
            if status:
                data['job'] = {k: status[k] for k in ('status', 'message', 'progress')}
            return data

    @router.post('/select')
    def select(body: Selection):
        with change, checked('Profiles changed. Refresh before choosing a version.'):
            known, state = desk.profiles()
            if body.current != state['current'] or body.name == 'Portrait 205' or body.name not in known.values():
                raise ValueError('Stale selection')
            return versions.select(desk.archive, body.name)

    @router.post('/start')
    def start(body: Batch):
        nonlocal job
        from scripts.portrait_session import run
        with change, checked('Choose a folder of Sony RAWs and a verified profile.'):
            if job and engine.get_job(job)['status'] == 'running':
                raise HTTPException(409, detail='A portrait batch is already running.')
            source = _folder(Path(body.source))
            archive = desk.archive
            if body.profile == 'Portrait 205' and body.profile in desk.profiles()[0].values():
                archive = desk.extension
            if not source.is_absolute() or versions.selected(archive).stem != body.profile:
                raise ValueError('Invalid source or selection')
            name = body.name.strip() or datetime.now().strftime('Portraits %Y-%m-%d %H.%M.%S')
            if (len(name) > 90 or name.startswith('.') or any(ord(c) < 32 or c in '/:' for c in name)):
                raise HTTPException(400, detail='Use a short batch name without slashes or colons.')
            desk.reviews.mkdir(mode=0o700, exist_ok=True)
            output = _folder(desk.reviews)/name
            if output.exists() or output.is_symlink():
                raise HTTPException(409, detail='That review already exists. Choose a new name.')

            def process(identifier):
                def progress(value, message):
                    engine.update_job(identifier, progress=value, message=message)

                progress(.02, 'Checking originals')
                result = run(archive, source, output, profile_name=body.profile, progress=progress)
                key = next(k for k, folder in desk.folders() if folder == output)
                desk.connect(key, source)
                return dict(batch=key, frames=result['frames'])

            result = spawn('portraits', None, process)
            job = result['job_id']
            return result

    @router.get('/{key}')
    def review(key: str):
        with checked('This review couldn’t be verified. Check its profile, sheet and sidecars.'):
            with change:
                return dict(desk.open(key), lightroom=lightroom.status(desk, key),
                            lightroom_job=exporting(key))

    @router.post('/{key}/lightroom')
    def finish(key: str, body: Handoff):
        with change, checked('Reconnect the original RAW folder and reopen this review.'):
            if exporting(key):
                raise HTTPException(409, detail="This batch is already being processed.")
            if not desk.source(key) or desk.open(key)["revision"] != body.revision:
                raise ValueError("Stale or disconnected review")

            def process(identifier):
                last = 0

                def progress(value, message):
                    nonlocal last
                    now = time.monotonic()
                    if now - last >= .2:
                        if engine.is_cancelled(identifier):
                            raise lightroom.HandoffError("Export cancelled.")
                        engine.update_job(identifier, progress=value, message=message)
                        last = now

                try:
                    return lightroom.run(desk, key, body.revision, confirm=body.confirm,
                                         restore=body.restore, progress=progress)
                except lightroom.HandoffError:
                    raise
                except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
                    raise lightroom.HandoffError(
                        "Check the RAW folder, drive space and write permissions. Reopen the review to retry."
                    ) from exc

            result = spawn("lightroom", None, process)
            exports[key] = result["job_id"]
            return result

    @router.post('/{key}/lightroom/show')
    def show(key: str, backup: bool = False):
        with checked("Reconnect the drive or check your backup folder."):
            folder = lightroom.reveal(desk, key, backup)
            if sys.platform == 'darwin':
                try:
                    subprocess.run(['/usr/bin/open', str(folder)], check=True, timeout=8)
                    return dict(opened=True)
                except (OSError, subprocess.SubprocessError):
                    pass
            return dict(opened=False, folder=str(folder))

    @router.post('/{key}/source')
    def locate(key: str, body: Source):
        with change, checked('These originals don’t match. Choose the folder containing the original Sony RAWs.'):
            if exporting(key):
                raise HTTPException(409, detail="Wait for the Lightroom export to finish.")
            desk.connect(key, Path(body.source))
            return dict(ok=True)

    @router.post('/{key}/decision')
    def decide(key: str, body: Decision):
        with checked('The review changed or couldn’t be saved. Reload to check your decisions.'):
            return desk.decide(key, body.raw, body.vote, body.revision)

    @router.post('/{key}/approved')
    def approved(key: str, body: Revision):
        with checked('Check your decisions and sidecars. An existing collection is never overwritten.'):
            folder, count = desk.collect(key, body.revision)
        opened = False
        if sys.platform == 'darwin':
            try:
                subprocess.run(['/usr/bin/open', str(folder)], check=True, timeout=8)
                opened = True
            except (OSError, subprocess.SubprocessError):
                pass
        return dict(count=count, folder=str(folder), opened=opened)

    @router.get('/{key}/photo/{raw}/{kind}')
    def preview(key: str, raw: str, kind: str):
        with checked('Can’t open this pair. Check the RAW folder and the saved XMP.'):
            return Response(desk.preview(key, raw, kind), media_type='image/webp',
                            headers={'Cache-Control': 'private, no-store'})

    from .scene_routes import register_scenes
    register_scenes(router, desk, engine, spawn, change, exporting, checked)
    app.include_router(router)
