import { useEffectEvent, useEffect, useRef, useState } from "react"
import { Check, ChevronLeft, ChevronRight, Expand, LoaderCircle, RotateCw } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { asCount, post } from "../lib/studioTools.ts"
import { faceNote, faceSetting, type FaceMode, type FaceCue, type FaceTrial } from "../lib/studioLighting.ts"
import { CameraRawCheck, type MatchedBrush } from "./StudioCameraRaw.tsx"
import { checkBrushImages } from "../lib/studioBrushReview.ts"
import { useHoldForCurrent } from "./useHoldForCurrent.ts"
import "../styles/studio-light-set.css"

export type LightingReceipt = { frames: string[]; count: number; token: string; softened?: boolean }
type Entry = { index: number; cue: FaceCue }
type Variant = {
  canProof?: boolean
  areas?: {
    key: string
    crop: string
    preview?: string
    before?: number
    after?: number
    remaining?: FaceCue["reason"] | null
  }[]
  trial?: FaceTrial
  ticket?: string
}
type Option = Variant & {
  name: string
  moreLight?: Variant
  handoff?: MatchedBrush
  strong?: boolean
  face?: string
  reason?: FaceCue["reason"] | null
  reading: FaceCue["reading"]
  id: string
  index: number
  current: string
  crop: string
  unavailable?: string
}
type Result = Option | { error: string }
function visibleOption(card: Option) {
  return card.strong && card.moreLight ? { ...card, ...card.moreLight } : card
}
const image = (bytes: string) => "data:image/jpeg;base64," + bytes
const perPage = 3
const warning = {
  limited: "Too little improvement",
  shadows: "Shadows may lose detail",
  highlights: "Highlights may lose detail",
  faces: "Other details at risk",
  spill: "Surroundings would change",
}
const heldReason = {
  limited: "A stronger brush didn’t give a safe, useful lift.",
  shadows: "More light could hide shadow detail.",
  highlights: "A stronger brush could wash out highlights.",
  faces: "A stronger brush could affect other details.",
  spill: "A stronger brush would change nearby areas.",
}
const reasons = {
  manual: "A subtle change to the selected face.",
  backlight: "This face is in shadow against a bright background.",
  black: "Deep shadows may be hiding detail here.",
  red: "The reds here are close to losing detail.",
  white: "Part of this area looks washed out.",
}
const cueLabel = {
  manual: "Subtle adjustment",
  backlight: "Backlit",
  black: "Deep shadows",
  red: "Strong reds",
  white: "Bright highlights",
}
const afterNote = {
  manual: "Check the light on the face.",
  backlight: "The face is still in shadow against a bright background.",
  black: "Some detail may still be lost in shadow.",
  red: "Check the reds for lost detail in this preview.",
  white: "Check the brightest areas for lost detail in this preview.",
}
const problem = (e: unknown) => (e instanceof Error ? e.message : "Check the lighting again.")

function BrushEvidence({ trial, cue }: { trial: FaceTrial; cue: FaceCue }) {
  const color = !!trial.newClips || !!trial.protection?.newWhite
  const light = trial.after.median - cue.reading.median
  return (
    <div className="sls-evidence">
      {trial.remaining ? <strong>{afterNote[trial.remaining]}</strong> :
        !trial.caution && <strong>{trial.effective < 0
          ? cue.reason === "manual" ? "Less light on this face. Color settings stay the same."
            : "Highlights are softer. Lost detail may still be missing."
          : cue.reason === "manual" ? "More light on this face. Check the edges before applying."
          : "The shadow warning cleared in this preview."}</strong>}
      {trial.recoveryHeld ? <p>{heldReason[trial.recoveryHeld]}</p> :
        trial.narrow ? <p>Check the edges{color && " and bright colors"} around the smaller brush.</p> :
        color ? <p>Check the brightest colors for lost detail.</p> :
        !trial.caution && !!trial.otherShift && <p>Check the light on nearby faces too.</p>}
      <details>
        <summary>Measurements</summary>
        <dl className="sls-spill" aria-label="Preview brightness changes">
          <div><dt>Face</dt><dd>{light > 0 ? "+" : ""}{light} levels</dd></div>
          {cue.faces > 1 && <div><dt>Other faces</dt>
            <dd>{trial.otherShift ? "≤ " + trial.otherShift + " levels" : "Steady"}</dd></div>}
          {trial.spill != null && <div title="Share of sampled pixels outside the face area that changed by more than 3 levels">
            <dt>Outside area</dt><dd>{trial.spill > 0 ? trial.spill + "% shifted" : "Steady"}</dd>
          </div>}
        </dl>
        <p>{faceNote(cue, trial)}</p>
        <p>Levels use a 0–255 scale. The outside check samples the scene beyond the face area at preview size.</p>
        {trial.protection && <p>New near-white areas cover {trial.protection.newWhite}% of the preview.</p>}
        {trial.newClips != null && <p>A color channel neared clipping in {trial.newClips}% of the sampled face area.</p>}
      </details>
    </div>
  )
}

function BrushPreview({ current, trial, mask, toggle, closeUp }: {
  closeUp: boolean
  current: string
  trial: FaceTrial
  mask: boolean
  toggle: () => void
}) {
  const { peek, hold } = useHoldForCurrent()
  return (
    <figure className="sls-mask">
      <button className="sls-compare" {...hold}>
        <img draggable={false} src={image(peek ? current : closeUp ? trial.crop : trial.image)}
          alt={closeUp ? (peek ? "Current detail" : "Preview detail") : (peek ? "Current photo" : "Lighting preview")} />
        {!closeUp && mask && !peek && <img src={"data:image/png;base64," + trial.mask} alt="Face brush coverage" />}
      </button>
      {!closeUp && <button type="button" aria-pressed={mask} onClick={toggle}>
        {mask ? "Hide brush" : "Show brush"}
      </button>}
      <figcaption>
        {peek ? "Current · Release to preview" : "Preview · " + faceSetting(trial)}
        {!peek && <span className="sls-compare-hint">Hold to compare</span>}
      </figcaption>
    </figure>
  )
}

export function StudioLightSet({
  job,
  endpoint,
  available,
  scope,
  mode,
  coverage,
  topic,
  faceOnly = false,
  single = false,
  backLabel,
  back,
  close,
  refresh,
  applied,
  verify,
}: {
  job: string
  endpoint: string
  available: Entry[]
  scope: string
  mode: FaceMode
  coverage: string
  topic?: string
  faceOnly?: boolean
  single?: boolean
  backLabel?: string
  back: () => void
  close: () => void
  refresh: () => void
  applied: (r: LightingReceipt) => void
  verify?: () => Promise<unknown>
}) {
  const [cards, store] = useState<Record<number, Result>>({})
  const [selected, choose] = useState<number[]>([])
  const [seen, mark] = useState<Record<number, boolean>>({})
  const [offset, page] = useState(0)
  const [review, confirm] = useState<number>()
  const [view, show] = useState<"current" | "preview" | "brush">("preview")
  const [observed, remember] = useState<Record<string, string>>({})
  const [proofTicket, proof] = useState<string>()
  const [zoomed, zoom] = useState<string>()
  const [brush, showBrush] = useState<string>()
  const [focus, inspect] = useState<number | undefined>(single ? available[0]?.index : undefined)
  const [choices, identify] = useState<Record<number, string>>({})
  const [saving, save] = useState(false)
  const [error, fail] = useState("")
  const [discard, ask] = useState<"back" | "close" | "refresh">()
  const queue = useRef(Promise.resolve())
  const savingRef = useRef(false)
  const chosen = available.filter(({ index }) => selected.includes(index))
  const final = review !== undefined
  const list = final ? chosen : available
  const start = Math.min(review ?? offset, Math.floor(Math.max(0, list.length - 1) / perPage) * perPage)
  const visible = list.slice(start, start + perPage)
  const [targets, target] = useState<Record<number, string>>({})
  const pending =
    visible.find(({ index }) => index === focus && !cards[index]) ??
    visible.find(({ index }) => !cards[index])
  const next = pending?.index
  const id = pending?.cue.id
  const faces = pending?.cue.faces
  const face = next === undefined ? undefined : targets[next]
  const count = chosen.length
  const checked = Object.keys(seen).length
  const ready = Object.values(seen).filter(Boolean).length
  const accept = useEffectEvent((next: number, result: Result) => {
    if (!("error" in result)) {
      const ok = !!result.ticket
      mark((prev) => ({ ...prev, [next]: ok }))
    }
    store((prev) => {
      const keep = new Set(selected)
      const copy = { ...prev, [next]: result }
      for (const i of Object.keys(copy).map(Number)) {
        if (!keep.has(i) && Object.keys(copy).length > Math.max(12, keep.size + 9)) {
          if (!available.slice(start, start + perPage).some((c) => c.index === i)) delete copy[i]
        }
      }
      return copy
    })
  })
  const dim = faceOnly && mode === "bright"
  const label = mode === "shade" ? "Shadows" : mode === "bright" ? "Highlights" : "Face lighting"
  function turn(delta: number) {
    if (savingRef.current || discard || focus !== undefined) return
    const n = start + delta * perPage
    if (n >= 0 && n < list.length) (final ? confirm : page)(n)
  }
  // One render at a time. Never keep a whole wedding of base64 previews in memory.
  useEffect(() => {
    if (next === undefined || final || discard) return
    let stopped = false
    queue.current = queue.current.then(async () => {
      if (stopped) return
      let result: Result
      try {
        const response = await post<Option>(endpoint, { action: "lightOption", job, index: next, face })
        const more = response.moreLight
        if (response.id !== id || response.index !== next || (face && response.face !== face) ||
          (response.ticket && !response.trial) ||
          (faceOnly && faces && faces > 1 &&
            (response.areas?.length !== faces || !response.face ||
              new Set(response.areas.map(a => a.key)).size !== faces ||
              !response.areas.some(a => a.key === response.face))) ||
          (faceOnly && response.ticket && (!response.trial?.mask || !response.trial.preferred)) ||
          (faceOnly && response.trial && (!Number.isFinite(response.trial.effective) ||
            (dim ? response.trial.effective >= 0 : response.trial.effective <= 0))) ||
          (more && (dim || !faceOnly || !response.ticket || !more.ticket || more.ticket === response.ticket ||
            !response.trial || more.trial?.control !== "faceFill" || !more.trial.preferred || !more.trial.mask ||
            !Number.isFinite(more.trial.effective) || more.trial.effective <= response.trial.effective ||
            more.areas?.length !== response.areas?.length ||
            more.areas?.some((area, i) => area.key !== response.areas?.[i]?.key))) ||
          (response.trial && (response.trial.control === "faceFill") !== faceOnly))
          throw Error("The photo changed. Check again.")
        if (faceOnly && response.trial) {
          const { current, crop, trial, areas } = response
          await checkBrushImages(current, trial.image, crop, trial.crop, trial.mask, areas?.map(a => a.crop))
          if (more?.trial)
            await checkBrushImages(current, more.trial.image, crop, more.trial.crop, more.trial.mask,
              more.areas?.map(a => a.crop))
        }
        result = { ...response, strong: false }
      } catch (e) {
        result = { error: problem(e) }
      }
      if (stopped) return
      accept(next, result)
    })
    return () => {
      stopped = true
    }
  }, [job, id, next, endpoint, final, discard, face, faceOnly, faces, dim])
  function strength(index: number, strong: boolean, handoff?: MatchedBrush, reset = false) {
    const item = cards[index]
    if (!item || "error" in item || (strong && !item.moreLight) ||
      (!handoff && !reset && !!item.strong === strong) || final || savingRef.current || discard) return
    if (handoff && handoff.basedOn !== (strong ? item.moreLight?.ticket : item.ticket)) return
    choose((prev) => prev.filter((i) => i !== index))
    showBrush(undefined)
    store((prev) => ({ ...prev, [index]: { ...item, strong, handoff } }))
  }
  function changeFace(index: number, key: string) {
    if (final || savingRef.current || discard) return
    choose((prev) => prev.filter((i) => i !== index))
    target((prev) => ({ ...prev, [index]: key }))
    mark((prev) => {
      const copy = { ...prev }
      delete copy[index]
      return copy
    })
    store((prev) => {
      const copy = { ...prev }
      delete copy[index]
      return copy
    })
  }
  function requiresFace(item: Option) {
    return faceOnly && (item.areas?.length ?? 0) > 1 && (!item.face || choices[item.index] !== item.face)
  }
  function toggle(index: number) {
    const item = cards[index]
    if (!item || !("ticket" in item) || !item.ticket || savingRef.current || discard) return
    if (!selected.includes(index) && (requiresFace(item) || ((item.areas?.length ?? 0) > 1 && focus !== index))) {
      inspect(index)
      return
    }
    if (selected.includes(index)) {
      choose(selected.filter((i) => i !== index))
      if (final) {
        inspect(undefined)
        if (count === 1) confirm(undefined)
      }
    } else if (count < 60) {
      choose([...selected, index])
    }
  }
  function leave(where: "back" | "close" | "refresh") {
    if (savingRef.current) return
    if (count && !discard) {
      ask(where)
      return
    }
    if (where === "back") back()
    if (where === "close") close()
    if (where === "refresh") refresh()
  }
  function escape() {
    if (savingRef.current) return
    if (discard) ask(undefined)
    else if (!single && focus !== undefined) inspect(undefined)
    else if (final) confirm(undefined)
    else leave("close")
  }
  const solo = single && available.length === 1 ? cards[available[0].index] : undefined
  const canApplyOne = solo && "ticket" in solo && !!solo.ticket && !requiresFace(solo)
  async function apply() {
    if (savingRef.current || discard || error) return
    if (single ? !canApplyOne : !count || !final || focus !== undefined) return
    savingRef.current = true
    save(true)
    try {
      const selected = (single ? available : chosen).map(({ index }) => {
        const item = cards[index]
        if (!item || "error" in item) throw Error("Check these photos again.")
        const c = visibleOption(item)
        if (!c.ticket || requiresFace(c)) throw Error("Check these photos again.")
        if (c.handoff && c.handoff.basedOn !== c.ticket) throw Error("Check the Lightroom setting again.")
        return { ticket: c.handoff?.ticket ?? c.ticket, index, face: (c.areas?.length ?? 0) > 1 ? c.face : undefined }
      })
      await verify?.()
      const r = await post<LightingReceipt>(endpoint, { action: "applyLights", job, selected, confirm: true })
      applied(r)
    } catch (e) {
      fail(problem(e))
      savingRef.current = false
      save(false)
    }
  }
  const detail = visible.find((x) => x.index === focus)
  const focused = detail && cards[detail.index]
  const candidate = focused && !("error" in focused) ? visibleOption(focused) : undefined
  const needsChoice = candidate && requiresFace(candidate)
  const canProof = candidate?.canProof && candidate.ticket && candidate.face && candidate.trial &&
    !needsChoice && !saving && !discard && !final && !error
  if (canProof && proofTicket === candidate.ticket && detail && focused && !("error" in focused)) {
    return <CameraRawCheck
      key={proofTicket}
      original={focused}
      index={detail.index}
      endpoint={endpoint}
      job={job}
      back={() => proof(undefined)}
      select={(strong, match) => { proof(undefined); strength(detail.index, strong, match) }}
      record={(ticket, note) => remember((prev) => ({ ...prev, [ticket]: note }))}
    />
  }
  const check = canProof && <Button variant="ghost" onClick={() => proof(candidate.ticket)}>Check in Camera Raw</Button>
  function includeButton(index: number, name: string) {
    const includes = selected.includes(index)
    return (
      <button
        className="sls-choose"
        disabled={saving || (!includes && (count >= 60 || !!needsChoice))}
        onClick={() => toggle(index)}
        aria-pressed={includes}
        aria-label={"Include " + name}
      >
        {includes && <Check size={14} />}
        {includes ? "Included" : "Include"}
      </button>
    )
  }
  return (
    <Modal
      open
      xl
      focusTitle
      title={
        discard
          ? "Discard your selection?"
          : detail
            ? dim ? "Soften face brightness" : "Compare lighting"
            : final
              ? "Review " + asCount(count)
              : "Light on faces"
      }
      testId="studio-light-set"
      onOpenChange={(open) => {
        if (!open) escape()
      }}
      onEscapeKeyDown={(e) => {
        e.preventDefault()
        escape()
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.metaKey || e.ctrlKey || e.altKey || e.repeat || saving || discard || detail) return
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault()
          turn(e.key === "ArrowRight" ? 1 : -1)
        }
        const entry = visible[Number(e.key) - 1]
        if (!final && entry && /^[123]$/.test(e.key)) toggle(entry.index)
      }}
      footer={
        single ? (
          <div className="sls-actions">
            <Button variant="ghost" disabled={saving} onClick={close}>Cancel</Button>
            {check}
            <span role="status">{needsChoice ? "Choose the face you mean above" : "This photo only"}</span>
            {error ? <Button onClick={refresh}>Check again</Button> :
              <Button variant="primary" disabled={saving || !canApplyOne} onClick={apply}>
                {saving ? "Checking…" : "Apply to this photo"}
              </Button>}
          </div>
        ) : discard ? (
          <div className="sls-actions">
            <Button onClick={() => ask(undefined)}>Keep reviewing</Button>
            <Button variant="danger" onClick={() => leave(discard)}>
              Discard selection
            </Button>
          </div>
        ) : (
          <div className="sls-actions">
            <Button
              variant="ghost"
              disabled={saving}
              onClick={
                detail ? () => inspect(undefined) : final ? () => confirm(undefined) : () => leave("back")
              }
            >
              <ChevronLeft size={14} />
              {detail ? "Grid" : final ? "Keep choosing" : backLabel ?? (faceOnly ? "Chat" : "Lighting check")}
            </Button>
            <span role="status">
              {saving
                ? "Verifying every change…"
                : detail
                  ? needsChoice ? "Choose a face to include this photo" : ""
                  : final
                    ? "One undo restores the set"
                    : count === 60
                      ? "60 selected · Limit reached"
                      : count
                        ? count + " selected"
                        : "Select the changes you like"}
            </span>
            {check}
            {detail && focused && "ticket" in focused && focused.ticket && includeButton(detail.index, focused.name)}
            {!detail && (
              <>
                {(!faceOnly || backLabel || final) && (
                  <Button variant="ghost" disabled={saving} onClick={() => leave("close")}>
                    Cancel
                  </Button>
                )}
                {error ? (
                  <Button onClick={() => leave("refresh")}>
                    <RotateCw size={14} />
                    {backLabel ?? "Check again"}
                  </Button>
                ) : (
                  <Button
                    variant="primary"
                    disabled={!count || saving || next !== undefined}
                    onClick={
                      final
                        ? apply
                        : () => {
                            show("preview")
                            confirm(0)
                          }
                    }
                  >
                    {saving ? (
                      <>
                        <LoaderCircle className="animate-spin" size={14} />
                        Applying…
                      </>
                    ) : final ? (
                      "Apply to " + asCount(count)
                    ) : count ? (
                      "Review " + asCount(count)
                    ) : (
                      "Review selection"
                    )}
                  </Button>
                )}
              </>
            )}
          </div>
        )
      }
    >
      {discard ? (
        <p>You’ve chosen changes for {asCount(count)}. The photos themselves haven’t changed.</p>
      ) : (
        <>
          {!detail && (
            <div className="sls-bar">
              <div>
                <strong>{final ? faceOnly ? "Face brushes only" : "Lighting adjustments only"
                  : scope + " · " + (topic ?? (faceOnly && single ? "Face light" : dim ? "Bright faces" : faceOnly ? "Faces in shadow" : label))}</strong>
                <div>
                  {final
                    ? faceOnly ? "One soft brush per photo. Finish in Lightroom writes the XMP separately."
                      : "These sliders affect each whole photo. Originals and XMPs stay untouched."
                    : coverage}
                </div>
              </div>
              <div className="sl-options" role="group" aria-label="Show full photos">
                <button aria-pressed={view === "current"} onClick={() => show("current")}>
                  Current
                </button>
                <button aria-pressed={view === "preview"} onClick={() => show("preview")}>
                  Preview
                </button>
                {faceOnly && (
                  <button aria-pressed={view === "brush"} onClick={() => show("brush")}>
                    Brush
                  </button>
                )}
              </div>
              {list.length > perPage && (
                <div className="sls-pages">
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label="Previous photos"
                    disabled={!start || saving}
                    onClick={() => turn(-1)}
                  >
                    <ChevronLeft size={16} />
                  </Button>
                  <span>
                    {start + 1}{visible.length > 1 ? "–" + (start + visible.length) : ""} of {list.length}
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label="Next photos"
                    disabled={start + perPage >= list.length || saving}
                    onClick={() => turn(1)}
                  >
                    <ChevronRight size={16} />
                  </Button>
                </div>
              )}
            </div>
          )}
          {error && (
            <p className="sls-alert" role="alert">
              {error}
            </p>
          )}
          <div className={detail ? "sls-detail" : "sls-grid"} data-brush={faceOnly || undefined}
            data-columns={visible.length}>
            {(detail ? [detail] : visible).map(({ index, cue }) => {
              const item = cards[index]
              if (!item || "error" in item)
                return (
                  <div className="sls-wait" key={index}>
                    {item ? (
                      <>
                        <span>{item.error}</span>
                        <Button
                          size="sm"
                          onClick={() =>
                            store((prev) => {
                              const copy = { ...prev }
                              delete copy[index]
                              return copy
                            })
                          }
                        >
                          Retry
                        </Button>
                      </>
                    ) : (
                      <>
                        <LoaderCircle className={next === index ? "animate-spin" : ""} size={18} />
                        {next === index ? "Testing the light…" : "Waiting for preview"}
                      </>
                    )}
                  </div>
                )
              const card = visibleOption(item)
              const t = card.trial
              const note = card.handoff ? "Matched XMP +" + card.handoff.ev.toFixed(2) + " EV · " + card.handoff.note :
                card.ticket && observed[card.ticket]
              const group = card.areas && card.areas.length > 1
              const closeUp = !!t?.mask && zoomed === card.id
              const needsFace = group && !detail && !selected.includes(index)
              const includes = selected.includes(index)
              const blocked = card.unavailable || (t?.caution && warning[t.caution]) || "No clear gain"
              return (
                <article key={index} data-selected={includes}>
                  {detail ? (
                    <div className="sls-pair">
                      <figure className={t?.mask ? "sls-mask" : undefined}>
                        <img src={image(closeUp ? card.crop : card.current)} alt={closeUp ? "Current detail" : "Current photo"} />
                        {t?.mask && <button type="button" aria-pressed={closeUp}
                          onClick={() => { zoom(closeUp ? undefined : card.id); showBrush(undefined) }}>
                          {closeUp ? "Full photo" : "Face detail"}
                        </button>}
                        <figcaption>Current · {card.name}</figcaption>
                      </figure>
                      {t?.mask ? (
                        <BrushPreview key={card.ticket ?? card.face} trial={t}
                          closeUp={closeUp} current={closeUp ? card.crop : card.current}
                          mask={brush === card.id}
                          toggle={() => showBrush(brush === card.id ? undefined : card.id)} />
                      ) : t && (
                        <figure>
                          <img src={image(t.image)} alt="Lighting preview" />
                          <figcaption>Preview · {faceSetting(t)}</figcaption>
                        </figure>
                      )}
                      {!t && (
                        <figure>
                          <img src={image(card.crop)} alt="Selected face area" />
                          <figcaption>Selected area · Current</figcaption>
                        </figure>
                      )}
                    </div>
                  ) : (
                    <button
                      className="sls-view"
                      onClick={() => inspect(index)}
                      disabled={saving}
                      aria-label={"Compare " + card.name}
                    >
                      <img src={image(view !== "current" && t ? t.image : card.current)} alt={card.name} />
                      {view === "brush" && t?.mask && (
                        <img src={"data:image/png;base64," + t.mask} alt={"Brush on " + card.name} />
                      )}
                      <Expand size={13} />
                    </button>
                  )}
                  {detail && group && !final && (
                    <div className="sls-targets" role="group" aria-label="Choose a face to check">
                      <div>
                        <strong>{needsChoice || !t ? "Choose a face" : "Brightness by face"}</strong>
                        {t && !faceOnly && <p>Current → preview</p>}
                        {t && !needsChoice && includes && <p>Switching faces clears this selection.</p>}
                      </div>
                      <section className="sls-faces">
                        {card.areas?.map(({ key, crop, preview, before, after, remaining }, i) => {
                          const delta = before != null && after != null ? after - before : undefined
                          const change = delta == null
                            ? undefined
                            : "Brightness " + before + " → " + after + (remaining ? " · " + cueLabel[remaining] : "")
                          return (
                            <button
                              key={key}
                              aria-pressed={key === card.face && !needsChoice}
                              aria-label={"Check face " + (i + 1)}
                              aria-description={change}
                              title={change}
                              disabled={saving}
                              onClick={() => {
                                if (faceOnly) identify((prev) => ({ ...prev, [index]: key }))
                                if (key !== card.face) changeFace(index, key)
                              }}
                            >
                              <img src={image(crop)} alt="" />
                              {preview && !faceOnly && <img src={image(preview)} alt="" />}
                              {delta != null && (
                                <span>
                                  Face {i + 1} · <strong>{delta > 0 && "+"}{delta}</strong>
                                </span>
                              )}
                            </button>
                          )
                        })}
                      </section>
                    </div>
                  )}
                  <div className="sls-light">
                    {detail && !final && item.trial && item.moreLight?.trial ? (
                      <div className="sls-pair sls-strength" role="group" aria-label="Face light strength">
                        <figure>
                          <img src={image(card.crop)} alt="Current detail" />
                          <figcaption>Current</figcaption>
                        </figure>
                        {[item.trial, item.moreLight.trial].map((choice, pos) => (
                          <button
                            key={pos}
                            disabled={saving}
                            aria-pressed={!!card.strong === (pos === 1)}
                            aria-description={faceSetting(choice) + (choice.remaining ? " · " + cueLabel[choice.remaining] : "")}
                            onClick={() => strength(index, pos === 1)}
                          >
                            <img alt="" src={image(choice.crop)} />
                            <span>{pos ? "More light" : "Gentle"}</span>
                          </button>
                        ))}
                      </div>
                    ) : t && !(detail && faceOnly) && (
                      <div className="sls-pair">
                        {[card.crop, t.crop].map((bytes, pos) => (
                          <figure key={pos}>
                            <img alt={pos ? "Preview detail" : "Current detail"} src={image(bytes)} />
                            <figcaption>{pos ? "Preview" : "Current"}</figcaption>
                          </figure>
                        ))}
                      </div>
                    )}
                    {!detail && !t && (
                      <div className="sls-pair">
                        <figure>
                          <img src={image(card.crop)} alt="Current detail" />
                          <figcaption>Current</figcaption>
                        </figure>
                        <span>No adjustment</span>
                      </div>
                    )}
                    {detail && t && (
                      <div aria-live="polite">
                        {faceOnly ? (
                          <>
                            {note && <p className="sls-adobe-note">{note}
                              {card.handoff && !final && <button disabled={saving} onClick={() =>
                                strength(index, !!card.strong, undefined, true)}>Reset XMP</button>}
                            </p>}
                            <BrushEvidence trial={t} cue={{ ...cue, reason: card.reason ?? cue.reason, reading: card.reading }} />
                          </>
                        ) : (
                          <>
                            {t.remaining ? (
                              <strong>{afterNote[t.remaining]}</strong>
                            ) : card.reason && <strong>{reasons[card.reason]}</strong>}
                            <p>
                              {group && !t.caution
                                ? "This face moves from " + card.reading.median + " to " + t.after.median +
                                  ". The adjustment affects everyone in the photo."
                                : faceNote({ ...cue, reading: card.reading }, t)}
                            </p>
                            {t.protection && (
                              <p>
                                {t.protection.held ? "Held back to protect highlights. " : ""}
                                {t.protection.newWhite === 0
                                  ? "No new near-white patches at this preview size."
                                  : "New near-white patches cover " +
                                    (t.protection.newWhite < 0.001 ? "less than 0.001" : Number(t.protection.newWhite.toFixed(3))) +
                                    "% of the preview."}
                              </p>
                            )}
                          </>
                        )}
                      </div>
                    )}
                  </div>
                  {detail ? !card.ticket && <p className="sls-alert">{blocked}</p> : (
                    <div className="sls-caption">
                      <div>
                        <strong>{card.name}</strong>
                        <span>
                          {card.ticket && t ? faceSetting(t) : blocked}
                          {note && <span className="sls-residual">{note}</span>}
                          {t?.remaining && card.ticket && (
                            <span className="sls-residual">
                              {faceOnly && !dim && !backLabel ? "Still " + (t.remaining === "backlight" ? "backlit" : "in shadow") : cueLabel[t.remaining] + " in preview"}
                              {card.moreLight && !final && !card.strong ? " · Two strengths" : ""}
                            </span>
                          )}
                        </span>
                      </div>
                      {single ? null : needsFace ? (
                        <button
                          className="sls-choose"
                          aria-label={(faceOnly ? "Choose face in " : "Check faces in ") + card.name}
                          onClick={() => inspect(index)}
                        >
                          {faceOnly ? "Choose face" : "Check faces"}
                        </button>
                      ) : card.ticket ? includeButton(index, card.name) : (
                        <small>Unchanged</small>
                      )}
                    </div>
                  )}
                </article>
              )
            })}
          </div>
          {!detail && !final && (
            <div className="sls-status">
              <span aria-live="polite">
                {checked} of {available.length} tested{checked ? " · " + ready + " suggested" : ""}
              </span>
              <span>{view === "brush"
                ? "Green shows the brush area. Select a photo to inspect the edges."
                : faceOnly
                ? "One soft brush per photo. Check the edges and nearby faces."
                : "Check the face area. Sliders affect the whole photo."}</span>
            </div>
          )}
        </>
      )}
    </Modal>
  )
}
