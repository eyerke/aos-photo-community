#!/usr/bin/env bash
# Freeze the engine into src-tauri/resources/engine/aos-engine (onedir).
# The binary matches the machine that runs this script. Apple Silicon builds
# are aarch64. A Linux binary is only for the packaging check and is gitignored.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$ROOT/src-tauri/.packaging-venv"
OUT="$ROOT/src-tauri/resources/engine/aos-engine"

if ! command -v python3.12 >/dev/null 2>&1; then
  echo "python3.12 is required to freeze the engine." >&2
  exit 1
fi

if [[ ! -x "$VENV/bin/python" ]]; then
  python3.12 -m venv "$VENV"
fi

"$VENV/bin/python" -m pip install -U pip

STAGE="$(mktemp -d)"
cleanup() {
  rm -rf "$STAGE"
}
trap cleanup EXIT

mkdir -p "$STAGE/engine"
tar -C "$ROOT/engine" \
  --exclude .venv \
  --exclude build \
  --exclude __pycache__ \
  --exclude '*.egg-info' \
  -cf - . | tar -C "$STAGE/engine" -xf -

engine_package="$STAGE/engine"
if [[ "$(uname -s)" == Darwin ]]; then
  engine_package="${engine_package}[mac]"
fi
"$VENV/bin/python" -m pip install "$engine_package" pyinstaller

rm -rf "$ROOT/src-tauri/resources/engine" "$ROOT/src-tauri/.pyinstaller"
mkdir -p "$ROOT/src-tauri/resources"
export AOS_REPO_ROOT="$ROOT"
"$VENV/bin/python" -m PyInstaller --noconfirm --clean \
  --workpath "$ROOT/src-tauri/.pyinstaller" \
  --distpath "$ROOT/src-tauri/resources" \
  "$ROOT/src-tauri/packaging/aos-engine.spec"

if [[ ! -x "$OUT" ]]; then
  echo "PyInstaller did not write $OUT" >&2
  exit 1
fi
chmod +x "$OUT"

internal="$ROOT/src-tauri/resources/engine/_internal"
brain="$internal/models/brains/manifest.json"
dino="$internal/models/backbones/dinov2_vits14.onnx"
yunet="$internal/models/backbones/face_detection_yunet_2023mar.onnx"
curves="$internal/aos_engine/basecurves"
if [[ ! -f "$brain" || ! -f "$dino" || ! -f "$yunet" || ! -d "$curves" ]]; then
  echo "Freeze is missing the shipped brain, DINOv2, YuNet, or base curves." >&2
  exit 1
fi
python3 - "$brain" <<'PY'
import json
import sys
manifest = json.load(open(sys.argv[1], encoding="utf-8"))
if manifest.get("version") != "lgbm-personal-catalog-1.227.0":
    raise SystemExit(f"frozen brain is {manifest.get('version')}, expected lgbm-personal-catalog-1.227.0")
PY

if find "$ROOT/src-tauri/resources/engine" -type f \( \
  -iname '*.arw' -o -iname '*.nef' -o -iname '*.cr2' -o -iname '*.cr3' \
  -o -iname '*.dng' -o -iname '*.raf' -o -iname '*.lrcat' -o -iname '*.xmp' \
  \) | grep -q .; then
  echo "Refusing to keep a freeze that contains photo files." >&2
  exit 1
fi

if [[ "$(uname -s)" == Darwin ]]; then
  xcrun clang -O2 -dynamiclib -fobjc-arc -mmacosx-version-min=14.0 \
    -framework Vision -framework CoreGraphics -framework Foundation -framework CoreVideo \
    -install_name @rpath/libAOSFaces.dylib "$ROOT/src-tauri/packaging/FaceLandmarks.m" \
    -o "$internal/libAOSFaces.dylib"
  xcrun clang -O2 -dynamiclib -fobjc-arc -mmacosx-version-min=14.0 \
    -framework Vision -framework Foundation -install_name @rpath/libStudioScene.dylib \
    "$ROOT/src-tauri/packaging/StoryVision.m" -o "$internal/libStudioScene.dylib"
  "$VENV/bin/python" "$ROOT/scripts/stage-mac-runtime.py"
  "$OUT" --check-portrait-runtime
fi

echo "Froze $(file "$OUT")"
