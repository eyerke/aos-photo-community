# Security

Studio—Y Photo is a local app. The engine listens on `127.0.0.1` only. It is not a hosted service.

## Reporting a vulnerability

Please report security issues privately. Do not open a public GitHub issue for a vulnerability.

Email the maintainer through the contact on the GitHub repository owner profile, or use GitHub's private vulnerability reporting if it is enabled for this repository.

Include:

- A short description of the issue
- Steps to reproduce
- The affected version or commit
- Whether the issue needs a packaged Mac app, a checkout, or both

You should receive an acknowledgement within a few days. Please give a reasonable window to ship a fix before any public disclosure.

## What we care about

- The engine token leaking into logs, the UI, or a release artifact
- The engine binding beyond loopback
- Path traversal in the Mac shell UI proxy
- A packaged app starting or attaching to a sidecar that rejects this install's token
- Secrets, Apple certificates, or private photographs committed to git

## Local token

The bearer token is `AOS_ENGINE_TOKEN`, or `engine.token` in the data directory (mode `0600`). Debug checkouts may use the local-only token `aos-dev-token`. Do not expose the engine port off the machine. Do not log the token.

## Private data

Client photographs, catalogs, sidecars, and personal trained weights do not belong in this repository. If you find any of those files in git, treat that as a security and privacy issue and report it privately.

## Optional hosted critique

Photo critique accepts a session key in renderer memory or an optional Mac Keychain item. The native host limits saved-key use to the main app origin and fixed local engine routes. It does not return the saved secret to the renderer. Testing a key reads model metadata from OpenAI after a separate user action. Each photo request needs an explicit confirmation and the current preview digest. No untrusted provider URLs, automatic retries or fallback uploads are supported. Never include keys, HTTP bodies, client photos, databases or debugging traces in an issue. Use only a trusted local machine. Rotate keys entered into older builds that allowed plaintext storage, including keys preserved in backups.
