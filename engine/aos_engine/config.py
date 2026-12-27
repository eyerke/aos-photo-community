"""Paths, versions, and the open decisions that are configurable."""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

# Preserve the original library location across the Studio—Y Photo rename.
APP_NAME = "AOS Photo"
# Shipped Mac app. The engine and slider brain keep the 1.227.0 lineage.
APP_VERSION = "1.5.1"
ENGINE_VERSION = "1.227.0"
# Synthetic fallback identity. GET /health reports the loaded brain, not this string.
MODEL_VERSION = "lgbm-fixture-1.0.0"
# Process version pinned on the EY preset (§6.2, §10.3).
PROCESS_VERSION = "15.4"

# PAIRING TARGET
# Informational only. Training is not gated on it. Every edit row is used
# for the slider regressors, whether or not the original pixels are online.
# Override with AOS_PAIRING_TARGET (a ratio, e.g. 0.72).
DEFAULT_PAIRING_TARGET = 0.72


def pairing_target() -> float:
    raw = os.environ.get("AOS_PAIRING_TARGET", str(DEFAULT_PAIRING_TARGET))
    try:
        value = float(raw)
    except ValueError:
        value = DEFAULT_PAIRING_TARGET
    return min(1.0, max(0.0, value))


def repo_root() -> Path:
    # engine/aos_engine/config.py -> repo root
    return Path(__file__).resolve().parents[2]


def fixture_shoot_dir() -> Path:
    env = os.environ.get("AOS_FIXTURE_DIR")
    if env:
        return Path(env)
    return repo_root() / "tests" / "fixtures" / "raws" / "sample-shoot"


def data_dir() -> Path:
    env = os.environ.get("AOS_DATA_DIR")
    if env:
        path = Path(env)
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        path = Path.home() / ".local" / "share" / "aos-photo"
    path.mkdir(parents=True, exist_ok=True)
    for child in ("previews", "renders", "features", "presets", "backups/xmp", "datasets", "logs", "sidecars", "exports", "linear"):
        (path / child).mkdir(parents=True, exist_ok=True)
    return path


def engine_token() -> str:
    """Bearer token for the localhost API (§12.3 / §12.4).

    AOS_ENGINE_TOKEN wins. Otherwise a token file is created in the data dir
    on first launch. The dev script sets a local-only token so the Vite proxy
    can attach it. Do not expose this port off the machine.
    """
    env = os.environ.get("AOS_ENGINE_TOKEN")
    if env:
        return env
    path = data_dir() / "engine.token"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(32)
    path.write_text(token, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return token


def engine_port() -> int:
    return int(os.environ.get("AOS_ENGINE_PORT", "18921"))
