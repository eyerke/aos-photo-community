"""Authenticated, local-only routes for frozen portrait review."""
from contextlib import contextmanager
import csv
from datetime import datetime
from pathlib import Path
import threading
import subprocess
import sys

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from aos_engine import portrait_versions as versions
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
            if body.current != state['current'] or body.name not in known.values():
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
            if not source.is_absolute() or versions.selected(desk.archive).stem != body.profile:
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
                result = run(desk.archive, source, output, profile_name=body.profile, progress=progress)
                key = next(k for k, folder in desk.folders() if folder == output)
                desk.connect(key, source)
                return dict(batch=key, frames=result['frames'])

            result = spawn('portraits', None, process)
            job = result['job_id']
            return result

    @router.get('/{key}')
    def review(key: str):
        with checked('This review couldn’t be verified. Check its profile, sheet and sidecars.'):
            return desk.open(key)

    @router.post('/{key}/source')
    def locate(key: str, body: Source):
        with checked('These originals don’t match. Choose the folder containing the original Sony RAWs.'):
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

    app.include_router(router)
