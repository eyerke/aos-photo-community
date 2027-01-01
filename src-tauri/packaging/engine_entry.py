"""PyInstaller entry for the AOS Photo engine sidecar.

The desktop shell spawns this frozen binary. Binding stays in
``aos_engine.__main__`` (127.0.0.1 only). The token is AOS_ENGINE_TOKEN.
This file must not print it.
"""

from __future__ import annotations

import multiprocessing
import sys


def main() -> None:
    multiprocessing.freeze_support()
    if sys.argv[1:] == ["--mcp"]:
        from aos_engine.studio_mcp import run
        run()
        return
    if sys.argv[1:] == ["--check-portrait-runtime"]:
        # Probe the bundled imports without loading any user catalog or RAW.
        import numpy as np
        from aos_engine.faces import calibrated_faces, detect_faces
        from aos_engine.portrait_regions import _vision
        from scripts import portrait_session, portrait_studio

        _, quartz, _, _ = _vision()
        if not (quartz.CVPixelBufferLockBaseAddress and portrait_session.run and portrait_studio.build):
            raise RuntimeError("Incomplete portrait runtime")
        with calibrated_faces():
            detect_faces(np.zeros((128, 128, 3), dtype=np.uint8))
        print("Portrait runtime verified")
        return
    from aos_engine.__main__ import main as engine_main

    engine_main()


if __name__ == "__main__":
    main()
