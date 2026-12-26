#!/bin/bash
# Run independently of the packaged app so OS reader changes surface quickly.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHONPATH=engine python3 - <<'PY' | xcrun swift scripts/probe-imageio.swift
from aos_engine.xmp import _blank, _serialize, fill_iptc
import sys

data, fields, _ = fill_iptc(_serialize(_blank()), {"city": "Lyon"})
assert fields == 1
sys.stdout.buffer.write(data.encode("utf-8"))
PY
