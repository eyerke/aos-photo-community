"""One local canvas, one reviewed composition. Never write into the source shoot."""

import base64
import io
import json
import math
import secrets
import threading
import time
from hashlib import sha256
from pathlib import Path
from typing import Literal

from aos_engine import studio_story
from aos_engine.exporting import publish_unique
from aos_engine.pipeline import _atomic_image_path, linear_to_uint8, srgb_icc
from aos_engine.training_edits import local_file
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import color_grading
from .export_presets import _check_space, _render_developed


class Layout(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    photos: list[str] = Field(min_length=1, max_length=16)
    width: int = Field(ge=64, le=12000)
    height: int = Field(ge=64, le=12000)
    columns: int = Field(ge=1, le=8)
    border: int = Field(ge=0, le=2000)
    gap: int = Field(ge=0, le=1000)
    background: str = Field(pattern="^#[0-9a-fA-F]{6}$")
    style: Literal["grid", "masonry"]
    fit: Literal["fit", "fill"]
    format: Literal["jpg", "png", "psd"]

    @model_validator(mode="after")
    def check_canvas(self):
        # Reject impossible proposals before queuing a review or decoding photos.
        # Masonry can require more rows once we know the actual aspect ratios.
        if self.width * self.height > 50_000_000:
            raise ValueError("Choose a canvas up to 50 MP.")
        if len(set(self.photos)) != len(self.photos):
            raise ValueError("Choose each photo once.")
        cols = min(len(self.photos), self.columns)
        rows = math.ceil(len(self.photos) / cols)
        for side, count in ((self.width, cols), (self.height, rows)):
            if side - 2 * self.border - (count - 1) * self.gap < 8 * count:
                raise ValueError("Reduce the border or gap to fit all the photos.")
        return self


def split(length, weights, gap):
    space = length - (len(weights) - 1) * gap
    if space <= 0:
        raise ValueError("Reduce the gap or border.")
    total = sum(weights)
    start = 0
    cumulative = 0
    for i, weight in enumerate(weights):
        cumulative += weight
        end = round(space * cumulative / total)
        if end - start < 8:
            raise ValueError("Allow more space for each photo.")
        yield start + i * gap, end - start
        start = end


def positions(spec, sizes):
    n = len(sizes)
    cols = min(n, spec.columns)
    b, g = spec.border, spec.gap
    w, h = spec.width - 2 * b, spec.height - 2 * b
    if spec.style == "grid":
        rows = math.ceil(n / cols)
        for j, (y, dy) in enumerate(split(h, [1] * rows, g)):
            for i, (x, dx) in enumerate(split(w, [1] * min(cols, n - j * cols), g)):
                yield j * cols + i, b + x, b + y, dx, dy
    else:
        heights = [height / width for width, height in sizes]
        stacks = [[] for _ in range(cols)]
        totals = [0.0] * cols
        for i, value in enumerate(heights):
            col = totals.index(min(totals))
            stacks[col].append(i)
            totals[col] += value
        widths = [
            (h - (len(stack) - 1) * g) / total for stack, total in zip(stacks, totals)
        ]
        if min(widths) <= 0:
            raise ValueError("Reduce the gap or border.")
        for stack, (x, dx) in zip(stacks, split(w, widths, g)):
            for i, (y, dy) in zip(stack, split(h, [heights[k] for k in stack], g)):
                yield i, b + x, b + y, dx, dy


def compose(spec, sizes, read, preview=False):
    tiles = list(positions(spec, sizes))
    scale = min(1, 1250 / max(spec.width, spec.height)) if preview else 1
    size = round(scale * spec.width), round(scale * spec.height)
    image = Image.new("RGB", size, spec.background)
    layers = []
    if not preview and spec.format == "psd":
        layers.append(("Paper", image.copy(), 0, 0))
    for i, x, y, w, h in tiles:
        a, b = round(scale * x), round(scale * y)
        dx, dy = max(1, round(scale * (x + w)) - a), max(1, round(scale * (y + h)) - b)
        photo = read(i)
        if spec.fit == "fit":
            factor = min(dx / photo.width, dy / photo.height)
            fit = tuple(max(1, round(v * factor)) for v in photo.size)
            tile = photo.resize(fit, Image.Resampling.LANCZOS)
            a += (dx - tile.width) // 2
            b += (dy - tile.height) // 2
        else:
            tile = ImageOps.fit(photo, (dx, dy), method=Image.Resampling.LANCZOS)
        image.paste(tile, (a, b))
        if layers:
            layers.append((f"Photo {i + 1}", tile, a, b))
        del photo
    return image, layers


def inputs(e, sid, spec):
    paths = []
    sizes = []
    stamp = []
    for fid in spec.photos:
        frame = e.get_frame(fid)
        if not frame or frame["shoot_id"] != sid:
            raise ValueError("Choose photos from this shoot.")
        proof = studio_story.paths(e, frame)
        pred = e.prediction(fid)
        edited = bool(pred)
        if frame.get("blink_patch") and not edited:
            raise ValueError("Edit the repaired photo before placing it.")
        raw = Path(frame["path"])
        if edited and (frame.get("preview_only") or not local_file(raw)):
            raise ValueError("Reconnect all edited originals to use this layout.")
        with Image.open(proof) as im:
            sizes.append(im.size)

        def version(path):
            st = path.stat()
            return [str(path), st.st_size, st.st_mtime_ns, st.st_ino]

        stamp.append(
            [
                fid,
                version(proof),
                version(raw) if edited else None,
                pred,
                frame.get("blink_patch"),
                color_grading.load_sidecar(e.root, sid, fid) if edited else None,
            ]
        )
        paths.append((frame, proof, edited))
    return (
        paths,
        sizes,
        sha256(json.dumps(stamp, sort_keys=True, default=str).encode()).digest(),
    )


class Layouts:
    def __init__(self, engine):
        self.engine = engine
        self.pending = {}
        self.lock = threading.Lock()

    def request(self, sid, body):
        if not self.lock.acquire(timeout=1):
            raise ValueError("Another layout is rendering. Try again.")
        try:
            return self._render(sid, body)
        finally:
            self.lock.release()

    def _render(self, sid, body):
        e = self.engine
        now = time.monotonic()
        self.pending = {k: v for k, v in list(self.pending.items())[-15:] if v[1] > now}
        preview = body["action"] == "preview"
        if preview:
            try:
                spec = Layout.model_validate(body["layout"])
            except ValueError:
                raise ValueError(
                    "Check the photo count, canvas size and layout settings."
                ) from None
        else:
            if body["action"] != "save" or body.get("confirm") is not True:
                raise ValueError("Preview your layout before saving.")
            ticket = self.pending.pop(body["token"], None)
            if not ticket or sid != ticket[0]:
                raise ValueError("Preview this layout again.")
            spec = ticket[2]
        items, sizes, revision = inputs(e, sid, spec)
        if not preview:
            if revision != ticket[3]:
                raise ValueError("A photo changed. Preview the layout again.")
            _check_space(e.root, spec.width * spec.height * 18)

        def read(i):
            frame, path, edited = items[i]
            if preview or not edited:
                with Image.open(path) as im:
                    return im.convert("RGB")
            rgb = _render_developed(e, frame)
            if rgb is None:
                raise ValueError("Check that all originals are available.")
            return Image.fromarray(linear_to_uint8(rgb))

        image, layers = compose(spec, sizes, read, preview)
        if preview:
            token = secrets.token_hex(18)
            buf = io.BytesIO()
            image.save(buf, format="JPEG", quality=94, subsampling=0)
            self.pending[token] = (sid, now + 600, spec, revision)
            return {
                "token": token,
                "image": base64.b64encode(buf.getvalue()).decode(),
                "proxies": sum(not edited for _, _, edited in items),
            }
        directory = e.root / "exports" / "Finished"
        if directory.is_symlink() or directory.parent.is_symlink():
            raise ValueError("Check your output directory.")
        dest = directory / f"Studio-{spec.width}x{spec.height}.{spec.format}"
        tmp = _atomic_image_path(dest)
        try:
            if spec.format == "psd":
                from .layers import write_layers

                write_layers(tmp, image, layers)
            else:
                image.save(
                    tmp,
                    format="JPEG" if spec.format == "jpg" else "PNG",
                    quality=96,
                    subsampling=0,
                    icc_profile=srgb_icc(),
                )
            if inputs(e, sid, spec)[2] != revision:
                raise ValueError("A photo changed while saving. Preview again.")
            saved = publish_unique(tmp, dest)
            return {"filename": saved.name, "folder": str(directory)}
        finally:
            tmp.unlink(missing_ok=True)
