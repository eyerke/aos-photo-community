"""Frozen Sony portrait batches, review and feedback. No network or catalog writes."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

import numpy as np

from aos_engine import portrait_feedback as feedback, portrait_versions as versions
from aos_engine.faces import calibrated_faces, load_preview_faces
from aos_engine.pipeline import apply_develop
from aos_engine.portrait_benchmark import digest
from aos_engine.portrait_review import inspect_frame, review_gallery
from aos_engine.raw_decode import read_exif
from aos_engine.service import Engine, _render_camera
from aos_engine.xmp import read_lightroom_sidecar


def measure(engine, frame, path, fired):
    """Run a private import with the prediction attached, never the original sidecar."""
    packet = read_lightroom_sidecar(path, include_detail=True, source_orientation=frame['orientation'])
    if not packet or not (packet.get('native_finish') or {}).get('optics'):
        raise ValueError("Expected calibrated portrait sidecar")
    prediction = engine.prediction(frame['id'])
    if not prediction or prediction['sliders'][0].get('native_finish') != json.loads(json.dumps(packet['native_finish'])):
        raise ValueError("Reopened prediction differs from the saved XMP")
    linear = engine.edit_linear(frame)
    before = apply_develop(linear, dict(Exposure2012=0, Contrast2012=0,
                           Temperature=frame.get('as_shot_temp') or 5500,
                           Tint=frame.get('as_shot_tint') or 0),
                           frame.get('as_shot_temp') or 5500, frame.get('as_shot_tint') or 0,
                           camera=_render_camera(frame))
    after = engine._develop_review(frame, prediction, linear)
    boxes = [f['bbox'] for f in load_preview_faces(frame['preview_path'])[1]]
    a, b = (np.rint(np.clip(image, 0, 1)*255).astype(np.uint8) for image in (before, after))
    sample = inspect_frame(frame, a, b, boxes, packet['sliders'], fired)
    return sample, a, b


def reopen(engine, files, directory):
    """Isolated input only. The caller creates fresh, paired copies in directory."""
    job = engine.create_job("import")
    imported = engine.import_folder(str(directory), "Check portraits", job['id'])
    engine.finish_job(job['id'], imported)
    sid = imported['shoot_id']
    frames = engine.list_frames(sid)
    if {f['filename'] for f in frames} != {p.name for p in files} or len(frames) != len(files):
        raise ValueError("Incomplete review import")
    job = engine.create_job("edit", sid)
    result = engine.edit(sid, 'ey', None, job['id'])
    engine.finish_job(job['id'], result)
    for item in frames:
        f = engine.get_frame(item['id'])
        if not f.get('inbound_json'):
            raise ValueError("Missing sidecar during review")
        yield f


def audit(source, folder, progress=None):
    files = sorted(p for p in source.iterdir() if not p.name.startswith('.') and p.is_file()
                   and not p.is_symlink() and p.suffix.lower() == '.arw')
    if not files or len({p.stem.casefold() for p in files}) != len(files):
        raise ValueError("Choose uniquely named RAWs")
    samples = []
    identities = {}
    for start in range(0, len(files), 32):
        if progress:
            progress(.65 + .34*start/len(files), f"Checking sidecars · {start} of {len(files)}")
        with tempfile.TemporaryDirectory() as work:
            engine = Engine(Path(work)/'review')
            directory = Path(work)/'pairs'
            directory.mkdir()
            batch = files[start:start+32]
            for path in batch:
                name = path.with_suffix('.xmp').name
                sidecar = folder/'XMP'/name
                shutil.copyfile(path, directory/path.name)
                shutil.copyfile(sidecar, directory/name)
                identities[path.name] = dict(raw=digest(directory/path.name), xmp=digest(directory/name))
            for frame in reopen(engine, batch, directory):
                path = Path(frame['path'])
                flash = bool(int(read_exif(path).get('ExifIFD:Flash') or 0) & 1)
                sample, _, _ = measure(engine, frame, path.with_suffix('.xmp'), flash)
                samples.append(sample)
    return publish_review(folder, folder/'Portrait.json', samples, identities)


def _raw_inputs(source):
    return {p.name: digest(p) for p in source.iterdir()
            if not p.name.startswith('.') and p.is_file()
            and not p.is_symlink() and p.suffix.lower() == '.arw'}


def publish_review(folder, profile, samples, identities):
    observations = {s['name']: s for s in samples}
    if observations.keys() != identities.keys():
        raise ValueError("Incomplete batch")
    records = []
    for result in review_gallery(samples):
        name = result['name']
        data = observations[name]
        records.append(dict(result, **identities[name], **{
            k: data[k] for k in ('exposure', 'temperature', 'camera', 'time', 'count')}))
    return feedback.make_sheet(folder, profile, records)


@calibrated_faces()
def run(folder, source, output, *, profile_name=None, progress=None):
    from scripts.portrait_studio import build
    profile = versions.verify(folder)[profile_name] if profile_name else versions.selected(folder)
    frozen = digest(profile)
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(source.resolve()):
        raise ValueError("Choose a new output directory outside the source folder")
    originals = _raw_inputs(source)
    if not originals:
        raise ValueError("Expected Sony RAWs")
    # Stage on the same filesystem. Publish only after every sidecar reopens.
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        batch = Path(temp)/'batch'
        if progress:
            progress(.1, f"Applying {profile.stem} to {len(originals)} photos")
        build(json.loads(profile.read_text()), source, batch, folder/'Originals')
        if json.loads((batch/'Portrait.json').read_text()) != json.loads(profile.read_text()):
            raise ValueError("Changed profile")
        shutil.copyfile(profile, batch/'Portrait.json')
        report = audit(source, batch, progress)
        if originals != {r['name']: r['raw'] for r in report['records']}:
            raise ValueError("RAW files changed during processing")
        if report['profile'] != frozen or digest(versions.verify(folder)[profile.stem]) != frozen:
            raise ValueError("Changed profile during review")
        if output.exists():
            raise FileExistsError(output)
        batch.rename(output)
    return dict(profile=profile.stem, frames=len(report['records']), folder=str(output))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, help='Private version archive')
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('freeze')
    create.add_argument('library', type=Path)
    create.add_argument('profiles', type=Path, nargs='+')
    commands.add_parser('verify')
    commands.add_parser('select').add_argument('name')
    commands.add_parser('rollback')
    apply = commands.add_parser('apply')
    apply.add_argument('source', type=Path)
    apply.add_argument('output', type=Path)
    read = commands.add_parser('feedback')
    read.add_argument('batch', type=Path, nargs='+')
    read.add_argument('--corrected', type=Path)
    args = parser.parse_args()
    root = args.folder
    if args.command == 'freeze':
        value = list(versions.freeze(root, args.library, args.profiles))
    elif args.command == 'verify':
        value = dict(versions=list(versions.verify(root)), selection=versions.select(root))
    elif args.command == 'apply':
        value = run(root, args.source, args.output)
    elif args.command == 'feedback':
        if args.corrected and len(args.batch) != 1:
            parser.error("Supply a separate correction folder for a single batch")
        known = {digest(p): name for name, p in versions.verify(root).items()}
        votes = []
        for batch in args.batch:
            if json.loads((batch/'Review.json').read_text())['profile'] not in known:
                raise ValueError("Feedback belongs to a different profile archive")
            votes.extend(feedback.decisions(batch, args.corrected))
        value = feedback.learn(votes)
        for suggestion in value['suggestions']:
            suggestion['version'] = known[suggestion['profile']]
    else:
        value = versions.select(root, getattr(args, 'name', None), rollback=args.command == 'rollback')
    print(json.dumps(value, indent=2))


if __name__ == '__main__':
    main()
