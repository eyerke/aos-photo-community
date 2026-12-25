## Summary

<!-- What changed, and why a photographer or contributor should care. -->

## Test plan

Run the checks that match the files you touched. Paste the command and the result.

- [ ] `./engine/.venv/bin/pytest -q --tb=short` (or `cd engine && python -m pytest -q`)
- [ ] `cd ui && npm run typecheck && npm run lint && npm test && npm run build`
- [ ] `npx playwright test tests/e2e/pixel-perfect.spec.ts` when the photo stage, thumbnails, or layout changed
- [ ] `cd src-tauri && cargo test --locked` when the Mac shell, proxy, or packaging changed
- [ ] `bash scripts/check-packaging.sh` when freeze, sidecar, or Mac packaging changed

## Checklist

- [ ] No personal, client, or shoot photographs, catalogs, XMP from a real job, feature tables, or private machine paths
- [ ] No secrets, `.env` files, Apple certificates, API keys, or the engine bearer token
- [ ] New dependencies are MIT, Apache-2.0, BSD, or otherwise compatible with this repository's MIT license
- [ ] Public fixtures stay the CC0 files under `tests/fixtures/`
- [ ] RAW files on disk are still never opened for write
- [ ] The change is focused, and I described how I tested it
