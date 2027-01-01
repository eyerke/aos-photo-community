import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react"
import { ProofImage, type DetailPoint } from "./ProofImage.tsx"
import { Check, ChevronLeft, LoaderCircle } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import {
  checkFaces,
  checkLight,
  lightSummary,
  lightTradeoff,
  outcomes,
  refinementHint,
  refinePhoto,
  type FaceTrial,
  type ColorResult,
  type ColorView,
  type LightTrial,
  type Refinement,
} from "../lib/studioColor.ts"
import { post } from "../lib/studioTools.ts"
import { heldFaceIndices } from "../lib/studioSample.ts"
import type { LightingReceipt } from "./StudioLightSet.tsx"

export type ColorState = "available" | "asShot" | "matched" | "balanced" | "faces" | "inactive" | null
export type BalanceReceipt = LightingReceipt & {
  lightroomColor?: "asShot" | "custom" | "matched" | "balanced" | "faces"
}
const image = (data: string) => "data:image/jpeg;base64," + data

function FaceSelection({ targets, offsets, ignored, busy, running, run }: {
  targets: ColorResult["faceTargets"]
  offsets?: number[]
  ignored?: string[]
  busy: boolean
  running: boolean
  run: (ids?: string[]) => void
}) {
  // Keyed to one measured preview. Never infer who belongs in a group.
  const [chosen, choose] = useState<string[]>(() => targets?.length === 1 && !ignored?.includes(targets[0].id) ? [targets[0].id] : [])
  const options = targets?.filter((t, i) => !ignored?.includes(t.id) && Math.abs(offsets?.[i] ?? 0) >= 8)
  if (ignored?.length && !options?.length && targets?.length === offsets?.length)
    return <span>Restore an ignored face in “Check detected faces” to include it in a comparison.</span>
  if (targets && (!options?.length || targets.length !== offsets?.length))
    return <span role="alert">Face previews changed. Compare again.</span>
  return <>
    {targets && (
      <div className="wb-targets" role="group" aria-label="Choose faces to adjust">
        {targets.map((t, i) => {
          const delta = offsets?.[i] ?? 0
          if (ignored?.includes(t.id) || Math.abs(delta) < 8) return null
          const included = chosen.includes(t.id)
          const label = "Face " + (i + 1) + ", " + Math.abs(delta) + " levels " + (delta < 0 ? "darker" : "brighter")
          return <button type="button" key={t.id} aria-pressed={included} title={label} aria-label={label}
            disabled={busy} onClick={() => choose(included ? chosen.filter(id => id !== t.id) : [...chosen, t.id])}>
            <img src={image(t.image)} alt="" />
            {included && <span><Check size={11} strokeWidth={3} aria-hidden /></span>}
          </button>
        })}
        {options && options.length > 1 && (
          <button type="button" disabled={busy} className="wb-target-toggle"
            onClick={() => choose(chosen.length === options.length ? [] : options.map(t => t.id))}>
            {chosen.length === options.length ? "Clear" : "Select all"}
          </button>
        )}
      </div>
    )}
    <Button disabled={busy || (!!targets && !chosen.length)} onClick={() => run(targets ? chosen : undefined)}>
      {running && <LoaderCircle size={14} className="animate-spin" />}
      {running ? "Checking faces…" : targets && chosen.length
        ? "Match " + chosen.length + (chosen.length === 1 ? " face" : " faces") + " in Photoshop"
        : "Match faces in Photoshop"}
    </Button>
  </>
}

export function ColorPair({
  fit,
  studio,
  result: original,
  refined,
  filename,
  view,
  select,
  busy,
  batch,
  showOriginal,
  ignored,
  light,
}: {
  fit: Ref<(event: KeyboardEvent) => void>
  studio: string
  result: ColorResult
  refined?: Refinement
  filename: string
  view: ColorView
  select: (view: ColorView) => void
  busy: boolean
  batch?: boolean
  showOriginal?: boolean
  ignored?: string[]
  light: { running: boolean; faces: boolean; stale: boolean; run: (key: string, faces?: boolean, targets?: string[]) => void }
}) {
  const adjusted = view === "Refined" && refined
  const result = adjusted || original
  const combined = adjusted && adjusted.curve
  const balanced: LightTrial | undefined = view === "Balanced" ? original.balanced
    : adjusted && adjusted.curve && adjusted.currentLight && adjusted.cameraLight &&
      adjusted.currentGap != null && adjusted.cameraGap != null && adjusted.coverage != null
      ? {
          before: adjusted.currentLight, after: adjusted.cameraLight, camera: adjusted.camera,
          ticket: adjusted.ticket, colorBefore: adjusted.currentGap, colorAfter: adjusted.cameraGap,
          coverage: adjusted.coverage, curve: adjusted.curve, from: "Refined", cameraFaceKey: adjusted.cameraFaceKey,
        }
      : undefined
  const portrait = view === "Faces" ? original.portrait : undefined
  const [point, inspect] = useState<DetailPoint>()
  useImperativeHandle(fit, () => event => {
    if (point && !portrait) {
      event.preventDefault()
      inspect(undefined)
    }
  }, [point, portrait])
  const measured = balanced?.after ?? (view === "Current XMP" ? original.currentLight : result.cameraLight)
  // Only the human-facing summary follows local exclusions. The raw readings,
  // safety checks and target indices still describe the full comparison.
  const summary = measured && ignored?.length && original.faceTargets?.length === measured.faces?.length
    ? { ...measured, faces: measured.faces?.filter((_, i) => !ignored.includes(original.faceTargets?.[i]?.id ?? "")) }
    : measured
  const canTarget = !original.faceTargets || (original.faceTargets.length === measured?.faces?.length &&
    summary?.faces?.some(offset => Math.abs(offset) >= 8))
  const tradeoff = view !== "Current XMP" && lightTradeoff(result)
  const key = view === "Current XMP" ? original.currentLightKey : result.cameraLightKey
  const held = original.heldLight?.[view]
  const tryLight = !light.stale && !original.balanced && !held && key
  const views: ColorView[] = ["Current XMP", "As Shot"]
  if (refined) views.push("Refined")
  if (original.balanced) views.push("Balanced")
  if (original.portrait) views.push("Faces")
  const heldFaces = original.heldFaces?.[view]
  const tryFaces =
    !light.stale &&
    !original.portrait &&
    !heldFaces &&
    (balanced ? balanced.cameraFaceKey : view === "Current XMP" ? original.currentFaceKey : result.cameraFaceKey)
  const faceNotice = !busy && original.faceNotice?.view === view && original.faceNotice.text
  const faceSelection = tryFaces && (
    <FaceSelection key={tryFaces + ":" + (ignored ?? []).join(",")} ignored={ignored}
      targets={original.faceTargets} offsets={measured?.faces}
      busy={busy} running={light.faces} run={ids => light.run(tryFaces, true, ids)} />
  )
  const cast = view !== "Current XMP" ? result.cameraCast : result.currentCast
  const gap = view !== "Current XMP" ? result.cameraGap : result.currentGap
  // Balanced measurements are relative to the version that was actually
  // checked. The middle preview and the measured "before" must agree.
  const baseline = view === "Balanced" && balanced ? balanced.from : "Current XMP"
  const includeOriginal = (showOriginal || (batch && view === "Balanced")) && view !== "Current XMP"
  const columns = includeOriginal ? ["Studio", baseline, view] : ["Studio", view]
  const difference = cast
    ? view + " looks more " + cast + " than Studio across the midtones."
    : gap != null && gap >= 12
      ? "Color still differs across the frame. No single shift explains it."
      : ""
  return (
    <div className="wb-proof">
      <div className="wb-proof-top">
        <span>{filename}</span>
        <div className="sl-options" role="group" aria-label="Compare with Studio">
          {views.map((v) => (
            <button key={v} disabled={!!busy} aria-pressed={view === v} onClick={() => select(v)}>
              {v === "Faces" && original.portrait?.curveSource ? "Light + faces" : v}
            </button>
          ))}
        </div>
      </div>
      {portrait ? (
        <FaceComparison
          studio={studio}
          parent={portrait.curveSource === "balanced" ? original.balanced?.camera :
            portrait.curveSource === "refined" ? refined?.camera : undefined}
          trial={portrait}
          busy={busy || light.stale}
          running={light.faces}
          change={(key) => light.run(key, true)}
        />
      ) : (
        <>
          <div className="wb-pair" data-original={includeOriginal || undefined}>
            {columns.map((title, index) => (
              <figure key={title}>
                <ProofImage
                  point={point}
                  inspect={inspect}
                  src={image(
                    title === "Studio"
                      ? studio
                      : title === "Current XMP"
                        ? original.current
                        : title === "As Shot"
                          ? original.camera
                          : title === "Refined" && refined
                            ? refined.camera
                            : (balanced?.camera ?? result.camera),
                  )}
                  alt={title === "Studio" ? "Studio edit" : "Camera Raw · " + title}
                />
                <figcaption className="wb-caption">
                  <strong>{title === "Studio" ? "Studio" : "Camera Raw · " + title}</strong>
                  <span>
                    {title === "Studio"
                      ? "Your edit"
                      : title === "Current XMP"
                        ? "Planned settings"
                      : includeOriginal && index === 1
                        ? "Starting point"
                      : combined
                        ? adjusted && adjusted.shadowChannel ? "White balance + curves" : "White balance + curve"
                      : balanced
                        ? balanced.mix
                          ? "Curve · " + balanced.mix[0] + " mix"
                          : "Point curve"
                        : adjusted
                          ? adjusted.temperature + " K · Tint " + (adjusted.tint > 0 ? "+" : "") + adjusted.tint
                          : title === "As Shot"
                            ? "Camera white balance"
                            : "Planned settings"}
                  </span>
                </figcaption>
              </figure>
            ))}
          </div>
          <section aria-live="polite">
            {balanced ? (
              <>
                <strong>
                  {combined ? "Color and brightness are closer to Studio" : "Brightness is closer to Studio"}
                  {balanced.mix ? " and the " + balanced.mix[0].toLowerCase() + " tones are closer" : ""}.
                </strong>
                <p>
                  {balanced.colorAfter > balanced.colorBefore ? "The overall color gap increased slightly. " : ""}
                  {combined && adjusted && (
                    <>White balance {adjusted.temperature} K · Tint {adjusted.tint > 0 ? "+" : ""}{adjusted.tint} · Editable point curve.{" "}</>
                  )}
                  {combined && adjusted && adjusted.shadowChannel && (
                    <>A second curve protects shadow detail in the {adjusted.shadowChannel.toLowerCase()} channel.{" "}</>
                  )}
                  {combined && difference && difference + " "}
                  {lightSummary(summary)}
                  {!summary?.faces?.length && " No faces verified. Check people before saving."}
                </p>
                {tryFaces && (
                  <div className="wb-light">
                    {faceSelection}
                    <span role="status">
                      {faceNotice ? faceNotice + " You can still keep the curve." :
                        light.faces ? "Checking each face and the surrounding area…" :
                        canTarget ? "Choose who to adjust. The curve stays in place." : "The curve stays in place."}
                    </span>
                  </div>
                )}
                {heldFaces && <p role="status">{heldFaces} You can still keep {view}.</p>}
                <div className="wb-changes">
                  {view === "Balanced" && <span>{baseline} → Balanced</span>}
                  <span>
                    Brightness gap{" "}
                    <b>
                      {balanced.before.gap} → {balanced.after.gap}
                    </b>
                  </span>
                  {balanced.mix && (
                    <span>
                      {balanced.mix[0]} gap{" "}
                      <b>
                        {balanced.hueBefore} → {balanced.hueAfter}
                      </b>
                    </span>
                  )}
                  <span>
                    Overall color gap{" "}
                    <b>
                      {balanced.colorBefore} → {balanced.colorAfter}
                    </b>
                  </span>
                </div>
                <details>
                  <summary>What changes in Lightroom</summary>
                  <p>
                    {combined ? "Refined white balance" : balanced.from} with an editable point curve
                    {combined && adjusted && adjusted.shadowChannel && (
                      <> and a small lift in the {adjusted.shadowChannel.toLowerCase()} channel’s darkest tones</>
                    )}
                    {balanced.mix
                      ? " and " +
                        balanced.mix[0].toLowerCase() +
                        " adjustments (hue " +
                        balanced.mix[1] +
                        ", saturation " +
                        balanced.mix[2] +
                        ")"
                      : ""}
                    . Your Studio edit stays the same.
                  </p>
                  <p>
                    Smaller gaps are closer. Brightness uses 0–255 levels. Color uses Lab a/b. Shared midtones
                    cover {balanced.coverage}% of this preview.
                  </p>
                  {balanced.after.faces?.length ? (
                    <p>
                      Face brightness vs Studio ·{" "}
                      {balanced.after.faces
                        .map((n, i) => "#" + (i + 1) + "  " + balanced.before.faces?.[i] + " → " + n)
                        .join("   ·   ")}{" "}
                      levels
                    </p>
                  ) : (
                    <p>No face areas verified.</p>
                  )}
                </details>
              </>
            ) : (
              <>
                <strong>
                  {tradeoff
                    ? view + " brings color closer, but " + tradeoff + "."
                    : adjusted
                    ? "The refined white balance brings Adobe’s color closer to Studio."
                    : result.reason === "clipping" && result.risks?.length
                      ? "Closer color, but the " + result.risks[0].end + " could lose detail."
                      : outcomes[result.reason]}
                </strong>
                {tradeoff && result.currentLight && result.cameraLight && (
                  <div className="wb-changes">
                    <span>Brightness gap <b>{result.currentLight.gap} → {result.cameraLight.gap}</b></span>
                    <span>Overall color gap <b>{result.currentGap} → {result.cameraGap}</b></span>
                  </div>
                )}
                <p>
                  {difference && difference + " "}
                  {lightSummary(summary)}{" "}
                  {!tryFaces && !tryLight && result.reason === "closer"
                    ? difference
                      ? "Compare faces and intentional warmth before choosing."
                      : "Only the XMP white balance changes. Check faces and intentional warm light before choosing."
                    : tryLight || tryFaces
                      ? ""
                      : batch
                        ? "Keep your current settings. Check the light in this photo before delivery."
                        : "Keep the current settings or sample a neutral spot in White balance."}
                </p>
                {(tryLight || tryFaces) && (
                  <div className="wb-light">
                    {faceSelection}
                    {tryLight && (
                      <Button disabled={busy} onClick={() => light.run(tryLight)}>
                        {light.running && <LoaderCircle size={14} className="animate-spin" />}
                        {light.running ? "Checking light…" : "Match light in Photoshop"}
                      </Button>
                    )}
                    <span role="status">
                      {faceNotice ? faceNotice + " No brushes were added." : light.faces
                        ? "Checking each face and the surrounding area…"
                        : tryFaces && !canTarget && !light.running
                          ? tryLight ? "You can still compare the whole photo." : ""
                        : tryFaces && !light.running
                          ? tryLight
                            ? "Choose faces to compare, or adjust the whole photo."
                            : original.faceTargets?.length
                              ? "Select a face to preview a brush. Nothing is saved yet."
                              : "Preview separate brushes for this photo. Nothing is saved yet."
                          : light.running
                            ? "Testing the curve and checking faces and detail…"
                            : "Preview a tone curve and, if needed, one color adjustment. Up to three comparisons."}
                    </span>
                  </div>
                )}
                {heldFaces && <p role="status">{heldFaces} No face changes saved.</p>}
                {held && <p role="status">{held} Your settings are unchanged.</p>}
                {result.currentGap != null && (
                  <details
                    onToggle={(e) => {
                      if (e.currentTarget.open) e.currentTarget.scrollIntoView({ block: "nearest" })
                    }}
                  >
                    <summary>Color readings</summary>
                    <p>
                      Median color gap from Studio · Current {result.currentGap} ·{" "}
                      {adjusted ? "Refined" : "As Shot"} {result.cameraGap}. Smaller is closer.
                    </p>
                    <p>
                      Measured over {result.coverage}% of the {result.trimmed ? "shared frame" : "preview"},
                      excluding deep shadows and bright highlights.{" "}
                      {result.faces ? "Face areas checked · " + result.faces : "No face areas verified."}
                    </p>
                    {measured && (
                      <p>
                        Brightness gap · {measured.gap} levels on a 0–255 scale.
                        {measured.faces?.length
                          ? " Face brightness vs Studio · " +
                            measured.faces
                              .map((n, i) => "#" + (i + 1) + "  " + (n > 0 ? "+" : "") + n)
                              .join("  ·  ")
                          : ""}
                      </p>
                    )}
                    {result.risks?.map((r) => (
                      <p key={r.channel + r.end}>
                        {r.channel} · {r.end} at the limit increased from {r.before}% to {r.after}%.
                      </p>
                    ))}
                  </details>
                )}
              </>
            )}
          </section>
        </>
      )}
    </div>
  )
}

export function StudioColorProof({
  source,
  filename,
  endpoint,
  frame,
  back,
  close,
  applied,
  review,
}: {
  source: { image: string; version: string; lightroomColor?: ColorState }
  filename: string
  endpoint: string
  frame: string
  review?: string
  back: () => void
  close: () => void
  applied: (receipt: BalanceReceipt) => void
}) {
  const [result, show] = useState<ColorResult>()
  const [refined, setRefined] = useState<Refinement>()
  const [held, hold] = useState("")
  const [view, select] = useState<ColorView>("As Shot")
  const [error, fail] = useState("")
  const [busy, work] = useState<"render" | "save" | "refine" | "light" | "faces">()
  const [stale, invalidate] = useState(false)
  const [share, setShare] = useState(false)
  const sending = useRef(false)
  const fit = useRef<(event: KeyboardEvent) => void>(null)
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  const state = source.lightroomColor
  const reset =
    state === "faces" || state === "asShot" || state === "balanced" || state === "matched" || state === "inactive"
  const approve = result?.reason === "closer" && !result.clipping && result.ticket && view === "As Shot"
  const matched = view === "Refined" && refined
  const balanced = view === "Balanced" && result?.balanced
  const portrait = view === "Faces" && result?.portrait
  const canAct =
    !stale && (reset || (state === "available" && (!result || approve || !!matched || !!balanced || !!portrait)))
  const canRefine = !portrait && !balanced && !!result?.refineKey && !stale && !held && !refined
  async function refine() {
    if (!canRefine || busy || sending.current || !result?.refineKey) return
    sending.current = true
    work("refine")
    fail("")
    try {
      const reply = await refinePhoto(endpoint, frame, result.refineKey, result, source.version)
      if (!mounted.current) return
      if ("unavailable" in reply) hold(reply.unavailable)
      else {
        setRefined(reply)
        select("Refined")
      }
    } catch (e) {
      if (!mounted.current) return
      const message = e instanceof Error ? e.message : "Try comparing again."
      fail(message)
      if (/changed|reopen|expired/i.test(message)) invalidate(true)
    } finally {
      sending.current = false
      if (mounted.current) work(undefined)
    }
  }
  async function tryLight(key: string, faces = false, targets?: string[]) {
    if (!result || sending.current || busy || stale) return
    sending.current = true
    work(faces ? "faces" : "light")
    fail("")
    try {
      const origin = { version: source.version }
      const reply = faces
        ? await checkFaces(endpoint, frame, key, origin, view, { ...result, refined }, targets)
        : await checkLight(endpoint, frame, key, origin, view, result)
      if (!mounted.current) return
      show(reply)
      if (faces && reply.portrait) select("Faces")
      else if (!faces && reply.balanced) select("Balanced")
    } catch (e) {
      if (!mounted.current) return
      const message = e instanceof Error ? e.message : "Check the comparison and try again."
      fail(message)
      if (/changed|expired|reopen/i.test(message)) invalidate(true)
    } finally {
      sending.current = false
      if (mounted.current) work(undefined)
    }
  }
  async function act() {
    if (sending.current || !canAct) return
    const compare = !reset && !result
    sending.current = true
    work(compare ? "render" : "save")
    fail("")
    const body = { frame, version: source.version, confirm: true }
    try {
      if (compare) {
        const reply = await post<ColorResult>(endpoint, {
          ...body,
          action: "compareColor",
          review: share ? review : undefined,
        })
        if (
          !reply.camera ||
          !reply.current ||
          !(reply.reason in outcomes) ||
          (reply.reason === "closer") !== !!reply.ticket
        )
          throw Error("Reopen this photo to compare again.")
        if (!mounted.current) return
        show(reply)
        select(reply.reason === "closer" ? "As Shot" : "Current XMP")
      } else {
        const receipt = await post<BalanceReceipt>(endpoint, {
          ...body,
          action: reset
            ? "resetColor"
            : portrait
              ? "useMatchedFaces"
              : balanced || (matched && matched.curve)
                ? "useBalancedLight"
                : matched
                  ? "useRefinedColor"
                  : "useCameraColor",
          ticket: portrait
            ? portrait.ticket
            : balanced
              ? balanced.ticket
              : matched
                ? matched.ticket
                : result?.ticket,
        })
        if (mounted.current) applied(receipt)
      }
    } catch (e) {
      if (!mounted.current) return
      const message = e instanceof Error ? e.message : "Check the Lightroom settings and try again."
      fail(message)
      if (!compare || /changed|reopen|expired/i.test(message)) invalidate(true)
    } finally {
      sending.current = false
      if (mounted.current) work(undefined)
    }
  }
  return (
    <Modal
      title="Lightroom color"
      open
      xl
      focusTitle
      testId="studio-color-proof"
      onEscapeKeyDown={event => fit.current?.(event)}
      onOpenChange={(open) => {
        if (!open && busy !== "save") close()
      }}
      onKeyDown={(e) => e.stopPropagation()}
      footer={
        <div className="wb-footer wb-proof-actions">
          <Button variant="ghost" onClick={back} disabled={!!busy}>
            <ChevronLeft size={14} />
            White balance
          </Button>
          <div>
            <Button variant="ghost" onClick={close} disabled={busy === "save"}>
              {result || reset ? "Keep current settings" : "Close"}
            </Button>
            {canRefine && (
              <Button onClick={refine} disabled={!!busy}>
                {busy === "refine" && <LoaderCircle size={14} className="animate-spin" />}
                {busy === "refine" ? "Refining…" : "Refine in Photoshop"}
              </Button>
            )}
            {result?.reason === "closer" && view === "Current XMP" && !stale && !refined && (
              <Button variant="primary" disabled={!!busy} onClick={() => select("As Shot")}>
                Preview As Shot
              </Button>
            )}
            {canAct && (
              <Button variant="primary" disabled={!!busy} onClick={act}>
                {busy && busy !== "refine" && busy !== "light" && busy !== "faces" && (
                  <LoaderCircle size={14} className="animate-spin" />
                )}
                {busy === "render"
                  ? "Comparing…"
                  : busy === "save"
                    ? "Saving…"
                    : reset
                      ? "Reset XMP color"
                      : result
                        ? portrait
                          ? portrait.curveSource ? "Save light + faces" : "Save face adjustments"
                          : balanced
                            ? "Use Balanced for XMP"
                            : matched
                              ? "Use Refined for XMP"
                              : "Use As Shot for XMP"
                        : error
                          ? "Try again"
                          : "Compare in Photoshop"}
              </Button>
            )}
          </div>
        </div>
      }
    >
      {result ? (
        <ColorPair
          fit={fit}
          studio={source.image}
          result={result}
          refined={refined}
          light={{ stale, running: busy === "light", faces: busy === "faces", run: tryLight }}
          filename={filename}
          view={view}
          select={select}
          busy={!!busy}
        />
      ) : (
        <div className="wb-intro">
          <img src={image(source.image)} alt={filename} />
          <div>
            <h3>
              {state === "faces"
                ? "Face adjustments are selected"
                : state === "balanced"
                  ? "Balanced light is selected"
                  : state === "matched"
                    ? "Refined color is selected"
                    : state === "asShot"
                      ? "As Shot is selected"
                      : state === "inactive"
                        ? "Your settings changed"
                        : !state
                          ? "Color check unavailable"
                          : "How will Adobe see this photo?"}
            </h3>
            <p>
              {state === "faces"
                ? "The XMP will include your reviewed face brushes and any curve you paired with them. Reset to remove this delivery choice."
                : state === "balanced"
                  ? "The XMP will include your reviewed curve and color settings. Reset to use the original Studio settings."
                  : state === "matched"
                    ? "The XMP will use your reviewed temperature and tint. Reset to use Studio’s settings again."
                    : state === "asShot"
                      ? "Lightroom will use the white balance recorded by the camera. Reset to use Studio’s temperature and tint again."
                      : state === "inactive"
                        ? "Your latest settings take precedence. Reset the earlier XMP choice to compare again."
                        : !state
                          ? "Choose an edited local RAW with editable white balance and no adjacent sidecar. Photoshop must be installed on this Mac."
                          : "Compare your current XMP with the camera’s own white balance. A useful check when the light looks too orange or blue."}
            </p>
            {state === "available" && (
              <p role="status">
                {busy
                  ? "Rendering two temporary copies on this Mac. You can close this while Photoshop finishes."
                  : "Open Photoshop with no documents. Studio will render two temporary copies on this Mac."}
              </p>
            )}
            <p>Your Studio edit stays the same. Sidecars are written separately in Finish in Lightroom.</p>
            {review && state === "available" && (
              <label className="wb-share">
                <input
                  type="checkbox"
                  checked={share}
                  disabled={!!busy}
                  onChange={(e) => setShare(e.target.checked)}
                />
                Let the requesting agent read the color measurements for up to 10 minutes.
              </label>
            )}
          </div>
        </div>
      )}
      {error ? (
        <p role="alert">{error}</p>
      ) : held && !balanced ? (
        <p role="status">{held} No new option was added.</p>
      ) : (
        canRefine && (
          <p role="status">
            {busy === "refine"
              ? "Comparing temporary copies in Photoshop…"
              : refinementHint(result)}
          </p>
        )
      )}
    </Modal>
  )
}

function FaceComparison({
  studio,
  parent,
  trial,
  busy,
  running,
  change,
}: {
  studio: string
  parent?: string
  trial: FaceTrial
  busy: boolean
  running: boolean
  change: (key: string) => void
}) {
  const [focus, inspect] = useState<number | null>(null)
  const changed = trial.amounts.filter(Boolean).length
  const choice = focus === null ? null : trial.faceKeys[focus]
  const count = trial.crops.length
  const requested = trial.selected?.filter(Boolean).length ?? count
  const held = heldFaceIndices(trial)
  const heldIndex = held.length === 1 ? held[0] : undefined
  const describe = (v: number) =>
    v === 0
      ? "Matches Studio"
      : Math.abs(v) + (v === 1 || v === -1 ? " level" : " levels") + (v > 0 ? " brighter" : " darker")
  const title =
    focus === null
      ? changed === requested
        ? requested === 1
          ? "Face brightness is closer to Studio."
          : "All " + requested + (trial.selected ? " selected" : " measured") + " faces are closer in brightness."
        : changed + " of " + requested + (trial.selected ? " selected" : " measured") +
          " faces " + (changed === 1 ? "is" : "are") + " closer in brightness."
      : trial.amounts[focus] === 0
        ? "Face " + (focus + 1) + " · No brush added"
        : "Face " + (focus + 1) + (trial.amounts[focus] > 0 ? " · Brightened" : " · Darkened")
  const final = parent ? "Light + faces" : "Faces"
  const sources = focus === null ? parent ? [studio, parent, trial.camera] : [studio, trial.camera] : trial.crops[focus]
  const labels = focus === null
    ? parent ? ["Studio", trial.from, final] : ["Studio", "Camera Raw · Faces"]
    : ["Studio", trial.from, final]
  const notes =
    focus === null
      ? ["Your edit", ...(parent ? ["Starting point"] : []), (parent ? "" : trial.from + " · ") + changed + (changed === 1 ? " brush" : " brushes")]
      : ["Your edit", describe(trial.before.faces[focus]), describe(trial.after.faces[focus])]
  return (
    <>
      <div className={"wb-pair wb-faces" + (focus === null && !parent ? "" : " wb-closeup")}>
        {sources.map((src, i) => (
          <figure key={labels[i]}>
            <img
              src={image(src)}
              alt={labels[i] + (focus === null ? " · Whole photo" : " · Face " + (focus + 1))}
            />
            <figcaption className="wb-caption">
              <strong>{labels[i]}</strong>
              <span>{notes[i]}</span>
            </figcaption>
          </figure>
        ))}
      </div>
      <div className="wb-people" role="group" aria-label="Inspect faces">
        <button type="button" disabled={busy} aria-pressed={focus === null} onClick={() => inspect(null)}>
          Whole photo
        </button>
        {trial.crops.map((crop, i) => (
          <button
            type="button"
            key={i}
            data-adjusted={trial.amounts[i] !== 0 || undefined}
            title={"Face " + (i + 1) + " · " + (trial.amounts[i] === 0 ? "Unchanged" : trial.amounts[i] > 0 ? "Brightened" : "Darkened")}
            aria-label={"Inspect face " + (i + 1) + (trial.amounts[i] === 0 ? ", unchanged" : "")}
            disabled={busy}
            aria-pressed={focus === i}
            onClick={() => inspect(i)}
          >
            <img src={image(crop[0])} alt="" />
            {!!trial.amounts[i] && <span><Check size={10} strokeWidth={3} aria-hidden /></span>}
          </button>
        ))}
      </div>
      <section aria-live="polite">
        <div className="wb-person-action">
          <strong>{title}</strong>
          {choice && focus !== null && (
            <Button disabled={busy} onClick={() => change(choice)}>
              {running && <LoaderCircle size={14} className="animate-spin" />}
              {running
                ? "Checking in Photoshop…"
                : trial.amounts[focus] === 0
                  ? "Preview with this face"
                  : "Preview without this face"}
            </Button>
          )}
        </div>
        <p>
          {focus === null
            ? heldIndex != null
              ? "Face " + (heldIndex + 1) + " is still " + describe(trial.after.faces[heldIndex]) + " than Studio."
              : held.length ? held.length + " faces still differ. Check the thumbnails without a brush."
              : "Choose a face to compare it up close."
            : trial.amounts[focus] === 0
              ? held.includes(focus) ? "No brush passed the checks for this face." : "This face was left out of the adjustment."
              : "Brightness is measured against this person in the Studio edit."}{" "}
          {trial.colorAfter > trial.colorBefore ? "Overall color moved slightly further from Studio. " : ""}
          {Math.abs(trial.after.shift) >= 7
            ? "The photo is still " + (trial.after.shift < 0 ? "darker" : "brighter") + " overall. "
            : ""}
          {parent
            ? "Saving keeps the " + trial.from + " curve and " + (changed === 1 ? "one brush." : changed + " brushes.")
            : changed === 1
            ? "Saving includes one face adjustment."
            : "Saving includes all " + changed + " adjustments."}
        </p>
        <details>
          <summary>What changes in Lightroom</summary>
          <p>
            {trial.from}{parent && " settings, including the point curve,"} with {changed === 1 ? "one editable brush" : changed + " editable brushes"}.{" "}
            {trial.amounts
              .map(
                (v, i) =>
                  "Face " +
                  (i + 1) +
                  " · " +
                  (v === 0 ? "no brush" : (v > 0 ? "+" : "") + (v / 100).toFixed(2) + " EV"),
              )
              .join("   /   ")}
          </p>
          <p>
            Brightness uses 0–255 levels. Outside the checked areas, {trial.spill.toFixed(2)}% of sampled pixels
            changed by more than 3 levels. Overall color gap {trial.colorBefore} → {trial.colorAfter}. Check skin
            and edges before saving.
          </p>
        </details>
      </section>
    </>
  )
}
