#!/usr/bin/env bash
# Start the engine and the browser UI, then open AOS Photo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
export AOS_ENGINE_TOKEN="${AOS_ENGINE_TOKEN:-aos-dev-token}"
export AOS_ENGINE_PORT="${AOS_ENGINE_PORT:-18921}"
export AOS_UI_PORT="${AOS_UI_PORT:-43123}"
export AOS_DATA_DIR="${AOS_DATA_DIR:-$ROOT/data}"
export AOS_FIXTURE_DIR="${AOS_FIXTURE_DIR:-$ROOT/tests/fixtures/raws/sample-shoot}"
export AOS_ENGINE_ORIGIN="http://127.0.0.1:${AOS_ENGINE_PORT}"
URL="http://127.0.0.1:${AOS_UI_PORT}"
HEALTH="http://127.0.0.1:${AOS_ENGINE_PORT}/health"
mkdir -p "$AOS_DATA_DIR/logs"

ENGINE_PID=""
UI_PID=""
OWNED=0

http_ok() {
  curl -sf -o /dev/null --max-time 2 "$1"
}

port_open() {
  (echo >/dev/tcp/127.0.0.1/"$1") >/dev/null 2>&1
}

open_browser() {
  if [[ "$(uname -s)" == "Darwin" ]] && command -v open >/dev/null 2>&1; then
    open "$URL" || true
  elif [[ -n "${DISPLAY:-${WAYLAND_DISPLAY:-}}" ]] && command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  else
    printf 'Open %s\n' "$URL"
  fi
}

stop_pid() {
  local pid="$1"
  [[ -n "$pid" ]] || return 0
  # npm and the engine both leave children. Signal the whole group when we can.
  kill -TERM -"$pid" 2>/dev/null || true
  pkill -TERM -P "$pid" 2>/dev/null || true
  kill -TERM "$pid" 2>/dev/null || true
}

cleanup() {
  local status=$?
  trap - INT TERM
  if [[ "$OWNED" == 1 ]]; then
    printf '\nStopping AOS Photo…\n'
    stop_pid "$UI_PID"
    stop_pid "$ENGINE_PID"
    wait "$UI_PID" "$ENGINE_PID" 2>/dev/null || true
  fi
  exit "$status"
}

if http_ok "$HEALTH" && http_ok "$URL"; then
  printf 'AOS Photo is already running at %s\n' "$URL"
  open_browser
  exit 0
fi

if [[ ! -x "$ROOT/engine/.venv/bin/python" ]]; then
  printf 'Run ./setup.sh first.\n'
  exit 1
fi
if [[ ! -d "$ROOT/ui/node_modules" ]]; then
  printf 'UI packages are missing. Run ./setup.sh first.\n'
  exit 1
fi

if ! http_ok "$HEALTH" && port_open "$AOS_ENGINE_PORT"; then
  printf 'Port %s is in use, but the engine health check failed.\n' "$AOS_ENGINE_PORT"
  printf 'Stop the other process, or set AOS_ENGINE_PORT to a free port.\n'
  exit 1
fi
if ! http_ok "$URL" && port_open "$AOS_UI_PORT"; then
  printf 'Port %s is in use, but the UI did not answer.\n' "$AOS_UI_PORT"
  printf 'Stop the other process, or set AOS_UI_PORT to a free port.\n'
  exit 1
fi

trap cleanup INT TERM
OWNED=1

if ! http_ok "$HEALTH"; then
  printf 'Starting the engine on %s …\n' "$HEALTH"
  cd "$ROOT/engine"
  if command -v setsid >/dev/null 2>&1; then
    setsid "$ROOT/engine/.venv/bin/python" -m aos_engine >>"$AOS_DATA_DIR/logs/engine.log" 2>&1 &
  else
    "$ROOT/engine/.venv/bin/python" -m aos_engine >>"$AOS_DATA_DIR/logs/engine.log" 2>&1 &
  fi
  ENGINE_PID=$!
  cd "$ROOT"
fi

if ! http_ok "$URL"; then
  printf 'Starting the UI on %s …\n' "$URL"
  cd "$ROOT/ui"
  if command -v setsid >/dev/null 2>&1; then
    setsid npm run dev >>"$AOS_DATA_DIR/logs/ui.log" 2>&1 &
  else
    npm run dev >>"$AOS_DATA_DIR/logs/ui.log" 2>&1 &
  fi
  UI_PID=$!
  cd "$ROOT"
fi

wait_http() {
  local url="$1"
  local label="$2"
  local i
  for i in $(seq 1 60); do
    if http_ok "$url"; then
      return 0
    fi
    sleep 0.5
  done
  printf '%s did not come up. See %s/logs.\n' "$label" "$AOS_DATA_DIR"
  return 1
}

if ! http_ok "$HEALTH"; then
  wait_http "$HEALTH" "The engine" || { cleanup; exit 1; }
fi
if ! http_ok "$URL"; then
  wait_http "$URL" "The UI" || { cleanup; exit 1; }
fi

printf 'AOS Photo is running at %s\n' "$URL"
printf 'Press Ctrl+C to stop.\n'
open_browser

while true; do
  if [[ -n "$ENGINE_PID" ]] && ! kill -0 "$ENGINE_PID" 2>/dev/null; then
    printf 'The engine stopped. See %s/logs/engine.log\n' "$AOS_DATA_DIR"
    cleanup
    exit 1
  fi
  if [[ -n "$UI_PID" ]] && ! kill -0 "$UI_PID" 2>/dev/null; then
    printf 'The UI stopped. See %s/logs/ui.log\n' "$AOS_DATA_DIR"
    cleanup
    exit 1
  fi
  # Adopted an already-healthy half and started nothing we can wait on.
  if [[ -z "$ENGINE_PID" && -z "$UI_PID" ]]; then
    exit 0
  fi
  sleep 1
done
