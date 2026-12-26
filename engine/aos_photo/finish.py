"""Local finishing tools for a separately published, metadata-free sRGB copy."""
import base64
import ctypes
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import threading

import cv2
import numpy as np
from fastapi import Depends, HTTPException
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Annotated, Literal

from aos_engine.exporting import publish_unique
from aos_engine.pipeline import _atomic_image_path, linear_to_uint8, srgb_icc
from aos_photo.export_presets import _check_space, _render_developed

_busy = threading.Lock()
Coord = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Stroke(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["erase","restore","hide"] = "erase"
    radius: float = Field(ge=.002, le=.1)
    points: list[tuple[Coord, Coord]] = Field(min_length=1, max_length=2048)


class Recipe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strokes: list[Stroke] = Field(default_factory=list, max_length=64)
    cutout: bool = False
    double: bool = False
    revision: str | None = Field(default=None, max_length=64)
    save: bool = False

    @model_validator(mode="after")
    def check(self):
        if sum(len(s.points) for s in self.strokes) > 16384:
            raise ValueError("Too many brush points")
        if not self.cutout and any(s.mode != "erase" for s in self.strokes):
            raise ValueError("Edge corrections require background removal")
        if self.save and not (self.strokes or self.cutout or self.double):
            raise ValueError("Select an adjustment first")
        return self


def _vision():
    if sys.platform != "darwin":
        return None
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2] /
                        "src-tauri/resources/engine/_internal"))
    try:
        fn = ctypes.CDLL(str(root / "libAOSFaces.dylib")).aos_foreground
    except (AttributeError, OSError):
        return None
    fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    fn.restype = ctypes.c_int
    return fn


def foreground(rgb):
    fn = _vision()
    if not fn:
        raise HTTPException(503, "Background removal needs the macOS Vision bridge.")
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    h, w = rgb.shape[:2]
    alpha = np.empty((h,w), np.uint8)
    if fn(rgb.ctypes.data, w, h, alpha.ctypes.data) <= 0 or alpha.max() < 128 or alpha.min() > 127:
        raise HTTPException(422, "No clear foreground found. Try a photo with a distinct subject.")
    return alpha


def _paint(mask, stroke, value, *, smooth=False):
    h,w = mask.shape
    radius = max(1, round(stroke.radius*min(w,h)))
    points = np.rint(np.array(stroke.points)*[w-1,h-1]).astype(np.int32)
    line = cv2.LINE_AA if smooth else cv2.LINE_8
    cv2.polylines(mask,[points],False,value,2*radius,lineType=line)
    for point in (points[0],points[-1]):
        cv2.circle(mask,tuple(point),radius,value,-1,lineType=line)


def erase(rgb, strokes):
    h,w = rgb.shape[:2]
    mask = np.zeros((h,w), np.uint8)
    for stroke in strokes:
        _paint(mask,stroke,255)
    if cv2.countNonZero(mask) > .12*w*h:
        raise HTTPException(422, "Brush a smaller area. Erase works best on small distractions.")
    # Solve locally to bound the working set and keep all unpainted pixels exact.
    x,y,bw,bh = cv2.boundingRect(mask)
    area = np.s_[max(0,y-32):y+bh+32, max(0,x-32):x+bw+32]
    result = rgb.copy()
    result[area] = cv2.inpaint(rgb[area],mask[area],3,cv2.INPAINT_TELEA)
    return result


def finish(rgb, recipe):
    if recipe.double and rgb.shape[0]*rgb.shape[1] > 26_000_000:
        raise HTTPException(422, "2× supports edits up to 26 megapixels. Crop first or use the current size.")
    cleanup = [s for s in recipe.strokes if s.mode == "erase"]
    if cleanup:
        rgb = erase(rgb,cleanup)
    image = Image.fromarray(rgb)
    if recipe.cutout:
        alpha = foreground(rgb)
        for stroke in recipe.strokes:
            if stroke.mode != "erase":
                _paint(alpha,stroke,255 if stroke.mode == "restore" else 0,smooth=True)
        image.putalpha(Image.fromarray(alpha))
    if recipe.double:
        # Pillow resamples RGBA with premultiplied alpha. Avoid dark halos.
        image = image.resize((image.width*2,image.height*2), Image.Resampling.LANCZOS)
    if recipe.cutout:
        # Strip hidden background pixels in the delivered PNG too. Keep
        # fractional edge colors straight for compositing on other surfaces.
        clear = image.getchannel("A").point([255]+[0]*255)
        image.paste((0,0,0,0),mask=clear)
    return image


def register_finish(app, guard):
    @app.post("/frames/{frame_id}/finish")
    def render(frame_id:str, recipe:Recipe, engine=Depends(guard)):
        if not _busy.acquire(blocking=False):
            raise HTTPException(409,"Another copy is rendering. Try again shortly.")
        try:
            frame = engine.get_frame(frame_id)
            if not frame:
                raise HTTPException(404,"Photo unavailable.")
            developed = _render_developed(engine,frame)
            if developed is None:
                raise HTTPException(422,"Edit this photo and reconnect its original first.")
            rgb = np.ascontiguousarray(linear_to_uint8(developed))
            del developed
            digest = hashlib.sha256(str(rgb.shape).encode())
            digest.update(rgb)
            rev = digest.hexdigest()
            if (recipe.save or recipe.strokes or recipe.double or recipe.cutout) and recipe.revision != rev:
                raise HTTPException(409,"The photo changed. Reopen the tools to refresh your preview.")
            image = finish(rgb,recipe)
            result = dict(width=image.width,height=image.height,revision=rev,vision=_vision() is not None)
            if not recipe.save:
                image.thumbnail((1440,1440),Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                image.save(buf,format="PNG",compress_level=2)
                return dict(result,preview=base64.b64encode(buf.getvalue()).decode("ascii"))
            folder = engine.root/"exports"/"Finished"
            if folder.is_symlink() or folder.parent.is_symlink():
                raise HTTPException(409,"The output folder is a link. Check your library.")
            _check_space(engine.root, image.width*image.height*5)
            stem = Path(frame["filename"]).stem[:48]
            dest = folder / (stem + ("-cutout" if recipe.cutout else "-finished") + ".png")
            tmp = _atomic_image_path(dest)
            try:
                image.save(tmp,format="PNG",icc_profile=srgb_icc(),compress_level=3)
                saved = publish_unique(tmp,dest)
            finally:
                tmp.unlink(missing_ok=True)
            return dict(result,filename=saved.name,folder=str(folder))
        except (OSError,ValueError,RuntimeError,cv2.error):
            raise HTTPException(422,"Couldn’t render this copy. Check the original, repairs and available disk space.") from None
        finally:
            _busy.release()

    @app.post("/finish/reveal")
    def reveal(engine=Depends(guard)):
        folder = engine.root/"exports"/"Finished"
        if sys.platform != "darwin" or not folder.is_dir() or folder.is_symlink() or folder.parent.is_symlink():
            raise HTTPException(404,"Finished folder unavailable.")
        try:
            subprocess.run(["/usr/bin/open",str(folder)],check=True,timeout=5)
        except (OSError,subprocess.SubprocessError):
            raise HTTPException(502,"Finder could not open the folder.") from None
        return {"opened":True}
