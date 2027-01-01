import { useEffect, useRef, useState } from "react"
import { ArrowRight, LoaderCircle, Scan, ZoomIn, ZoomOut } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { post, preference } from "../lib/studioTools.ts"
import {
  finding,
  edgeDescription,
  flaggedArea,
  ink,
  priority,
  reviewPeople,
  sampleName,
  type Box,
  type Critique,
  type Part,
} from "../lib/studioCritique.ts"
import type { Level } from "../lib/useGuidance.ts"
import type { LightingReceipt } from "./StudioLightSet.tsx"
import "../styles/studio-critique.css"

export type ReviewEdit = {
  sid: string
  frame: string
  filename: string
  token: string
  focus: Part
  count: number
}
const jpeg = (source: string) => "data:image/jpeg;base64," + source
const errorText = (e: unknown) => (e instanceof Error ? e.message : "Reopen the proposed edit and try again.")

function People({
  report,
  chosen,
  choose,
  disabled,
}: {
  report: Critique
  chosen: number
  choose: (index: number) => void
  disabled: boolean
}) {
  const ref = useRef<HTMLDivElement>(null)
  const people = reviewPeople(report.areas, report.review)
  useEffect(() => {
    // Decode the current preview once. Keep every crop in this dialog only.
    const image = new Image()
    image.onload = () => {
      const canvases = ref.current?.querySelectorAll("canvas")
      const w = image.naturalWidth,
        h = image.naturalHeight
      reviewPeople(report.areas, report.review).forEach(({ box }, i) => {
        const ctx = canvases?.[i]?.getContext("2d")
        if (!ctx) return
        const side = Math.min(w, h, Math.max(w * (box.right - box.left), h * (box.bottom - box.top)) * 1.28)
        const x = Math.min(w - side, Math.max(0, ((box.left + box.right) * w) / 2 - side / 2))
        const y = Math.min(h - side, Math.max(0, ((box.top + box.bottom) * h) / 2 - side / 2))
        ctx.drawImage(image, x, y, side, side, 0, 0, 112, 112)
      })
    }
    image.src = jpeg(report.current)
    return () => {
      image.onload = null
    }
  }, [report])
  return (
    <div className="sc-people" ref={ref} role="group" aria-label="People from left to right">
      {people.map(({ face, cheek, label }, position) => {
        const warning = flaggedArea(report.areas[face]) || (cheek >= 0 && flaggedArea(report.areas[cheek]))
        const hint =
          (cheek >= 0 ? "Cheek available." : "Face only.") + (warning ? " Check detail in the proposal." : "")
        return (
          <button
            key={label}
            type="button"
            title={label + " · " + hint}
            aria-label={label}
            aria-description={hint}
            disabled={disabled}
            aria-pressed={chosen === face}
            onClick={() => choose(face)}
            onKeyDown={(e) => {
              const to =
                e.key === "ArrowLeft"
                  ? position - 1
                  : e.key === "ArrowRight"
                    ? position + 1
                    : e.key === "Home"
                      ? 0
                      : e.key === "End"
                        ? people.length - 1
                        : undefined
              if (to === undefined || e.metaKey || e.altKey || e.ctrlKey) return
              e.preventDefault()
              const next = (to + people.length) % people.length
              ref.current?.querySelectorAll("button")[next]?.focus()
              choose(people[next].face)
            }}
          >
            <canvas width="112" height="112" aria-hidden="true" />
            {warning && <span className="sc-cue" aria-hidden="true" />}
          </button>
        )
      })}
    </div>
  )
}

function Version({
  source,
  label,
  box,
  zoom,
  context,
}: {
  source: string
  label: string
  box: Box | null
  context?: Box
  zoom: boolean
}) {
  const [size, set] = useState<[number, number]>()
  const [w, h] = size ?? [1, 1]
  // Use the native aspect ratio and the same normalized rectangle on both sides.
  const left = box ? box.left * w : 0,
    top = box ? box.top * h : 0
  const width = box ? box.right * w - left : w,
    height = box ? box.bottom * h - top : h
  // A skin sample is often only a few pixels. Keep the face visible at zoom
  // and mark the sampled area within it on both versions.
  const extent = context ?? box
  const frameLeft = extent ? extent.left * w : 0,
    frameTop = extent ? extent.top * h : 0
  const frameWidth = extent ? (extent.right - extent.left) * w : w
  const frameHeight = extent ? (extent.bottom - extent.top) * h : h
  const pad = Math.max(frameWidth, frameHeight) * 0.45
  const x = Math.max(0, frameLeft - pad),
    y = Math.max(0, frameTop - pad)
  const view =
    zoom && box
      ? [x, y, Math.min(w, frameLeft + frameWidth + pad) - x, Math.min(h, frameTop + frameHeight + pad) - y]
      : [0, 0, w, h]
  return (
    <figure>
      <figcaption>{label}</figcaption>
      <div className="sc-mat">
        <img
          hidden
          alt=""
          src={jpeg(source)}
          onLoad={(e) => set([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])}
        />
        {size && (
          <svg role="img" aria-label={label} viewBox={view.join(" ")} preserveAspectRatio="xMidYMid meet">
            <image href={jpeg(source)} width={w} height={h} />
            {box && (!zoom || context) && (
              <g fill="none">
                {["#16161688", "#fff"].map((stroke, i) => (
                  <rect
                    key={stroke}
                    x={left}
                    y={top}
                    width={width}
                    height={height}
                    rx={Math.min(5, width * 0.1)}
                    stroke={stroke}
                    strokeWidth={i ? 1.5 : 4}
                    vectorEffect="non-scaling-stroke"
                  />
                ))}
              </g>
            )}
          </svg>
        )}
      </div>
    </figure>
  )
}
export function StudioCritique({
  request,
  level,
  close,
  point,
  applied,
}: {
  request: ReviewEdit
  level: Level
  close: () => void
  point: (end: "high" | "low") => void
  applied: (receipt: LightingReceipt) => void
}) {
  const { sid, frame, token, focus, filename, count } = request
  const [data, show] = useState<Critique>()
  const [index, setIndex] = useState(0)
  const [visited, setVisited] = useState<number[]>([])
  const reading = useRef<HTMLHeadingElement>(null)
  function select(i: number) {
    setIndex(i)
    setVisited((prior) => (prior.includes(i) ? prior : [...prior, i]))
  }
  const [zoom, enlarge] = useState(false)
  const [skin, preferSkin] = useState(focus === "cheek")
  const [soft, change] = useState(false)
  const [error, warn] = useState("")
  const [saving, save] = useState(false)
  const writing = useRef(false)
  const mounted = useRef(false)
  const endpoint = sid + "/adjust"
  useEffect(() => {
    let active = true
    mounted.current = true
    async function load() {
      for (let i = 0; active; i++) {
        try {
          const report = await post<Critique>(endpoint, { action: "critique", token, frame })
          if (!active) return
          if (report.frame !== frame || !report.areas[report.attention])
            throw Error("Reopen the proposed photo to review it.")
          const initial = priority(report, focus)
          // Never answer a question about missing evidence with whole-frame numbers.
          const unavailable = initial === 0 && focus !== "auto" && focus !== "whole"
          const start = unavailable ? -1 : initial
          setIndex(start)
          setVisited(start >= 0 ? [start] : [])
          preferSkin(focus === "cheek" || report.areas[initial]?.kind === "cheek")
          show(report)
          return
        } catch (e) {
          if (!active) return
          if (i >= 3 || !/render is busy|preview busy/i.test(errorText(e))) {
            warn(errorText(e))
            return
          }
          await new Promise((r) => setTimeout(r, 200 * (i + 1)))
        }
      }
    }
    const start = requestAnimationFrame(() => void load())
    return () => {
      active = false
      mounted.current = false
      cancelAnimationFrame(start)
    }
  }, [endpoint, token, frame, focus])
  const alt = data?.alternative
  const recipe =
    alt &&
    Object.entries(alt.changes)
      .map(([k, v]) => preference(k, v, true))
      .join(" · ")
  const choosing = index < 0
  const row = data?.areas[choosing ? 0 : index]
  const people = reviewPeople(data?.areas ?? [], data?.review)
  const person = choosing ? undefined : people.find((p) => index === p.face || index === p.cheek)
  const context = row?.kind === "cheek" ? person?.box : undefined
  const group = people.length > 1
  const noSample = skin && person && person.cheek < 0
  function seePerson(face: number) {
    const cheek = people.find((p) => p.face === face)?.cheek ?? -1
    if (choosing) enlarge(true)
    select(skin && cheek >= 0 ? cheek : face)
  }
  const measure = soft ? row?.gentle : row?.proposed
  const missing = choosing && data && !data.areas.some((f) => f.kind === focus)
  const askingPerson = group && (focus === "cheek" || focus === "face")
  const next =
    !soft &&
    data?.review?.detailRisks.find((i) => data.areas[i] && !visited.includes(i) && flaggedArea(data.areas[i]))
  function inspectRisk(i: number) {
    const area = data?.areas[i]
    if (!area) return
    const face = area.kind === "face" || area.kind === "cheek"
    if (face) preferSkin(area.kind === "cheek")
    enlarge(face)
    select(i)
    requestAnimationFrame(() => reading.current?.focus({ preventScroll: true }))
  }
  const faces = data?.areas.filter((f) => f.kind === "face").length ?? 0
  const flagged = data?.areas.filter(flaggedArea).length ?? 0
  async function commit() {
    if (choosing || !alt || !soft || writing.current || count !== 1 || error) return
    writing.current = true
    save(true)
    try {
      const result = await post<{ frames: string[]; count: number; undo: { token: string } }>(endpoint, {
        action: "applyChecked",
        token,
        confirm: true,
        selected: [{ frame, ticket: alt.ticket }],
      })
      if (mounted.current) applied({ frames: result.frames, count: result.count, token: result.undo.token })
    } catch (e) {
      if (mounted.current) {
        warn(errorText(e) + " Check the catalog before starting another preview.")
        save(false)
      }
    }
  }
  return (
    <Modal
      open
      xl
      focusTitle
      title="Check this edit"
      testId="studio-critique"
      onOpenChange={(v) => {
        if (!v && !saving) close()
      }}
      onKeyDown={(e) => e.stopPropagation()}
      footer={
        <div className="sc-footer">
          <Button variant="ghost" disabled={saving} onClick={close}>
            Back to preview
          </Button>
          {data && row && !soft && !error && (
            <Button
              variant="ghost"
              disabled={saving}
              onClick={() => {
                const area = choosing ? focus : row.kind
                point(area === "dark" || area === "face" || area === "cheek" ? "low" : "high")
              }}
            >
              <Scan size={15} aria-hidden />
              Point to an area
            </Button>
          )}
          {soft && alt && count === 1 && !error && (
            <Button variant="primary" disabled={saving} onClick={commit}>
              {saving ? "Applying…" : "Apply gentler edit to 1 photo"}
            </Button>
          )}
        </div>
      }
    >
      {error && (
        <p role="alert" className="sc-alert">
          {error}
        </p>
      )}
      {!error && !data && (
        <div className="sc-loading" role="status">
          <LoaderCircle className="animate-spin" size={17} />
          Checking the same areas in both photos…
        </div>
      )}
      {data && row && measure && (
        <div className="sc-review">
          <header>
            <span title={filename}>{filename}</span>
            {count > 1 && <strong>Checking 1 of {count} photos</strong>}
            {row.area && (
              <Button variant="ghost" disabled={saving} size="sm" onClick={() => enlarge(!zoom)}>
                {zoom ? <ZoomOut size={14} /> : <ZoomIn size={14} />}
                {zoom ? "Full photo" : "Zoom in"}
              </Button>
            )}
          </header>
          <div className="sc-pair">
            <Version
              source={data.current}
              box={row.area}
              context={context}
              label="Current edit"
              zoom={zoom}
            />
            <Version
              key={soft ? "gentle" : "proposal"}
              source={soft && alt ? alt.image : data.proposed}
              box={row.area}
              context={context}
              label={soft ? "Gentler edit" : "Proposed edit"}
              zoom={zoom}
            />
          </div>
          <div className="sc-picker" role="group" aria-label="Check an area">
            {group && (
              <People report={data} chosen={person?.face ?? -1} choose={seePerson} disabled={saving} />
            )}
            <div className="sc-areas">
              {data.areas.map((a, i) =>
                group && (a.kind === "face" || a.kind === "cheek") ? null : (
                  <button
                    key={a.label}
                    aria-pressed={i === index}
                    aria-description={flaggedArea(a) ? "Check detail in the proposal" : undefined}
                    disabled={saving}
                    onClick={() => {
                      select(i)
                      if (!a.area) enlarge(false)
                    }}
                  >
                    {a.label}
                    {flaggedArea(a) && (
                      <span className="sc-cue" aria-hidden="true" title="Check detail in the proposed edit" />
                    )}
                  </button>
                ),
              )}
            </div>
          </div>
          {choosing && (
            <div className="sc-question" role="status">
              {askingPerson ? (
                <>
                  <h3>{skin && !missing ? "Whose skin should I check?" : "Which face should I check?"}</h3>
                  <p>
                    {skin && missing
                      ? "No clear cheek samples. Choose a face to compare its overall light."
                      : "Choose a face to see it up close in both versions."}
                  </p>
                </>
              ) : (
                <>
                  <h3>I couldn’t isolate {sampleName(focus)} reliably.</h3>
                  <p>Choose another sample or point to the detail yourself.</p>
                </>
              )}
            </div>
          )}
          {!choosing && (
            <>
              <section className="sc-result">
                <div className="sc-reading">
                  <div className="sc-location">
                    <h3 tabIndex={-1} ref={reading}>
                      {row.label}
                    </h3>
                    {group && person && person.cheek >= 0 && (
                      <div role="group" aria-label="Measure this person" className="sc-strength">
                        <button
                          aria-pressed={index === person.face}
                          disabled={saving}
                          onClick={() => {
                            preferSkin(false)
                            select(person.face)
                          }}
                        >
                          Face
                          {flaggedArea(data.areas[person.face]) && (
                            <span className="sc-cue" aria-hidden="true" />
                          )}
                        </button>
                        <button
                          aria-pressed={index === person.cheek}
                          disabled={saving}
                          onClick={() => {
                            preferSkin(true)
                            select(person.cheek)
                          }}
                        >
                          Cheek
                          {flaggedArea(data.areas[person.cheek]) && (
                            <span className="sc-cue" aria-hidden="true" />
                          )}
                        </button>
                      </div>
                    )}
                  </div>
                  <div role="status">
                    <span className="sr-only">{row.label}. </span>
                    {noSample && <p>No clear cheek sample. This reading covers the whole face.</p>}
                    {(row.kind === "light" || row.kind === "dark") && (
                      <p>Confirm the outline is on the fabric you mean.</p>
                    )}
                    <p>{finding(row, soft, data.areas, level !== "quiet")}</p>
                  </div>
                  {typeof next === "number" && (
                    <button className="sc-next" disabled={saving} onClick={() => inspectRisk(next)}>
                      Check {data.areas[next].label.toLowerCase()} <ArrowRight size={14} aria-hidden />
                    </button>
                  )}
                </div>
                {alt && count === 1 && (
                  <div role="group" aria-label="Compare strengths" className="sc-strength">
                    <button aria-pressed={!soft} disabled={saving} onClick={() => change(false)}>
                      Proposed
                    </button>
                    <button aria-pressed={soft} disabled={saving} onClick={() => change(true)}>
                      Gentler
                    </button>
                  </div>
                )}
              </section>
              {soft && alt && (
                <p className="sc-recipe">
                  {level === "quiet"
                    ? recipe + " · Whole photo"
                    : level === "guided"
                      ? "This changes the whole photo. Check the other marked areas before saving."
                      : "A smaller adjustment across the whole photo."}
                </p>
              )}
              {!faces && (
                <p>
                  {data.unavailable.includes("faces")
                    ? "Face detection was unavailable."
                    : "No reliable face areas found."}{" "}
                  Check faces by eye.
                </p>
              )}
              <details>
                <summary>Measurements</summary>
                {soft && recipe && level !== "quiet" && <p>{recipe} · Whole photo</p>}
                <p>
                  Median brightness {measure.before} → {measure.after} on a 0–255 scale. Color shift{" "}
                  {measure.colorShift} in Lab a/b.
                </p>
                <p>
                  The middle 80% of brightness values span {measure.spreadBefore} → {measure.spreadAfter}{" "}
                  levels.
                </p>
                {row.proposed.edges.map((e) => (
                  <p key={e.channel + e.end}>
                    {ink(e.was)} → {ink(soft && e.gentle !== undefined ? e.gentle : e.now)}{" "}
                    {edgeDescription(e)}
                  </p>
                ))}
                <p>
                  {faces} face areas · {flagged} areas to check in the proposal ·{" "}
                  {ink(data.changed.percentChangedBy4)} of the frame changed by 4 or more levels in any
                  channel.
                </p>
                <p>
                  Estimated regions on rendered previews. Check the outlined area by eye. These readings can’t
                  tell how much detail the RAW holds or what skin color should be.
                </p>
                {data.unavailable.length > 0 && <p>Unavailable analysis · {data.unavailable.join(", ")}</p>}
              </details>
            </>
          )}
        </div>
      )}
    </Modal>
  )
}
