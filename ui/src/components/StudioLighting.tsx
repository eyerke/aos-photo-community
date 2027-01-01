import type { GalleryFocus } from "./StudioGallery.tsx"
import { useEffect, useRef, useState } from "react"
import { ArrowLeftRight, Check, ChevronLeft, ChevronRight, RefreshCw, Undo2 } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { cancelJob, waitJob } from "../lib/api.ts"
import { post, type Proof } from "../lib/studioTools.ts"
import {
  direction,
  faceNote,
  faceSetting,
  type FaceMode,
  type FaceCue,
  type FaceTrial,
  type FaceView,
  evaluateTrial,
  lightingScopes,
  type LightingTrial,
  type LightingScope,
  type Axis,
} from "../lib/studioLighting.ts"
import { StudioDetail, type AreaRequest } from "./StudioDetail.tsx"
import { StudioLightSet, type LightingReceipt } from "./StudioLightSet.tsx"
import { StudioFaceLight } from "./StudioFaceLight.tsx"
import "../styles/studio-lighting.css"

type Match = { pair: boolean; support: number; neighbors: number }
type Report = {
  scope?: LightingScope
  mode?: FaceMode
  sourceScope?: string
  members?: string[]
  care?: string
  total: number
  read: number
  compared?: number
  measured?: number
  unavailable?: number
  skipped: number
  missing: number
  checks: (Match | FaceCue)[]
}
type Photo = { id: string; name: string; image: string }
type Related = { index: number; name: string; image: string; crop: string }
type Decision = { indices: number[]; receipt: string | null }
function queue(checks: Report["checks"], kept: boolean) {
  return checks.flatMap((check, i) => (Boolean("reason" in check && check.kept) === kept ? [i] : []))
}
type View = {
  frames: Photo[]
  axis: Axis
  difference: number
  editable: boolean
  source: "edit" | "camera" | "story"
  control: string
  delta: number
}
type Result = { photo: Photo; control: string; delta: number; proof: Proof; note: string }
const err = (e: unknown) => (e instanceof Error ? e.message : "Try the lighting check again.")
const labels = { edit: "Catalog edit", camera: "Camera preview", story: "Saved proof" }
const image = (jpeg: string) => "data:image/jpeg;base64," + jpeg
const setting = (axis: Axis, v: number) =>
  ({ light: "Exposure", tint: "Tint", warmth: "Temperature" })[axis] +
  " " +
  (v > 0 ? "+" : "") +
  Number(v.toFixed(axis === "light" ? 2 : 0)) +
  { light: " EV", tint: "", warmth: " K" }[axis]
const trialLabel = (view: View) => {
  const options = {
    light: ["darker", "brighter"],
    tint: ["less magenta", "less green"],
    warmth: ["cooler", "warmer"],
  }
  return "Try a " + options[view.axis][Number(view.delta > 0)] + " edit"
}
const traits = { light: "brightness", warmth: "warmth", tint: "tint" }
export function StudioLighting({
  sid,
  start,
  faceStart,
  keptStart,
  groupFrames,
  sourceScope,
  verify,
  setStart,
  faceOnly = false,
  applied,
  frame,
  share,
  close,
  review,
  readOnly,
  seed,
}: {
  seed?: GalleryFocus
  sid: string
  start: LightingScope
  faceStart?: FaceMode
  keptStart?: boolean
  setStart?: boolean
  faceOnly?: boolean
  groupFrames?: string[]
  sourceScope?: "shortlist" | "stars"
  verify?: () => Promise<unknown>
  applied: (receipt: LightingReceipt) => void
  frame?: string
  share: (frame: string, note: string) => void
  close: () => void
  review: (p: Result) => void
  readOnly: boolean
}) {
  const [area, setArea] = useState<AreaRequest>()
  const [scope, group] = useState(start)
  const single = scope === "photo"
  const exact = scope === "group"
  const [showSet, openSet] = useState(!!setStart)
  const [faces, setFaces] = useState(faceStart)
  const dim = faceOnly && faces === "bright"
  const brushCare = dim ? "faceDim" : "face"
  const [faceView, openFace] = useState<FaceView>()
  const [faceTrial, tryFace] = useState<FaceTrial>()
  const [run, again] = useState(0)
  const [scan, setScan] = useState<{ job: string; report: Report } | undefined>(seed && { job: seed.job, report: seed.report })
  const [cursor, page] = useState(0)
  const [kept, showKept] = useState(!!keptStart)
  const [undo, setUndo] = useState<Decision>()
  const [similar, showSimilar] = useState<Related[]>()
  const [selected, choose] = useState<number[]>([])
  const [swap, flip] = useState(false)
  const [view, setView] = useState<View>()
  const [trial, setTrial] = useState<LightingTrial>()
  const [visible, show] = useState(false)
  const [activity, setBusy] = useState(seed ? "" : "Checking lighting…")
  const [error, fail] = useState("")
  const [staging, stage] = useState(false)
  const mounted = useRef(true)
  const endpoint = sid + "/lighting"
  const checks = scan?.report.checks ?? []
  const available = checks.flatMap((c, i) =>
    "reason" in c && c.editable && !c.kept && c.source === "edit" ? [{ index: i, cue: c }] : [],
  )
  const canReview = !seed && !!faces && (!single || faceOnly) && scope !== "story" && !kept && !readOnly && available.length > 0
  const board = showSet && canReview
  const list = seed ? [seed.index] : queue(checks, kept)
  const keptCount = kept ? list.length : checks.length - list.length
  const index = list[cursor] ?? -1
  const item = checks[index]
  const busy = activity || (item && !error && !view && !faceView ? "Loading photos…" : "")
  const current = item && "pair" in item ? item : undefined
  const cue = item && "reason" in item ? item : undefined
  const peers = cue?.similar?.filter((j) => {
    const other = checks[j]
    return other && "reason" in other && !other.kept
  })
  const report = scan?.report
  const job = scan?.job
  const result = trial && evaluateTrial(trial)
  const preview = visible && trial
  const params = { index, job, swap }
  function reset() {
    showSimilar(undefined)
    setUndo(undefined)
    openFace(undefined)
    tryFace(undefined)
    setTrial(undefined)
    setView(undefined)
    show(false)
    fail("")
    setBusy("Loading photos…")
  }
  function rescan(value: LightingScope, mode: FaceMode | "nearby" = faces ?? "nearby") {
    if (seed) return seed.rescan()
    setFaces(mode === "nearby" ? undefined : mode)
    if (mode === "nearby") showKept(false)
    reset()
    page(0)
    flip(false)
    setScan(undefined)
    group(value)
    again((a) => a + 1)
  }
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  useEffect(() => {
    if (seed) return
    const controller = new AbortController()
    const signal = controller.signal
    let pending: string | undefined
    const stop = (id: string) => void cancelJob(id).catch(() => {})
    async function load() {
      try {
        const { job_id } = await post<{ job_id: string }>(endpoint, {
          action: "scan",
          care: faceOnly ? brushCare : undefined,
          scope,
          faces,
          frame,
          group: groupFrames,
          sourceScope,
        })
        if (signal.aborted) {
          stop(job_id)
          return
        }
        pending = job_id
        const output = await waitJob(
          job_id,
          (j) => {
            if (!signal.aborted && j.status === "running") setBusy(j.message || "Checking nearby photos…")
          },
          signal,
        )
        pending = undefined
        if (signal.aborted) return
        const report = output.result as unknown as Report
        if (faceOnly && scope !== "photo") {
          const ids = new Set(groupFrames)
          const invalid = report.checks.some(c =>
            !("reason" in c) || c.kind !== faces || (scope === "group" && !ids.delete(c.id)))
          if (report.scope !== scope || report.mode !== faces || report.care !== brushCare || invalid ||
              report.sourceScope !== sourceScope ||
              (scope === "group" && report.total !== groupFrames?.length) ||
              (sourceScope && (report.members?.length !== groupFrames?.length ||
                groupFrames?.some((id, i) => id !== report.members?.[i]))))
            throw Error("These photos changed. Ask for a fresh face check.")
        }
        if (scope === "photo") {
          if (faceOnly && (report.care !== brushCare || report.checks.length > 1 ||
              (dim && (report.mode !== "bright" || report.checks.some(c => !("kind" in c) || c.kind !== "bright")))))
            throw new Error("Reopen this photo to preview face light.")
          if (report.total !== 1 || report.checks.some((c) => !("reason" in c) || c.id !== frame))
            throw new Error("The photo changed. Open it and try again.")
          showKept(queue(report.checks, true).length > 0)
        }
        setScan({ job: job_id, report })
        setBusy("")
      } catch (e) {
        if (!signal.aborted) {
          fail(err(e))
          setBusy("")
        }
      }
    }
    // Let an immediately superseded mount cancel before posting a RAW job.
    queueMicrotask(() => { if (!signal.aborted) void load() })
    return () => {
      controller.abort()
      if (pending) stop(pending)
    }
  }, [endpoint, run, scope, faces, frame, groupFrames, seed, faceOnly, sourceScope, brushCare, dim])
  useEffect(() => {
    if (!job || !item || board || faceOnly) return
    let alive = true
    post<View | FaceView>(endpoint, { action: "open", job, index, swap })
      .then((data) => {
        if (alive) {
          if ("frames" in data) setView(data)
          else if ("reason" in item && (item.kept ?? null) !== (data.kept ?? null))
            fail("Lighting decisions changed. Check again to see the latest review.")
          else openFace(data)
        }
      })
      .catch((e) => {
        if (alive) fail(err(e))
      })
      .finally(() => {
        if (alive) setBusy("")
      })
    return () => {
      alive = false
    }
  }, [job, item, index, swap, endpoint, board, faceOnly])
  function step(delta: number) {
    const next = cursor + delta
    if (!scan || list[next] === undefined || busy || similar) return
    reset()
    flip(false)
    page(next)
  }
  function toggleKept() {
    if (busy || !scan) return
    reset()
    setBusy("")
    page(0)
    showKept(!kept)
  }
  async function related() {
    if (busy || !job || readOnly || !cue || kept) return
    fail("")
    setBusy("Finding similar light…")
    try {
      const { photos } = await post<{ photos: Related[] }>(endpoint, { action: "similar", ...params })
      if (photos.length < 2) throw new Error("The other photos changed. Check again to refresh.")
      showSimilar(photos)
      choose([index])
    } catch (e) {
      fail(err(e))
    } finally {
      setBusy("")
    }
  }
  async function decide(indices: number[], receipt?: string | null) {
    if (!scan || busy || readOnly || !indices.length || staging) return
    stage(true)
    fail("")
    setBusy(receipt ? "Returning to review…" : "Saving your choice…")
    try {
      const saved = await post<Decision>(endpoint, {
        action: receipt ? "restore" : "keep",
        job,
        index: indices[0],
        indices,
        receipt,
        confirm: true,
      })
      if (!mounted.current) return
      const next = checks.map((check, i) =>
        "reason" in check && saved.indices.includes(i) ? { ...check, kept: saved.receipt } : check,
      )
      const remaining = queue(next, false)
      const focus = receipt ? indices[0] : remaining.find((i) => i > index)
      reset()
      setScan({ ...scan, report: { ...scan.report, checks: next } })
      seed?.decide(saved.indices, saved.receipt)
      showKept(seed ? !!saved.receipt : false)
      page(focus === undefined ? 0 : Math.max(0, remaining.indexOf(focus)))
      if (saved.receipt) setUndo(saved)
    } catch (e) {
      fail(err(e))
    } finally {
      stage(false)
      setBusy("")
    }
  }
  async function attempt() {
    setBusy("Comparing adjustments…")
    fail("")
    try {
      if (cue) tryFace(await post<FaceTrial>(endpoint, { action: "try", ...params }))
      else setTrial(await post<LightingTrial>(endpoint, { action: "try", ...params }))
      show(true)
    } catch (e) {
      fail(err(e))
    } finally {
      setBusy("")
    }
  }
  async function finish() {
    if (readOnly || !visible) return
    const choice =
      cue && faceTrial?.preferred && faceView
        ? {
            photo: faceView,
            control: faceTrial.control,
            delta: faceTrial.delta,
            note: faceSetting(faceTrial) + " on " + faceView.name + ". " + faceNote(cue, faceTrial),
            guard: { control: faceTrial.control, delta: faceTrial.delta, render: faceTrial.render },
          }
        : trial && view && result?.closer
          ? {
              photo: view.frames[0],
              control: view.control,
              delta: trial.delta,
              note:
                setting(view.axis, trial.effective) +
                " on " +
                view.frames[0].name +
                ". " +
                result.summary +
                " " +
                result.effects,
              guard: { slot: trial.slot, render: trial.render },
            }
          : undefined
    if (!choice) return
    setBusy("Preparing your preview…")
    stage(true)
    fail("")
    try {
      const { guard, ...decision } = choice
      const proof = await post<Proof>(endpoint, { action: "review", ...params, ...guard })
      if (mounted.current && proof.frames.length === 1 && proof.frames[0] === decision.photo.id)
        review({ ...decision, proof })
    } catch (e) {
      fail(err(e))
    } finally {
      setBusy("")
      stage(false)
    }
  }
  const total = list.length
  const isPair = current?.pair
  const ready = view && current && !busy
  const source = view ? labels[view.source] : ""
  const extra = report
    ? [
        report.skipped ? report.skipped + " excluded" : "",
        report.unavailable ? report.unavailable + " without detection" : "",
        report.missing ? report.missing + " unavailable" : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : ""
  const coverage = report && [
    report.read + " of " + report.total + " checked",
    report.measured + " with faces measured",
    keptCount ? keptCount + " kept" : "",
    extra,
  ].filter(Boolean).join(" · ")
  const setLabel = single ? "This photo" : exact ? faceOnly ? "Selected photos" : "Agent selection" : lightingScopes[scope]
  if (faceOnly && !single && !board) {
    const summary = error || activity || (checks.length
      ? "No editable faces left to review. Kept lighting and protected edits stay as they are."
      : report?.measured
        ? dim ? "No strong highlight warnings on the faces I could measure. Open a photo to make a subtle adjustment."
          : "No strong shadow or backlight found on the faces I could measure."
        : "I couldn’t measure a face reliably in these photos.")
    return (
      <Modal open title="Light on faces" focusTitle onOpenChange={(v) => !v && close()}
        footer={<Button onClick={close}>{activity ? "Cancel" : "Close"}</Button>}>
        <strong>{setLabel}</strong>
        <p role={error ? "alert" : "status"}>{summary}</p>
        {coverage && <p>{coverage}</p>}
        {!activity && <p>No photos changed.</p>}
      </Modal>
    )
  }
  if (faceOnly && !board) {
    const note = error || activity || (keptCount || kept
      ? "You kept this lighting. Return the photo to review before changing it."
      : report?.missing || report?.unavailable || report?.skipped || !report?.measured
        ? "I couldn’t measure a face reliably on this photo. No change was made."
        : checks.length ? "Choose an editable photo without protected settings."
          : dim ? "No face available to adjust. No change was made."
          : "Adding light could hide bright detail on the face. No change was made.")
    return (
      <Modal open title="Face light" focusTitle onOpenChange={(v) => !v && close()}
        footer={<Button onClick={close}>{activity ? "Cancel" : "Close"}</Button>}>
        <p role={error ? "alert" : "status"}>{note}</p>
      </Modal>
    )
  }
  if (board && job && report && faces)
    return (
      <StudioLightSet
        key={job}
        job={job}
        endpoint={endpoint}
        available={available}
        faceOnly={faceOnly}
        single={single}
        scope={setLabel}
        mode={faces}
        coverage={coverage ?? ""}
        verify={verify}
        back={faceOnly ? close : () => openSet(false)}
        refresh={() => rescan(scope)}
        close={close}
        applied={applied}
      />
    )
  if (area)
    return (
      <StudioDetail
        area={area}
        close={() => setArea(undefined)}
        onResult={({ source, message, proof, control, delta }) => {
          if (!proof) share(area.frame, message)
          else if (
            control &&
            delta !== undefined &&
            proof.frames.length === 1 &&
            proof.frames[0] === area.frame
          )
            review({
              photo: { id: area.frame, name: source.filename, image: source.image },
              proof,
              control,
              delta,
              note: message,
            })
        }}
      />
    )
  if (similar)
    return (
      <Modal
        key="similar"
        open
        xl
        focusTitle
        title="Keep this light"
        testId="studio-similar-light"
        onOpenChange={(open) => {
          if (!open && !staging) showSimilar(undefined)
        }}
        onKeyDown={(e) => e.stopPropagation()}
        footer={
          <div className="sl-actions">
            <span className="sl-progress" role="status">
              {busy || selected.length + " of " + similar.length + " selected"}
            </span>
            <Button variant="ghost" disabled={staging} onClick={() => showSimilar(undefined)}>
              Back
            </Button>
            <Button variant="primary" disabled={staging || readOnly} onClick={() => void decide(selected)}>
              Keep light on {selected.length} {selected.length === 1 ? "photo" : "photos"}
            </Button>
          </div>
        }
      >
        <p>
          These nearby photos have similar lighting. Choose which ones to leave as they are. Your edits won’t
          change.
        </p>
        {error && (
          <p className="sl-alert" role="alert">
            {error}
          </p>
        )}
        <div className="sl-sheet" data-photos={similar.length}>
          {similar.map((p) => {
            const anchor = index === p.index
            const checked = selected.includes(p.index)
            return (
              <button
                key={p.index}
                aria-label={p.name}
                aria-pressed={checked}
                disabled={anchor || staging}
                onClick={() =>
                  choose((prev) =>
                    prev.includes(p.index) ? prev.filter((i) => i !== p.index) : [...prev, p.index],
                  )
                }
              >
                <img alt="" src={image(p.image)} />
                <span>
                  <img alt="" src={image(p.crop)} />
                  <strong>{p.name}</strong>
                  {anchor && <small>Current</small>}
                  {checked && <Check size={16} aria-hidden />}
                </span>
              </button>
            )
          })}
        </div>
      </Modal>
    )
  return (
    <Modal
      open
      xl
      focusTitle
      title="Lighting check"
      testId="studio-lighting"
      onOpenChange={(open) => {
        if (!open && !staging) close()
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.target instanceof HTMLSelectElement || e.altKey || e.shiftKey || e.metaKey || e.ctrlKey) return
        if (
          e.key.toLowerCase() === "k" &&
          !e.repeat &&
          !e.nativeEvent.isComposing &&
          cue &&
          faceView &&
          !kept &&
          !readOnly &&
          !visible &&
          !busy
        ) {
          e.preventDefault()
          void decide([index])
        }
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault()
          step(e.key === "ArrowLeft" ? -1 : 1)
        }
      }}
      footer={
        <div className="sl-actions">
          {total > 0 && !single && !seed && (
            <div className="sl-steps">
              <Button
                size="sm"
                aria-label="Previous difference"
                disabled={!!busy || cursor === 0}
                onClick={() => step(-1)}
              >
                <ChevronLeft size={15} />
              </Button>
              <span aria-live="polite">
                {cursor + 1} of {total}
              </span>
              <Button
                size="sm"
                aria-label="Next difference"
                disabled={!!busy || cursor === total - 1}
                onClick={() => step(1)}
              >
                <ChevronRight size={15} />
              </Button>
            </div>
          )}
          <div className="sl-progress" role="status">
            {busy ||
              (undo && (
                <div className="sl-saved">
                  <span>
                    {undo.indices.length === 1 ? "Light kept" : "Kept on " + undo.indices.length + " photos"}
                  </span>
                  <button
                    disabled={staging || readOnly}
                    onClick={() => void decide(undo.indices, undo.receipt)}
                  >
                    <Undo2 size={13} /> Undo
                  </button>
                </div>
              ))}
          </div>
          <Button disabled={staging} variant="ghost" onClick={close}>
            {seed ? "Back to gallery" : busy && !scan ? "Cancel" : "Close"}
          </Button>
          {cue && faceView && !readOnly && !kept && !visible && (
            <Button
              variant={single ? "primary" : "outline"}
              disabled={!!busy}
              aria-keyshortcuts="K"
              title={seed ? "Keep the light on this version (K)" : "Keep the light on this version and move to the next photo (K)"}
              onClick={() => void decide([index])}
            >
              Keep this light
            </Button>
          )}
          {cue?.kept && faceView && !readOnly && kept && (
            <Button disabled={!!busy} onClick={() => void decide([index], cue.kept)}>
              Return to review
            </Button>
          )}
          {cue?.editable && faceView && !readOnly && !faceTrial && !kept && !single && (
            <Button variant="primary" disabled={!!busy} onClick={() => void attempt()}>
              {cue.kind === "shade" ? "Try more light" : "Try softer highlights"}
            </Button>
          )}
          {view?.editable && !readOnly && !trial && (
            <Button variant="primary" disabled={!ready} onClick={() => void attempt()}>
              {trialLabel(view)}
            </Button>
          )}
          {((preview && result?.closer) || (visible && faceTrial?.preferred)) && !readOnly && (
            <Button variant="primary" disabled={!!busy} onClick={() => void finish()}>
              Review edit
            </Button>
          )}
        </div>
      }
    >
      <div className="sl-head">
        {seed ? (
          <strong>{lightingScopes[seed.scope]} · {faces ? "Face lighting" : "Nearby photos"}</strong>
        ) : exact ? (
          <strong>{groupFrames?.length} from agent</strong>
        ) : single ? (
          <strong>This photo only</strong>
        ) : (
          <div className="sl-options" role="group" aria-label="Check lighting on">
            <button
              disabled={!!busy && !!scan}
              aria-pressed={!faces}
              onClick={() => faces && rescan(scope, "nearby")}
            >
              Nearby photos
            </button>
            <button
              disabled={!!busy && !!scan}
              aria-pressed={!!faces}
              onClick={() => !faces && rescan(scope, "all")}
            >
              Faces
            </button>
          </div>
        )}
        {faces && !seed && (
          <select
            aria-label="Light on faces"
            value={faces}
            disabled={!!busy && !!scan}
            onChange={(e) => rescan(scope, e.target.value as FaceMode)}
          >
            <option value="all">All lighting</option>
            <option value="shade">Shadows</option>
            <option value="bright">Highlights</option>
          </select>
        )}
        {!single && !exact && !seed && (
          <select
            value={scope}
            disabled={!!busy && !!scan}
            aria-label="Photos to check"
            onChange={(e) => rescan(e.target.value as LightingScope)}
          >
            {Object.entries(lightingScopes).map(([k, label]) => (
              <option value={k} key={k}>
                {label}
              </option>
            ))}
          </select>
        )}
        {faces && !seed && !single && (keptCount > 0 || kept) && (
          <button className="sl-kept" aria-pressed={kept} disabled={!!busy} onClick={toggleKept}>
            {kept ? "Back to review" : "Kept · " + keptCount}
          </button>
        )}
        {canReview && !faceTrial && (
          <Button size="sm" disabled={!!busy} onClick={() => openSet(true)}>
            Preview fixes
          </Button>
        )}
        {report && (
          <span>
            {report.read} of {report.total} checked ·{" "}
            {faces ? report.measured + " with faces measured" : report.compared + " with close matches"}
            {extra ? " · " + extra : ""}
          </span>
        )}
        <button
          className="sl-refresh"
          title="Check again"
          aria-label="Check again"
          disabled={!!busy}
          onClick={() => rescan(scope)}
        >
          <RefreshCw size={14} />
        </button>
      </div>
      {error && (
        <div role="alert" className="sl-alert">
          {error} <button onClick={() => rescan(scope)}>Check again</button>
        </div>
      )}
      {cue && faceView && (
        <StudioFaceLight
          key={cue.id}
          single={single}
          related={
            !kept && !readOnly && !visible && !seed && peers?.length
              ? { count: peers.length, open: related, busy: !!busy }
              : undefined
          }
          redirect={
            job && !busy && !readOnly && !kept && !single && !(visible && faceTrial)
              ? () =>
                  setArea({
                    lighting: { job, index },
                    sid,
                    frame: cue.id,
                    end: cue.kind === "shade" ? "low" : "high",
                  })
              : undefined
          }
          cue={cue}
          view={faceView}
          trial={faceTrial}
          swapTrial={
            !busy && faceTrial?.alternative
              ? () => {
                  const { alternative, ...first } = faceTrial
                  if (alternative) tryFace({ ...alternative, alternative: first })
                  show(true)
                }
              : undefined
          }
          visible={visible}
          show={show}
          readOnly={readOnly}
        />
      )}
      {!view && !faceView && !error && (
        <div className="sl-empty">
          {busy ? (
            <progress aria-label="Checking lighting" />
          ) : single ? (
            <>
              <strong>
                {keptCount
                  ? "Light kept for this version"
                  : !report?.read
                    ? "This preview isn’t available"
                    : "No matching face lighting suggestion"}
              </strong>
              <p>
                {keptCount
                  ? "Your edit is unchanged. You can revisit this decision from Kept."
                  : "There’s nothing to dismiss for this photo in this view. Nothing changed."}
              </p>
              {keptCount > 0 && (
                <Button size="sm" onClick={toggleKept}>
                  See kept photo
                </Button>
              )}
            </>
          ) : faces && (kept || keptCount > 0) ? (
            <>
              <strong>
                {kept ? "No kept lighting in this view" : "You’ve reviewed every flagged photo here"}
              </strong>
              <p>
                {kept
                  ? "Try another group or lighting filter."
                  : "Your choices apply only to these versions. No photos were edited."}
              </p>
              <Button size="sm" onClick={toggleKept}>
                {kept ? "Review flagged photos" : "See kept photos"}
              </Button>
            </>
          ) : (
            <>
              <strong>
                {!report?.read
                  ? "No previews to check"
                  : faces
                    ? report.measured
                      ? "No strong warning signs in the measured areas"
                      : "No face areas to measure"
                    : report.compared
                      ? "No large differences in the matched photos"
                      : "No close matches in this group"}
              </strong>
              <p>
                {!report?.read
                  ? "Choose another group or check again once previews are ready."
                  : faces
                    ? "Small, hidden or turned faces can be missed. Check the photos that matter to you."
                    : "I compare similar framing and light from the same camera and lens. Unmatched shots still need your eye."}
              </p>
              {!exact && scope !== "shoot" && (
                <Button size="sm" onClick={() => rescan("shoot")}>
                  Check the whole shoot
                </Button>
              )}
            </>
          )}
        </div>
      )}
      {view && current && (
        <>
          <div className="sl-photos">
            {view.frames.map((p, i) => (
              <figure key={p.id}>
                <img alt={p.name} src={image(i === 0 && preview ? preview.image : p.image)} />
                <figcaption>
                  <strong>{i ? "Reference" + (isPair ? "" : " " + i) : preview ? "Preview" : source}</strong>
                  <span>{p.name}</span>
                </figcaption>
              </figure>
            ))}
          </div>
          <div className="sl-explain">
            <div aria-live="polite">
              <strong>
                {preview && result
                  ? result.closer
                    ? "Closer in " + traits[view.axis]
                    : "Keep the current edit"
                  : "The first photo looks " + direction(view.axis, view.difference)}
              </strong>
              <p>
                {preview && result
                  ? (result.closer
                      ? "Check faces and whites before you decide. "
                      : result.effects
                        ? ""
                        : "The other changes outweigh the improvement here. ") + result.effects
                  : isPair
                    ? "Either version could be intentional. Switch sides to inspect the other photo."
                    : current.support +
                      " nearby photos with similar framing agree. Check whether the change in light was intentional."}
              </p>
              {readOnly ? (
                <p>Finish or dismiss the pending proposal in chat before trying a change.</p>
              ) : (
                !view.editable && (
                  <p>
                    {view.source === "story"
                      ? "Saved proofs stay unchanged. Choose Edited photos to compare catalog versions."
                      : view.source === "camera"
                        ? "This is a camera preview. Run a first edit to try changes."
                        : "This edit is protected."}
                  </p>
                )
              )}
              <details>
                <summary>How I compared them</summary>
                <p>
                  I aligned similar parts of nearby previews, leaving out very dark and very bright areas.{" "}
                  {preview && "I compared " + preview.tested + " small adjustments on the same areas. "}
                  {view.axis === "light"
                    ? "Lightness (L*)"
                    : view.axis === "tint"
                      ? "Green to magenta (a*)"
                      : "Blue to yellow (b*)"}{" "}
                  differs by about {Math.abs(view.difference)} units.{" "}
                  {preview ? setting(view.axis, preview.effective) + " affects the whole photo. " : ""}
                  {preview && result?.closer ? result.summary + " " : ""}Framing or a change in the scene can
                  affect this estimate.
                </p>
              </details>
            </div>
            <aside>
              {trial && (
                <div className="sl-options" role="group" aria-label="View first photo">
                  <button aria-pressed={!visible} onClick={() => show(false)}>
                    Current
                  </button>
                  <button aria-pressed={visible} onClick={() => show(true)}>
                    {setting(view.axis, trial.effective)}
                  </button>
                </div>
              )}
              {isPair && (
                <Button
                  disabled={!ready}
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    reset()
                    flip(!swap)
                  }}
                >
                  <ArrowLeftRight size={14} />
                  Switch sides
                </Button>
              )}
            </aside>
          </div>
        </>
      )}
    </Modal>
  )
}
