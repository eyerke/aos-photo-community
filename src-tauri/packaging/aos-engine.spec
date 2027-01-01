# -*- mode: python ; coding: utf-8 -*-
"""Freeze aos_engine into an onedir sidecar named aos-engine.

Run through scripts/freeze-engine.sh, which sets AOS_REPO_ROOT.
The output is src-tauri/resources/engine/aos-engine plus _internal/.
That directory is gitignored. Do not point this spec at private raws.
"""

import os

from PyInstaller.utils.hooks import collect_all, copy_metadata

root = os.environ.get("AOS_REPO_ROOT")
if not root:
    raise SystemExit("AOS_REPO_ROOT is not set. Run scripts/freeze-engine.sh.")

entry = os.path.join(root, "src-tauri", "packaging", "engine_entry.py")
distpath = os.path.join(root, "src-tauri", "resources")
curves = os.path.join(root, "engine", "aos_engine", "basecurves")
# Sibling of the aos_engine package. brains.py and embeddings.py resolve
# parents[1] / "models", which is _internal/models in the onedir freeze.
models = os.path.join(root, "engine", "models")
if not os.path.isdir(os.path.join(models, "brains")) or not os.path.isfile(
    os.path.join(models, "backbones", "dinov2_vits14.onnx")
):
    raise SystemExit(f"engine/models is missing the shipped slider head or DINOv2 ({models})")

datas = [
    (os.path.join(root, "scripts", "shortcut-status.sh"), "aos_engine"),
    (curves, os.path.join("aos_engine", "basecurves")),
    (models, "models"),
]
# Carry package metadata and license files with the layered PSD writer.
datas += copy_metadata("psd-tools") + copy_metadata("attrs")
binaries = []
hidden = [
    "scripts.portrait_session",
    "scripts.portrait_studio",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.http.httptools_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "httptools",
    "h11",
    "anyio",
    "sniffio",
    "uvloop",
    "websockets",
    "rawpy",
    "onnxruntime",
    "onnx",
    "lightgbm",
    "pyarrow",
    "PIL",
    "numpy",
    "scipy",
    "cv2",
]

for package in (
    "aos_engine",
    "aos_photo",
    "uvicorn",
    "fastapi",
    "starlette",
    "lightgbm",
    "onnxruntime",
    "rawpy",
    "pyarrow",
    "PIL",
    "numpy",
    "onnx",
    "scipy",
    "cv2",
):
    collected_datas, collected_binaries, collected_hidden = collect_all(package)
    datas += collected_datas
    binaries += collected_binaries
    hidden += collected_hidden

a = Analysis(
    [entry],
    pathex=[os.path.join(root, "engine")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="aos-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="engine",
    distpath=distpath,
)
