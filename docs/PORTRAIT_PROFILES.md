# Creating portrait profiles

Profile Studio is a local experiment for making variants of a trained personal profile. It runs in a browser without a web service. It does not switch the active Mac app profile. A generated page embeds private previews and XMP metadata. Keep the page private.

## Frozen batch review

The local batch commands in `engine/scripts/portrait_session.py` keep review, feedback and version selection separate from rendering. They use private, calibrated Sony profiles. From the engine directory, use the Python environment that runs Profile Studio.

1. **Freeze** with `python -m scripts.portrait_session ARCHIVE freeze LIBRARY PROFILE...`. Use a new private archive and calibrated versions of the same personal model. The archive pins the underlying model, active slot and profile bytes in read-only files. Keep it off shared storage. The digest manifest detects accidental drift. It is not a digital signature.
2. **Select** with `python -m scripts.portrait_session ARCHIVE select "Portrait 204"`. Use `verify` to inspect selection and check every archived file. Use `rollback` to swap back to the preceding version. Selection is atomic and changes only future batches started with this archive. Completed sidecars and the Mac app's default model stay untouched.
3. **Apply** with `python -m scripts.portrait_session ARCHIVE apply RAW_FOLDER NEW_BATCH`. Choose uniquely named ARWs in one directory and a new destination outside it. Allow space for isolated copies and temporary previews. Reopen each sidecar and check the identity of the RAW and native settings before publishing. Keep the XMP folder separate from originals with existing sidecars.
4. **Review** in `Review.csv`. The 0–100 heuristic ranks possible lighting, clipping, mixed-color, group and orientation issues. It is not a probability of approval. First is 45 or below, Check is 46–76, and Routine still needs sampling. Compare the change in face light, face color and scene appearance against at least two of the eight closest eligible neighbors within 90 seconds. Require similar starting light, composition, camera, lens and flash usage. Do not transfer settings across the sequence. The frozen profile's existing 150-second exposure plan remains separate.
5. **Record feedback** with Keep for untouched delivery, Adjust for an edit and Skip for exclusions. Leave unseen rows blank. Save the same CSV with IDs intact. Put corrected XMPs in a separate directory. Run `python -m scripts.portrait_session ARCHIVE feedback BATCH --corrected CORRECTIONS`. Without corrections the command still summarizes votes. The numerator is Keep, the denominator is Keep plus Adjust. Unreviewed frames are never auto-approved. Suggestions are grouped by profile digest, camera and lighting. Require five observations, at least four changes in one direction and 75% agreement. Limit the median adjustment by slider, then shrink it toward zero. Suggestions never rewrite a profile or existing XMP. Re-running the report reads the current votes.

### Review in the Mac app

This workflow appears on a Mac with a private frozen archive under `Portrait Versions` in the Studio—Y Photo data directory. Neither profiles nor client files ship with the app. The general editor still uses its own personal style selection.

1. Open **Review** beside Library or choose **View → Review & Profiles**. Select the profile for future reviews. The checkmark shows the active version. **Return to** restores the previous choice. A running or completed batch always uses its original version.
2. Choose **New review** and a single folder of supported Sony ARWs. The app uses a temporary private copy and verifies every XMP before publishing to `Portrait Reviews`. Allow room for a copy of the shoot and working previews. Existing review folders one level below `Research` or `Portrait Reviews` also appear if their manifests match a verified profile. Select the original RAW folder when prompted. A different file with the same name fails the fingerprint check.
3. Choose **Resume** for the first undecided photo. **Check first** shows remaining high-priority frames. The review order comes from the saved inspection, independent of your decisions. Compare shows a neutral RAW rendering on the left and the reopened XMP in Studio—Y on the right. The previews stay in memory. Adobe may render the same XMP differently.
4. Choose **Approve** only for photos you would deliver exactly as shown. **Needs work** flags an edit for follow-up. **Skip** excludes a frame from the delivery rate. The next photo opens after a successful save. You can revisit any decision by filter, change it or clear it. Undo is available during the current review session. The app saves decisions immediately in the existing review CSV. Reload if the sheet changed elsewhere.
5. Open **Approved → Save approved XMPs** to collect the matching sidecars in a separate folder in the review and show them in Finder. The app checks the copies, reuses an identical collection and refuses to overwrite changes. Prior collections remain snapshots if you change decisions.

| Key | Action |
| --- | --- |
| A / N / S | Approve / Needs work / Skip |
| ⌘Z | Undo the last decision |
| C | Toggle comparison |
| Hold `\` | Show the neutral RAW preview |
| ← / → | Previous / next photo in the current filter |
| J, then Return | Find by filename or number and jump to the match |

**How to read the score.** Progress includes skips. The untouched rate divides approvals by approvals plus Needs work. It stays blank until there is a rated photo. For example, seven approvals, two edits and one skip show ten reviewed and 7 of 9 untouched (77.8%). This is a personal decision rate on the rated subset. A high-priority queue can skew it. Each profile counts the same RAW fingerprint only once, using the last saved sheet with an explicit vote. Different frozen versions keep separate totals. Decisions do not change RAWs, XMP predictions, the profile or model. Corrected-XMP suggestions remain a separate command-line step.

**Reproducing frozen results.** Run both workflows on the same group of RAWs. The batch lighting plan depends on neighboring photos. The packaged and command versions use YuNet for the calibrated face boxes and Apple Vision for the person mask. A thread-local context keeps this choice separate from normal culling. The Mac build runs `aos-engine --check-portrait-runtime` to exercise the imports and detector without loading any user files. Compare parsed XMP settings, local controls and geometry on matching inputs after a packaging change. A matching profile digest alone cannot rule out a changed runtime.

### Finish in Lightroom

For a full shoot, go straight to **Review → open the batch → Finish in Lightroom**. Close Lightroom Classic and other sidecar editors before clicking. Every paired Sony RAW in that review receives its saved edit, including skipped and unrated photos. Filtering and searching never limit the export. For just the keepers, use **Approved → Save approved XMPs** instead.

- Studio—Y checks each original and saved edit before writing. It stops for missing or mismatched files, ambiguous matches, unsupported companion ACR files, malformed XMP or insufficient space. Keep the drive connected until the handoff finishes.
- A matching sidecar is left alone. Metadata such as ratings, labels, authorship and keywords is carried into the new file. If any existing sidecar already has different Camera Raw settings, **Back up and replace** confirms the batch together. This applies the complete saved develop settings, including curves and masks. The app keeps verified copies of changed sidecars in a private backup folder with the review.
- Use **Show RAWs in Finder** and import the originals into Lightroom Classic. If they are already cataloged, back up the catalog and protect any catalog-only edits before selecting those photos and using [Metadata → Read Metadata from File](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/advanced-metadata-actions.html). This can replace catalog adjustments. The app cannot see unsaved Lightroom edits.
- If Library still shows the camera’s embedded preview, select the imported photos and choose **Library → Previews → Build Standard-Sized Previews**. Compare in Develop with no import preset. The native review and Adobe Camera Raw render colors and lens corrections differently, even with identical settings.
- Review respects an existing XMP display rotation when the saved edit does not supply one. Other adjustments from that old sidecar stay out of the preview. A centered straightened crop is fitted to the sensor, including on portrait frames. This only changes the preview.
- **View backup** reveals the earlier XMPs. **Restore… → Restore previous XMPs** reinstates prior sidecar contents and removes sidecars created by the handoff. Restore stops if it detects newer changes. If the connection drops or the app closes mid-write, reconnect the original drive, open the same review and restore before retrying. Keep the review and its backup together.

The handoff writes no JPEGs, never edits a RAW or catalog and does not change ratings in the review, retrain a profile or recalculate saved edits.

### Scene editing and Lightroom feedback

Available in the local development build for linked portrait reviews. Portrait 204 and its renderer stay frozen.

1. Open **Review → Scenes**. Choose a sequence, search for a filename, or choose **Edit one** to start from the current photo. **All** includes single photos. **Check first** selects groups with outstanding review flags.
2. Adjust light, color or detail relative to the existing edit. The image responds during the drag. Wait for **Adjusted** to see the native rendering of the proposed XMP. Double-click a slider to zero it. Use **C** to compare, **F** to hide the controls, or hold the backslash key to see the saved edit. **Faces** shows details from the sequence without assigning identities. Face boxes are temporary.
3. Choose **Preview matches**. Inspect the individual settings, deselect any photo, or choose **Only this photo**. Approved and skipped frames are protected. If a source, decision or review changes, reopen the review and preview again.
4. **Save changes** makes a separate complete review with its own XMPs. The app retains decisions for unchanged frames, reopens adjusted frames and leaves the earlier review intact. **Previous version** returns to it. Scores in the profile manager exclude scene versions so an adjustment cannot count as an untouched profile result. Use **Finish in Lightroom** from the version you want to deliver. Saving a scene alone never writes beside a RAW.
5. After editing in Lightroom Classic, save metadata to the originals or close Classic and choose its catalog. Open the same exported review and use **Scenes → Lightroom → Compare edits**. Studio Y verifies the export receipt, folder and RAW identities. The catalog reader requires an exact path to a unique master. It ignores virtual copies. A result of “no detected change” only covers supported fields, with no implication of approval.
6. Inspect changes to exposure, contrast, highlights, shadows, temperature, tint, texture and clarity. Where all changes fit the editor limits, **Preview changes** uses Studio Y to render those controls. Changes to masks, cropping, profiles, curves and other Adobe settings are outside this comparison.

**Matching rules.** Groups share camera and lighting category. Each spans at most three minutes, has no gap above 65 seconds and holds at most 18 photos. A gap above 750 K or 1.35 EV from the starting edit starts another group. Frames with missing time stand alone. The matcher checks face availability and differences in lightness and color on rendered previews. It scales exposure, temperature and tint to the frame, reducing positive exposure when highlights have less headroom. Other controls move by relative amounts. Each photo retains its own geometry, masks and calibration. Matching is a suggestion and does not infer that two people are the same person.

**Learning rules.** The scan runs locally and reads the selected return. It never edits the catalog, source files or frozen model. A burst counts as one scene per camera and lighting category. For each control, keep the most recent quarter of scenes for validation, with at least two held out. Require at least five other scenes, 75% direction agreement, and a bounded median correction shrunk toward zero. Only offer it if mean absolute error on the held-out scenes falls by more than 10% and a majority of those scenes improve. Save a suggestion explicitly, then try it from **Edit one** for that profile, camera and light. No automatic training or application. Within-shoot validation cannot establish performance on another wedding.

### Full wedding evaluation

On December 28, 2026, processed a complete nine-hour RAW folder with the frozen 204 engine. Staged 731 distinct files from two supported Sony bodies. Preserved adjacent XMPs and excluded them from prediction. The rolling implementation waited for every eligible neighbor before committing each exposure. The engine's independent full-gallery pass reproduced every decision. The existing plan proposed nonzero offsets on 442 frames. All 731 sidecars reopened in isolated Studio Y catalogs. A separate five-frame repeat reproduced all parsed controls, local edits and geometry. For 29 examples, Adobe Camera Raw read back the expected main controls, camera and lens profiles and brush counts.

There were no usable develop sliders in the original metadata sidecars. Locked all XMP predictions before opening the 719 finished color exports. Matched images by visual similarity, local features and one-to-one assignment. Required separation from the runner-up, sufficient shared area and subject agreement where measurable. Of 731 RAWs, 43 lacked a clear unique match, seven had too little overlap and one failed the pose check. Among 680 retained pairs, 573 had supporting subject matches, 11 had sparse face evidence and 96 had no detected faces. Burst matches remain estimates. Mean ΔE76 on aligned, smoothed 528-pixel previews measures color and tone. It does not grade rotation, cropping, fine detail or client readiness.

| Group | Pairs | Neutral Studio Y | Frozen 204 | Closer with 204 |
| --- | ---: | ---: | ---: | ---: |
| All | 680 | 20.354 | 9.785 | 603 |
| Outside prior evaluation lists | 618 | 20.419 | 9.735 | 551 |
| Previously evaluated | 62 | 19.706 | 10.286 | 52 |
| At least four face detections | 324 | 19.614 | 9.753 | 292 |
| High ISO, warm white balance | 418 | 22.219 | 10.687 | 386 |

The shoot contributed earlier examples. This is a workflow test for one photographer. Of 65 previously listed files, 62 had scored pairs. The 666 remaining files have no known prior evaluation entry. That does not establish independence from every ancestor of the personal model.

**Review replay.** Matched neighbors supported consistency checks on 282 frames. Found 21 brightness jumps and seven color jumps across 24 distinct photos. The initial queue placed 242 First, 273 Check and 216 Routine. A dim reception shot with a severe lift landed in Routine. Added warnings for high rendered lift in dark scenes and newly clipped backlit frames. Replayed the saved measurements without rerendering or changing the profile. The revised queue placed 272 First, 266 Check and 193 Routine. Of the 21 frames with error ≥20, 14 were First and seven Check. Previously four of those were Routine. Seventeen of 77 neutral wins still landed in Routine. Validate on a separate shoot before trusting triage. Two matched frames differed from the delivered orientation by about a quarter turn. Keep manual review for possible camera orientation mistakes and creative rotations.

## Portrait 204

**Local candidate, December 28, 2026.** Keep 202 as the comparison baseline. 204 had the lowest whole-image error on the 500 development frames. On a fresh 20, 203 led in Studio Y and 202 led in Camera Raw. The personal profile and comparison materials remain outside the repository.

### What changed

1. Measure face light again after the existing edits. Taper additional lift as global recovery, local fill and the brightest face channels approach their limits. Preserve the texture and clarity choices in 203 Guarded.
2. If a group has at least four initial detections and no face brush, require at least three distinct face locations to agree on the developed preview. Check contrast, color and luminance inside each face. Require at least two eligible locations before adding small editable dabs. Pack similar settings together and cap the total at 24 brush groups. A partial face mask can still miss people.
3. For dim, warm, high-ISO scenes, use available highlight headroom to limit exposure, shadow and highlight changes. Reduce excessive yellow and saturation in eligible face brushes. Flash bypasses the new adjustments. The new global exposure rule did not change EV on the 500 or the fresh 20, so its real-world benefit remains unproven.
4. Fit a bounded native color correction to Studio Y and Camera Raw renders of identical settings. Freeze the per-image matrix in the existing native XMP payload. Adobe reads the standard controls and brush edits. The private fit stays on the Mac.

### Reproduction and controls

Start with 203 Guarded. Pair registered native and Adobe samples from 91 prior non-flash files in 18 shoots, excluding the four evaluation shoots and designated newborn sets. Use only renderer outputs as targets for this new fit. The inherited model includes earlier personal training. Sample up to 500 common pixels plus up to 75 face pixels with seed 204. Balance shoots and frames, reserving 20% of each eligible frame's weight for faces. Fit three rounds of robust ridge regression to the RGB difference, conditioning on the camera, ISO, white balance and tone settings. Constrain neutral black and white. Hold out each shoot in turn and select the penalty from 0.01, 0.002 and 0.0005. At 0.0005 the average paired renderer gap fell from 4.671 to 4.580 and the face gap from 4.500 to 4.309. These folds informed model selection.

The initial stronger correction lost on the 500. Limit its response using a 125-color grid. Reduce strength for ordinary exposure and extreme tungsten. Store the fit under `calibration.render` and the opt-in fill version under `calibration.fill`. The saved inputs produced a byte-identical profile on refit. Freeze the profile and code before judging fresh predictions.

### Results

Mean ΔE76 per frame against a matched finished color export, lower is closer. Brightness rows use mean absolute L\* error. All results measure aligned previews. Face and skin regions are estimates. Different sets have different lighting and difficulty.

| Evaluation | 202 | 203 | 203 Guarded | 204 |
| --- | ---: | ---: | ---: | ---: |
| Development, native, 500 | 7.539 | 7.413 | 7.415 | 7.395 |
| Development faces, 459 | 7.871 | 7.659 | 7.652 | 7.604 |
| Development face brightness, 459 | 5.395 | 5.091 | 5.123 | 5.092 |
| At least 4 detections, 119 | 6.810 | 6.655 | 6.656 | 6.667 |
| At least 10 detections, 19 | 7.763 | 7.768 | 7.765 | 7.822 |
| ISO ≥800 and 204 below 4500 K, 38 | 10.286 | 10.237 | 10.240 | 10.179 |
| Fresh 20, native | 8.762 | 8.580 | 8.618 | 8.656 |
| Fresh 20, native faces | 11.501 | 11.783 | 11.746 | 11.684 |
| Fresh 20, native skin | 10.391 | 10.530 | 10.516 | 10.447 |
| Fresh 20, native face brightness | 5.968 | 6.212 | 6.155 | 6.094 |
| Fresh 20, native background | 8.778 | 8.528 | 8.576 | 8.633 |
| Fresh 20, Adobe | 7.500 | 7.582 | 7.517 | 7.516 |
| Fresh 20, Adobe faces | 11.069 | 11.630 | 11.357 | 11.314 |
| Fresh 20, Adobe face brightness | 5.584 | 6.204 | 5.993 | 5.908 |

**Development.** The three archived baseline scores reproduced exactly for every frame. Against Guarded, 204 improved 249 frames and lost 227, with 24 ties within 0.005. It improved the mean on 14 of 31 shoots. On the 19 most crowded frames, disabling only the renderer correction reduced whole-image error from 7.822 to 7.762 and face error from 7.912 to 7.843. On a separate replay of two earlier difficult groups, Adobe face brightness error fell from 11.13 to 7.70 and 5.66 to 4.46. The strong amber cast remained.

**Fresh test.** Five previously untested RAWs from each of four shoots outside both 203 tests, 12 Sony α7 III and 8 α7R II. Exclude 1,561 known hashes, earlier names and benchmark frames. Seal all 80 predictions before opening reference exports. All 20 distinct matches passed the pose checks and stayed in the test. The common area covered 74.6–93.5% of each comparison frame. Some shoots contributed other frames to historical development. This is file-level blinding for one photographer. It does not establish performance on new photographers or identify the software that produced the exports.

**Diagnosis.** Native face error improved over Guarded on 13 of 20 but whole-image error improved on only nine. In Camera Raw, 19 whole-image differences fell within 0.005 and one improved. Reopening 204 with only the native correction disabled isolates its effect. Enabling it reduced the gap to the same Adobe settings on faces from 6.472 to 6.306 and on skin from 5.901 to 5.744, while increasing the background gap from 5.875 to 5.893. Against finished edits, leaving out any one shoot preserved the direction of all three changes. In the worst reception scene both renderers raised room light far above the target. Next test a correction confined to supported people, stronger protection for dark event backgrounds and separate evidence for intentional church warmth versus unwanted amber casts. Use fresh shoots for acceptance.

**Checks.** All 80 packets preserved expected native and Adobe settings and camera and lens identifiers. All 20 candidate previews reopened pixel-identically in Studio Y. Verified original RAW, existing sidecar and reference hashes. The engine suite passed 1,117 tests with three fixture-dependent skips.

## Portrait 203

Two optional variants build on 202. The frozen 203 candidate measures the effect of the earlier brushes before predicting local light. The Guarded follow-up uses the same learned coefficients and limits the extra fill in haze and after strong recovery. Both use the calibrated Sony workflow. Neither changes the default or includes a new camera calibration.

### How to reproduce the fit

1. Rebuild 188, 200, 201 and 202 on the fixed 500 registered RAW and color-export pairs. Keep camera response, daylight gains, gallery corrections, brush geometry, global controls and skin response fixed. Verify all 500 scores per baseline against the previous records. This run matched exactly.
2. Exclude all shoots reserved for the first trial, related folders, known newborn sessions and flash. Of the 265 available frames in 18 shoots, 243 supplied usable pairs. No RAWs from the second trial entered this fit either. Rerender the 202 brush pass on the upright 480-pixel preview, with the same skin response. Measure each face separately. Use the core of an existing brush and require strong person coverage for faces, or clear background without skin for scenery. A missing or uncertain region keeps its earlier treatment.
3. Compare registered lightness in the corresponding painted region with the finished color export. Ignore clipped and poorly supported samples. For each corresponding pair estimate the exposure residual as `3 log2((L_target + 16) / (L_native + 16))` in the cubic range of CIELAB, take the median and limit to ±0.55 EV. This is a proxy for a rendered adjustment. The Adobe and Studio Y responses differ.
4. Fit two regularized linear regressions to 497 face and 309 background regions. Predict from lightness, separation, local and global contrast, color, earlier exposure, temperature, highlights and foliage. Give each shoot equal weight, each frame in that shoot equal weight and divide frame weight among observations of the same kind. Choose penalty and scale by leaving out each shoot in turn. Require a gain over zero greater than 1% in weighted absolute EV error. The selected penalty was 4 for both. Scale was 1.0 for faces and 0.7 for backgrounds. The fold errors of 0.264 to 0.252 and 0.284 to 0.254 EV informed model selection.
5. Keep the learned coefficients local. Reapplying the fit to saved observations reproduced both profile files byte for byte. Limit extra face and background corrections to 0.26 and 0.15 EV respectively and total brush exposure to ±0.46 EV. Suppress small moves below 0.015 EV and taper positive corrections near channel or luminance clipping. Only existing Face, Background and Foliage exposures can change. No added fill on flash, absent face brushes or absent person evidence. Preserve texture, clarity, brush locations and all global settings.

### Results

Mean error is ΔE76 against matched finished color exports over registered overlap, equal weight per frame. Face brightness means absolute L* error inside detected face regions. Lower is closer. These measurements assess processed previews. Full-resolution detail still needs review. The first 20 were selected using RAW thumbnails and exposure. All sidecar predictions were sealed before reference matching. Confirm correspondence inside the photographed people independently of the static background.

| Evaluation | 188 | 200 | 201 | 202 | 203 | Guarded |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development, native, 500 | 7.955 | 7.631 | 7.621 | 7.539 | 7.413 | 7.415 |
| First 20, native | 7.375 | 7.086 | 7.028 | 7.036 | 6.942 | 6.917 |
| First 20, Adobe | 6.592 | 6.610 | 6.527 | 6.599 | 6.373 | 6.377 |
| First 20, native face brightness | 5.722 | 5.763 | 5.753 | 5.744 | 6.027 | 5.514 |
| First 20, Adobe face brightness | 5.160 | 5.582 | 5.551 | 5.551 | 5.803 | 5.140 |

203 improved the native mean on 22 of 31 development shoots. It improved 258 frames, worsened 163 and tied 79 within 0.005 ΔE76. Four different galleries supplied the first blind 20. Other pictures from those shoots exist in the development benchmark. The new lighting fit excluded them. Studio Y improved seven, worsened ten and tied three against 202. Adobe improved nine, worsened eight and tied three. Both averages still led after removing the largest individual gain in each renderer.

**Guarded is a replay on those first 20.** Added fill helped some backlit family groups yet raised average face brightness error. To reduce double compensation, taper positive face lift where the face already has substantial fill, little shadow structure or high lightness. Reduce background lift after deep global recovery. The replay reduced face brightness error in both renderers. Development face error averaged 7.652 versus 7.659 on 203 and 7.871 on 202. Guarded reduced the number of development face regressions from 172 to 97 of 459 measurable frames. Two difficult group images still received no new face corrections even with detections. A face box by itself does not establish safe brush coverage.

### Separate Guarded trial

Freeze both profile and guard before opening the next finished exports. Exclude 1,541 known fingerprints, prior sidecar names and all six trial shoots from the new lighting fit. The next 20 feature ten outdoor single portraits and ten family-session photos from two more galleries, with no overlap with the first 20 or the 500-pair benchmark. Older white-balance calibration saw other RAWs from both shoots. The original personal model's entire training history is unknown. These are blind file predictions within one photographer's Sony α7 III archive. They do not establish performance on a new photographer. The two trials used different frames. Compare each candidate with the controls in its own trial.

| Mean error, second 20 | Native 202 | Native Guarded | Adobe 202 | Adobe Guarded |
| --- | ---: | ---: | ---: | ---: |
| Overall | 6.919 | 6.999 | 5.909 | 5.789 |
| Face | 5.846 | 6.028 | 5.577 | 5.590 |
| Face brightness | 3.821 | 4.102 | 3.705 | 3.715 |
| Skin | 6.277 | 6.390 | 5.749 | 5.759 |
| Background | 6.572 | 6.708 | 5.822 | 5.703 |
| Reds | 9.250 | 9.177 | 7.210 | 7.106 |
| Highlights | 5.563 | 5.529 | 5.050 | 4.945 |

Compared with 202, Guarded improved seven native frames, worsened nine and tied four. Adobe improved eight, worsened eight and tied four. Removing the largest Adobe gain leaves a mean advantage of only 0.005. The skin and face results do not justify switching. One occluded face needed visual verification of the matching pose. Retain the frame for whole-image results and treat automated face regions as approximations.

Keep 202 as the comparison baseline and both 203 variants opt-in. Prioritize native shadow and skin response at the same XMP settings, false face detections and missing mattes in large groups, and uncontrolled orange venue lighting. Validate any future change on separate shoots with different cameras and photographers. Private artifacts remain outside the repository. The local archive holds observations, fit settings, replays, sidecars, registered measurements, and future exclusions for 1,561 RAW fingerprints.

## Portrait 202

The private batch profile adds a camera-neutral fit, a check against an unstyled native preview, limited highlight and contrast recovery, and separate color for warm backgrounds. It inherits 201's exposure and gallery model, 200's face and region brushes and 188's calibrated controls. No newborn-specific model was added. The installed app and active personal model have not changed.

### Learning camera balance

1. Work from temporary RAW-only copies of earlier photographs. Record the camera model, the four as-shot gains and the three daylight gains. Pair them with temperature and tint read from a local Camera Raw default development. A gain ratio alone can be ambiguous. Different sensors reporting the same model have different daylight triplets.
2. For each camera, subtract the log of the daylight triplet from the log of the as-shot gains, repeating the green daylight value. Use red minus blue and red plus blue minus both greens as two coordinates. Fit reciprocal Kelvin and tint with a small regularized polynomial. Include the cubic term only with enough samples. Keep the fitted coefficients and the range of the inputs. Leave the original engine estimate intact for older profiles.
3. Use 149 pairs from 30 earlier shoots. In leave-one-shoot-out checks, 145 fell within the calibration limits. Median absolute temperature error relative to Camera Raw dropped from 878 K to 13 K on those frames. Median tint error dropped from 3.18 to 0.34 units. This measures sensor conversion accuracy. The photographer may prefer a different creative white balance. Inputs, rebuild instructions and coefficients stay outside this repository.
4. For 202 only, consult the fitted neutral after the existing style prediction. Increase trust when a strong tungsten mismatch or extremely warm skin agrees with indoor lighting. A well-lit stage can be bright even under tungsten. Avoid removing deliberate warmth from daylight or sunset scenes. Reduce trust when a dark face requires substantial recovery. Missing or out-of-range readings and flash retain the prior settings.
5. Compare unstyled native lightness against the proposed portrait, including face and highlight measurements. Back off positive exposure, contrast and whites selectively. Preserve texture and clarity. For golden backgrounds, select warm interior points away from skin, clothing, foliage and sky. Use editable feathered background brushes in XMP. This reference is an estimate available before writing sidecars. Camera Raw is used for validation and calibration, never required at prediction time.

### Development and guardrails

All three earlier native baselines reproduced their historical scores exactly on the same 500 registered pairs from 31 shoots. This set informed development. An initial broad highlight adjustment increased error to 7.627. A narrower version reached 7.581. More aggressive tungsten correction produced an individual regression of 11.74. Protecting heavily lifted subjects and declining out-of-range camera readings reduced the largest regression versus 201 to 1.04. The final mean improved in each of the six measured scene categories.

Compared with 201, 107 frames improved, 124 worsened and 269 were within 0.005 ΔE76. At a one-unit margin, 18 improved and one worsened. Mean error fell on 21 of 31 shoots. On two earlier reception examples the same Adobe pipeline improved from 22.78 to 10.05 and from 15.50 to 2.26. These cases informed the design and are excluded from the fresh result.

### Five-shoot comparison

A first draw contained newborns in family sessions and was retired in full. The next draw excluded 1,454 known RAW fingerprints and 2,545 older XMP basenames. Six wedding frames lacked a reliable export match. The same walls and furnishings can align across poses. Check tentative correspondences around detected faces before filtering outliers. When there are too few, inspect the pose and full image. A separate reserve pass used the frozen code and profile to complete the 20. Store each original prediction lock and batch membership. The published figures count every accepted pair, including detail shots. No reference edit entered prediction.

The final 20 frames span five shoots outside the new sensor fit. Other frames from three of them are in the development set. The original personal model's shoot coverage is uncertain. This is a blind prediction test within a single photographer's archive. The references are matched finished color exports. Compare only registered overlap and weight every frame equally. No flash fired. Of 20 new camera-neutral estimates, 18 qualified with a median absolute error of 9.43 K and 0.37 tint units against Camera Raw. Two deferred to 201.

| Mean ΔE76, lower is closer | 188 | 200 | 201 | 202 |
| --- | ---: | ---: | ---: | ---: |
| Development, native, 500 | 7.955 | 7.631 | 7.621 | 7.539 |
| Fresh, native, 20 | 8.303 | 8.092 | 8.071 | 7.938 |
| Fresh, Camera Raw, 20 | 8.258 | 7.961 | 7.866 | 7.711 |
| Face, Camera Raw, 16 | 8.380 | 7.684 | 7.652 | 7.652 |
| Skin, Camera Raw, 16 | 7.579 | 7.120 | 7.027 | 7.027 |
| Background, Camera Raw, 16 | 6.636 | 6.392 | 6.224 | 6.332 |
| Highlights, Camera Raw, 20 | 7.415 | 7.242 | 7.126 | 7.065 |
| Reds, Camera Raw, 18 | 8.119 | 7.864 | 7.750 | 7.503 |

Keep 202 optional. Against 201, Studio Y won five and lost five. Camera Raw won two and lost eight. Ten tied in each. One gym still life accounts for the whole average lead. Removing it changes 201 versus 202 to 7.885 versus 7.905 in Studio Y and 7.679 versus 7.747 in Camera Raw. Both wedding recipes stayed the same as 201. Future tests should separate details from portraits, recover dark subjects under backlight and confirm cast handling without shifting neutral materials or warm backgrounds. Require fresh galleries and independent photographers before generalizing.

## Portrait 201

The private 201 profile extends 200 with an optional exposure model. Start with 188's calibrated global settings. Keep the 200 face and region brushes, sensor correction and preview calibration. Apply a limited portion of 200's global exposure adjustment when bright faces, scene highlights or low ambient light support it. Retain the photographer's texture and clarity settings. Older profiles do not enter the new exposure or gallery paths.

### Learning exposure from prior renders

Fit the change in lightness from earlier Camera Raw renders to the photographer's finished color exports. The training pool has 100 frames from 17 shoots across revisions 185–188 and 200. Each shoot has equal influence. The face region carries more weight in tight portraits. A 16-input correction failed to beat leaving the prior alone. The selected two-input fit anchors ordinary portraits at zero learned change. In leave-one-shoot-out selection, the weighted lightness error fell from 5.94 to 5.70. This is model selection on prior examples. The private fit inputs and rebuild script reproduced the final profile byte for byte.

Use the largest detected face to estimate framing. Limit lift as skin or highlights approach clipping. A missing face alone never triggers atmospheric darkening. Require a person in context, a lit background, warm color and daylight exposure evidence. This cannot infer artistic intent reliably. On two **training** examples, a close-up improved from 14.36 to 13.55 ΔE76 in Adobe and a wide portrait facing away improved from 20.96 to 16.09. Both still need adjustment.

### Keeping a sequence consistent

The batch launcher meters nearby RAWs before writing edits. It compares timestamps within 150 seconds, camera identity, lens, face count and scale, light, color and exposure metadata. Missing time or flash bypasses matching. Correct the suggested exposure difference for changes in camera EV and use a bounded median of comparable neighbors. Corrections never feed into later frames. Each adjustment is limited to ±0.095 stops. On the 500-frame development set, 79 photos qualified. Re-rendering these without the adjustments gave a paired comparison across 54 overlapping pairs. The sparse blind test is separate from this gallery check.

### Six-shoot blind comparison

The first batch cleared the fingerprint check. Three names also appeared in legacy sidecar folders for the same shoots. Retire all 20 from blind evaluation. With the model unchanged, select a replacement set from six other shoots by exposure strata, excluding 1,414 RAW hashes and 2,242 older sidecar basenames. Lock 188, 200 and 201 predictions before matching the existing color exports. Other frames from the same shoots appear in the 500-pair benchmark. The earlier personal model may also know the shoots. These are held-out frames from one photographer, not independent photographers or wholly unseen galleries.

| Mean registered error, lower is closer | 188 | 200 | 201 |
| --- | ---: | ---: | ---: |
| 500 development frames, Studio Y | 7.955 | 7.631 | 7.621 |
| 20 fresh frames, Studio Y | 10.46 | 9.93 | 9.93 |
| 20 fresh frames, Adobe | 10.01 | 9.47 | 9.43 |
| 16 face regions, Adobe | 10.30 | 9.77 | 9.79 |
| 18 backgrounds, Adobe | 8.79 | 8.26 | 8.19 |
| 20 highlights, Adobe | 8.33 | 8.15 | 8.05 |

In Adobe, 201 won 13 of 20 against 188. Against 200 it won eight, lost nine and tied three within 0.005. The sample included 16 α7 III and four α7R II captures, including two wedding details. No flash fired. Keep the installed model unchanged. The three-profile benchmark launcher and all private materials remain outside the source tree.

### Follow-up experiments

After scoring, render eight cases with camera white balance, a 0.45-stop exposure change, and both together. Keep the remaining settings and masks fixed. On a reception portrait, switching only white balance from the predicted 4301 K and +7 tint to the camera's 3250 K and −2 reduced error from 15.50 to 3.23. The same policy worsened two other reception frames. Adding 0.45 stops to two newborn frames reduced error from 7.34 to 2.26 and 16.85 to 7.90. These 24 diagnostic renders are excluded from all benchmark scores. Test confidence in the camera's neutral balance and subject exposure against pale backgrounds on new photographs before changing the model.

## Portrait 200

This opt-in Sony candidate uses the same personal model and optical calibration as 188. Its name identifies a revision. The batch launcher runs the calibrated RAW-only path and writes new XMPs to an empty destination. It never switches the installed app profile.

### Building and reproducing the profile

1. Keep six new shoots out of the fitting and regression pools. Exclude all previously tracked RAW hashes. Use the 80 retired examples from 185–188 plus 119 additional registered pairs for the style changes. Fit against finished color exports in aligned image regions. The older personal base has its own history, so we cannot guarantee it has never seen these shoots.
2. Use `portrait_scene.describe` to calculate 26 inputs including light percentiles, face separation, cast, foliage, ISO, predicted exposure and white balance. The lighting scores combine flash metadata with backlight, golden light, interior, shade, overcast and ordinary daylight cues. The dominant score selects a few safeguards. These are estimates. Real flash still needs a dedicated set.
3. Fit robust regressions with equal shoot weighting and choose regularization by leaving one shoot out at a time. Learn scene and background changes on 199 examples from 17 shoots, with usable face samples on 154. Separately estimate the native midtone response from 80 matched native and Adobe renders at identical settings. Store the coefficients under `calibration.scene_model` on a copy of 188. The private archive includes the fit inputs and a rebuild script. Rebuilding reproduced the saved profile exactly.
4. Use `calibrated_portrait.recipe` for both the batch tool and benchmark. Meter each usable face separately, taper exposure near bright skin and retain the prior texture and clarity controls. Guard edges before placing local corrections. Bright neutral fabric, upper-frame sky and foliage are color and position estimates. Inspect pale walls and white clothing for false matches. The editable controls travel in Camera Raw XMP. Native response metadata is for Studio Y only.

### Fixed development benchmark

Keep the local RAW and reference path index private. `portrait_benchmark.freeze_suite` pins content fingerprints and shoot membership. `regression` rejects missing or duplicate rows, changed pairs, weak registration and incomplete measurements. A small change within 0.005 ΔE76 counts as a tie. The local benchmark launcher creates temporary RAW-only batches, verifies original and target hashes and writes a new paired scorecard. A five-frame replay from source reproduced the initial scores exactly.

Across 500 historical pairs from 31 shoots at 520 pixels long edge, the first attempt increased mean error from 7.955 to 8.113. Adding the extra fit examples and limiting corrections brought it to 7.631. 303 improved, 192 worsened and 5 tied. 19 shoots improved. Mean face error went from 8.15 to 7.94 on 459 frames. This benchmark informs tuning and cannot measure independent generalization or full-resolution detail.

### Locked 20-frame comparison

Select by exposure strata using seed 200. Exclude the 1,374 tracked RAW fingerprints. Lock both versions' predictions before matching the photographer's existing exports. Score all frames on common registered pixels, weighting each image equally. The four panels show Camera Raw defaults, Studio Y reopening the 200 XMP, Camera Raw rendering the same XMP, and the finished export. Its original editing application is unverified. Render 188 in both engines as paired controls. The test contains 19 α7 III and one α7R II captures. No flash fired.

| Lower is closer | Frames | 188 | 200 |
| --- | ---: | ---: | ---: |
| Native vs finished ΔE76 | 20 | 8.15 | 7.92 |
| Adobe vs finished ΔE76 | 20 | 7.36 | 7.45 |
| Native vs Adobe ΔE76 | 20 | 4.37 | 4.02 |
| Native skin color distance | 19 | 4.17 | 4.01 |
| Native face lightness error | 18 | 4.98 | 5.17 |
| Adobe background lightness error | 20 | 6.43 | 6.74 |

Native and Adobe renders moved closer together on five of the six shoots. Against finished exports, three shoots improved in Studio Y and four improved in Adobe. Resampling six whole shoots with replacement gave changes on both sides of zero for each renderer against the photographer's edits. A rerun from the source RAW copies reproduced the predicted settings and native rendering controls on all 20 files.

We swapped just the mask groups for another 40 Camera Raw renders. Adobe face error was 7.11 for 188, 6.82 with 200 masks alone, 7.51 with 200 global settings alone and 7.07 for full 200. The best face combination still scored 7.40 overall. Keep 188 for Adobe delivery. Diagnose global brightness and background density before another independent test. Never count the swaps as fresh predictions.

## Selective portraits 187 and 188

These are private, opt-in profiles for the same calibrated Sony bodies and lenses as 186. Use the batch workflow under 184 with the matching personal base. Use a new folder for output. Keep the local profile, RAWs, proofs, reference exports, alignment samples and Adobe metadata outside the repository.

### Building the profile

1. Start with the 186 camera response, lens map, personal controls and exposure model. For 187, register older native previews to Camera Raw renders of identical settings. Use 32 of the previous 40 development frames with at least 40 face-center samples. Convert both sets of samples to display sRGB. Fit `portrait_color.fit` with one native array, Adobe array and settings dictionary per frame. Store its result under `calibration.portrait_color`.
2. Weight each frame equally. Fit four robust ridge passes with midtone, brightness and red and blue differences from green. Condition on temperature and tint. Freeze a bounded 4 by 3 matrix per image. Limit the native response to painted face areas with a soft chroma gate. Keep the appearance of the photographer's finished exports separate from this same-settings calibration.
3. Measure local exposure, temperature, tint and saturation independently on four retired RAWs. For each new portrait, measure the center of each resolved face within a confident person matte. Use a bounded local temperature, tint and saturation adjustment. Require a brighter environment and headroom for a lift. Protect even unresolved face rectangles and uncertain matte boundaries from the background controls. Separate green foliage, blue shade and remaining midtones. Skip selective paint when a person cannot be separated.
4. For 188 enable `calibration.adaptive_exposure` and store the calibrated α7 III camera-to-linear-sRGB matrix under `calibration.sensor_space` keyed by camera model. Use a supported development RAW to obtain the matrix. For extreme magenta as-shot gains only, check normalized sensor red times blue against the requested tint before applying a bounded transform in linear light. Preserve other bodies and unmeasured cases. Ease background darkening on frames already requiring substantial exposure recovery. Protect bright neutral backdrops. A separate recovery rule reduces contrast for deeply underexposed subjects with highlight headroom.
5. Write local adjustments as normalized sensor-space Adobe brush dabs. No external AI mask cache is required. A native-only response is stored separately in the stamped XMP metadata. Adobe uses its own renderer. The earlier four-element exposure strokes still read unchanged. Import the sidecar with a separate RAW copy to compare the two. Never replace the photographer's existing XMP.

### Checking the result

Lock predictions and model hashes before decoding the photographer's reference pixels. Compare the default Adobe develop, a native reopen, the same XMP in Camera Raw and a matched existing Lightroom color export. Validate capture metadata, registration, brush readback and original hashes. Report equal-weight per-frame averages over aligned common areas. ΔE76 includes both brightness and color. Report absolute L* error and a*b* distance separately. Use identical masks within a pass and require more than 40 valid pixels for a region. The masks are estimates.

The first 20-frame group was retired for diagnosis. Two Camera Raw renders per applicable frame removed face color or background exposure separately. The second group used different captures, including six shared shoots and one additional shoot. The final native preview adjustment followed scoring. Its exposure response was measured on 19 backgrounds from the first group. Preserve both the blind result and the replay. The next validation needs unrelated shoots and additional camera bodies.

## Calibrated portraits 185 and 186

Use the local command described under 184 with a version 2 calibrated profile and its matching personal base. The original model stays active. A batch checks the supported cameras, lenses and radial maps before predicting. Profiles 185 and 186 are opt-in. Older releases do not know how to reproduce the new native rendering.

### Separating the renderer from the edit

- Start with aligned, uncropped pairs at the same Develop settings. Fit a shared nonlinear correction for shadow and highlight transitions, chroma, saturated channels and local brightness. Condition only the lower-order terms on camera, lens, white balance and tone settings. Each frame has equal weight. Fit robustly and select regularization by four interleaved folds across 127 pairs. These folds select the model. Reserve other shoots to check it.
- Fit a separate radial correction using landmark displacements normalized by the sensor diagonal. Evaluate held-out frames on each supported camera and lens. Require sufficient coverage near the edges. Apply the warp after paint strokes and before cropping. The fit approximates geometric displacement and does not implement Adobe's lens or chromatic aberration profiles.
- Freeze 36 RGB coefficients per channel and three radial coefficients in the native XMP field. Retain the 14-term path for older files. A changed Develop stamp invalidates the native transform. Adobe uses its own camera and lens treatment. Keep the private models, sample locations and proofs local.
- Reopen the predicted XMP in each renderer. To isolate rendering, substitute the older camera response and remove the new warp on a copy of the decoded adjustment data. Keep exposure, white balance, crop and strokes identical. Measure both native versions against the same Camera Raw rendering. To measure editing accuracy separately, compare each full pipeline against the photographer's actual finished export.

### Difficult lighting

Meter a reduced preview in the original calibration space. Combine aperture, shutter and ISO with a person matte, face brightness, subject highlights, upper-frame brightness and background level. Estimate exposure and temperature residuals for sun and shade from the existing calibration pool. Develop from linear data again when controls change. The old and new camera responses never stack.

Version 186 adds bounded adjustments for severe backlighting, cool open shade and bright amber room light. Require resolved face and subject evidence before invoking these adjustments. Clip changes to the supported Develop range. A dark outfit alone is insufficient to lift a subject. The corrections are heuristics on top of a learned profile. They cannot establish intent for a silhouette, a theatrical color cast or a clipped exposure.

The first 20 frames informed the revision. Preserve that comparison and label subsequent replays of those frames as development results. Freeze the next 20 before opening reference pixels. Check RAW identity, capture-time separation and reference matching. Compare against actual Lightroom color exports at common coverage. Different frames from familiar events cannot validate a different photographer's style.

## Calibrated portrait 184

This optional local profile uses the existing personal model. From the engine directory run `python -m scripts.portrait_studio PROFILE.json RAW_FOLDER NEW_DIRECTORY` with a calibrated profile. The command works on temporary copies, requires a matching personal base, and checks every Sony body and lens against the fit before generating output. Use a separate review catalog and copies of the RAWs when opening the results. Calibrated runs produce a reusable profile and XMPs only. The browser workbench below applies to earlier profiles.

1. Match historical Develop settings to color exports. Set aside complete test identities and their temporal neighbors before fitting. For the native calibration, align uncropped renders of the same frame at identical Develop values. Fit bounded color and radial brightness residuals by camera and lens. The four interleaved validation folds averaged 10.49 before correction and 7.00 after. These folds do not measure performance on new photographers.
2. Meter ambient and subject light, white balance, contrast and camera metadata. Choose the mix of personal prior, robust regression and fixed value separately for each control by withholding each training folder in turn. The new fit retained texture and clarity at −10, vibrance at +5 and saturation at −5.
3. Keep Adobe Color over Adobe Standard with automatic lens correction and lateral chromatic aberration correction for Adobe. Omit the previous compensating RGB curves. Place native-only calibration in the Studio Y namespace. Use separate editable paint strokes for subject, background and face light when justified. They contain private location data. Test every group in Camera Raw against a version with its adjustment removed.
4. Freeze hashes for the profile, training list, RAWs and predictions. Check against prior tests. Compare Adobe defaults, native Studio Y, the same XMP in Camera Raw and a reconstruction of the recorded Lightroom edit. Check that the catalog Develop digest matches an export history entry and that the reconstruction matches the actual export. Align the common areas and report mean per-frame ΔE76 on lightly blurred, 760-pixel sRGB previews. Preserve errors for faces and reds separately. The private archive contains sampled colors and a score replay script. Keep all proofs, records, model weights and file identities outside the source tree.

## Use a profile

1. Open **Profile Studio.html**. Choose a photo in the strip or press the left and right arrow keys. Compare **Previous**, **Retrained** and **My edit**.
2. Start with one change. Highlight warmth adjusts the red and blue curves near their bright ends. Red channel changes the balance of reds across the image, including faces. Midtone light adjusts all channels through the middle of the tone range. Contrast separates the darker and brighter tones. Double-click a slider to reset it.
3. Check bright skin, a white dress, dark hair and a strongly colored object on multiple frames. Midtone light affects everything of similar brightness. Profiles 174 and 178 guide global curves with face measurements. Regional profiles add separate local corrections.
4. Name the variant and choose **Save profile** to download a JSON file with dials and model coefficients. **Open profile** reopens variants based on the same model. **Export photo XMP** writes an editable sidecar for the selected RAW. Preserve existing Lightroom edits by keeping new sidecars separate.
5. For a new batch on the research Mac, open **Apply to Sony RAWs.command** beside the page. Choose the JSON, a source folder and a private local destination. Each run creates a folder containing the XMPs and a new workbench. The original profile version and development checkout must be available. The launcher uses macOS folder pickers. An equivalent command from the engine directory is shown below.

```sh
.venv/bin/python -m scripts.portrait_studio PROFILE.json RAW_FOLDER NEW_OUTPUT_DIRECTORY
```

The runner reads top-level ARWs, skips adjacent sidecars and uses a temporary library with a copy of the personal model. Allow scratch space for the RAWs and preview cache. The engine rejects existing non-linear develop curves to avoid replacing someone's custom curve. A completed batch has a JSON profile, XMP folder and private HTML preview for up to 16 frames. The browser approximates dial changes with channel lookup tables. Confirm final rendering in Lightroom. Do not install JSON as an Adobe preset.

## How the model is made

The starting point is the photographer's personal edit model. This pass refits the finish on top of that model. The original Lightroom slider estimators, camera calibration and geometry logic remain in place.

1. Split by shoot and capture date before scoring. Keep test dates out of both the personal model and finish training. Check RAW hashes and record the sample seed. Use only approved local files.
2. Render a baseline from an isolated RAW import with the intended base profile. Use the same engine and intensity for training and evaluation. Register the camera preview against finished color exports by image content. Require a clear match with features spread across the frame. Renamed files, adjacent frames and alternate black-and-white exports can otherwise contaminate the pairs.
3. Align the baseline to the approved export with a robust scale, rotation and translation fit. Use the common visible area. Ignore borders and downweight extreme differences. Require enough matches and reject weak or ambiguous pairs.
4. Build a 16-value scene vector from light percentiles, contrast, bright area, color spread, highlight color balance, detected face light and the baseline exposure, temperature, tint, contrast, shadows and highlights. These inputs are available at prediction time. The filename, date and target edit are excluded.
5. Render a second probe at +12 vibrance and +5 saturation. Each training row in `aos_engine.portrait_finish.fit` contains a shoot ID, the vector and an N×13 registered sample array. Columns are pre-calibration RGB, profile RGB, probe RGB, finished RGB and a face-region flag. The colors are in the range 0 to 1. Use at least 24 matched photos from three sessions.
6. Fit a robust, smooth per-photo response to the probe and three channel curves at 0, 40, 88, 136, 182, 220 and 255. Give extra weight to bright areas, red subjects and skin-like pixels within face regions. Fit a regularized regression from scene features to those responses, giving each shoot the same total weight. The stored coefficients and normalization values contain no images or face coordinates.
7. Keep curve endpoints fixed. Bound changes to avoid crossed points. The second candidate reduces highlight shifts on already warm or bright images. The four signed dials apply additional bounded offsets. Export the original prediction with updated vibrance, saturation and RGB curves. Preserve geometry, detail settings and the nested Adobe look. Save the model version, parameters and training provenance privately.
8. Before opening test references, freeze all predictions and sidecars and record hashes. Match the finished images separately. Show failures alongside successes. Compare another set of untouched sessions after any rule change.

## Subject-aware finish · experiment 174

The input remains the original RAW. In this experiment **Previous** means the highlight-protected finish from 171 over the personal model. The new stage uses an upright, uncropped 480-pixel preview of that edit, six develop settings, ISO and face detections. The preview is a model input only. The XMP contains editable point curves. Crop, angle, detail and base exposure are preserved.

1. Include earlier evaluation pairs in development only after retiring those trials as independent evidence. Fit on 175 registered color pairs from 16 shoots. Exclude two failed registrations. No new test targets enter training.
2. Sample corresponding colors from the original render, the protected finish and the reference at registered points. Fit robust per-channel corrections with smoothness penalties on five interior knots. Give additional weight to lighter pixels and central face regions. Balance shoots and choose regularization by leaving a whole shoot out at a time.
3. Predict the corrections from 27 features including shadow fraction, bright background, red-channel saturation, highlight and midtone casts, facial luminance and its relationship to the surroundings. Limit net lift near white. Keep curves monotone with fixed endpoints and preserve the trained shape when all manual dials are zero.
4. Separately evaluate whether individual exposure adjustments help. Fit a residual model on 303 face measurements using scene estimates from fits excluding the subject's shoot. These are observations, not unique people. Reject small or weak regions, suppress overlaps and limit the exposure change. Save only learned coefficients and normalization statistics in the profile.
5. In the recommended JSON, `localExposure` is false. Setting it to true at workbench generation enables experimental editable exposure radials. The XMP then contains location and size information. Treat it as private. The engine maps preview positions back to sensor coordinates and applies its own exposure approximation on reimport. It refuses to add masks over an existing correction group. See [community notes on XMP corrections](https://github-wiki-see.page/m/LrGenius/LrGeniusAI/wiki/Dev-AI-Edit-XMP-Findings). Verify positioning, feathering and exposure in Lightroom before any production use.
6. For the private comparison CSV, sort by set. New portrait shoots and previously unseen wedding frames are distinct evidence. Replays have already informed development. Blank scores mean missing measurements. In the research JSON, suffix 0 is the previous profile, 1 adds experimental local exposure and 2 is the recommended face-informed global correction.

## Backlight recovery · experiment 178

This optional profile builds on the 174 render. **Previous** in the workbench shows that earlier edit. The first column of the comparison sheets is the camera's embedded preview, which includes camera processing. The middle is the Studio Y edit. The right is the existing finished export. Unpaired wedding sheets instead show camera, 174 and 178. Training replays are labeled separately. Only the comparison images contain pixels. The deliverable photo edits are XMP sidecars.

1. Take the original 174 predictions and their registered, approved color references. Retire these frames from blind evaluation. Compute robust lightness differences in five overlapping tonal bands plus two estimates of red versus blue drift. Give extra weight to central face pixels. Fit with equal total weight per shoot and select regularization by leaving one shoot out at a time.
2. On a new RAW, measure the upright 174 render at 480 pixels. Compare the surrounding light, central shadows and the range of facial lightness. Keep the existing edit if there is no usable face, if nearby faces differ greatly, or if a pale backdrop is the only evidence. Preserve the endpoints of the curves and taper the lift approaching white. Limit the additional color when reds are saturated.
3. Store the coefficients under `subject.backlight` in the local profile. Keep `localExposure` off. Recovery adjusts global RGB curves, vibrance and saturation. It leaves exposure metadata, detail and geometry intact. Existing 174 profiles have no recovery block. A raw-folder run starts from the original profile and recalculates each step.
4. The private CSV separates first trials, new frames, high contrast and unscored weddings. Additional recovery means 178 changed the 174 settings. Score the camera preview only where it aligns to the same subject and covers at least 90% of the sampled region. In the 178 research JSON suffix 0 means 174, 1 means 178, and 2 means the camera preview. Use the labeled CSV for comparison across experiments.

## Regional portraits · experiments 179 to 181

The workbench compares **Previous** (178) to the new profile. The four browser dials remain global. To inspect the three local masks and the red mixer, use the XMP. Keep it in a separate test folder. Never replace an approved sidecar to preview a candidate.

1. Start from 178 using the full personal edit, including the earlier face-informed curve and backlight pass. Import isolated RAW copies with no sidecars. Resolve orientation before estimating masks. Use Apple Vision on a 480-pixel preview for the person matte. Limit skin estimates to detected faces inside that matte. Skip the regional step if foreground and background cannot both be measured. Missing skin or red samples disable those respective adjustments.
2. Align the previous render to each approved color export. Use the corresponding visible pixels to estimate separate exposure errors for the person outside the face, the background and face skin. Fit face temperature and tint and red hue and saturation against a* and b* differences using small simulated control changes. Face color has a local mask. The red mixer is global and may also affect red skin, lips and clothing.
3. Fit four regularized models with `region_profile.measurements` and `region_profile.fit`. Supply a stable shoot ID, registered render and target samples, normalized sample coordinates, preview, six develop values, ISO and masks. Combine batches from the same event under one ID. Give each shoot equal total weight, choose the penalty by holding out whole shoots and save the result under `subject.regions` alongside `subject.backlight`. The model contains coefficients and summary statistics. Store it privately.
4. Version 1 used median exposure ratios. Version 2 gives midtones more weight than very dark clothing, limits background lift near white and subtracts the final subject adjustment from the desired face adjustment. Face EV in the CSV is **additional** to subject EV. Keep global exposure, white balance, texture, clarity and crop from the previous edit.
5. Lock each XMP and record its hash before matching the test exports. The CSV uses separate columns for the camera preview, 178 and each regional candidate. Subject and background brightness are absolute L* errors inside the high-confidence person and background areas. Skin color and red color are distances in the a*b* plane. The red-axis score excludes enlarged face boxes. Independent face checks use central ellipses and reference color limits. Missing measurements are blank. Count unmatched photos separately. A test frame used later for fitting is retired from blind evaluation.

For 181, use `region_profile.combine` with the 180 person and skin fits and the 179 background and red fits. The choice followed the 180 comparison. The same comparison showed low red-axis values on average across all seven shoots. A manual calibration adds up to seven saturation points to the red mixer and fades out on already saturated reds. Background lift tapers with the fraction of bright pixels. Use a separate frame set for validation. The 180 results cannot be counted as blind evidence for this combination.

**Interoperability.** The Studio Y development engine recomputes its own soft masks on import. The XMP describes a subject selection, an inverted subject and face skin, plus red mixer settings. No bitmap or face coordinates travel with these regional controls. Adobe tools may need to regenerate the AI selections and can render different results. See the [independent Camera Raw mask notes](https://github-wiki-see.page/m/LrGenius/LrGeniusAI/wiki/Dev-AI-Edit-XMP-Findings). Check the masks in Lightroom before delivery. Studio Y comparisons do not validate Adobe rendering.

## Scene color · experiments 182 and 183

This profile starts from 181. The **Previous** workbench image includes the prior regional edit. The final sidecar contains the new curves, the red mixer and the existing regional controls. The installed profile stays unchanged. Keep the JSON alongside the private workbench.

1. Build an index of approved RAW and finished color pairs from earlier experiments. Exclude the new test shoots, file hashes and dates before fitting. An older model may already know other frames in a test shoot. Separate those from previously unrepresented dates. Ignore adjacent XMPs during prediction.
2. Recreate the base edit in Studio Y. Register the approved export with the base render. For each aligned pair, pass the group ID, registered RGB arrays, normalized coordinates, 480-pixel preview, camera settings, masks, 181 regional controls and prior RGB curves to `scene_color.measurement`. Balance shoots so a large wedding does not dominate.
3. Learn separate corrections at five interior points for each channel. Use corresponding pixels for color and a blend of corresponding luminance and matched brightness percentiles for tone. Fit red hue and saturation from the remaining difference after estimating the curves. Ignore face skin in this calibration. The actual red mixer is global.
4. Use `scene_color.fit` to select the regression penalties by holding out each shoot in turn. Compare eight combinations of tone, color, highlight warmth, contrast and red correction with 181 on development folds. Penalize worse face accuracy and increased near-white area. These are approximate development scores. The blind comparison uses actual Studio Y renders.
5. Save the chosen gains and coefficients under `subject.sceneColor` with the original `subject.regions`. Limit extra contrast to flatter images. Protect deep shadows and bright faces, reduce added warmth where highlights are already warm, and handle a broad amber cast separately. Keep curve endpoints fixed and all channel curves increasing. On a measurable face, simulate the response of exposure, temperature and tint to compensate for changes the new curves and mixer would cause. Aim for the previous prediction on that face. Recompute masks on the corrected preview as on XMP import.
6. Freeze the sidecars, model, earlier fit and prediction manifest before matching test exports. Record any ambiguous matches as unscored. Report absolute error in L* standard deviation for contrast and b* error for highlight warmth. Score difficult settings separately using ISO at least 800, exposure adjustment at least +1.15 EV or white balance at or beyond 3800 K or 7400 K. These thresholds identify a proxy group and can miss individual lighting problems. Review the comparisons before adopting a profile.

For 182, all 444 registered pairs contributed to the curve fit and 398 met the red-calibration criteria. The initial candidates failed the development check for faces. Compensating face light and color before selecting gains allowed a candidate to pass. For 183, 70 first-pass portrait matches joined the training set. One additional frame did not align reliably to the earlier render. The 41 first-pass wedding matches remained outside this fit. The resulting curve fit uses 514 examples from 23 shoots and the red fit uses 468 examples. Both profiles preserve the base calibration.

**Sony highlight repair.** Two earlier wedding frames showed magenta in clipped windows. All three sensor channels had reached white. The as-shot white balance and camera matrix then suppressed green. Studio Y now blends these pixels toward neutral only when all three sensor channels are at or near their limits and green has collapsed. Existing offline linear data remains readable. Connected Sony originals get a revised cache key for the corrected render. This fix is in the RAW decoder. Adobe readers use their own decoder. The original scores and before-and-after repair replays are separate. The second test uses the revised decoder for all three profiles.

## Reading the reports

The private run folders contain the frozen predictions, training membership, per-photo comparisons and experiment scripts. In the comparison tables suffix 0 denotes the previous render and 1 the candidate. Lab is mean per-pixel Euclidean CIELAB difference. Light is mean absolute L* error. Highlight is b* error on light, low-chroma reference regions, a proxy for warmth. Red is a* error on sufficiently red pixels outside central face regions. Skin is L* error on skin-like central face pixels. Bias is candidate minus reference. White measures the fraction above L* 98, not sensor clipping. Each metric averages eligible frames equally. These are rendering diagnostics, not a preference test, a skin segmentation benchmark or a guarantee of Adobe renderer parity.
