"""Build an independent, opt-in profile with two explicitly transferred lens pairs."""

import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from . import camera_finish, portrait_lens, portrait_versions, response
from .portrait_benchmark import digest

NAME = "Portrait 205"
# Both bodies are Sony full-frame. Radius is normalized by the sensor diagonal.
# This is a transfer of a lens measurement, not a claim of a new paired fit.
PAIRS = (
    ("ILCE-7M3", "FE 85mm F1.8", "ILCE-7RM2"),
    ("ILCE-7RM2", "FE 35mm F1.4 ZA", "ILCE-7M3"),
)


def extend(source, parent_digest):
    if source["name"] != "Portrait 204" or source["calibration"]["version"] != 2:
        raise ValueError("Expected the frozen 204 profile")
    profile = deepcopy(source)
    model = profile["calibration"]
    info = model["response"]
    transfers = []
    for camera, lens, donor in PAIRS:
        body = model["optics"][camera]
        coefficients = model["radial"][donor][lens]
        if (
            camera not in info["cameras"]
            or lens not in info["lenses"]
            or lens in info["supported"][camera]
            or lens in body["lenses"]
            or lens in model["radial"][camera]
            or lens not in info["supported"][donor]
            or lens not in model["optics"][donor]["lenses"]
            or not portrait_lens.valid(coefficients)
        ):
            raise ValueError("Missing independent body or lens evidence")
        # Keep existing weights intact. The old per-body validation matrix gets
        # no invented interaction. The v2 renderer combines the already fitted
        # target body and lens terms in response.freeze.
        body["lenses"].append(lens)
        body["weights"].append([[0.0, 0.0, 0.0] for _ in range(camera_finish.SIZE)])
        info["supported"][camera].append(lens)
        model["radial"][camera][lens] = list(coefficients)
        test = {"camera": camera, "lens": lens, "iso": 400, "as_shot_temp": 5300}
        settings = {
            "Temperature": 5300,
            "Tint": 6,
            "Exposure2012": 0.5,
            "Contrast2012": 25,
        }
        for transform in (
            camera_finish.freeze(model["optics"], test, settings),
            response.freeze(info, test, settings),
        ):
            if not camera_finish.valid(transform):
                raise ValueError("Invalid transferred transform")
        transfers.append(
            {
                "camera": camera,
                "lens": lens,
                "radial_source": donor,
                "evidence": "transferred",
                "paired_fit": False,
            }
        )
    profile.update(
        name=NAME,
        coverage={
            "parent": source["name"],
            "sha256": parent_digest,
            "method": "additive-response-full-frame-v1",
            "transfers": transfers,
        },
    )
    return profile


def build(archive, destination):
    archive, destination = Path(archive).resolve(), Path(destination).resolve()
    if destination.is_relative_to(archive) or destination.exists():
        raise ValueError("Choose a fresh archive alongside the original")
    parent = portrait_versions.verify(archive)["Portrait 204"]
    profile = extend(json.loads(parent.read_bytes()), digest(parent))
    with TemporaryDirectory() as temp:
        child = Path(temp) / "profile.json"
        child.write_text(json.dumps(profile, allow_nan=False, separators=(",", ":")))
        portrait_versions.freeze(destination, archive / "Originals", [child])
    portrait_versions.select(destination, NAME)
    return portrait_versions.verify(destination)[NAME]
