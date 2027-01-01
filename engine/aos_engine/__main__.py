"""python -m aos_engine  —  bind the sidecar to localhost only."""

from __future__ import annotations

import os
import signal
import threading

import uvicorn

from aos_engine.config import engine_port, engine_token
from aos_photo.server import create_app


def _watch_host() -> None:
    """Only a desktop-owned engine receives a dedicated stdin pipe."""
    try:
        while os.read(0, 1024):
            pass
    except OSError:
        # A broken pipe is also the end of the host's lifetime.
        pass
    # Use the same graceful shutdown as a normal desktop quit.
    os.kill(os.getpid(), signal.SIGTERM)


def main() -> None:
    if os.environ.pop("AOS_HOST_PIPE", None) == "1":
        threading.Thread(target=_watch_host, name="desktop-lifetime", daemon=True).start()
    token = engine_token()
    port = engine_port()
    # The token is local configuration, not a log line, unless the operator asks.
    if os.environ.get("AOS_PRINT_TOKEN") == "1":
        print(f"AOS engine token: {token}")
    print(f"Studio—Y Photo engine on http://127.0.0.1:{port}")
    app = create_app()
    from .adobe_develop import ReviewAhead
    ahead = ReviewAhead(app.state.engine)
    app.state.engine.review_ahead = ahead
    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
    finally:
        ahead.close()


if __name__ == "__main__":
    main()
