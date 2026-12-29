"""Create a private offline profile workbench and XMPs in a new directory.

From engine: python -m scripts.portrait_studio PROFILE.json RAW_FOLDER NEW_DIRECTORY
Only Sony ARWs are validated for this experimental profile. Uses a private
temporary copy of the current personal profile. Calibrated profiles produce
sidecars and the reusable profile only. No originals or adjacent edits
are modified. Generated HTML contains private downscaled photo previews.
"""
import argparse
import base64
import io
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image

from aos_engine import portrait_finish as pf
from aos_engine import subject_finish as sf
from aos_engine.faces import load_preview_faces
from aos_engine.geometry import apply_geometry
from aos_engine.service import Engine
from aos_engine.xmp import parse_tone_curves, parse_xmp_sliders, write_native_finish
from aos_photo.curves import normalize_curves


def preview(pixels):
    im = Image.fromarray(pixels)
    im.thumbnail((1100, 1100), Image.Resampling.LANCZOS)
    data = io.BytesIO()
    im.save(data, format="WEBP", quality=90)
    return "data:image/webp;base64," + base64.b64encode(data.getvalue()).decode()


def sample(filename, text, before, after, curve):
    return dict(filename=filename, xmp=text, before=preview(before), after=preview(after),
                channels=[curve[k] for k in pf.CHANNELS])


def write_studio(folder, profile, samples):
    payload = json.dumps(dict(profile=profile, basis=pf.BASIS.tolist(), samples=samples),
                         allow_nan=False, ensure_ascii=True).replace("<", r"\u003c")
    html = Path(__file__).with_name("portrait_studio.html").read_text()
    with (folder/"Profile Studio.html").open("x") as out:
        out.write(html.replace("/*PRIVATE_DATA*/null", payload))
    with (folder/"Portrait.json").open("x") as out:
        json.dump(profile, out, allow_nan=False)


def gallery_plan(e, frames, calibration):
    """Collect only small RAW-derived measurements, never the reference edits."""
    from aos_engine.raw_decode import read_exif
    from aos_engine import portrait_intent
    if 'scene_model' not in calibration:
        return {}
    flash = {}
    daylight = {}
    signatures = {}
    for entry in frames:
        key = entry['id']
        frame = e.get_frame(key)
        if frame.get('inbound_json'):
            raise ValueError("Calibrated profiles require a fresh RAW-only prediction")
        tags = read_exif(Path(frame['path']))
        if 'balance' in calibration:
            daylight[key] = tags.get('SR2SubIFD:WB_RGBLevelsDaylight')
        flash[key] = bool(int(tags.get('ExifIFD:Flash') or 0) & 1)
        if 'intent' in calibration and len(frames) > 1:
            boxes = [b['bbox'] for b in load_preview_faces(frame['preview_path'])[1]]
            values = e._develop_values(key, e.prediction(key))
            signatures[key] = portrait_intent.signature(
                frame, e.edit_linear(frame), boxes, values, calibration['sliders'], flash[key])
    corrections = portrait_intent.corrections(signatures)
    if 'balance' in calibration:
        return {key: (fired, corrections.get(key, 0.), daylight[key]) for key, fired in flash.items()}
    return {key: (fired, corrections.get(key, 0.)) for key, fired in flash.items()}


def apply_profile(e, frame, profile, output, include, plan=None):
    pred = e.prediction(frame["id"])
    x = e.edit_linear(frame)
    if 'calibration' in profile:
        from aos_engine import calibrated_portrait as cp
        model = profile['calibration']
        if model.get('version') not in (1, 2) or any(profile['dials'].values()):
            raise ValueError("Use a calibrated profile with neutral legacy curve dials")
        if frame.get("inbound_json"):
            raise ValueError("Calibrated profiles require a fresh RAW-only prediction")
        boxes = [b['bbox'] for b in load_preview_faces(frame['preview_path'])[1]]
        if plan is None:
            plan = gallery_plan(e, [frame], model)
        flash, gallery_ev, *daylight = plan.get(frame['id'], (False, 0.))
        if daylight:
            frame = dict(frame, wb_daylight=daylight[0])
        recipe = cp.recipe(model, frame, x, boxes, e._develop_values(frame['id'], pred),
                           flash, gallery_ev)
        settings, matrix, brushes, radial, skin_response, cast, _ = recipe
        from aos_engine import portrait_render
        finish = portrait_render.freeze(model.get('render'), frame, settings, flash)
        text = e.write_xmp(frame["shoot_id"], delivery_frame=frame)["text"]
        packet = cp.packet(text, settings, matrix, brushes, frame['orientation'],
                           radial=radial, skin_response=skin_response, linear_cast=cast,
                           finish_color=finish)
        with (output / Path(frame["filename"]).with_suffix(".xmp").name).open("x") as out:
            out.write(packet)
        return None
    base = e._develop_review(frame, pred, x)
    values = e._develop_values(frame["id"], pred)
    boxes = [b["bbox"] for b in load_preview_faces(frame["preview_path"])[1]]
    size = 380 / max(base.shape[:2])
    to_byte = lambda rgb: np.rint(255*np.clip(rgb, 0., 1.)).astype(np.uint8)
    small = cv2.resize(base, (round(base.shape[1]*size), round(base.shape[0]*size)),
                       interpolation=cv2.INTER_AREA)
    vector = pf.features(to_byte(small), boxes, [values[k] for k in
                         ("Exposure2012", "Temperature", "Tint", "Contrast2012", "Shadows2012", "Highlights2012")])
    text = e.write_xmp(frame["shoot_id"], delivery_frame=frame)["text"]
    default = dict(profile, dials=dict.fromkeys(pf.DIALS, 0))
    neutral = pf.recipe(default, vector, values)
    masks = []
    regional = None
    if profile.get("subject"):
        from aos_engine.pipeline import apply_develop
        from aos_engine.service import _render_camera
        prior = apply_develop(x, dict(values, **neutral), frame.get("as_shot_temp") or 5500,
                              frame.get("as_shot_tint") or 0, camera=_render_camera(frame))
        base = e._apply_local(prior, pred, frame)
        size = 480 / max(base.shape[:2])
        small = cv2.resize(base, (round(base.shape[1]*size), round(base.shape[0]*size)),
                           interpolation=cv2.INTER_AREA)
        keys = ("Exposure2012", "Temperature", "Tint", "Contrast2012", "Shadows2012", "Highlights2012")
        neutral, masks = sf.predict(profile["subject"], to_byte(small), boxes,
                                    [values[k] for k in keys], frame.get("iso") or 100, neutral)
        if profile.get("localExposure") is not True:
            masks = []
        if "backlight" in profile["subject"]:
            from aos_engine.backlight import recover
            if profile.get("localExposure") is True:
                raise ValueError("Backlight recovery requires the global subject profile")
            prior = apply_develop(x, dict(values, **neutral), frame.get("as_shot_temp") or 5500,
                                  frame.get("as_shot_tint") or 0, camera=_render_camera(frame))
            base = e._apply_local(prior, pred, frame)
            preview = cv2.resize(base, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_AREA)
            neutral = recover(profile["subject"]["backlight"], to_byte(preview), boxes,
                              [values[k] for k in keys], frame.get("iso") or 100, neutral)
        if "regions" in profile["subject"]:
            from aos_engine import region_profile, region_xmp
            from aos_engine.portrait_regions import preview_regions
            if "backlight" not in profile["subject"]:
                raise ValueError("Region profile requires its calibrated starting edit")
            prior = apply_develop(x, dict(values, **neutral), frame.get("as_shot_temp") or 5500,
                                  frame.get("as_shot_tint") or 0, camera=_render_camera(frame))
            base = e._apply_local(prior, pred, frame)
            preview, fields = preview_regions(base, boxes)
            regional = region_profile.predict(profile["subject"]["regions"], preview, fields,
                                              [values[k] for k in keys], frame.get("iso") or 100)
            if "sceneColor" in profile["subject"]:
                from aos_engine.scene_color import predict as finish_scene
                if include:
                    base = region_profile.apply(base, fields, regional)
                neutral, regional = finish_scene(
                    profile["subject"]["sceneColor"], preview, fields,
                    [values[k] for k in keys], frame.get("iso") or 100, neutral, regional)
        elif "sceneColor" in profile["subject"]:
            raise ValueError("Scene color requires the calibrated region profile")

    def packet_for(settings):
        packet = pf.patch_sidecar(text, settings)
        if regional:
            packet = region_xmp.write_regions(packet, regional)
        packet = write_native_finish(packet, pred["sliders"], pred["intensity"])
        return sf.write_masks(packet, masks, frame["orientation"])

    patch = pf.customize(neutral, profile["dials"])
    filename = Path(frame["filename"]).with_suffix(".xmp").name
    with (output/filename).open("x") as out:
        out.write(packet_for(patch))
    if not include:
        return None
    packet = packet_for(neutral)
    settings = parse_xmp_sliders(packet)
    curves = normalize_curves(parse_tone_curves(packet, strict=True))
    from aos_engine.pipeline import apply_develop
    from aos_engine.service import _render_camera
    values.update(curves, Vibrance=int(settings["Vibrance"]), Saturation=int(settings["Saturation"]))
    after = apply_develop(x, values, frame.get("as_shot_temp") or 5500,
                          frame.get("as_shot_tint") or 0, camera=_render_camera(frame))
    after = sf.apply_masks(e._apply_local(after, pred, frame), masks)
    if regional:
        if "sceneColor" in profile["subject"] and any(regional.values()):
            # Match a fresh import of the new XMP, which regenerates masks
            # from the corrected image rather than the starting preview.
            _, fields = preview_regions(after, boxes)
        after = region_profile.apply(after, fields, regional)
    view = lambda im: to_byte(apply_geometry(im, pred.get("crop")))
    return sample(filename, packet, view(base), view(after), neutral)


def build(profile, source, output, library):
    files = sorted(p for p in source.iterdir() if not p.name.startswith(".") and p.is_file()
                   and not p.is_symlink() and p.suffix.lower() == ".arw")
    if not files or len({p.stem.casefold() for p in files}) != len(files):
        raise ValueError("Choose a folder with uniquely named Sony RAWs")
    state = json.loads((library/"models/active-profile.json").read_text())
    personal = (library/"models"/state["personal"]).resolve()
    if personal.parent != (library/"models").resolve():
        raise ValueError("Invalid local model directory")
    if json.loads((personal/"manifest.json").read_text())["version"] != profile["base"]:
        raise ValueError("This finish requires its original personal model")
    samples = []
    with TemporaryDirectory() as temp:
        root = Path(temp)
        pending = root/"input"
        pending.mkdir()
        shutil.copytree(personal, root/"models"/personal.name)
        (root/"models/active-profile.json").write_text(json.dumps(
            dict(source="personal", personal=personal.name, previous=None)))
        for file in files:
            shutil.copyfile(file, pending/file.name)
        e = Engine(root)
        job = e.create_job("import")
        imported = e.import_folder(str(pending), "Proofs", job["id"])
        e.finish_job(job["id"], imported)
        sid = imported["shoot_id"]
        frames = e.list_frames(sid)
        if len(frames) != len(files) or any(f.get("inbound_json") for f in frames):
            raise ValueError("Expected a complete RAW-only import")
        if 'calibration' in profile:
            # Reject mixed supported/unsupported batches before publishing any sidecars.
            optics = profile['calibration']['optics']
            for entry in frames:
                f = e.get_frame(entry['id'])
                if f.get('lens') not in optics.get(f.get('camera'), {}).get('lenses', []):
                    raise ValueError("This camera and lens have not been calibrated")
                if profile['calibration'].get('version') == 2:
                    from aos_engine.portrait_lens import valid
                    model = profile['calibration']
                    camera, lens = f.get('camera'), f.get('lens')
                    if (lens not in model['response']['supported'].get(camera, [])
                            or not valid(model['radial'].get(camera, {}).get(lens))):
                        raise ValueError("Incomplete camera and lens calibration")
        job = e.create_job("edit", sid)
        result = e.edit(sid, "ey", None, job["id"], profile_version=profile["base"])
        e.finish_job(job["id"], result)
        plan = gallery_plan(e, frames, profile.get('calibration', {}))
        output.mkdir(mode=0o700)
        (output/"XMP").mkdir()
        for f in frames:
            item = apply_profile(e, e.get_frame(f["id"]), profile, output/"XMP", len(samples) < 16, plan)
            if item:
                samples.append(item)
        if 'calibration' in profile:
            with (output / 'Portrait.json').open('x') as out:
                json.dump(profile, out, allow_nan=False)
        else:
            write_studio(output, profile, samples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("profile", "source", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    if args.output.exists():
        parser.error("Choose a new output directory")
    build(json.loads(args.profile.read_text()), args.source, args.output,
          Path.home()/"Library/Application Support/AOS Photo")
