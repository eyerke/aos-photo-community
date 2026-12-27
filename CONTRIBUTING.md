# Contributing

Thanks for helping with Studio—Y Photo. This is a local photo editor. Please keep private photographs, catalogs, and trained weights out of git.

## Before you start

1. Read [README.md](README.md) and [docs/OPEN_SOURCE.md](docs/OPEN_SOURCE.md).
2. Use a checkout, not a packaged `.app`, for engine and UI work:

   ```bash
   ./setup.sh && ./start.sh
   ```

3. Do not add client raws, Lightroom catalogs, XMP sidecars from real shoots, feature CSVs, or personal brains. The public fixtures are the CC0 files in `tests/fixtures/raws/sample-shoot/`.

## Development

| Area | Where |
| --- | --- |
| Engine | `engine/aos_engine` |
| Browser UI | `ui/` |
| Mac shell | `src-tauri/` |
| Packaging | `scripts/build-macos.sh`, `scripts/check-packaging.sh` |

Engine tests:

```bash
./engine/.venv/bin/pytest -q --tb=short
```

UI typecheck:

```bash
cd ui && npx tsc -b --pretty false
```

Packaging check on Linux:

```bash
bash scripts/check-packaging.sh
```

Public export dry run:

```bash
bash scripts/prepare-public-release.sh
```

The Mac `.app` and `.dmg` are built on Apple Silicon with `bash scripts/build-macos.sh`. See [docs/BUILD-macOS.md](docs/BUILD-macOS.md).

## Pull requests

- Keep the change focused.
- Do not commit secrets, `.env` files, Apple certificates, or API keys.
- Do not commit `src-tauri/resources/`, freeze virtualenvs, or built disk images.
- Describe how you tested the change.
- If you touch packaging, run `bash scripts/check-packaging.sh` on Linux.

## Personal style training

Users train from their own Lightroom sidecars with `./scripts/train-my-style.sh`. That path is documented in the README. Contributions should keep that data on the user's machine.

## License

By contributing, you agree that your contribution is licensed under the MIT License in [LICENSE](LICENSE).
