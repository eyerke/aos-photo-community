#!/usr/bin/env bash
# Start the engine and the browser UI. Local only.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export AOS_ENGINE_TOKEN="${AOS_ENGINE_TOKEN:-aos-dev-token}"
export AOS_ENGINE_PORT="${AOS_ENGINE_PORT:-18921}"
export AOS_DATA_DIR="${AOS_DATA_DIR:-$ROOT/data}"
export AOS_ENGINE_ORIGIN="http://127.0.0.1:${AOS_ENGINE_PORT}"
mkdir -p "$AOS_DATA_DIR"
cd "$ROOT/engine"
PYTHONPATH="$ROOT/engine" "$ROOT/engine/.venv/bin/python" -m aos_engine &
ENGINE_PID=$!
trap 'kill $ENGINE_PID' EXIT
cd "$ROOT/ui"
exec npm run dev
