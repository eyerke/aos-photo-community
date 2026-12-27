# Open source

Studio—Y Photo is MIT licensed. See [LICENSE](../LICENSE).

This is the free community edition. Local editing needs no API key. Optional OpenAI photo critique is billed directly to the user by OpenAI. Before flipping visibility, run `bash scripts/prepare-public-release.sh`. The script is a dry run by default. `bash scripts/prepare-public-release.sh --export /tmp/aos-photo-public` writes a new single-commit repository from the tracked `HEAD` files after archive exclusions and leaves older private history behind. Follow the [launch checklist](LAUNCH_CHECKLIST.md) to publish the reviewed build under its exact version tag. GitHub Actions then builds `Studio-Y-Photo-macOS-arm64.dmg` and `SHA256SUMS.txt`.

## What stays out of git

- Client photos, catalogs, XMP sidecars, exports, and feature tables
- Personal trained weights under `AOS_BRAIN_DIR` or a local `personal-brain/` directory
- Apple signing certificates, app-specific passwords, and API keys

The public sample shoot is three CC0 ARW files from raw.pixls.us. See [tests/fixtures/raws/SOURCES.md](../tests/fixtures/raws/SOURCES.md).

The shipped slider head in `engine/models/brains` is part of the app. Train a personal style from your own Lightroom sidecars with `./scripts/train-my-style.sh`. That writes a new brain under your data directory and leaves the shipped files alone.

## Third-party licenses

- LibRaw, via the `rawpy` wheels. LibRaw is dual-licensed LGPL-2.1 or CDDL.
- DINOv2 ViT-S/14 at `engine/models/backbones/dinov2_vits14.onnx`. Upstream is Meta's DINOv2, Apache License 2.0. The license text sits beside the file.
- ExifTool 13.59 is downloaded at Mac build time and bundled with the `.app`. It is not stored in git.

- YuNet face detector. See [the included license](../engine/models/backbones/YUNET-LICENSE).
