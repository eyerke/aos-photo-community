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

## Native integrations

The Apple Silicon package builds the Objective-C bridge in `src-tauri/packaging/FaceLandmarks.m` with the engine. In a checkout without that library, manual keywords remain available. The engine exposes capabilities at `GET /native/features`.

- **Vision.** The existing face landmarks bridge also supports [image classification](https://developer.apple.com/documentation/vision/vnclassifyimagerequest) and [text recognition](https://developer.apple.com/documentation/vision/vnrecognizetextrequest). Analysis runs on demand on one preview capped at 2,048 pixels per side. An edited preview may omit cropped content. One request runs at a time. Closing the dialog discards suggestions, although a running native request may finish. Only keywords the user applies enter the local catalog.
- **Finder.** Loupe resolves the original from the catalog and requests selection using the system open command. Export retains its separate completed-folder action. An offline original can still have a usable preview.
- **Power.** Each synchronous job owns a [Foundation activity](https://developer.apple.com/documentation/foundation/processinfo/beginactivity(options:reason:)) in the engine process. The [idle sleep flag](https://developer.apple.com/documentation/foundation/processinfo/activityoptions/idlesystemsleepdisabled) lets the display sleep. Release happens on return, cancellation or exception. The legacy shell watcher is not required for these jobs. Verify with `pmset -g assertions` during overlapping jobs and again when idle.

### Next integrations to evaluate

| Priority | Workflow | Acceptance test |
| --- | --- | --- |
| 1 | Connect Import and Backup to the shell's [NSOpenPanel](https://developer.apple.com/documentation/appkit/nsopenpanel) command and bookmark refresh. The current UI calls an AppleScript chooser. | Cancel, reconnect and rename an external folder. Confirm correct resolution, writable destination access and no duplicate access scopes. |
| 2 | Offer the [macOS share picker](https://developer.apple.com/documentation/appkit/nssharingservicepicker) after delivery. | Present only the reviewed, successfully exported files. Verify cancel and retry. Never choose a recipient automatically. |
| 3 | Offer an explicit [Photos library](https://developer.apple.com/documentation/photos/phphotolibrary) export for selected finished JPEGs. | Request permission only on use. Test denial, limited access, duplicate detection and partial completion before release. |
| 4 | Expose a small set of [Shortcuts actions](https://developer.apple.com/documentation/appintents) for starting an import and checking progress. | Confirm a shortcut cannot silently overwrite files or expand export scope. |

Keep catalog text, filenames and detected words out of system-wide indexes by default.
