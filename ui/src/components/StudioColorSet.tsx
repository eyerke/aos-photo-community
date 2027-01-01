import { useEffect, useRef, useState, type CSSProperties } from "react"
import { ArrowLeft, ArrowUp, Check, ChevronDown, EyeOff, LoaderCircle, LockKeyhole, Pause, ScanFace, Search, Undo2 } from "lucide-react"
import { renderUrl } from "../lib/api.ts"
import { asCount, post, scopes } from "../lib/studioTools.ts"
import type { ColorScope } from "../lib/studioBalance.ts"
import {
  canIgnore,
  detectionCaption,
  faceDifferences,
  plannedView,
  reviewOrder,
  sampleCoverage,
  sampleQuestion,
  sampleReading,
  sampleTrend,
  topics,
  type SampleNotes,
  type SampleTopic,
} from "../lib/studioSample.ts"
import { ColorPair } from "./StudioColorProof.tsx"
import {
  checkFaces,
  checkLight,
  lightTarget,
  refinementHint,
  refinePhoto,
  type ColorResult,
  type ColorView,
  type Refinement,
} from "../lib/studioColor.ts"
import type { LightingReceipt } from "./StudioLightSet.tsx"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import "../styles/studio-color-set.css"

export type ColorCheck = { sid: string; scope: ColorScope; review?: string; targets?: Record<string, string> }
type Frame = { id: string; filename: string; camera?: string; lens?: string; iso?: number }
type Sample = { key: string; items: Frame[]; total: number; ready: number; available: number; cameras: number; manual?: boolean }
type Pair = ColorResult & {
  frame: string
  studio: string
  canRefine?: boolean
  refined?: Refinement
  unavailable?: string
}
type Receipt = LightingReceipt & { matched?: number }
type Queue = { kind: "color" | "light"; ids: string[] }
function previewView(r: Pair, choice?: string): ColorView {
  if (choice !== undefined) return plannedView(r, choice) ?? "Current XMP"
  if (r.portrait) return "Faces"
  if (r.balanced) return "Balanced"
  if (r.refined) return "Refined"
  return r.ticket ? "As Shot" : "Current XMP"
}
function previewData(r: Pair, version: ColorView) {
  switch (version) {
    case "Current XMP": return r.current
    case "As Shot": return r.camera
    case "Refined": return r.refined?.camera
    case "Balanced": return r.balanced?.camera
    case "Faces": return r.portrait?.camera
  }
}
const failure = (e: unknown) => (e instanceof Error ? e.message : "Check the original and try again.")
const label: Record<ColorResult["reason"], string> = {
  closer: "Compare",
  face: "Check faces",
  mixed: "Mixed light",
  clipping: "Check detail",
  framing: "Framing differs",
  detail: "Low detail",
  detector: "Faces unverified",
  farther: "Keep current",
  similar: "Little change",
}

export function StudioColorSet({
  request,
  close,
  refresh,
  applied,
}: {
  request: ColorCheck
  close: () => void
  refresh?: () => void
  applied: (receipt: Receipt) => void
}) {
  const { sid, scope, review, targets } = request
  const url = sid + "/color-check"
  const [size, amount] = useState(6)
  const [attempt, restart] = useState(0)
  const [plan, setPlan] = useState<Sample>()
  const [results, show] = useState<Record<string, Pair>>({})
  const [choices, choose] = useState<Record<string, string>>({})
  // Notes exist only for this open check. They are never save tickets.
  const [notes, annotate] = useState<Record<string, SampleNotes>>({})
  const [ratios, setRatios] = useState<Record<string, number>>({})
  const [active, select] = useState<Frame>()
  const [topic, setTopic] = useState<SampleTopic>()
  const [question, ask] = useState("")
  const [clarify, setClarify] = useState(false)
  const search = useRef<HTMLInputElement>(null)
  const gallery = useRef<HTMLDivElement>(null)
  const detail = useRef<HTMLDivElement>(null)
  const returning = useRef<{id?: string; index: number} | undefined>(undefined)
  const [view, switchTo] = useState<ColorView>("Current XMP")
  const [busy, work] = useState<"plan" | "compare" | "refine" | "queue" | "light" | "faces" | "save" | undefined>("plan")
  // Staging more comparisons never adds a save ticket to the user's choices.
  const [queue, setQueue] = useState<Queue>()
  const staged = queue?.ids
  const lighting = queue?.kind === "light"
  const [interrupted, markInterrupted] = useState(false)
  const [paused, pause] = useState(false)
  const [share, shareReadings] = useState(false)
  const [error, fail] = useState("")
  const stopped = useRef(false)
  const fit = useRef<(event: KeyboardEvent) => void>(null)
  const sending = useRef(false)
  const live = useRef(false)
  const consumed = useRef<string | undefined>(undefined)
  const result = active && results[active.id]
  const offer =
    view === "Faces"
      ? result?.portrait?.ticket
      : view === "Balanced"
        ? result?.balanced?.ticket
        : view === "Refined"
          ? result?.refined?.ticket
          : view === "As Shot"
            ? result?.ticket
            : undefined
  const count = Object.keys(choices).length
  const hasRefined = Object.entries(choices).some(
    ([id, ticket]) =>
      results[id]?.portrait?.ticket === ticket ||
      results[id]?.refined?.ticket === ticket ||
      results[id]?.balanced?.ticket === ticket,
  )
  const measured = Object.keys(results).length
  const items = plan?.items ?? []
  const comparing = busy === "compare"
  const invalidChoice = Object.entries(choices).some(([id, ticket]) => !results[id] || !plannedView(results[id], ticket))
  const stale = invalidChoice || /changed|expired|rebuild/i.test(error)
  const [running, setRunning] = useState("")
  const suggestions = Object.values(results).filter(
    (r) => r.ticket || r.refined || r.balanced || r.portrait,
  ).length
  const completed = measured > 0 && measured === items.length
  const refining = busy === "queue"
  const colorCandidates = items.filter(({id}) => {
    const r = results[id]
    const remainingGap = r?.ticket ? r?.cameraGap : r?.currentGap
    return r?.canRefine && !choices[id] && !r.refined && !r.balanced && !r.portrait &&
      remainingGap != null && remainingGap >= 12
  })
  const lightCandidates = items
    .filter(f => !choices[f.id] && lightTarget(results[f.id]))
    .sort((a, b) => {
      const first = lightTarget(results[a.id])!
      const second = lightTarget(results[b.id])!
      return first.rank - second.rank || second.gap - first.gap
    })
  const candidates = lighting ? lightCandidates : colorCandidates
  const offerQueue = completed && items.length > 1 && !stale && !queue && !topic
  const progress = staged ? staged.filter(id =>
    lighting ? !lightTarget(results[id]) : !results[id]?.canRefine
  ).length : 0
  const readings = Object.fromEntries(Object.entries(results).map(([id, proof]) =>
    [id, sampleReading(proof, choices[id], notes[id])]))
  const checked = items.filter(f => readings[f.id])
  const { ordered, reasons } = reviewOrder(checked, readings)
  const trend = sampleTrend(Object.values(readings))
  const matches = (key: SampleTopic) => key === "first" ? ordered.slice(0, 3)
    : key === "review" ? ordered : checked.filter(f => readings[f.id].flags[key])
  const pending = topic === "first" || topic === "review"
  const reviewed = matches("reviewed").length
  const currentPlan = active && readings[active.id]
  const lookingAtPlan = currentPlan && currentPlan.view === view
  const filtered = topic ? matches(topic) : checked
  const visible = staged && !refining ? candidates : topic ? filtered : items
  // A portrait and a landscape can share a baseline without clipping either.
  // Use the proof itself. RAW metadata can describe the unrotated sensor.
  const strip = topic === "first" && visible.length === 3 ? visible.map(f => ratios[f.id]) : []
  const layout = strip.length && strip.every(r => r >= .58 && r <= 1.8) ? {
    "--cs-cols": strip.map(r => "minmax(0," + r + "fr)").join(" "),
    "--cs-aspects": strip.reduce((sum, r) => sum + r, 0),
  } as CSSProperties : undefined
  const coverage = topic ? checked.filter(f => sampleCoverage(readings[f.id], topic)).length : 0
  // A recheck can remove the last match. Keep that photo open until the
  // photographer moves or returns to the updated list.
  const navigation = active && !filtered.includes(active) ? [active, ...filtered] : filtered
  const canAsk = !!measured && !staged && !busy && !stale
  function focusOn(next?: SampleTopic) {
    setTopic(next)
    setClarify(false)
    ask("")
  }
  useEffect(() => {
    if (active) {
      detail.current?.focus({preventScroll: true})
      detail.current?.scrollIntoView({block: "start"})
      return
    }
    const from = returning.current
    if (!from) return
    returning.current = undefined
    // When a review mark removes a photo, the next one takes its place.
    // Preserve keyboard position without focusing a save or discard action.
    const buttons = Array.from(gallery.current?.querySelectorAll<HTMLButtonElement>("button:enabled") ?? [])
    const node = buttons.find(b => b.dataset.frame === from.id) ??
      buttons[Math.min(from.index, buttons.length - 1)] ?? search.current
    node?.focus({ preventScroll: true })
    node?.scrollIntoView({ block: "nearest" })
  }, [active, topic])
  const refinedCount = Object.values(results).filter(r => r.refined).length
  const balancedCount = Object.values(results).filter(r => r.balanced).length
  const heldCount = Object.values(results).filter(r => r.heldLight && !r.balanced).length
  useEffect(() => {
    live.current = true
    let cancelled = false
    let key: string | undefined
    // A queued run exists only in this dialog. Closing stops at the current RAW.
    const open = setTimeout(() => {
      void post<Sample>(url, targets ? { action: "review", targets } : { action: "plan", scope, size })
        .then((sheet) => {
          if (cancelled) {
            void post(url, { action: "close", key: sheet.key }).catch(() => {})
            return
          }
          key = sheet.key
          if (targets && (sheet.items.length !== Object.keys(targets).length ||
            new Set(sheet.items.map(f => f.id)).size !== sheet.items.length ||
            sheet.items.some(f => !Object.hasOwn(targets, f.id)))) {
            throw Error("The selection changed. Close this check and review the photos again.")
          }
          setPlan(sheet)
        })
        .catch((e) => {
          if (!cancelled) fail(failure(e))
        })
        .finally(() => {
          if (!cancelled) work(undefined)
        })
    }, 0)
    return () => {
      clearTimeout(open)
      stopped.current = true
      cancelled = true
      live.current = false
      if (key && key !== consumed.current) void post(url, { action: "close", key }).catch(() => {})
    }
  }, [url, scope, size, attempt, targets])

  function rebuild(n: number) {
    if (busy) return
    focusOn()
    work("plan")
    setPlan(undefined)
    shareReadings(false)
    annotate({})
    setRatios({})
    show({})
    choose({})
    setQueue(undefined)
    markInterrupted(false)
    select(undefined)
    fail("")
    amount(n)
    restart((x) => x + 1)
  }
  function inspect(frame: Frame) {
    const r = results[frame.id]
    if (!r || busy) return
    select(frame)
    switchTo(topic ? readings[frame.id].view ?? "Current XMP" : previewView(r, choices[frame.id]))
  }
  function move(delta: number) {
    if (!active) return
    const photos = navigation
    const index = photos.findIndex((f) => f.id === active.id)
    if (index >= 0) inspect(photos[(index + photos.length + delta) % photos.length])
  }
  async function compare() {
    if (!plan || plan.manual || sending.current || busy || stale || topic) return
    sending.current = true
    stopped.current = false
    work("compare")
    pause(false)
    fail("")
    try {
      for (const f of items) {
        if (stopped.current || !live.current) break
        if (results[f.id]) continue
        setRunning(f.id)
        const pair = await post<Pair>(url, {
          action: "compare",
          key: plan.key,
          frame: f.id,
          confirm: true,
          review: share ? review : undefined,
        })
        if (!live.current) break
        if (
          pair.frame !== f.id ||
          !pair.studio ||
          !pair.current ||
          !pair.camera ||
          !(pair.reason in label) ||
          !!pair.ticket !== (pair.reason === "closer" && !pair.clipping)
        )
          throw Error("The sample changed. Rebuild it to continue.")
        show((old) => ({ ...old, [f.id]: pair }))
      }
    } catch (e) {
      if (live.current) fail(failure(e))
    } finally {
      sending.current = false
      if (live.current) {
        work(undefined)
        setRunning("")
        pause(false)
      } else {
        void post(url, { action: "close", key: plan.key }).catch(() => {})
      }
    }
  }
  function prepare(kind: Queue["kind"]) {
    if (!offerQueue || busy) return
    fail("")
    markInterrupted(false)
    setQueue({ kind, ids: (kind === "light" ? lightCandidates : colorCandidates).map(f => f.id) })
  }

  async function refine() {
    if (!plan || busy || stale || sending.current) return
    const ids = active ? [active.id] : candidates.filter(f => staged?.includes(f.id)).map(f => f.id)
    if (!ids.length || (!active && ids.length !== staged?.length)) return
    if (ids.some(id => lighting ? !lightTarget(results[id]) : !results[id]?.canRefine)) return
    sending.current = true
    stopped.current = false
    work(active ? "refine" : "queue")
    markInterrupted(false)
    pause(false)
    fail("")
    let finished = 0
    try {
      for (const id of ids) {
        if (stopped.current || !live.current) break
        setRunning(id)
        if (lighting) {
          const start = lightTarget(results[id])!
          const reply = await checkLight(url, id, start.key, { sheet: plan.key, recommended: true }, start.from, results[id])
          if (!live.current) return
          show(old => ({ ...old, [id]: { ...old[id], ...reply, lightCheck: null } }))
        } else {
          const reply = await refinePhoto(url, id, plan.key, results[id])
          if (!live.current) return
          const update = "unavailable" in reply ? { unavailable: reply.unavailable } : { refined: reply }
          show(old => ({ ...old, [id]: { ...old[id], ...update, canRefine: false, lightCheck: reply.lightCheck } }))
          if (active && "ticket" in reply) switchTo("Refined")
        }
        finished++
      }
    } catch (e) {
      if (live.current) fail(failure(e))
    } finally {
      sending.current = false
      if (live.current) {
        if (!active) {
          const remaining = ids.slice(finished)
          setQueue(remaining.length && queue ? { ...queue, ids: remaining } : undefined)
          markInterrupted(!!remaining.length)
        }
        setRunning("")
        pause(false)
        work(undefined)
      }
      else void post(url, { action: "close", key: plan.key }).catch(() => {})
    }
  }
  async function tryLight(key: string, faces = false, targets?: string[]) {
    if (!active || !result || !plan || sending.current || busy || stale) return
    const id = active.id
    const ignored = readings[id].ignored
    if (faces && ignored.length && view !== "Faces" && (!targets || targets.some(t => ignored.includes(t)))) {
      fail("Check the selected faces before continuing.")
      return
    }
    sending.current = true
    work(faces ? "faces" : "light")
    fail("")
    try {
      const reply = faces
        ? await checkFaces(url, id, key, { sheet: plan.key }, view, result, targets)
        : await checkLight(url, id, key, { sheet: plan.key }, view, result)
      if (!live.current) return
      show((old) => ({ ...old, [id]: { ...result, ...reply } }))
      if (
        faces &&
        result.portrait &&
        choices[id] === result.portrait.ticket &&
        reply.portrait?.ticket !== result.portrait.ticket
      ) {
        // A different set of brushes always needs a new, explicit inclusion.
        annotate(old => ({ ...old, [id]: { ignored: old[id]?.ignored } }))
        choose((old) => {
          const next = { ...old }
          delete next[id]
          return next
        })
      }
      if (faces && reply.portrait) switchTo("Faces")
      else if (!faces && reply.balanced) switchTo("Balanced")
    } catch (e) {
      if (live.current) fail(failure(e))
    } finally {
      sending.current = false
      if (live.current) work(undefined)
      else void post(url, { action: "close", key: plan.key }).catch(() => {})
    }
  }
  async function save() {
    if (!plan || busy || stale || topic || !count || sending.current) return
    sending.current = true
    work("save")
    fail("")
    try {
      const r = await post<Receipt>(url, { action: "save", key: plan.key, choices, confirm: true })
      // A successful save already disposed the proof sheet in the engine.
      consumed.current = plan.key
      if (live.current) applied(r)
    } catch (e) {
      if (live.current) fail(failure(e) + " Rebuild the sample and check the catalog before saving again.")
    } finally {
      sending.current = false
      if (live.current) work(undefined)
    }
  }
  const back = () => {
    returning.current = {id: active?.id, index: active ? Math.max(0, visible.indexOf(active)) : 0}
    select(undefined)
  }
  const toggle = () => {
    if (!active || !offer || busy || stale) return
    const next = { ...choices }
    if (next[active.id] === offer) delete next[active.id]
    else next[active.id] = offer
    annotate(old => ({ ...old, [active.id]: { ignored: old[active.id]?.ignored } }))
    choose(next)
    back()
  }
  function markReviewed() {
    if (!active || !currentPlan || !lookingAtPlan || busy || stale) return
    const id = active.id
    const reviewed = currentPlan.flags.reviewed ? undefined : choices[id] ?? null
    annotate(old => ({ ...old, [id]: { ...old[id], reviewed } }))
    back()
  }
  function toggleDetection(index: number) {
    if (!active || !result || !currentPlan || busy || stale || !canIgnore(result, index)) return
    const key = result.faceTargets?.[index].id
    if (!key) return
    const ids = currentPlan.ignored
    const ignored = ids.includes(key) ? ids.filter(t => t !== key) : [...ids, key]
    annotate(old => ({ ...old, [active.id]: { ignored } }))
  }
  return (
    <Modal
      title="Lightroom color check"
      open
      xl
      focusTitle
      testId="studio-color-set"
      onEscapeKeyDown={event => fit.current?.(event)}
      onOpenChange={(open) => {
        if (!open && busy !== "save" && busy !== "refine" && busy !== "light" && busy !== "faces") {
          if (active) back()
          else if (topic) focusOn()
          else if (staged && !busy) setQueue(undefined)
          else if (!count) close()
        }
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (!active || e.altKey || e.metaKey || e.ctrlKey) return
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault()
          move(e.key === "ArrowLeft" ? -1 : 1)
        }
      }}
      footer={
        <div className="cs-foot">
          {active ? (
            <>
              <Button variant="ghost" disabled={!!busy} onClick={back}>
                <ArrowLeft size={14} />
                {topic ? "Back to results" : targets ? "Back to review" : "All examples"}
              </Button>
              {navigation.length > 1 && <span>
                {navigation.indexOf(active) + 1} of {navigation.length} · ← →
              </span>}
              <div>
                {lookingAtPlan && !stale && topic && (currentPlan.flags.reviewed || currentPlan.flags.review) && (
                  <Button disabled={!!busy} variant={!offer && !currentPlan.flags.reviewed ? "primary" : "outline"} onClick={markReviewed}>
                    {currentPlan.flags.reviewed ? <Undo2 size={14} aria-hidden /> : <Check size={14} aria-hidden />}
                    {currentPlan.flags.reviewed ? "Return to review" : "Mark reviewed"}
                  </Button>
                )}
                {result?.canRefine && view !== "Faces" && view !== "Balanced" && !stale && (
                  <Button disabled={!!busy} onClick={refine}>
                    {busy === "refine" && <LoaderCircle size={14} className="animate-spin" />}
                    {busy === "refine" ? "Refining…" : "Refine in Photoshop"}
                  </Button>
                )}
                {offer && !stale ? (
                  <Button disabled={!!busy} variant="primary" onClick={toggle}>
                    {choices[active.id] === offer
                      ? "Remove from changes"
                      : (choices[active.id] ? "Switch to " : "Include ") +
                        (view === "Faces" && result?.portrait?.curveSource ? "Light + faces" : view)}
                  </Button>
                ) : (
                  navigation.length > 1 && <Button variant="ghost" disabled={!!busy} onClick={() => move(1)}>
                    Next photo
                  </Button>
                )}
              </div>
            </>
          ) : topic ? (
            <>
              <span>{count ? count + " included across the sample" : "No changes included"}</span>
              <Button variant={count ? "primary" : "ghost"} onClick={() => focusOn()}>
                <ArrowLeft size={14}/>{count ? "Review all before saving" : "All previews"}
              </Button>
            </>
          ) : (
            <>
              {(!!staged || !!count || !completed || stale) && <Button variant="ghost" disabled={busy === "save" || (refining && !!count)}
                onClick={staged && !busy ? () => setQueue(undefined) : close}>
                {staged && !busy ? "Back to results" : count ? "Discard choices" : "Close"}
              </Button>}
              <div>
                {busy && <LoaderCircle size={16} className="animate-spin" />}
                {comparing || refining ? (
                  <Button
                    disabled={paused}
                    onClick={() => {
                      stopped.current = true
                      pause(true)
                    }}
                  >
                    <Pause size={14} />
                    {paused ? "Finishing this photo…" : "Pause"}
                  </Button>
                ) : stale || (!plan && error) ? (
                  refresh && stale ? <Button onClick={refresh}>Refresh selection</Button>
                    : <Button onClick={() => rebuild(size)}>{targets ? "Check again" : "Rebuild sample"}</Button>
                ) : staged ? (
                  <Button variant="primary" disabled={!staged.length || !!busy} onClick={refine}>
                    {interrupted ? "Resume" : lighting ? "Match light for" : "Refine"} {asCount(staged.length)} in Photoshop
                  </Button>
                ) : (
                  <>
                    {!!items.length && !plan?.manual && !completed && (
                      <Button disabled={!!busy} onClick={compare} variant={count ? "ghost" : "primary"}>
                        {measured ? "Continue checking" : error ? "Try again" : "Compare in Photoshop"}
                      </Button>
                    )}
                    {count > 0 && (
                      <Button variant="primary" disabled={!!busy} onClick={save}>
                        {busy === "save"
                          ? "Saving…"
                          : (hasRefined ? "Save XMP choices for " : "Use As Shot for ") + asCount(count)}
                      </Button>
                    )}
                    {completed && !count && (
                      <Button variant="primary" onClick={close}>
                        Keep current settings
                      </Button>
                    )}
                  </>
                )}
              </div>
            </>
          )}
        </div>
      }
    >
      {active && result ? (
        <div className="cs-detail" ref={detail} tabIndex={-1} role="group" aria-label={"Compare " + active.filename}>
          <ColorPair
            fit={fit}
            key={active.id}
            batch
            showOriginal={!!targets}
            studio={result.studio}
            result={result}
            filename={active.filename}
            view={view}
            select={switchTo}
            busy={!!busy}
            refined={result.refined}
            ignored={currentPlan?.ignored}
            light={{ stale, running: busy === "light", faces: busy === "faces", run: tryLight }}
          />
          {currentPlan && !stale && !!result.faceTargets?.length && (
            <details key={active.id} className="cs-detections">
              <summary>
                <ScanFace aria-hidden size={16} />
                <span>Check detected faces</span>
                <ChevronDown aria-hidden size={14} />
              </summary>
              <p>Ignore artwork or bystanders for this check and new face adjustments.</p>
              <div role="group" aria-label="Detected faces">
                {result.faceTargets.map((t, i) => {
                  const hidden = currentPlan.ignored.includes(t.id)
                  const locked = !canIgnore(result, i)
                  const note = locked ? "Protected" : hidden ? "Ignored" : detectionCaption(result, view, i)
                  return <button key={t.id} type="button" aria-pressed={hidden}
                    aria-label={(locked ? "Protected" : hidden ? "Restore" : "Ignore") + " detection " + (i + 1)}
                    aria-description={note}
                    title={locked ? "An existing brush or pending adjustment protects this face" : hidden ? "Restore this face" : "Ignore this face"}
                    disabled={!!busy || locked} onClick={() => toggleDetection(i)}>
                    <img src={"data:image/jpeg;base64," + t.image} alt=""/>
                    <span>Face {i + 1}<small>{note}</small></span>
                    {locked ? <LockKeyhole size={15} aria-hidden /> : hidden ? <Undo2 size={16} aria-hidden /> : <EyeOff size={16} aria-hidden />}
                  </button>
                })}
              </div>
            </details>
          )}
          {error ? (
            <p role="alert">{error}</p>
          ) : result.unavailable && view !== "Faces" && view !== "Balanced" ? (
            <p role="status">{result.unavailable} No new option was added.</p>
          ) : (
            result.canRefine &&
            view !== "Faces" &&
            view !== "Balanced" &&
            !stale && (
              <p role="status">
                {busy === "refine"
                  ? "Comparing temporary copies in Photoshop…"
                  : refinementHint(result)}
              </p>
            )
          )}
        </div>
      ) : (
        <section className="cs-panel" data-priority={topic === "first"}>
          <header>
            <div aria-live="polite">
              <strong className={topic === "first" ? "sr-only" : undefined}>
                {staged
                  ? lighting
                    ? refining ? "Matching light" : "Choose photos to match"
                    : refining ? "Refining color" : "Choose photos to refine"
                  : topic ? topics[topic] : targets ? "Possible warm shift" : scopes[scope]}
                {topic ? " · " + asCount(filtered.length) : plan && !staged ? " · " + asCount(plan.total) : ""}
              </strong>
              <p>
                {staged
                  ? refining
                    ? Math.min(progress + 1, staged.length) + " of " + staged.length + " in Photoshop · " + (items.find(f => f.id === running)?.filename ?? "")
                    : (interrupted ? "Paused. " : "") + staged.length + " of " + candidates.length + " selected." +
                      (lighting ? " Click to skip a preview. Up to three comparisons per photo." :
                        count ? " Your included photos stay as they are." : " Click a photo to include or skip it.")
                  : topic
                  ? "Planned XMPs vs Studio" +
                    (topic !== "first" || !completed ? " · " + measured + " of " + items.length + " checked" : "") +
                    (topic === "first" && ordered.length ? " · " + ordered.length + " left to review" : "") +
                    (coverage < measured ? " · " + (measured - coverage) + " without a reading" : "")
                  : !plan
                  ? error ? "No comparison started." : targets ? "Checking the selected photos…" : "Choosing examples across cameras and lighting…"
                  : plan.manual
                    ? "Check these photos in Lightroom. Automatic comparison requires local RAWs and Photoshop on this Mac."
                  : !items.length
                    ? "No eligible camera RAWs. Check for Photoshop, downloaded originals and editable white balance. Existing sidecars are protected."
                    : comparing
                      ? "Comparing " +
                        Math.min(measured + 1, items.length) +
                        " of " +
                        items.length +
                        " in Photoshop"
                      : measured
                        ? measured +
                          " of " +
                          items.length +
                          " checked · " +
                          suggestions +
                          " to compare · " +
                          count +
                          " included"
                        : targets ? "These photos may look warmer in Lightroom. Compare them before deciding what to keep." : items.length +
                          " examples from " +
                          asCount(plan.available) +
                          " eligible for a color check"}
              </p>
            </div>
            {pending && !stale && (
              <div className="cs-tools">
                {topic === "first" && ordered.length > filtered.length && (
                  <Button aria-label={"See all " + ordered.length} onClick={() => focusOn("review")}>See all</Button>
                )}
                {topic === "review" && ordered.length > 3 && (
                  <Button onClick={() => focusOn("first")}>First three</Button>
                )}
                {reviewed > 0 && !!ordered.length && <Button onClick={() => focusOn("reviewed")}>Reviewed {reviewed}</Button>}
              </div>
            )}
            {offerQueue && (colorCandidates.length > 0 || lightCandidates.length > 0) && (
              <div className="cs-tools">
                {!!colorCandidates.length && <Button disabled={!!busy} onClick={() => prepare("color")}>
                  Refine color…
                </Button>}
                {!!lightCandidates.length && <Button disabled={!!busy} onClick={() => prepare("light")}>
                  Match light…
                </Button>}
              </div>
            )}
            {!targets && plan && !measured && !busy && plan.available > 6 && (
              <div className="sl-options" role="group" aria-label="Sample size">
                {[6, Math.min(12, plan.available)].map((n) => (
                  <button
                    key={n}
                    onClick={() => {
                      if (Math.min(size, plan.available) !== n) rebuild(n === 6 ? 6 : 12)
                    }}
                    aria-pressed={items.length === n}
                  >
                    {n} photos
                  </button>
                ))}
              </div>
            )}
          </header>
          {canAsk && (
            <div className="cs-find">
              <div role="group" aria-label="Review planned XMPs">
                {(["first", "faces", "held", "included"] as const).map(key => {
                  if (key === "first" && !ordered.length && reviewed)
                    return <button key="reviewed" aria-pressed={topic === "reviewed"}
                      onClick={() => focusOn(topic === "reviewed" ? undefined : "reviewed")}>Reviewed <span>{reviewed}</span></button>
                  const n = matches(key).length
                  return (n > 0 || topic === key) && (
                    <button key={key} aria-pressed={topic === key}
                      onClick={() => focusOn(topic === key ? undefined : key)}>
                      {key === "included" ? "My choices" : topics[key]} <span>{n}</span>
                    </button>
                  )
                })}
              </div>
              <form role="search" aria-label="Search these comparisons" onSubmit={event => {
                event.preventDefault()
                const next = sampleQuestion(question)
                if (!next) setClarify(true)
                else {
                  const filter = next === "all" ? undefined : next
                  if (filter !== topic) returning.current = { index: 0 }
                  focusOn(filter)
                }
              }}>
                <Search aria-hidden size={15} />
                <input ref={search} type="text" autoComplete="off" maxLength={160}
                  aria-label="Ask about checked photos"
                  placeholder={topic ? "Ask about another difference…" : "Which faces still look darker?"}
                  value={question}
                  onChange={event => { ask(event.target.value); setClarify(false) }} />
                {!!question.trim() && <button type="submit" aria-label="Find photos"><ArrowUp size={15} /></button>}
              </form>
              {clarify && <p role="status">This only searches checked photos. No choices changed. Try “darker faces”, “brighter overall” or “color differences”.</p>}
            </div>
          )}
          {comparing && <progress max={items.length} value={measured} aria-label="Compared photos" />}
          {refining && staged && <progress max={staged.length} value={progress} aria-label={lighting ? "Light comparisons checked" : "Color refinements checked"} />}
          {topic && !visible.length && <div className="cs-empty" role="status">
            {!!reviewed && pending && <div className="cs-reviewed" aria-hidden>
              {matches("reviewed").slice(-3).map(({id}) => {
                const view = readings[id].view
                const preview = view && previewData(results[id], view)
                return preview && <img key={id} src={"data:image/jpeg;base64," + preview} alt="" />
              })}
            </div>}
            <strong>{pending && reviewed ? "No more flagged previews to review" :
              coverage ? "No matches in these comparisons" : "No readings available for this question"}</strong>
            <p>{pending && reviewed ? "Open Reviewed to revisit a photo. Your marks last until you close this check." :
              "Try another question or return to all previews."}</p>
          </div>}
          <div ref={gallery} className="cs-grid" data-strip={!!layout} style={layout} data-dense={visible.length > 6} data-size={visible.length} data-light={lighting && !refining} data-filtered={!!topic}>
            {visible.map((f) => {
              const r = results[f.id]
              const included = !!choices[f.id]
              const selected = staged?.includes(f.id)
              const start = lightTarget(r)
              const finding = topic && readings[f.id]
              const reason = pending ? reasons.get(f.id) : topic
              const areas = reason && finding ? faceDifferences(finding.faces, reason) : []
              const version = finding ? finding.view : r && (lighting && !refining && start ? start.from : previewView(r, choices[f.id]))
              const preview = r && version && previewData(r, version)
              const caption = finding && (finding.label + (finding.ignored.length ? " · " + finding.ignored.length + " ignored" : ""))
              return (
                <button
                  key={f.id}
                  data-frame={f.id}
                  disabled={!r || !!busy}
                  onClick={() => queue
                    ? setQueue({ ...queue, ids: selected ? queue.ids.filter(id => id !== f.id) : [...queue.ids, f.id] })
                    : inspect(f)}
                  aria-pressed={staged && !refining ? selected : undefined}
                  data-focused={running === f.id}
                  data-included={included}
                  data-offer={!!r?.ticket || !!r?.refined || !!r?.balanced || !!r?.portrait}
                  title={[f.filename, version, f.camera, f.lens].filter(Boolean).join(" · ")}
                >
                  <img
                    src={preview ? "data:image/jpeg;base64," + preview : renderUrl(f.id, "after", 0)}
                    alt=""
                    onLoad={preview ? event => {
                      const { naturalWidth, naturalHeight } = event.currentTarget
                      if (!naturalWidth || !naturalHeight) return
                      const ratio = naturalWidth / naturalHeight
                      setRatios(old => old[f.id] === ratio ? old : { ...old, [f.id]: ratio })
                    } : undefined}
                    onError={(e) => {
                      if (r && !e.currentTarget.src.startsWith("data:"))
                        e.currentTarget.src = "data:image/jpeg;base64," + r.studio
                      else e.currentTarget.alt = "Preview unavailable"
                    }}
                  />
                  <span className="cs-caption">
                    <span>{topic === "first" ? <><span>{f.filename}</span><small>{caption}</small></> : f.filename}</span>
                    <span>
                      {finding && topic ? (
                        <>
                          {included && <Check size={13} aria-label="Included" />}
                          {reason && finding.flags[reason]}
                        </>
                      ) : staged && !refining ? (
                        selected ? <Check size={16} aria-hidden="true"/> : "Skipped"
                      ) : running === f.id ? (
                        lighting ? "Matching…" : refining ? "Refining…" : "Checking…"
                      ) : included ? (
                        <>
                          <Check size={13} />
                          {r?.portrait && choices[f.id] === r.portrait.ticket
                            ? r.portrait.curveSource ? "Light + faces" : "Faces"
                            : r?.balanced && choices[f.id] === r.balanced.ticket
                              ? "Balanced"
                              : r?.refined
                                ? choices[f.id] === r.refined.ticket
                                  ? "Refined"
                                  : "As Shot"
                                : "Included"}
                        </>
                      ) : r ? (
                        r.portrait?.curveSource ? "Light + faces" :
                        !r.portrait && ((r.balanced?.cameraFaceKey && !r.heldFaces?.Balanced) ||
                          (r.refined?.curve && r.refined.cameraFaceKey && !r.heldFaces?.Refined)) ? "Check faces" :
                        r.balanced && !r.portrait ? "Balanced" :
                        r.heldLight && !r.portrait && !r.balanced ? "Light held" :
                        start?.attention === "face" ? "Check face" :
                        start?.attention === "brightness" ? "Check light" :
                        r.refined && !r.portrait && !r.balanced ? "Refined" : r.portrait || r.balanced ? (
                          "Compare"
                        ) : r.reason === "similar" && (r.currentGap ?? 0) >= 12 ? (
                          "Both differ"
                        ) : (
                          label[r.reason]
                        )
                      ) : (
                        (f.camera ?? "Camera RAW")
                      )}
                    </span>
                  </span>
                  {finding && topic !== "included" && (topic !== "first" || areas.some(a => a.image)) && (
                    <small className="cs-start">
                      {topic !== "first" && <span>{caption}</span>}
                      {areas.some(a => a.image) && <span className="cs-areas">
                        {areas.map(a => {
                          const description = "Studio face " + (a.index + 1) + " · " + Math.abs(a.offset) +
                            (a.offset < 0 ? " levels darker in Adobe" : " levels brighter in Adobe")
                          return a.image && <img key={a.index} src={"data:image/jpeg;base64," + a.image}
                            alt={description} title={description}/>
                        })}
                      </span>}
                    </small>
                  )}
                  {lighting && !refining && start && (
                    <small className="cs-start">
                      <span>{start.from}</span>
                      <span>{start.attention === "face" ? "Face brightness" :
                        start.attention === "brightness" ? "Brightness changed" : "Brightness gap " + start.gap}</span>
                    </small>
                  )}
                </button>
              )
            })}
          </div>
          {!!items.length && !plan?.manual && (!topic || !!visible.length) && (
            <p className="cs-info">
              {topic
                ? pending
                  ? trend && visible.length
                    ? <>Adobe looks {trend.topic === "dark" ? "darker" : "brighter"} overall in{" "}
                        <button className="cs-trend" onClick={() => focusOn(trend.topic)}>
                          {trend.count} of {trend.measured} measured photos
                        </button>. Review marks leave edits unchanged.</>
                    : "Open a photo to compare it with Studio. Marking it reviewed leaves the edit unchanged."
                  : topic === "reviewed"
                  ? "These review marks last until you close this check or switch a choice. Open a photo to return it to review."
                  : topic === "held"
                  ? "A correction was held back in whole or in part. Previews show your current plan, including later choices."
                  : topic === "included"
                    ? "These are the versions you included. Open one to change your choice."
                    : topic === "missing" || topic === "unknown"
                      ? "Check these by eye. Detection can miss people and mistake artwork for faces."
                      : topic === "faces" || topic === "darkFaces" || topic === "brightFaces"
                        ? "Crops show what Studio measured. Check for artwork or missed faces. The difference is at least 8 brightness levels."
                        : "Only included choices replace Current XMP in this view. Open a photo to compare."
                : staged && !refining
                ? lighting
                  ? "Photoshop checks temporary copies. You decide which changes to keep."
                  : refinementHint(...staged.map(id => results[id]))
                : !measured && !busy
                ? "Open Photoshop with no documents. Studio will compare two temporary copies of each example. No files will be written beside your originals."
                : comparing || refining
                  ? "You can pause after the current photo. Nothing is applied automatically."
                  : (balancedCount || heldCount
                    ? balancedCount + " balanced · " + heldCount + " held. Open a photo to compare light or see why a change was held. "
                    : (refinedCount ? "Refined options for " + asCount(refinedCount) + ". " : "") + "Open a photo to compare color. ") +
                    "Only included photos change, and only for Lightroom."}
            </p>
          )}
          {review && !targets && !measured && !busy && !!items.length && (
            <label className="wb-share">
              <input type="checkbox" checked={share} onChange={(e) => shareReadings(e.target.checked)} />
              Share sample measurements with the requesting agent while this check is open, up to 15 minutes.
            </label>
          )}
          {(invalidChoice || error) && <p role="alert">{invalidChoice ? "A choice no longer matches its preview. Rebuild the sample before saving." : error}</p>}
        </section>
      )}
    </Modal>
  )
}
