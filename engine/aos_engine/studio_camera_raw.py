"""Human-requested Adobe Camera Raw proofs from temporary copies of one local RAW."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image

from . import studio_detail, studio_face_fill, xmp
from . import studio_face_light as light
from .raw_decode import RAW_SUFFIXES
from .training_edits import local_file

_BUSY = threading.Lock()
_UNAVAILABLE = "Open Photoshop with no documents, then try again."
_FAILED = "Camera Raw couldn’t finish the comparison. Check Photoshop and Mac Automation permissions."
_CHANGED = "The source or its XMP changed. Check this photo again."
_MAX_BYTES = 1024**3

# Only the engine's random working directory and an allowlisted suffix cross
# the Apple event boundary. No file paths, scripts or XMP come from the caller.
_JS = r"""
(function(argv) {
 var base=argv[0], ext=argv[1], old=app.displayDialogs
 if(app.documents.length!==0) return "busy"
 try {
  app.displayDialogs=DialogModes.NO
  var count=argv[2]==="one"?1:2
  for(var i=0;i<count;i++){
   var key=i===0?"before":"after", src=new File(base+key+ext), d=null
   if(!src.exists||app.documents.length!==0||!new File(base+key+".xmp").exists)throw Error("source")
   try {
    var opened=app.open(src)
    if(!opened||opened.name!==src.name)throw Error("document")
    d=opened
    if(app.documents.length!==1)throw Error("in use")
    if(d.colorProfileName!=="sRGB IEC61966-2.1")d.convertProfile("sRGB IEC61966-2.1",Intent.RELATIVECOLORIMETRIC,true,false)
    var side=UnitValue(1600,"px")
    if(d.width.as("px")>=d.height.as("px"))d.resizeImage(side,null,null,ResampleMethod.BICUBIC)
    else d.resizeImage(null,side,null,ResampleMethod.BICUBIC)
    d.bitsPerChannel=BitsPerChannelType.EIGHT
    var out=new File(base+key+".png"), op=new PNGSaveOptions()
    op.interlaced=false;op.compression=1
    if(out.exists)throw Error("output")
    d.saveAs(out,op,true,Extension.LOWERCASE)
   } finally {if(d)d.close(SaveOptions.DONOTSAVECHANGES)}
  }
 } finally {app.displayDialogs=old}
 return "ready"
})(arguments)
"""
_SCRIPT = f"""on run argv
 if not (application id "com.adobe.Photoshop" is running) then return "busy"
 set src to {json.dumps(_JS)}
 with timeout of 90 seconds
  tell application id "com.adobe.Photoshop" to do javascript src with arguments argv
 end timeout
end run"""


def available(raw):
    return (
        sys.platform == "darwin"
        and raw.suffix.lower() in RAW_SUFFIXES - {".dng"}
        and any(Path("/Applications").glob("Adobe Photoshop*/Adobe Photoshop*.app"))
    )


def revision(raw):
    if (
        not available(raw)
        or not local_file(raw)
        or not 0 < raw.stat().st_size <= _MAX_BYTES
    ):
        raise ValueError("Use a downloaded camera RAW and Photoshop on this Mac.")
    if any(os.path.lexists(raw.with_suffix(s)) for s in (".xmp", ".XMP")):
        raise ValueError("Check the existing XMP first. It hasn’t been changed.")
    return xmp.destination_revision(raw)


def _photoshop(folder, suffix):
    count = "two" if (folder / "after.xmp").exists() else "one"
    try:
        proc = subprocess.run(
            ["/usr/bin/osascript", "-e", _SCRIPT, str(folder) + "/", suffix, count],
            capture_output=True,
            timeout=100,
            check=True,
        )
    except subprocess.TimeoutExpired:
        raise ValueError(
            "Photoshop took too long. Check for an open dialog before trying again."
        ) from None
    except (subprocess.CalledProcessError, OSError):
        raise ValueError(_FAILED) from None
    if proc.stdout.strip() == b"busy":
        raise ValueError(_UNAVAILABLE)
    if proc.stdout.strip() != b"ready":
        raise ValueError(_FAILED)


def _image(path):
    if not local_file(path) or path.stat().st_size > 32 * 1024**2:
        raise ValueError(_FAILED)
    with Image.open(path, formats=("PNG",)) as im:
        if max(im.size) != 1600:
            raise ValueError(_FAILED)
        return im.convert("RGB")


def render(raw, stamp, before, after):
    return _render(raw, stamp, before, after)


def render_one(raw, stamp, packet):
    return _render(raw, stamp, packet, None)[0]


def _render(raw, stamp, before, after):
    if not _BUSY.acquire(blocking=False):
        raise ValueError("A Camera Raw comparison is already running.")
    try:
        if revision(raw) != stamp:
            raise ValueError(_CHANGED)
        suffix = raw.suffix.upper()
        with tempfile.TemporaryDirectory(prefix="studio-proof-") as work:
            folder = Path(work)
            first = folder / ("before" + suffix)
            with os.fdopen(
                os.open(raw, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
            ) as src:
                info = os.fstat(src.fileno())
                if not stat.S_ISREG(info.st_mode) or revision(raw) != stamp:
                    raise ValueError(_CHANGED)
                with first.open("xb") as dest:
                    shutil.copyfileobj(src, dest)
            if revision(raw) != stamp or first.stat().st_size != info.st_size:
                raise ValueError(_CHANGED)
            (folder / "before.xmp").write_text(before, encoding="utf-8")
            if after is not None:
                shutil.copyfile(first, folder / ("after" + suffix))
                (folder / "after.xmp").write_text(after, encoding="utf-8")
            _photoshop(folder, suffix)
            if revision(raw) != stamp:
                raise ValueError(_CHANGED)
            result = _image(folder / "before.png")
            if after is None:
                return (result,)
            return result, _image(folder / "after.png")
    except OSError:
        raise ValueError(_FAILED) from None
    finally:
        _BUSY.release()


def compare(pair, boxes, position, studio_gain):
    a, b = pair
    if a.size != b.size:
        raise ValueError("The two Camera Raw crops differ. Compare the framing first.")
    area = boxes[position]
    start, end = [light.read(im, area)["median"] for im in pair]
    gain = end - start
    if studio_gain < 0:
        if gain > -2:
            raise ValueError(
                "Camera Raw showed no clear reduction. Check the face and framing before applying."
            )
    elif gain < 2:
        raise ValueError(
            "Camera Raw showed no clear lift here. Check the face and framing before applying."
        )
    others = [
        abs(light.read(b, box)["median"] - light.read(a, box)["median"])
        for i, box in enumerate(boxes)
        if i != position
    ]
    spill = studio_face_fill._spill(a, b, area)
    clips = studio_face_fill._new_channel_clips(a, b, area)
    return {
        "current": studio_detail.photo(a, 920),
        "preview": studio_detail.photo(b, 920),
        "crop": light._crop(a, area),
        "afterCrop": light._crop(b, area),
        "before": start,
        "after": end,
        "gain": gain,
        "studioGain": studio_gain,
        "otherShift": max(others, default=0),
        "spill": spill,
        "newClips": clips,
    }


def _reference(image):
    # Small in-memory comparison, independent of JPEG encoding and dither.
    return image.size, image.resize((32, 32), Image.Resampling.BOX).tobytes()


def observation(pair, result):
    """Store measurements, never a user-supplied exposure or a full proof."""
    if result["studioGain"] < 2 or result["gain"] - result["studioGain"] < 3:
        return None
    return {
        "reference": _reference(pair[0]),
        **{k: result[k] for k in ("before", "gain", "newClips", "otherShift", "spill")},
    }


def _same_base(reference, image):
    size, pixels = _reference(image)
    previous = reference[1]
    return size == reference[0] and sum(
        abs(a - b) for a, b in zip(previous, pixels)
    ) <= len(pixels)


def _candidate(ev100, initial, target, tried):
    # Interpolate the measured response. Display luma isn't linear in stops.
    # Start between linear and log response and verify in Adobe either way.
    import math

    start, gain = initial["before"], initial["gain"]
    upper = min(50, ev100 - 1)
    if not tried:
        ratio = target / gain
        if start:
            ratio = (ratio + math.log1p(target / start) / math.log1p(gain / start)) / 2
        result = round(ev100 * ratio)
    else:
        strength, seen = tried
        if seen >= target:
            # A lower response can protect channels even closer to the target.
            result = min(strength - 1, round(strength * target / seen))
        else:
            result = max(
                strength + 1,
                round(strength + (ev100 - strength) * (target - seen) / (gain - seen)),
            )
    return min(upper, max(1, result))


class NoMatch(ValueError):
    """Completed comparison without a safe candidate. Distinct from an interrupted check."""


def match(inputs, initial, check):
    """Find the same *increase*, never a target skin value. Every offer is rendered."""
    (raw, revision, baseline, fill, orientation), boxes, position, target = inputs
    original = round(100 * fill["ev"])
    previous = None
    reason = "The softer brush couldn’t reproduce Studio’s change in brightness."
    for attempt in (1, 2):
        stops = _candidate(original, initial, target, previous)
        if previous:
            if previous[0] == stops:
                break
            check()
        packet = studio_face_fill._packet(baseline, fill, orientation, stops)
        pair = render(raw, revision, baseline, packet)
        if (
            not _same_base(initial["reference"], pair[0])
            or pair[0].size != pair[1].size
        ):
            raise ValueError(
                "The base rendering changed. Check the photo in Camera Raw again."
            )
        start, end = [light.read(im, boxes[position])["median"] for im in pair]
        gain = end - start
        if abs(start - initial["before"]) > 1:
            raise ValueError(
                "The face brightness changed. Check the photo in Camera Raw again."
            )
        previous = stops, gain
        if (
            gain < 2
            or abs(gain - target) > 2
            or gain >= initial["gain"]
            or end >= initial["before"] + initial["gain"]
        ):
            continue
        result = compare(pair, boxes, position, target)
        if result["newClips"] > min(0.5, initial["newClips"]):
            reason = "The softer brush still risks losing color detail."
        elif (
            result["otherShift"] > min(2, initial["otherShift"])
            or result["spill"] > 0.1
        ):
            reason = "The softer brush may affect nearby details. Check the other faces and the background."
        else:
            receipt = {
                "v": 1,
                "stops100": stops,
                "target": target,
                "before": start,
                "after": end,
                "firstBefore": initial["before"],
                "first": initial["before"] + initial["gain"],
            }
            if receipt["first"] - start - target < 3:
                break
            return result, receipt, attempt
        if gain <= target:
            break
    raise NoMatch(reason)
