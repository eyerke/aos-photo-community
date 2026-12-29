# Can Studio Y Photo edit well for someone it has never met?

Research and validation plan · December 27, 2026 · Engine audit at `94af342`

**Decision.** Keep personal profiles separate. Measure the first shoot with no examples, then measure what improves after learning from that photographer. Give people editable files and a safe way back. A photographer should be able to finish a real job offline without a paid key, cloud credits or handing over a library. These are product requirements to verify.

**Original engineering priority at the audit revision.** Make an identical edit teach the same lesson whether it arrives through a Classic catalog or a RAW and XMP pair. Our current paths learn different things. A bigger training set cannot fix that inconsistency.

**Implementation update.** See the [local pilot procedure](LOCAL_PHOTO_PILOT.md) and [current results](PROGRESS.md). The two training routes now share global label validation and upright measurements. The preset collection was rechecked against the new eligibility filter. All 451 were refused as training examples. The historical findings below describe why these changes were necessary.

The vendor descriptions below describe public behavior. The suggested models, thresholds and pilot are our design proposals. Nothing here claims knowledge of a competitor's private training set, model weights, ranking formula or customer satisfaction.

## 1. What the current evidence establishes

The [local evaluation](PROGRESS.md) used 4,874 examples from one photographer and 120 distinct test RAWs. It is evidence about one style. Never count the separate shoots as separate photographers. The corrected baseline was rerun after unblinding because the original comparison environment lacked a detector. The candidate predictions stayed fixed. Repeat with matched environments from the start before making comparative claims.

| Observation | Decision it changes |
| --- | --- |
| On the first four shoots, camera roll error averaged 0.73° before and 0.68° after retraining. Only four of 23 meaningful turns were within 0.5° in either version. | Report actual correction recall and unnecessary rotations separately. A high number of level frames can hide poor performance. |
| On 68 measurable frames, skin chroma distance went from 6.62 to 6.82. An exploratory warmer adjustment reduced it to 6.28 and helped 52 frames. | This is a hypothesis generated on those images. Keep them out of the next blind set. |
| On a fifth shoot the earlier, retrained and warmer variants scored 3.46, 3.37 and 3.47 for skin chroma. Added warmth helped eight of 20 against retraining alone. Face brightness error also increased after retraining. | Reject a universal warming rule. Test calibration by camera, source profile and light, including scenes where the subject should stay dark. |
| The measured RAW rotation is inferred from registered finished photos when the actual angle is missing. | A photographer's crop, deliberate Dutch angle or perspective adjustment is a style label. Collect separate physical-level evidence. |
| The reviewed frames reopened in Studio Y. An exported file can contain Adobe controls plus a Studio Y finish. | A round trip through our own renderer cannot establish what Adobe will show. Run an Adobe-only round trip. |

The minimum viable success criterion is a photographer choosing to deliver the result after spending less time correcting it. A lower error on sliders alone does not answer that question.

## 2. What other products actually offer

| Product | Documented behavior | How to test the idea here |
| --- | --- | --- |
| [Imagen Personal AI](https://support.imagen-ai.com/hc/en-us/articles/6069711141009-What-is-a-Personal-AI-Profile) | Its guidance calls for 2,000 eligible edits, consistency of style and profile, and diversity of situations. Global adjustments provide training signals. It separates monochrome and color. Masks and separate AI tools are outside this profile's training. | Classify style and profile compatibility before counting useful files. Show how missing examples affect confidence. Keep subject recovery and leveling independently testable. |
| [Imagen updates](https://support.imagen-ai.com/hc/en-us/articles/6069799037457-When-and-how-to-train-your-Personal-AI-Profile) and [Talent profiles](https://support.imagen-ai.com/hc/en-us/articles/6069724748177-What-are-Talent-AI-Profiles) | Photographers can start from an existing look, submit corrections and retrain after accumulating evidence. | Save a frozen baseline and a candidate. Promote only after an independent comparison. An upload alone should never change the active profile. |
| [Aftershoot](https://support.aftershoot.com/en/articles/10601968-technical-answers-about-aftershoot) | Offers trained personal models, supplied looks and a preset-based starting point. Edited and corrected examples can contribute. | Let people start with zero examples, one compatible preset or an existing library. Score all three against the same real job. |
| [Adobe Lightroom Auto](https://blog.adobe.com/en/publish/2017/12/12/announcing-december-update-lightroom) | Adobe described a neural approach informed by tens of thousands of professional edits when it introduced this version of Auto in 2017. | Compare the unpersonalized engine to Auto and the user's normal starting preset. This historical description does not establish the current model architecture. |

The resulting product hypothesis is a conservative default plus an explicit personal look and reversible corrections. None of those vendors' public documents establish a threshold at which a new user will be satisfied. We must measure that ourselves.

## 3. Where edits really live

| Evidence | What to read | Where an importer can go wrong |
| --- | --- | --- |
| [Lightroom Classic catalog](https://helpx.adobe.com/lightroom-classic/desktop/technical-support/workflow-issues/catalog-issues/catalog-faq-lightroom.html) | A closed .lrcat, its version and companion .lrcat-data where present. Preserve the companion during transfer because it may hold AI edit data. | The original may be offline. A catalog is not a RAW backup. Never edit Adobe's database or accept an active journal as a stable snapshot. |
| [Virtual copies](https://helpx.adobe.com/lightroom-classic/desktop/manage-catalogs-and-files/photos.html) | A separate version ID, master identity and selected final version. | A color master and a black-and-white copy can share one RAW. A single same-stem XMP cannot represent the whole decision tree. Hold all versions together in evaluation. |
| [Classic metadata](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/metadata-basics-actions.html) and [conflicts](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/advanced-metadata-actions.html) | Proprietary camera RAWs commonly use adjacent XMP. DNG, JPEG, TIFF and PSD can contain embedded XMP. Compare the selected catalog version with disk. | Writing metadata may be disabled or delayed. Disk can contain newer edits from Bridge. Keep both candidates on disagreement and exclude the pair from fitting until resolved. Never choose solely by file date. |
| [Classic 15 and later sidecars](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/create-xmp-acr-files.html) | Keep matching .acr and .xmp together when Adobe creates both. Record their presence, sizes and completeness. | Denoise, complex masks or other AI work may depend on the companion. XMP alone may describe only part of what the photographer saw. Do not overwrite, generate a dummy companion or promise to replay unsupported AI edits. |
| [Camera Raw and Bridge](https://helpx.adobe.com/camera-raw/desktop/get-started/overview-and-setup/camera-raw-settings.html) | Settings can live in Camera Raw's database, a sidecar or a DNG. Check which source was deliberately saved. | Missing sidecar does not prove an unedited photo. Never force a save on the photographer's only copy. |
| [Smart Previews](https://helpx.adobe.com/lightroom-classic/desktop/viewing-photos/lightroom-smart-previews.html) | Reduced lossy DNGs may support an offline inventory or approximate composition analysis. | Do not grade high-ISO noise, clipping, fine detail or full-resolution sharpness from a proxy. Mark proxy results separately. |
| [Lightroom cloud API](https://developer.adobe.com/lightroom/lightroom-api-docs/guides/calling-api/) and [Classic SDK](https://developer.adobe.com/lightroom-classic) | Cloud assets and XMP endpoints are a separate integration. Classic exposes a Lua plug-in SDK. | Prefer an optional local Classic export of selected records when schemas drift. Verify API coverage per version. No cloud credentials should be needed for the local workflow. |
| [Capture One](https://support.captureone.com/hc/en-us/articles/360002544898-Metadata-in-XMP-sidecar-files), [Photo Mechanic](https://docs.camerabits.com/support/solutions/articles/48001142942-color-class-ratings) and [darktable](https://docs.darktable.org/usermanual/development/en/overview/sidecar-files/sidecar/) | Ratings, keywords and labels are useful catalog signals. Capture One keeps its adjustments in session files or its database. darktable maintains its own history. | Recognize the producer and namespaces. A five-star rating may mean “deliver this frame.” It does not grant permission to learn its style. Treat unsupported recipes as separate formats, even with an XMP extension. |

### One RAW can have six different kinds of profile

1. **Camera input profile.** DCP or an application-specific camera transform affects how sensor values become color. [Adobe describes profiles](https://helpx.adobe.com/ca/lightroom-classic/desktop/process-and-develop-photos/image-tone-color.html) that change appearance without moving sliders. Record camera model, chosen profile, process version and whether the profile is available.
2. **Creative look.** A nested Look, its amount and optional tables can change color even with the same base camera profile. Parse nested properties separately. An Adobe Standard base with an Adobe Color look is a useful fixture.
3. **Preset.** A named collection of adjustments can be partial, adaptive or include masks. [Raw defaults](https://helpx.adobe.com/lightroom-classic/desktop/help/raw-defaults.html) can vary by model, camera body and ISO. Measure the photographer's changes relative to the starting point when known.
4. **Lens correction.** Geometry, distortion and vignetting can change the line evidence and corner brightness. Record the correction state and lens identifier. Test roll after accounting for distortion.
5. **Output color space.** An embedded ICC profile describes rendered pixels. Transform the reference and candidate into the same declared working space before judging skin, including wide-gamut and HDR cases.
6. **Personal AI model.** A versioned predictor learns how a photographer changes controls for a given scene. A camera profile, an ICC file and a folder of presets each serve different purposes and cannot substitute for approved examples.

## 4. What the engine trained at the audit revision

| Path in this repository | Verified behavior | Work to do |
| --- | --- | --- |
| [catalog.py](../engine/aos_engine/catalog.py), [catalog_style.py](../engine/aos_engine/catalog_style.py) | Refuses an open or changing catalog, uses read-only queries, filters to masters when possible, checks local RAW availability, gives holdout folders priority during content deduplication. Scores exposure, temperature and tint on available labels. | Model the selected virtual copy explicitly. Validate schema before querying. The rows currently lack the detailed develop sample used by the sidecar route. A catalog and XMP can therefore train different models from the same work. |
| [train.py](../engine/aos_engine/train.py), [personal_style.py](../engine/aos_engine/personal_style.py) | Ten basic targets cover exposure, temperature and tint, contrast, highlights, shadows, whites, blacks, vibrance and saturation. The entry threshold is eight usable rows. Missing numeric targets can fall back to zero or camera WB. | Eight rows are sufficient to start code execution. They establish no quality guarantee. Keep a measured-value flag per control through fitting. Distinguish absent, zero, As Shot, Auto and intentional neutral. |
| [personal_develop.py](../engine/aos_engine/personal_develop.py) | The optional richer model can use upright preview measurements, brightness, camera settings, time, portrait features, detail choices and camera-relative color. New-shoot prediction has a path without absolute time. | Validate on different days and unseen bodies. Split monochrome before the base feature path as well as the detailed path. Verify timestamp-independent results when capture dates change. |
| [finished_edits.py](../engine/aos_engine/finished_edits.py) | Requires a matching embedded source filename, camera, capture time and complete core adjustments in a color JPEG for its strict training route. | Keep stripped exports for visual evaluation only after reliable alignment. Do not invent slider targets from pixels. Local analysis can use a finished image without making that image eligible for training. |
| [favorites.py](../engine/aos_engine/favorites.py), [learning.py](../engine/aos_engine/learning.py) | Explicit favorite snapshots use identity deduplication. Optional corrections are bounded and grouped by camera and personal model version after successful rendered delivery. | An XMP-only workflow does not satisfy that delivery trigger. Add an explicit “approved final edit” event for returned sidecars. Require a human correction or approval and retain the prediction it changed. |
| [xmp.py](../engine/aos_engine/xmp.py), [service.py](../engine/aos_engine/service.py) | Studio Y can write portable controls and private finish information. Existing develop work and locked controls affect editing. | Evaluate Adobe using only controls it understands. Preserve unknown metadata and related files. Confirm destructive overwrite is never the default in the test workflow. |

### A reproducible compatibility finding

The [Emulsion Presets collection](https://github.com/peva3/EmulsionPresets/tree/4312c978a3331ed69f87fd47c98a9c2a3caa2d26) publishes its XMP presets under [MIT terms](https://github.com/peva3/EmulsionPresets/blob/4312c978a3331ed69f87fd47c98a9c2a3caa2d26/LICENSE). The local audit read 451 files under Presets. All 451 carried PresetType, Look and a point curve. Studio Y parsed 451 without raising. Of these, 305 returned exposure or temperature, which is enough to pass the initial slider-presence check **if** an identically named RAW is paired. No public presets were trained into the personal model. This does not prove 305 successful imports or identical rendering.

Reproduce by pinning the revision, reading only preset XMP files, checking the Camera Raw namespace and comparing the returned keys from `parse_xmp_sliders` against the two keys checked by `build_rows`. Test a preset deliberately renamed to a RAW stem, a rating-only packet, a real edit with an embedded Look and a real zero exposure. Reject the preset as an example while allowing an intentional preset import. [Adobe's Camera Raw namespace](https://developer.adobe.com/xmp/docs/xmp-namespaces/crs/) is a starting reference. Test fields beyond the published table with real Adobe round trips.

## 5. Proposed local learning pipeline

### Build the same record from every source

1. Inventory selected folders without hydrating cloud placeholders. Keep source files read-only. Assign a private participant ID and separate shoot IDs. Do not put names, contact information, GPS, camera serials or client paths into model inputs.
2. Match a RAW by content digest and originating folder, with camera, capture time and filename as cross-checks. Detect duplicate exports, renamed copies, repeated filenames on different cameras, virtual copies and RAW plus JPEG capture. A timestamp or basename alone cannot decide a match.
3. Read the top-level Adobe settings, nested look, curves, orientation, crop and companion presence independently. Keep the renderer version, whether a value was actually measured, the source and a reason code for every skipped record. Preserve unrecognized namespaces. Split partial presets, metadata-only packets, monochrome, unsupported transforms and ambiguous edits into separate queues.
4. Preserve a read-only record of the decision. Link the original, starting defaults if known, AI suggestion, photographer's final choice and actual delivery approval. A favorite, a client pick and a photographer's own final correction answer three different questions.
5. Partition before computing summaries, scene neighbors, calibration curves or model selection. Exclude related images across splits even when file contents differ. Fit each preprocessing step on training data only.
6. Freeze a profile version, detector version, control ranges, applicable cameras and coverage. Render a held-out job through the actual delivery route. Preserve the previous profile for rollback. An absent dependency must invalidate comparison claims.

| Record component | Minimal local fields |
| --- | --- |
| Identity | anonymous participant, shoot, burst, source digest, version group, original or virtual copy |
| Permission | evaluation, individual calibration, separate optional shared-training permission, withdrawal reference, review date |
| Input | camera, lens class, aperture, shutter, ISO, flash where recorded, as-shot channel multipliers, orientation, RAW or proxy, decoder and camera transform |
| Appearance | luminance percentiles, clipping, skin-region confidence and dispersion, foreground/background difference, neutral candidates, edge evidence |
| Target | explicit controls and presence flags, process version, look, crop state, roll source, mask availability, delivery route |
| Feedback | exact suggestion version, edits undone, controls touched, final approval, time spent, reason rejected |

### Predict in stages

| Question | First implementation to compare | Failure handling |
| --- | --- | --- |
| What needs correction before style? | Estimate clipping, light distribution and as-shot balance. Try a conservative scene baseline, then the user's normal preset. Normalize input camera color before comparing rendering decisions. | For an unseen sensor with no reliable transform, preserve the as-shot state and flag uncertainty. |
| What does this photographer normally change? | Fit bounded residuals from approved examples. Test exposure in stops, temperature in reciprocal kelvin and camera-specific tint. Compare to a per-camera median and nearest similar scenes. | Shrink estimates toward the baseline when relevant examples are sparse. Never extrapolate a whole camera's response from one job. |
| Is the subject lit differently from the room? | Measure faces individually and compare skin-region dispersion to neutral surfaces and scene light. Compare global-only, restrained global and optional local corrections. | Do not neutralize stage light, golden hour or intentional silhouettes automatically. When faces disagree, avoid a global correction based on the largest face. Mark unsupported local work for review. |
| Which detail choices are stylistic? | Learn texture and clarity separately from exposure and white balance. Check at delivery size and 100% for fabric, hair, eyelashes and noise. | A photographer's negative clarity preference is personal. Do not transfer it to every user, body or landscape. |
| Does the frame need leveling? | Compare validated camera roll, clear horizons, separated verticals and horizontal edges. Rotate a proxy and remeasure residual tilt. Distinguish true roll from converging lines and angled terrain. | When evidence conflicts or the frame seems intentionally angled, abstain. Respect orientation and user lock. Report crop area lost. |
| Is a batch consistent? | Group by lighting and scene changes before smoothing. Test cross-camera portraits together with reference neutral shots where available. | Reset on flash changes, subject change or a move indoors. Keep a corrected frame and the user's intentional exceptions fixed. |

A useful training target for white balance is one million divided by final kelvin minus one million divided by as-shot kelvin. A reduction of six in that unit moves 3,200 K to about 3,263 K and 6,000 K to about 6,224 K. The same numeric slider change does not have uniform visual impact. Always evaluate actual rendered pixels. Never infer an absolute Kelvin value from a JPEG's relative temperature control.

For leveling, EXIF orientation tells us which way to display the image. Test optional vendor roll data against a physical level for each supported body, firmware, orientation and sign convention. [Apple Vision's horizon request](https://developer.apple.com/documentation/vision/detecthorizonrequest) provides an independent candidate. Evaluate its coverage and errors before enabling it. [GeoCalib](https://www.ecva.net/papers/eccv_2024/papers_ECCV/papers/05636.pdf) motivates an experiment estimating camera gravity with geometric constraints. Never infer the angle from a nearby frame alone.

### Relevant research and usable resources

| Evidence | Practical lesson | Boundary |
| --- | --- | --- |
| [MIT–Adobe FiveK](https://people.csail.mit.edu/vladb/photoadjust/) | Five trained editors worked on the same 5,000 photographs. Ask several photographers to edit the same small permitted reference set to measure legitimate differences in taste. | A research citation does not establish commercial or redistribution rights. No images imported. |
| [Personalization of Image Enhancement](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/12/PersonalizedEnhancement-CVPR2010.pdf) | Measure individual preference directly. Compare paired choices with the photographer's own work and allow a tie. | Test whether preferences survive new jobs and cameras. |
| [PPR10K](https://openaccess.thecvf.com/content/CVPR2021/papers/Liang_PPR10K_A_Large-Scale_Portrait_Photo_Retouching_Dataset_With_Human-Region_Mask_CVPR_2021_paper.pdf) | Score people and consistency across related frames as well as whole-image similarity. | Use as methodology. No dataset or faces imported. |
| [Mixed-illuminant white balance](https://arxiv.org/abs/2109.08750) | Multiple candidate white balances and spatial weighting can address scenes where one global temperature fails. | First test whether Adobe can reproduce the intended adjustments. A local render that cannot survive sidecar delivery is a separate capability. |
| [Compact ICC Profiles](https://github.com/saucecontrol/Compact-ICC-Profiles) | Use the CC0 sRGB v2, sRGB v4 and Display P3 v4 fixtures to test color conversion, embedded-profile handling and wide-gamut previews. | These describe color spaces. They do not supply camera calibration or taste. |
| [DCamProf](https://github.com/Beep6581/dcamprof) | Investigate per-camera characterization with a controlled chart and multiple light sources. | Audit tool and output terms separately before distribution. Never bundle a photographer's commercial presets or installed Adobe profiles by default. |

## 6. Pilot for photographers outside the training library

**Recruitment.** Start with five independent photographers to expose workflow failures. Expand toward 20–30 for broader estimates. Those numbers are planning targets. Record the actual number of independent contributors, camera families, shoots and usable edits. A large burst from one person must never dominate results. Include people who do their own edits and those who start from an AI service. Ask what was actually approved.

**Low-friction first contribution.** Request 10–20 matching RAW and final XMP pairs per job from three jobs if possible. Keep the third job intact for evaluation. This is an intake and small-sample pilot. For a serious learning curve, collect more complete, permitted shoots, then compare performance at zero, 20, 100, 500 and 2,000 unique examples where available. Keep the comparison jobs identical across sample counts. A user with one job can contribute to a cold-start test only. Do not present a split burst as independent validation.

| Experiment | What the model can see | What stays sealed |
| --- | --- | --- |
| First launch | Other permitted development data and a new photographer's original captures | Every edit by that photographer |
| Personalization | Approved past jobs from this photographer | All edits, previews of finished work, exports and sidecars from later test jobs |
| Camera transfer | One or more camera bodies from the same photographer | A different body or lens family and its target edits |
| Venue transfer | Previously represented conditions | A distinct venue or light source, including mixed LED, window, flash and tungsten |
| Feedback | Only approved revisions up to a fixed point | Later jobs and a permanent regression set |
| Competitive comparison | The same permitted input and a fair setup for each product | Randomized output labels until decisions are locked. Private contributions never go to vendors without separate explicit permission. |

**Blind procedure**

1. Freeze the capture list before inspecting reference settings. Include a representative random sample and a separately labeled stress sample. Remove any prior test already used for tuning from the blind pool.
2. Assign a neutral ID to each version. Have a separate process isolate target sidecars and rendered references. Predict from RAWs in an empty catalog. Check previews for baked-in edits. Record hashes of the inputs, model and predictions. No search over matching references until the lock.
3. Compare the normal workflow, default Studio Y, personal Studio Y and an optional permissioned competitor. Use the same time budget and match the personalization opportunity. A mature private model versus a generic preset answers a different question.
4. Open sidecars on separate disposable copies in a fresh Lightroom Classic catalog. Confirm which settings actually appear, profile availability, upright geometry, AI update prompts, clipping, curves and local adjustments. Inspect the Adobe result separately from Studio Y's own result. Leave client originals and production catalogs untouched. No rendered deliverables are required for the RAW and XMP pilot.
5. Randomize left and right independently. Ask which version the photographer would deliver, whether either is acceptable, and what needs changing. Ask again at full-shoot scale. Record edit time from import through review and final approval, including model setup, fixes, export and waiting.
6. Release reference data to scoring only after predictions are locked. Count ambiguous matches, skipped files and failures in coverage. A repair after opening the reference belongs in development. Reserve a new shoot for the next independent claim.

### Decision measures

| Measure | Definition and caveat |
| --- | --- |
| Ready to deliver | Approved frames requiring no meaningful correction divided by all selected frames, including failed predictions. Separately report minor changes, major changes and rejects. Define a meaningful correction with each photographer before the trial. |
| Time saved | Compare elapsed and hands-on minutes per 100 delivered photos with the photographer's normal process. Include setup cost separately for first and repeat jobs. Record returns for additional fixes. |
| Preference | Win, tie, loss and neither acceptable by photographer. Report each person's experience before averaging across people. Use participant-level resampling for uncertainty. Never treat a burst as hundreds of independent votes. |
| Color and skin | Color-manage and register images first. Compare face lightness and chroma separately, then full-image clipping and neutrals. Report worst face and spread for groups. Record missed faces and subject-light strata. Never infer ethnicity or normalize every person toward one complexion. |
| Geometry | On independently confirmed turns ≥0.5°, report coverage, direction, absolute error, fraction within 0.5°, overshoot and serious errors. On level frames, report unnecessary turns. Track intentional compositions as a separate group. |
| Reliability | Count unavailable originals, conflicting edits, unsupported profiles, masks, wrong matches, missing dependencies, unexpected writes and failed reopenings. Keep a denominator for every stage. |
| Cost | Offline CPU and memory, disk cache, wall time and battery use per 100 RAWs on entry-level and larger Macs. Record optional network and API spend separately, including who pays. |

**Decision rule.** Data loss, unauthorized sharing, silent replacement of edits or cross-photographer learning blocks release. A candidate must save review time without increasing major corrections on a fresh photographer-level test. Keep an opt-out and one-step rollback. Averages cannot clear a camera or difficult-light group with recurring severe failures. Earlier goals of 90% ready-to-deliver, 95% beneficial rotations and 80% time saved are aspirations. No result here substantiates those figures.

## 7. Build order and affordability

| Priority | Deliverable | Acceptance evidence |
| --- | --- | --- |
| 1 | One normalized record for catalog, sidecar, embedded metadata and approved return | Same test shot through each supported route agrees on measured controls, profile and version. Fixtures cover missing versus zero, presets, stale metadata, nested Looks, virtual copies, lock files, masks and malformed XML. |
| 2 | A repeatable local evaluation runner | Refuse comparisons with mismatched detector or renderer, training overlap or unlocked labels. Record exclusions. Reproduce from a manifest without client files in source control. |
| 3 | Reliable Adobe handoff | Use copied RAWs from multiple supported bodies and at least two Adobe versions. Reopen the edited controls and compare the Adobe render. Flag unavailable profiles and companion dependencies. |
| 4 | Cold start and personalization learning curves | Hold out photographers first, then shoots within each photographer. Compare each stage to a simple baseline. Retain the earlier profile on regression. |
| 5 | Specific hard cases | Build independent level references, mixed-light groups, dark skin under challenging light, deliberate silhouettes, bright clothing, winter scenes and multiple camera bodies. Track abstention and correction costs. |
| 6 | Affordable distribution | Complete a job without a key or network after installation. Bound cache size, process previews first, reuse local features, render high resolution on demand and expose optional costs before any send. |

Keep the core library portable with ordinary sidecars and documented export of the user's own corrections. Separate bundled code, third-party models, individual profiles and contributed examples in release manifests. A free app can still impose storage, hardware or Adobe costs. Publish the actual offline requirements and make Lightroom optional for photographers who never use it. Dropbox is a pilot collection route only. It should never be a requirement for personal training.
