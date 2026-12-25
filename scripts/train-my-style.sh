#!/usr/bin/env bash
# Fit a personal slider brain from a folder of raws and Lightroom .xmp sidecars.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [[ ! -x "$ROOT/engine/.venv/bin/python" ]]; then
  printf 'Python is not set up yet. From the repo root, run ./setup.sh and try again.\n'
  exit 1
fi

if [[ $# -lt 1 ]]; then
  cat <<'EOF'
Train a slider brain from your own Lightroom sidecars.

Usage: ./scripts/train-my-style.sh /path/to/shoots

Point it at a folder of raw files with a .xmp sidecar next to each one.
Nested shoot folders are fine. Nothing is uploaded. The shipped brain is left
alone, and the new one is written under your AOS data directory.

You need at least 8 edited raws. Each sidecar should include Exposure or Temperature.
EOF
  exit 2
fi

export AOS_DATA_DIR="${AOS_DATA_DIR:-$ROOT/data}"
export PYTHONPATH="$ROOT/engine${PYTHONPATH:+:$PYTHONPATH}"
exec "$ROOT/engine/.venv/bin/python" -m aos_engine.personal_style "$@"
