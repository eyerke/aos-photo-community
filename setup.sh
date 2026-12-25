#!/usr/bin/env bash
# One-time local setup for AOS Photo. Safe to re-run.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
export AOS_DATA_DIR="${AOS_DATA_DIR:-$ROOT/data}"
export AOS_FIXTURE_DIR="${AOS_FIXTURE_DIR:-$ROOT/tests/fixtures/raws/sample-shoot}"
mkdir -p "$AOS_DATA_DIR"

say() { printf '%s\n' "$*"; }

python_ok() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
}

pick_python() {
  local cmd
  for cmd in python3.12 python3.13 python3.11 python3; do
    if command -v "$cmd" >/dev/null 2>&1 && python_ok "$cmd"; then
      command -v "$cmd"
      return 0
    fi
  done
  return 1
}

if [[ "$(uname -s)" == "Darwin" ]]; then
  if ! sw_vers >/dev/null 2>&1; then
    say "Could not read the macOS version."
    exit 1
  fi
  MAC_VER="$(sw_vers -productVersion)"
  MAC_MAJOR="${MAC_VER%%.*}"
  if [[ "$MAC_MAJOR" -lt 13 ]]; then
    say "macOS 13 or newer is required. This Mac is ${MAC_VER}."
    exit 1
  fi
  say "macOS ${MAC_VER} — ok."
else
  say "Linux — ok. The native Mac app is built on a Mac. This machine can run the local engine and browser UI."
fi

if ! PY="$(pick_python)"; then
  say "Python 3.11 or newer is required and was not found."
  say "Install Python 3.12, then run ./setup.sh again."
  exit 1
fi
say "Python $("$PY" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])') ($PY) — ok."

if ! command -v node >/dev/null 2>&1; then
  say "Node 20 or newer is required for the dev UI and was not found."
  exit 1
fi
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
if [[ "$NODE_MAJOR" -lt 20 ]]; then
  say "Node 20 or newer is required for the dev UI. Found $(node -v)."
  exit 1
fi
say "Node $(node -v) — ok."

if command -v exiftool >/dev/null 2>&1; then
  say "ExifTool — ok."
else
  say "ExifTool is not installed. Previews fall back to LibRaw. On a Mac: brew install exiftool"
fi

say "Creating the Python environment in engine/.venv …"
if [[ ! -x "$ROOT/engine/.venv/bin/python" ]]; then
  "$PY" -m venv "$ROOT/engine/.venv"
fi
# shellcheck disable=SC1091
source "$ROOT/engine/.venv/bin/activate"
python -m pip install --upgrade pip
cd "$ROOT/engine"
if [[ -f requirements.txt ]]; then
  python -m pip install -r requirements.txt
fi
if [[ "$(uname -s)" == "Darwin" ]]; then
  if ! python -m pip install -e ".[dev,mac]"; then
    say "The Mac render extra did not install. Continuing with the default engine."
    python -m pip install -e ".[dev]"
  fi
else
  python -m pip install -e ".[dev]"
fi
cd "$ROOT"

say "Installing npm packages …"
npm install --prefix "$ROOT"
npm install --prefix "$ROOT/ui"

say "Checking the photo library …"
export PYTHONPATH="$ROOT/engine${PYTHONPATH:+:$PYTHONPATH}"
python -m aos_engine.demo_seed

say ""
say "Ready! Run ./start.sh to open AOS Photo"
say "  or:  make run"
say "  Library: $AOS_DATA_DIR"
say "  Sample:  $AOS_FIXTURE_DIR"
