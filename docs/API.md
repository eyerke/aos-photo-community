# Engine API (D-15)

Localhost only. Bearer token on every route except `GET /health`. Base URL `http://127.0.0.1:18921` (`AOS_ENGINE_PORT`). The token is `AOS_ENGINE_TOKEN`, or `engine.token` in the data directory. Image requests may pass `?access_token=`. The Vite harness attaches the header.

These are the engine routes. The screen routes further down (`/shoots/...`) stay so the harness can call the same work with the older paths. They call the same functions.

| Method | Path | Body | What it does |
| --- | --- | --- | --- |
| GET | `/health` | | Open. Liveness, platform `mac-apple-silicon`, `engine` at `1.227.0`, `app` at `1.0.0`, and `model` from the loaded brain (`lgbm-personal-catalog-1.227.0` on a fresh data directory). |
| POST | `/train` | `{action: start \| resume \| discard}` | Fit or drop the LightGBM cull ranker and per-slider regressors. `start` refits. `resume` loads the saved fit. `discard` deletes it. Returns when the fixture fit finishes. |
| GET | `/status` | | Platform, license, embedding backend, training data source, retouch mode, pairing gate (always false). |
| POST | `/predict_cull` | `{shoot_id, sensitivity?, keepers_per_group?}` | Job. LambdaRank keep/reject plus blur, eyes, duplicates, and a reason per frame. |
| POST | `/predict_sliders` | `{shoot_id, preset?, version?}` | Job. Per-slider LightGBM values, then the consistency pass. Manual before-AI values are applied on top. |
| POST | `/write_xmp` | `{shoot_id, beside?}` | XMP sidecars. Default is the staging folder, not beside the raw. A value outside the Lightroom range is clamped, stored back on the frame, and listed in `clamped`. Frames with no edit are counted in `skipped_unedited`. |
| POST | `/export` | `{shoot_id, format?, frame_ids?, beside?}` | Default format is `xmp`. `jpeg` and `tiff` are secondary renders. A frame that was not edited or could not be decoded is listed in `skipped`. An empty `frame_ids` list exports nothing. |
| GET | `/providers` | | Legacy provider metadata only. Session keys never appear here. |
| POST | `/providers` | `{action: add \| remove, id, kind?, label?}` | `kind` is `local` or `byok`. Stored keys are rejected. |
| GET | `/frames/{id}/critique` | | Local stripped JPEG preview, digest and model. Bearer header required. |
| POST | `/frames/{id}/critique` | `{key, digest, consent: true}` | One paid OpenAI request. Requires the current preview digest and bearer header. Returns feedback only. |
| GET | `/job/{id}` | | Job status. |
| POST | `/job/{id}` | `{action: status \| cancel}` | Cancel a running job. |

`GET /jobs/{id}` is the same status payload, kept for the harness poller.

## Screen routes

The harness still uses these. Cull and edit behavior matches `/predict_cull` and `/predict_sliders`. `POST /shoots/{id}/export` defaults to XMP as well.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/shoots` | `{path, name?, preset?, workflow?}` returns `{job_id}`. Choose `import` (default), `cull` for import and picks, or `edit` for import, picks and AI edits of all frames. Each request runs as one queued job. |
| GET | `/imports` | Active and waiting imports plus unresolved errors and skipped-file notices in this engine session. Check `/jobs/{job_id}` for the full result. Keep the engine running while the queue drains. |
| DELETE | `/imports/{job_id}` | Dismiss a finished notice. Active jobs return 409. Original files and saved jobs remain intact. |
| POST | `/shoots/{id}/cull` | `{sensitivity, keepers_per_group}`. Job. |
| POST | `/shoots/{id}/select-top` | Send `{n, preview: true, exact?, avoid_blinks?, pinned?, excluded?}` to preview. Pins and exclusions are arrays of frame IDs. Resend the same options with `preview: false` and the returned `revision` to apply. HTTP 400 on a stale preview. |
| POST | `/shoots/{id}/shortlist/undo` | Send `{token}` using the last application’s `undo` value. HTTP 409 if undo is no longer safe. |
| POST | `/shoots/{id}/edit` | `{preset, version, intensity?, frame_ids?}`. Omit `frame_ids` for the whole shoot. A nonempty list limits edits to those photos and preserves the shoot default. An invalid ID fails the job before writes. `intensity` is 0–1.5. |
| POST | `/shoots/{id}/write-xmp` | `{beside: bool}`. Default `beside: false` writes sidecars into the app staging folder. Out-of-range values are clamped. |
| GET | `/shoots/{id}/consistency` | Six §9.4 metrics plus the D-01 score. |
| POST | `/presets/train` | Grades a catalog. Does not fit a new head. The active preset stays put. |
| POST | `/presets/{id}/export` | Writes an unpacked `.eystyle` directory (no images). |
| POST | `/presets/import` | `{path}` to an unpacked preset directory. Unsigned imports are stored with `signed: false`. |
| GET | `/jobs/{id}` | Job status. |
| GET | `/jobs/{id}/events` | Server-sent events of the same status. |

## Routes the spec left open

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/version` | App, engine, model, pairing target, execution provider. |
| GET | `/settings` | Data location, preview-cache size, model versions, `blinkfix_enabled`. |
| PUT | `/settings` | `{blinkfix_enabled: bool}`. Fix Blink stays off until this is true. |
| POST | `/cache/clear` | Deletes preview, render, and linear caches. Refuses while a job is running. |
| GET | `/logs` | Engine log tail. |
| GET | `/presets` | Registry. |
| GET | `/presets/{id}` | One version (`?version=`). |
| GET | `/presets/{id}/versions` | History. |
| POST | `/presets/{id}/duplicate` | `{id, name}`. |
| POST | `/presets/{id}/rollback` | `{version}`. |
| POST | `/inventory` | `{catalog}`. Read-only copy, checksum, lock-file refusal. |
| GET | `/shoots` | Dashboard rows, including a sample update notice when the preset carries one. |
| GET | `/shoots/{id}` | One shoot. |
| GET | `/shoots/{id}/frames` | Frames, cull fields, `faces`, `blink_faces`, `open_eye_alternate_id`, `patchable`, and an active `blink_patch`. Cull and Develop use `?review=true` for a smaller response without feature vectors, inbound settings or cache paths. Add `?include_embeddings=true` to include `embedding_json` for each frame. |
| POST | `/shoots/{id}/frames/{fid}/swap-alternate` | Swap pick and rating with the open-eye alternate. Writes `overrides` and `audit`. |
| POST | `/shoots/{id}/frames/{fid}/blinkfix` | Job. Grafts open eyes from the burst donor in linear RGB when `blinkfix_enabled` is on. 409 when it is off. Only one repair can be active. Missing, ambiguous, changed or rejected donors can block a repair. A failed quality gate returns `ok: false` and keeps the original. Each successful attempt has its own output directory. Set `AOS_RECEIPT_ROOT` to opt into diagnostic repair receipts. |
| DELETE | `/blink-patches/{pid}` | Undo. Sets `undone_at`. The RAW stays. |
| GET | `/blink-patches/{pid}/proof` | Proof JPEG for a patch that has not been undone. |
| POST | `/shoots/{id}/undo` | Per-shoot undo back to the last ingest. Locked manual picks stay. |
| GET | `/shoots/{id}/kickstart` | Up to 20 seed frames. |
| POST | `/shoots/{id}/kickstart/apply` | Shrunk mean residual of edited seeds. |
| POST | `/shoots/{id}/style-offset` | Shift photos that are still on the prediction by the shrunk residual of photos you have edited. `kappa` is 5. No edited photo returns 400 `E-STY-01`. |
| GET/PUT | `/shoots/{id}/constraints` | Pre-pass locks, base, seed ids. |
| POST | `/shoots/{id}/overrides` | `{frame_id, slider, value, scope}`. `scope` is `frame` or `scene`. |
| POST | `/shoots/{id}/selective-sync` | Send `{source_id, frame_ids, groups}`. Returns changed IDs in `applied`, a history summary, staged XMP paths and any `refresh_failed` IDs. A no-op keeps the previous record. |
| GET | `/shoots/{id}/transfer-history` | Returns `history` as null or the latest transfer with source filename, action, token, count, eligible IDs and skipped IDs. |
| POST | `/shoots/{id}/transfer-history` | Send the reviewed `{token, eligible}`. The server rechecks the eligible set and rotates the token. On 409, review again. Only restored photos participate in the reverse operation. |
| POST | `/shoots/{id}/sync-edits` | `{source_id, frame_ids, sliders, mode?, values?, write_xmp?}`. Copies the primary frame, or an explicit `values` map, onto the other frames. `mode` is `absolute` or `delta`. Stages XMP for the frames that changed. A partial write does not mark the shoot written. |
| POST | `/shoots/{id}/check-catalog` | Send `{path, revisions}` with a closed local catalog and a map of selected frame IDs to adjacent-file revisions from the write plan. Returns a catalog `revision`, per-frame `issues` and numeric `comparisons` in Lightroom then XMP order. Profile identifiers, grain seeds and local edits stay private. Color grading, calibration, grain and vignette comparisons use neutral defaults for omitted fields. A null value marks an unverified number. Check issues even if both values are null. |
| POST | `/shoots/{id}/write-plan` | Dry-run counts. Out-of-range values stay in `to_write` and are listed in `out_of_range_clamped`. |
| POST | `/shoots/{id}/write-xmp` | For a guarded adjacent write, send `{beside: true, frame_ids, revisions, catalog_check: {path, revision}}`. Check and write the same selection. The engine rechecks the catalog and sidecars. HTTP 409 requires a fresh review. Check individual failures even on a successful request. |
| POST | `/shoots/{id}/export` | `{format: jpeg\|tiff, frame_ids?, preset?, template?, prefix?, watermark?}`. `preset` is `print`, `web`, `social`, `archive`, or a custom id. `template` is `{original}`, `{shoot}_{seq4}`, or `{date}_{shoot}_{seq3}`. `watermark` is `{text?, png?, anchor?, opacity?, scale?}`. Skipped frames come back in `skipped`. |
| GET | `/export-presets` | Built-in delivery presets, saved custom presets, and naming templates. |
| POST | `/export-presets` | `{name, format, quality?, long_edge?, sharpen?, xmp?}`. Saves a custom delivery preset. |
| POST | `/frames/{id}/geometry` | `{aspect, portrait, angle, rotation, flip_h, flip_v, crop, spots}`. Non-destructive crop, straighten, flips, and spot heal. Stored on the edit recipe and applied to preview and export. |
| POST | `/shoots/{id}/frames/{fid}/auto-straighten` | Measures tilt and writes CropAngle when confidence is high enough. Returns `{angle, apply, crop}`. |
| POST | `/shoots/{id}/auto-straighten` | `{frame_ids?}`. Straightens every frame, or the listed frames. |
| POST | `/shoots/{id}/frames/{fid}/smart-crop` | `{preset?}`. `preset` is `rule-of-thirds`, `headshot`, `4:5`, `3:2`, or `1:1`. Returns `{crop, recipe}`. |
| POST | `/shoots/{id}/smart-crop` | `{preset?, frame_ids?}`. Smart-crops the shoot. |
| POST | `/shoots/{id}/intensity` | `{intensity, frame_ids?}`. Scales the predicted look from 0 to 1.5 without running the model again. |
| POST | `/shoots/{id}/match-look` | `{reference_id, frame_ids?, use_edited?}`. Matches the other frames to the reference photo. |
| POST | `/shoots/{id}/frames/{fid}/local-adjust` | `{subject, background, skin, enabled?}`. Subject lift, background darken, and skin warmth/smooth, each 0–1. |
| POST | `/shoots/{id}/xmp/sync` | `{action: read\|write, beside?}`. `read` loads a sibling `.xmp` (`crs` develop sliders, crop edges and angle, rating, label, pick). `write` writes a Camera Raw sidecar from the current recipe. |
| POST | `/frames/{id}/flag` | `{pick, rating}`. Marks the frame as a manual lock. |
| POST | `/frames/{id}/reset` | Clears overrides on that frame and returns each slider to its AI prediction. |
| POST | `/frames/{id}/reset-slider` | `{slider}`. One slider back to its AI prediction. |
| GET | `/frames/{id}/tone-curve` | Current luma and RGB point arrays, identity flag, presets and channel names. |
| POST | `/frames/{id}/camera-tone` | Use bearer authentication. Returns the current curves, a revision and a suggestion or null. A suggestion contains luma points plus current and suggested JPEG previews encoded as base64. Does not apply a curve. |
| PUT | `/frames/{id}/tone-curve` | Provide curves, a preset and channel, or reset. Pass the previous curves as `expected` to detect competing changes. For camera tone send the proposal revision and only the new `ToneCurvePV2012` points. A stale comparison returns 409. Reload before trying again. |
| POST | `/frames/{id}/reset-raw` | Tone, vibrance, and saturation to 0. Temperature and tint to the camera as-shot. |
| GET | `/frames/{id}` | Frame plus prediction. |
| GET | `/frames/{id}/preview` | Review JPEG. `tier=screen` by default, `original` for the original preview or `full` for developed detail with fallback. Checks the current edit before reusing a local JPEG. |
| HEAD | `/frames/{id}/detail` | Authorization header required on protected engines. A local scheduling hint only. 200 for a matching detail file with JPEG boundaries, 204 otherwise. No body, no-store. Skips adjacent XMP and source media. The preview GET checks the normal edit token again. |
| POST | `/shoots/{shoot_id}/frames/{frame_id}/prepare-detail` | Same header requirement. No body. After user confirmation, queue one frame at a time. Returns `state` of `cached` or `built` with JPEG `bytes`, or `unsupported`, `offline`, `low_space` or `failed`. A missing or mismatched frame returns 404. Stop queuing on low space. |
| GET | `/frames/{id}/adjustment-proof?control=Exposure2012&value=0.5` | Temporary local JPEG of one unlocked Adjust slider, `intensity`, `face_light`, `subject`, `background` or `skin` over an existing edit. Requires a finite value in engine units. Returns 204 when busy or missing cached pixels. No saved changes. Responses use `Cache-Control: no-store`. |
| GET | `/frames/{id}/render?which=before\|after&geometry=0` | Approximate develop JPEG. `geometry=0` returns the developed frame before crop, straighten, and heal, for the Crop tool. |
| GET | `/shoots/{id}/consistency` | Six §9.4 metrics, the D-01 score, and lighting-group strips. |
| POST | `/shoots/{id}/lighting-groups/{gid}/match` | `{reference_id?}`. Copies Exposure, Temperature, and Tint from the reference frame onto the rest of the group. |
| POST | `/shoots/{id}/lighting-groups/{gid}/smooth` | `{exposure?, white_balance?}`. Pulls the group toward its median. Blend is 0–1. |
| POST | `/shoots/{id}/lighting-groups/undo` | Restores the last lighting-group match or smooth. |
| POST | `/presets/custom` | `{name, sliders, source_id?}`. Saves a local custom look from the current sliders. |
| GET | `/presets/{id}/json` | Full preset JSON. No photographs. |
| POST | `/presets/import-json` | `{preset}`. Imports a local JSON preset. |
| DELETE | `/presets/{id}` | Deletes a custom preset. Built-in starters stay. |
| GET | `/personal-style` | Active profile, XMP requirements, and whether a personal profile is trained. |
| GET | `/portraits/available` · `/portraits` | Archive presence for navigation, or verified selection, per-version counts, local batches, excluded batches and latest job progress. |
| POST | `/portraits/select` · `/portraits/start` | Select with `current` and `name`. Start an isolated Sony batch with `profile`, `name` and absolute folder `source`. Returns a job ID and pins the requested version. |
| GET | `/portraits/{id}` · `/portraits/{id}/photo/{raw}/{kind}` | Read revision, decisions, inspection order, active `lightroom` receipt and running `lightroom_job` ID. Preview a RAW fingerprint as `before`, `after` or `thumb` with private, uncached WebP responses. |
| POST | `/portraits/{id}/source` · `/portraits/{id}/decision` | Link an absolute `source` folder. Save a `vote` of keep, adjust, skip or an empty string with the current `revision` and `raw` fingerprint. A stale revision returns 409. |
| POST | `/portraits/{id}/approved` | With `revision`, collect verified approved XMP copies and open their folder on Mac. Returns `count`, `folder` and `opened`. |
| POST | `/portraits/{id}/lightroom` | Job. Pass the current `revision` to export the entire batch to the verified RAW folder. A `confirm` result makes no edits. Resubmit its token in `confirm` for the same files to authorize replacing existing develop settings. Send `restore` with the active receipt ID to undo. |
| POST | `/portraits/{id}/lightroom/show` | Reveal the recorded RAW folder, or use `?backup=true` for its verified sidecar backup. Accepts no arbitrary path. |
| POST | `/personal-style/train` | Job. Send `path` for a RAW and XMP folder, or the closed Classic catalog path with its inspection `revision`. Optional `holdout` selects a validation subfolder for XMP or an inspected master folder for a catalog. |
| POST | `/personal-style/learning` | Boolean `enabled` and optional `reset`. Reset clears stored correction examples across profiles. |
| POST | `/personal-style/review-xmp` | Send `frame_id` and `prediction_id` for a full-strength personal EY RAW edit with learning enabled. Reads only the adjacent XMP carrying that prediction ID. Returns bounded corrections, profile, local adjustment flag and a review revision. |
| POST | `/personal-style/approve-xmp` | Repeat both IDs with `revision` and `approved: true`. Stale, unmatched and unchanged returns fail with 409. This updates one correction record per profile and original. It does not change files or existing edits. Three examples per camera and control are required for future edits. |
| POST | `/personal-style/activate` | `{source: shipped\|personal}`. Switches the active local profile. |
| GET | `/fixtures/sample-shoot` | Path of the CC0 fixture folder, for the dev Import screen. |
| POST | `/shoots/{id}/retouch` | v1.x stub. 409 when the retouch provider is off. 200 stub when it is `local` or `byok`. No pixels are produced. |
| POST | `/photos/{photo_id}/retouch/prepare` | Builds or returns the cached Portrait Touch-Up layer pack for that frame (`photo_id` is the frame id) and the face list. `face` is `all` or a face index. Local only. External providers are rejected. |
| GET | `/photos/{photo_id}/retouch/layers/{layer_name}` | Cached PNG. `layer_name` is `Heal.png`, `DodgeBurn_SoftLight.png`, `WhiteTeeth.png`, `EyePop.png`, or `StrayHairs.png`. |
| POST | `/photos/{photo_id}/retouch/save-copy` | Bakes `{stem}_retouch_v{n}.jpg` or `.tif` with W3C `normal` and `softLight`. The original file is not overwritten. Inserts `photo_retouch_versions` and a linked `frames` row (`parent_photo_id`, `is_retouched_copy`, `retouch_recipe_json`) with badge `Retouched Copy`. |
| POST | `/shoots/{id}/retouch/batch` | `{frame_ids?, starred?, recipe?, face?, format?}`. Applies one Touch-Up recipe to the selected photos, or to starred photos when `starred` is true. |

Jobs are asynchronous. Poll `GET /jobs/{id}` until `status` is `done` or `error`. `result` is present when done.


### Optional Mac tools

These routes require engine authentication. POST actions resolve catalog IDs or an export receipt. The client cannot choose an arbitrary target path.

| Method | Endpoint | Behavior |
| --- | --- | --- |
| GET | `/native/features` | Availability flags for `vision` and `finder`. |
| POST | `/frames/{frame_id}/apple-vision` | Runs a user-requested local preview analysis. Returns up to eight subject labels and 24 text suggestions. No catalog writes. A concurrent scan returns 409. |
| POST | `/frames/{frame_id}/reveal` | Asks Finder to select the original. Returns 404 when the file is missing and 502 if the command fails. Success confirms command acceptance. |
| POST | `/export/delivery/jobs/{job_id}/image/{index}/{action}` | Use a bearer header, the original zero-based receipt index and either `finder` or `preview`. Opens one verified JPEG or TIFF. Missing indices and sidecars return 404. Changed images return 409. Success means macOS accepted the request. |

### Personal keywords

POST `/shoots/{shoot}/keywords/review` with `{frame_ids}` to read the keyword counts, shoot suggestions, revision and available history action. Use 1–50,000 distinct frame IDs from one shoot. POST `/shoots/{shoot}/keywords` with the same selection, `revision`, and `add` or `remove` arrays. A word may contain up to 80 characters, with no commas. Normalization uses NFC, whitespace folding and case-insensitive matching. Each photo supports 64 personal keywords. A stale revision or unavailable photo returns 409. All changes commit together.

Use `reverse: true` without additions or removals to apply the available undo or redo action for the same selection. Each shoot retains its last keyword change, including the previous values. Frame deletion clears the history for that shoot. The response includes the new review state and the number of changed photos. These authenticated operations update only the catalog. Photo search returns a `personal_keywords` array for each result.

### Library photo search

Authenticated POST `/library/photos` accepts an empty object or any combination of the following fields.

| Field | Values |
| --- | --- |
| `text` | Up to 160 characters. All whitespace-separated terms must occur as literal substrings in the shoot name, filename, camera, lens, capture timestamp or catalog keywords. Case-insensitive with Unicode normalization. |
| `flag` | `all`, `picked`, `rejected` or `unflagged` |
| `stars` | Minimum rating from 0 through 5. Zero includes unrated photos. |
| `label` | Empty string or one of Red, Yellow, Green, Blue, Purple |
| `offset` | Nonnegative row offset, default 0. Offsets beyond the final page return the final page. |

Returns `{total, offset, items}` for the same read snapshot, with up to 48 rows per request. Results are ordered by descending shoot creation time and shoot ID, then by frame sort index, filename and frame ID. Running imports are omitted. The result includes frame and shoot IDs, display metadata and decisions. Photo paths and feature vectors stay in the engine. The app persists explicitly saved filters locally.

### Verified local backups

All routes require engine authentication. One job can run at a time. Paths are local to the engine.

| Method | Path | Contract |
| --- | --- | --- |
| POST | `/backups/plan` | Send `{source, destinations: [primary, second]}` with three separate existing folders. Returns a source inventory token, output paths, file counts, bytes, free space and a shared volume warning. No writes. |
| POST | `/backups` | Send the reviewed plan including its token. Returns `{id}`. A changed source inventory, changed roots, invalid plan or busy worker yields HTTP 409. |
| GET | `/backups/history?before={cursor}` | Returns up to ten verified runs, newest first. Omit the cursor for page one. Use `next` until null. Each item includes the receipt ID, source, destinations, count, finish time and `checked` and `rebuilt` flags. |
| POST | `/backups/{id}/primary` | No body required. Returns `{path}` from a verified receipt after comparing current primary file names and metadata with the saved inventory. Missing, changed, linked, unverified or legacy copies return 409. Run an audit for a full two-copy hash check. |
| POST | `/backups/{id}/audit` | Send `{destinations: [primary, second]}` for a verified receipt. Returns a job ID. Check the two copies against the receipt without writing to either or reading the original. |
| POST | `/backups/{id}/rebuild/plan` | Send `{destinations: [survivor, replacement]}`. Both must be existing parent folders. Returns a read-only inventory with `rebuild_of`, a review token and missing byte counts. The inventory alone does not prove file contents. |
| POST | `/backups/{id}/rebuild` | Submit the reviewed plan. A stale plan or insufficient space returns 409. Poll the returned ID via latest. The worker checks all existing file hashes before writing, fills missing files only and reads both copies again. Only a successful job gets a new receipt. Destination zero is the survivor. |
| GET | `/backups/latest` | Returns `{run}` or `{run:null}`. States are `running`, `paused` and `verified`. Total progress units equal twice the source file count. For rebuilds, the first half covers recovery and the second covers the final two-copy check. |
| POST | `/backups/{id}/pause` | Requests a cooperative pause. Poll latest until settled. To resume, review the same folders and submit the new plan. Existing files are verified again. |
| GET | `/backups/{id}/receipt?search=&offset=0` | Verified runs only. Returns total and up to 50 items with relative name, destination index (0 primary, 1 second), size, SHA-256 and copied flag. Search matches a case-insensitive filename substring. |

### Mixed folder imports

GET `/import/inspect?path=…&previews=true` returns the default photo count and format mix. The count excludes empty files, inaccessible entries and suggested JPEG companions. The response includes `excluded_jpegs`, up to five relative paths in `pair_examples` and an `unavailable` count. A scan does not validate every image decode.

POST `/shoots` accepts a boolean `include_pairs` (default false). Pairing requires exactly one RAW and one JPEG with a matching case-insensitive stem in the same directory. Ambiguous names stay separate. The import result maps skipped relative paths to reasons in `skip_reasons`. An XMP shared by a recognized pair is read for the RAW only. Files are referenced in place. This operation does not create a backup.


### Transfer persistence

The local SQLite catalog stores new tone curves and the latest reversible selective transfer per shoot. Existing curve files remain readable as a fallback. An older build cannot see the newer database curves. The settings and history record commit together. Preview rendering and XMP staging run afterward. A refresh failure leaves the committed settings recoverable. Compare current settings before reversing a transfer. Later slider, crop, healing, local mask or curve changes protect the whole photo. Separate color grading and ratings are left alone. The legacy slider-only sync endpoint does not create transfer history.

### Shortlist eye warnings

`warning_ids` contains selected IDs only. A closed or partial frame assessment or any measured face score in [0, 0.55) qualifies. A missing or invalid score by itself never excludes a photo. With `avoid_blinks: true`, pins and locked picks still count toward the target and can appear in `warning_ids`. A change to a saved eye measurement invalidates the preview revision even if the proposed picks stay the same. Refresh the photos and show a new preview before applying.
