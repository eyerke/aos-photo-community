# macOS

The product is a Mac app on Apple Silicon. Packaging, signing, and the GitHub Release build are in [BUILD-macOS.md](BUILD-macOS.md).

End users download **AOS-Photo-macOS-arm64.dmg** from [GitHub Releases](https://github.com/eyerke/aos-photo-community/releases/latest). That app bundles the engine. Python and Node are not required.

## Local development

A checkout can still run the engine and the browser UI:

```bash
./setup.sh && ./start.sh
```

The engine binds `127.0.0.1` only. The bearer token is `AOS_ENGINE_TOKEN`, or `engine.token` in the data directory. Do not log the token.

On macOS the default data directory is `~/Library/Application Support/AOS Photo/` unless `AOS_DATA_DIR` is set.

The Mac shell installs the standard menu bar: Quit, Copy, Paste, Undo, Redo, Select All, Minimize, and Full Screen. Closing the window or quitting the app stops the bundled engine.

## Unsigned downloads

Open-source builds from GitHub Actions are ad-hoc signed when Apple secrets are not configured. Gatekeeper treats a downloaded copy as unsigned. Control-click the app and choose Open, or use System Settings → Privacy & Security → Open Anyway. Details are in [BUILD-macOS.md](BUILD-macOS.md).
