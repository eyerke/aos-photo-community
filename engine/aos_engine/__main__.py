"""python -m aos_engine  —  bind the sidecar to localhost only."""

from __future__ import annotations

import os

import uvicorn

from aos_engine.config import engine_port, engine_token
from aos_photo.server import create_app


def main() -> None:
    token = engine_token()
    port = engine_port()
    # The token is local configuration, not a log line, unless the operator asks.
    if os.environ.get("AOS_PRINT_TOKEN") == "1":
        print(f"AOS engine token: {token}")
    print(f"AOS Photo engine on http://127.0.0.1:{port}")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
