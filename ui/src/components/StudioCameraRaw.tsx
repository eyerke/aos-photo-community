import { useRef, useState } from "react"
import { ChevronLeft, LoaderCircle } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { post } from "../lib/studioTools.ts"
import { checkBrushImages } from "../lib/studioBrushReview.ts"
import { faceRenderGap, faceSetting, type FaceTrial } from "../lib/studioLighting.ts"

const image = (bytes: string) => "data:image/jpeg;base64," + bytes
type Variant = { trial?: FaceTrial; ticket?: string; canProof?: boolean }
type Source = Variant & {
  name: string
  face?: string
  reading: { median: number }
  current: string
  crop: string
  strong?: boolean
  moreLight?: Variant
}
export type MatchedBrush = { ticket: string; basedOn: string; ev: number; note: string }
type Proof = {
  gap?: string
  matchKey?: string
  unavailable?: string
  baseline: string
  ticket: string
  current: string
  preview: string
  crop: string
  afterCrop: string
  before: number
  after: number
  gain: number
  studioGain: number
  otherShift: number
  spill: number
  newClips: number
}
type RenderedMatch = Proof & { matchedTicket: string; xmpEV: number }

function note(result: Proof) {
  if (result.newClips > 0) return "Camera Raw · Check bright colors for lost detail."
  if (result.otherShift > 2) return "Camera Raw · Other faces changed too."
  if (result.spill > 0.1) return "Camera Raw · Light spreads beyond this face."
  return "Camera Raw · Face brightness " + result.before + " → " + result.after
}

export function CameraRawCheck({ original, index, endpoint, job, back, select, record }: {
  original: Source
  index: number
  endpoint: string
  job: string
  back: () => void
  select: (strong: boolean, match?: MatchedBrush) => void
  record: (ticket: string, note: string) => void
}) {
  const [strong, choose] = useState(!!original.strong)
  const [results, show] = useState<Record<string, Proof>>({})
  const card = strong ? { ...original, ...original.moreLight } : original
  const proof = card.ticket ? results[card.ticket] : undefined
  const alternate = strong ? original : original.moreLight
  const other = alternate?.ticket ? results[alternate.ticket] : undefined
  const [matches, keepMatch] = useState<Record<string, RenderedMatch>>({})
  const [view, viewAs] = useState<"studio" | "camera" | "matched">("camera")
  const studio = view === "studio"
  const matched = card.ticket ? matches[card.ticket] : undefined
  const active = view === "matched" ? matched : undefined
  const [busy, wait] = useState(false)
  const [error, fail] = useState("")
  const sending = useRef(false)
  const trial = card.trial!
  async function compare(next: boolean) {
    const option = next ? original.moreLight : original
    if (sending.current || !option?.ticket || !option.canProof || !option.trial || !original.face) return
    sending.current = true
    wait(true)
    fail("")
    try {
      const { ticket } = option
      const result = results[ticket] ?? await post<Proof>(endpoint, {
        job, action: "cameraRaw", index, ticket, face: original.face, confirm: true,
      })
      if (result.ticket !== ticket || !result.preview || !result.current || !result.crop ||
          !result.afterCrop || result.studioGain !== option.trial.after.median - original.reading.median ||
          result.gain !== result.after - result.before || !result.baseline ||
          (proof && (proof.baseline !== result.baseline || Math.abs(proof.before - result.before) > 1))) {
        throw Error("The previews don’t match. Check the lighting again.")
      }
      await checkBrushImages(result.current, result.preview, result.crop, result.afterCrop)
      const gap = faceRenderGap(original.reading.median, option.trial.after.median, result.before, result.after)
      show((prev) => ({ ...prev, [ticket]: { ...result, gap } }))
      record(ticket, note(result))
      choose(next)
      viewAs("camera")
    } catch (e) {
      fail(e instanceof Error ? e.message : "Check the lighting again.")
    } finally {
      sending.current = false
      wait(false)
    }
  }
  async function match() {
    if (sending.current || !proof?.matchKey || !original.face || matched) return
    sending.current = true
    wait(true)
    fail("")
    try {
      const result = await post<RenderedMatch | {ticket: string; baseline: string; unavailable: string}>(endpoint, {
        job, action: "cameraRaw", index, ticket: proof.ticket, face: original.face, match: proof.matchKey, confirm: true,
      })
      if (result.ticket !== proof.ticket || result.baseline !== proof.baseline)
        throw Error("The previews don’t match. Check the lighting again.")
      if (!("matchedTicket" in result)) {
        if (!result.unavailable) throw Error("Check the lighting again.")
        show((prev) => ({ ...prev, [proof.ticket]: { ...proof, matchKey: undefined, unavailable: result.unavailable } }))
        record(proof.ticket, "Camera Raw · " + result.unavailable)
        viewAs("camera")
        return
      }
      if (!result.matchedTicket || result.matchedTicket === proof.ticket || result.studioGain !== proof.studioGain ||
          !result.preview || !result.current || !result.crop || !result.afterCrop ||
          !(result.xmpEV > 0 && result.xmpEV <= .5 && result.xmpEV < trial.effective) ||
          Math.abs(result.before - proof.before) > 1 || result.gain !== result.after - result.before ||
          Math.abs(result.gain - proof.studioGain) > 2 || result.gain >= proof.gain) {
        throw Error("The adjustment couldn’t be verified. Keep the original brush.")
      }
      await checkBrushImages(result.current, result.preview, result.crop, result.afterCrop)
      const gap = faceRenderGap(original.reading.median, trial.after.median, result.before, result.after)
      keepMatch((prev) => ({ ...prev, [result.ticket]: { ...result, gap } }))
      viewAs("matched")
    } catch (e) {
      fail(e instanceof Error ? e.message : "Check the lighting again.")
    } finally {
      sending.current = false
      wait(false)
    }
  }
  const checked = active ?? proof
  const adobe = !studio && checked
  const source = adobe ? "Camera Raw" : "Studio"
  const before = adobe ? adobe.before : card.reading.median
  const after = adobe ? adobe.after : trial.after.median
  const strength = strong ? "More light" : "Gentle"
  const difference = proof ? proof.gain - proof.studioGain : 0
  const bothRisk = proof && other && proof.newClips > 0 && other.newClips > 0
  const held = proof?.unavailable
  const advice = checked && (
    active ? active.newClips > 0 ? "Closer lift. Check the brightest colors." : "A closer lift with a softer Lightroom brush." :
    held ? "No closer match for " + strength + "." :
    bothRisk ? "Both strengths risk losing color detail." :
    checked.newClips > 0 ? "Check the brightest colors on the face for lost detail." :
    checked.otherShift > 2 ? "Check the light on the other faces too." :
    checked.spill > 0.1 ? "Look around the edges. The light extends beyond this face." :
    proof && proof.studioGain < 0 && Math.abs(difference) >= 3 ?
      difference < 0 ? "Camera Raw darkens this face more." : "Camera Raw darkens this face less." :
    difference >= 3 ? "Camera Raw lifts this face more." :
    difference <= -3 ? "Camera Raw lifts this face less." :
    "The brightness change is similar in both previews."
  )
  return (
    <Modal open xl focusTitle testId="studio-camera-raw" title={proof ? "Compare face light" : "Check in Camera Raw"}
      onOpenChange={(open) => { if (!open) back() }}
      onKeyDown={(e) => e.stopPropagation()}
      footer={
        <div className="sls-actions">
          <Button variant="ghost" onClick={back}><ChevronLeft size={14} />Back to lighting</Button>
          {proof ? <>
            {busy && <span role="status">Rendering in Photoshop…</span>}
            {alternate?.canProof && <Button variant={held && strong ? "primary" : undefined} disabled={busy} onClick={() => compare(!strong)}>
              {other ? "View " : "Check "}{strong ? "Gentle" : "More light"}{!other && " in Photoshop"}
            </Button>}
            {active ? (
              <Button variant="primary" disabled={busy} onClick={() => select(strong, {
                basedOn: active.ticket, ticket: active.matchedTicket, ev: active.xmpEV, note: note(active),
              })}>Choose matched brush</Button>
            ) : <>
              {strong !== !!original.strong && <Button disabled={busy} onClick={() => select(strong)}>
                Preview {strength} in Studio
              </Button>}
              {proof.matchKey && !matched && !studio &&
                <Button variant="primary" disabled={busy} onClick={match} aria-describedby="sls-match-help">
                  {busy && <LoaderCircle className="animate-spin" size={14} />}Match Studio lift
                </Button>}
            </>}
          </> : <>
            <span role="status">{busy ? "Rendering in Photoshop…" : "This photo only"}</span>
            <Button variant="primary" disabled={busy} onClick={() => compare(strong)}>
              {busy && <LoaderCircle size={14} className="animate-spin" />}
              {error ? "Try again" : "Compare in Photoshop"}
            </Button>
          </>}
        </div>
      }>
      <div className="sls-detail sls-adobe">
        <div className="sls-bar">
          <div>
            <strong>{card.name}</strong>
            <div>{strength} · {active ? "Lightroom brush +" + active.xmpEV.toFixed(2) + " EV" : faceSetting(trial)}</div>
          </div>
          {proof && <div className="sl-options" role="group" aria-label="Preview renderer">
            <button aria-pressed={studio} onClick={() => viewAs("studio")}>Studio</button>
            <button aria-pressed={view === "camera"} onClick={() => viewAs("camera")}>Camera Raw</button>
            {matched && <button aria-pressed={view === "matched"} onClick={() => viewAs("matched")}>Matched</button>}
          </div>}
        </div>
        <article>
          <div className="sls-pair">
            {(adobe ? [adobe.current, adobe.preview] : [card.current, trial.image]).map((bytes, i) => (
              <figure key={i}>
                <img alt={source + (i ? " with face light" : " before face light")} src={image(bytes)} />
                <figcaption>{source} · {i ? active ? "Matched" : strength : "Current"}</figcaption>
              </figure>
            ))}
          </div>
          <div className="sls-light">
            <div className="sls-pair">
              {(adobe ? [adobe.crop, adobe.afterCrop] : [card.crop, trial.crop]).map((bytes, i) => (
                <figure key={i}>
                  <img src={image(bytes)} alt={i ? "Preview detail" : "Current detail"} />
                  <figcaption>{i ? "After" : "Before"} · {i ? after : before}</figcaption>
                </figure>
              ))}
            </div>
            <div className="sls-evidence" aria-live="polite">
              {proof && checked ? <>
                <strong>{advice}</strong>
                {checked.newClips > 0 && <p>A color channel nears its limit in {checked.newClips < 0.1 ? "under 0.1" :
                  checked.newClips.toFixed(1)}% of this face area after the brush.</p>}
                <p>{checked.gap}</p>
                <div className="sls-readings" role="group" aria-label="Face brightness out of 255">
                  <span>Studio · 0–255</span><b>{card.reading.median} → {trial.after.median}</b><span>{proof.studioGain > 0 && "+"}{proof.studioGain}</span>
                  <span>Camera Raw</span><b>{proof.before} → {proof.after}</b><span>{proof.gain > 0 && "+"}{proof.gain}</span>
                  {matched && <>
                    <span>Matched</span><b>{matched.before} → {matched.after}</b><span>+{matched.gain}</span>
                  </>}
                </div>
                {other && !matched && <p>{strong ? "Gentle" : "More light"} in Camera Raw reached {other.after}{bothRisk &&
                  " with " + (other.newClips < 0.1 ? "under 0.1" : other.newClips.toFixed(1)) + "% near the limit"}.</p>}
                {held ? <p role="status">{held} {strong && alternate?.canProof ? "Compare Gentle before deciding." : "You can keep the current light."}</p> :
                  active ? <p>Only the XMP brush changes. Your Studio edit stays the same.</p> :
                  proof.matchKey && !matched && !studio ?
                    <p id="sls-match-help">Test up to two softer settings in Photoshop to match the lift. The base color stays the same.</p>
                    : <p>Lightroom may render this differently.</p>}
                {error && <p role="alert">{error}</p>}
              </> : error ? <p role="alert">{error}</p> : busy ? <>
                <strong>Comparing the same RAW with and without face light.</strong>
                <p>You can go back while Photoshop finishes. Nothing will be applied.</p>
              </> : <>
                <strong>See how Adobe renders this brush.</strong>
                <p>Open Photoshop with no documents. Allow Automation if your Mac asks.</p>
                <p>Each check renders two temporary copies on this Mac. Your RAW, XMP and Lightroom catalog stay untouched.</p>
              </>}
            </div>
          </div>
        </article>
      </div>
    </Modal>
  )
}
