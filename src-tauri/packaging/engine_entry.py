"""PyInstaller entry for the AOS Photo engine sidecar.

The desktop shell spawns this frozen binary. Binding stays in
``aos_engine.__main__`` (127.0.0.1 only). The token is AOS_ENGINE_TOKEN.
This file must not print it.
"""

from __future__ import annotations

import multiprocessing


def main() -> None:
    multiprocessing.freeze_support()
    from aos_engine.__main__ import main as engine_main

    engine_main()


if __name__ == "__main__":
    main()
