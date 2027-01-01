import { useEffect, useId, useRef, useState, type PointerEvent } from "react"
import { Scan, ScanLine } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { percent } from "../lib/studioMeter.ts"
import {
  barelyChanged,
  moveArea,
  readDetail,
  rectangle,
  suggestedSpot,
  watchFaces,
  wholeEffect,
  type Area,
  type Change,
  type End,
  type Follow,
  type Spot,
  type Question,
  type Point,
  type Reading,
} from "../lib/studioDetail.ts"
import { post, type Proof } from "../lib/studioTools.ts"
import "../styles/studio-detail.css"

type Picture = Reading & { image: string }
type Source = Picture & { version: string; filename: string; source: string; editable: boolean }
type Sample = Picture & { low?: string; high?: string }
type Suggestion = Spot & { image: string }
type Sight = { areas: Suggestion[]; unavailable: string[] }
type Option = Sample & {
  delta: number
  effective: number
  render: string
  frame: string
  whole: Reading
  change: Change
  details: Follow[]
}
type Trial = {
  control: string
  options: Option[]
  baseline?: Sample
  originalWhole?: Reading
  originalFrame?: string
}
type Recovery = {
  preview?: Trial
  hold?: string
  before: { spread: number }
  suggestion?: { faceShift: number | null; after: { spread: number } }
}
type Result = { source: Source; message: string; proof?: Proof; control?: string; delta?: number }
export type AreaRequest = Question & {
  lighting?: { job: string; index: number }
  frame: string
  token?: string
  sid: string
  storyProof?: string
}
const photo = (item: { image: string }) => "data:image/jpeg;base64," + item.image
const signed = (n: number) => (n > 0 ? "+" : "") + n
const message = (e: unknown) => (e instanceof Error ? e.message : "Check the photo and try again.")
const centered = { x: 0.5, y: 0.5 }

async function request<T>(area: AreaRequest, body: object) {
  // Only operations that read or stage a single preview can use this route.
  for (let i = 0; ; i++) {
    try {
      return await post<T>(area.sid + "/detail", {
        frame: area.frame,
        token: area.token,
        storyProof: area.storyProof,
        lighting: area.lighting,
        ...body,
      })
    } catch (error) {
      if (i === 5 || !/preview busy/i.test(message(error))) throw error
      await new Promise((resolve) => setTimeout(resolve, 150 * (i + 1)))
    }
  }
}

export function StudioDetail({
  area,
  close,
  onResult,
}: {
  area: AreaRequest
  close: () => void
  onResult: (result: Result) => void
}) {
  const [source, setSource] = useState<Source>()
  const [box, setBox] = useState<Area>()
  const [drawing, draw] = useState<Area>()
  const [end, setEnd] = useState<End>(area.end)
  const [measured, setSample] = useState<Sample>()
  const [sight, setSight] = useState<Sight>()
  const interacted = useRef(false)
  const [trials, setTrials] = useState<Trial>()
  const [recovery, setRecovery] = useState<Recovery>()
  const sample = trials?.baseline ?? measured
  const [choice, choose] = useState<Option>()
  const [warning, mark] = useState(true)
  const [loading, work] = useState("Opening photo…")
  const [error, fail] = useState("")
  const [attempt, retry] = useState(0)
  const start = useRef<Point | undefined>(undefined)
  const help = useId()
  const boxNow = drawing ?? box
  const current = choice ?? sample
  const matched = trials?.originalFrame ? { image: trials.originalFrame } : source
  const selected = sight?.areas.find((r) => r.area === box)
  const high = end === "high"
  const ix = high ? 1 : 0
  const edge = high ? "white" : "black"
  const exposure = trials?.control === "Exposure2012"
  const control =
    trials?.control === "Contrast2012" ? "Contrast" : exposure ? "Exposure" : high ? "Highlights" : "Shadows"
  const amount = (v: Option) =>
    exposure ? signed(Number(v.effective.toFixed(2))) + " EV" : signed(Math.round(v.effective) || v.effective)
  const same =
    trials &&
    sample &&
    trials.options.every((v) => percent(v.meter.RGB[ix]) === percent(sample.meter.RGB[ix]))
  const tip = current ? readDetail(current, end, choice ? sample : undefined, choice?.change) : ""
  const tradeoff =
    choice && source ? wholeEffect(trials?.originalWhole ?? source, choice.whole, end) : undefined
  const faceImpact = choice && box ? watchFaces(choice.details, box) : undefined
  const caution = [faceImpact, tradeoff].filter(Boolean).join(" ")
  const locked = !!loading && loading !== "Measuring…"

  useEffect(() => {
    let active = true
    request<Source>(area, { action: "open" })
      .then(async (data) => {
        if (active) {
          setSource(data)
          work("")
          // Manual selection remains available during analysis and always wins.
          const result = await request<Sight>(area, { action: "locate", version: data.version }).catch(
            () => ({ areas: [], unavailable: ["vision"] }),
          )
          if (!active) return
          setSight(result)
          const first = suggestedSpot(area, result.areas)
          if (first && !interacted.current && !start.current) {
            setEnd(first.end)
            setBox(first.spot.area)
            work("Measuring…")
          }
        }
      })
      .catch((e) => {
        if (active) {
          fail(message(e))
          work("")
        }
      })
    return () => {
      active = false
    }
  }, [area, attempt])

  useEffect(() => {
    if (!box || !source) return
    let active = true
    const timer = setTimeout(() => {
      request<Sample>(area, { action: "measure", version: source.version, area: box })
        .then((data) => {
          if (active) {
            setSample(data)
            work("")
          }
        })
        .catch((e) => {
          if (active) {
            fail(message(e))
            work("")
          }
        })
    }, 75)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [box, area, source])

  function select(next: Area) {
    interacted.current = true
    setBox(next)
    draw(undefined)
    setRecovery(undefined)
    setSample(undefined)
    setTrials(undefined)
    choose(undefined)
    fail("")
    work("Measuring…")
  }
  function point(event: PointerEvent) {
    const r = event.currentTarget.getBoundingClientRect()
    return {
      x: Math.min(1, Math.max(0, (event.clientX - r.left) / r.width)),
      y: Math.min(1, Math.max(0, (event.clientY - r.top) / r.height)),
    }
  }
  async function recover() {
    if (!high || !box || !source?.editable || loading || !sample) return
    fail("")
    work("Checking the bright area and faces…")
    try {
      const result = await request<Recovery>(area, {
        action: "recover",
        area: box,
        version: source.version,
        end,
      })
      setRecovery(result)
      setTrials(result.preview)
      choose(result.preview?.options[0])
      mark(false)
    } catch (e) {
      fail(message(e))
    } finally {
      work("")
    }
  }
  async function compare(tryExposure = false) {
    if (!box || !source?.editable || loading || !sample) return
    fail("")
    work("Comparing two edits…")
    try {
      setTrials(
        await request<Trial>(area, {
          action: "compare",
          area: box,
          version: source.version,
          end,
          control: tryExposure ? "Exposure2012" : undefined,
        }),
      )
      choose(undefined)
      setRecovery(undefined)
      mark(false)
    } catch (e) {
      fail(message(e))
    } finally {
      work("")
    }
  }
  const holdMessage =
    (recovery?.hold &&
      (
        {
          area: "Mark a larger, brighter patch to look for detail.",
          flat: "Too little variation to judge. Try a patch with a visible fold or edge.",
          vision: "Face checks are unavailable. Compare manually.",
          unavailable: "Previews were unavailable. Try again in a moment.",
        } as Record<string, string>
      )[recovery.hold]) ||
    (recovery?.hold ? "No clear improvement in these tests. Try a manual comparison." : "")
  async function finish(review: boolean) {
    if (!current || !source || !box || loading) return
    const item = review ? choice : sample
    if (!item) return
    const trial = recovery?.preview?.options[0]
    const finding =
      recovery?.suggestion && trial
        ? control +
          " " +
          amount(trial) +
          " widened the tonal range here from " +
          recovery.before.spread +
          " to " +
          recovery.suggestion.after.spread +
          " in the preview. " +
          (recovery.suggestion.faceShift === null ? "No face detected. " : "")
        : holdMessage
          ? holdMessage + " "
          : ""
    const summary =
      "In the marked area of " +
      source.filename +
      ", " +
      percent(item.meter.RGB[ix]) +
      " of pixels are near " +
      edge +
      ". "
    if (!review || !choice || !trials) {
      onResult({
        source,
        message:
          finding +
          source.source +
          " · " +
          summary +
          (selected ? "Suggested box · " + selected.label + ". " : "") +
          "Across the whole photo, it’s " +
          percent(source.meter.RGB[ix]) +
          ".",
      })
      return
    }
    work("Preparing the full photo…")
    fail("")
    try {
      const proof = await request<Proof>(area, {
        action: "review",
        version: source.version,
        area: box,
        end,
        delta: choice.delta,
        control: trials.control,
        render: choice.render,
      })
      onResult({
        source: trials.originalFrame ? { ...source, image: trials.originalFrame } : source,
        proof,
        control: trials.control,
        delta: choice.delta,
        message:
          control +
          " " +
          amount(choice) +
          " across the whole photo. " +
          finding +
          summary +
          (caution || (barelyChanged(choice.change) ? tip : "Check the full frame before applying.")),
      })
    } catch (e) {
      fail(message(e))
    } finally {
      work("")
    }
  }

  return (
    <Modal
      open
      xl
      focusTitle
      testId="studio-detail"
      title={area.scan ? "Where to look" : area.subject ? "Check the " + area.subject : "Check an area"}
      onOpenChange={(open) => {
        if (!open && loading !== "Preparing the full photo…") close()
      }}
      onKeyDown={(e) => e.stopPropagation()}
      footer={
        <div className="dt-footer">
          <span role="status">{loading || (source ? source.filename + " · " + source.source : "")}</span>
          <Button variant="ghost" onClick={close} disabled={loading === "Preparing the full photo…"}>
            {area.lighting ? "Back to lighting" : "Close"}
          </Button>
          {sample && !choice && (
            <Button
              disabled={!!loading || !!drawing}
              variant={high && source?.editable && !recovery && !trials ? "ghost" : "primary"}
              onClick={() => void finish(false)}
            >
              Save to chat
            </Button>
          )}
          {choice && (
            <Button variant="primary" disabled={!!loading || !!drawing} onClick={() => void finish(true)}>
              Review edit
            </Button>
          )}
        </div>
      }
    >
      {source && (
        <div className="dt-layout">
          <section className="dt-canvas">
            <div className="dt-mat">
              <button
                className="dt-photo"
                type="button"
                aria-label="Select area on photo"
                aria-describedby={help}
                disabled={locked}
                onPointerDown={(e) => {
                  if (!e.isPrimary || e.button !== 0) return
                  interacted.current = true
                  e.currentTarget.setPointerCapture(e.pointerId)
                  start.current = point(e)
                  draw(rectangle(start.current, start.current))
                }}
                onPointerMove={(e) => {
                  if (e.isPrimary && start.current) draw(rectangle(start.current, point(e)))
                }}
                onPointerCancel={() => {
                  start.current = undefined
                  draw(undefined)
                }}
                onPointerUp={(e) => {
                  if (!e.isPrimary || !start.current) return
                  select(rectangle(start.current, point(e)))
                  start.current = undefined
                }}
                onKeyDown={(e) => {
                  const key = e.key
                  if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "+", "=", "-"].includes(key))
                    return
                  e.preventDefault()
                  select(moveArea(box ?? rectangle(centered, centered), key, e.shiftKey ? 0.05 : 0.01))
                }}
                onClick={(e) => {
                  if (!e.detail) select(rectangle(centered, centered))
                }}
              >
                <img
                  draggable={false}
                  src={choice ? "data:image/jpeg;base64," + choice.frame : photo(matched ?? source)}
                  alt={source.filename}
                />
                {boxNow && (
                  <span
                    className="dt-box"
                    style={{
                      left: 100 * boxNow.left + "%",
                      top: 100 * boxNow.top + "%",
                      width: 100 * (boxNow.right - boxNow.left) + "%",
                      height: 100 * (boxNow.bottom - boxNow.top) + "%",
                    }}
                  />
                )}
              </button>
            </div>
            <div id={help} className="dt-help">
              {choice
                ? "Preview · " + control + " " + amount(choice) + ". Mark another area to start over."
                : selected
                  ? "Suggested area · Confirm the location or draw a different box."
                  : "Click a spot or drag a box. Use arrows to move it and + or − to resize."}
            </div>
            {sight && sight.areas.length > 0 && (
              <div role="group" aria-label="Suggested areas" className="dt-spots">
                {sight.areas.map((entry) => (
                  <button
                    key={entry.label}
                    type="button"
                    disabled={locked || !!drawing}
                    aria-pressed={entry === selected}
                    onClick={() => {
                      if (entry === selected && !choice) return
                      select(entry.area)
                      if (entry !== selected) {
                        setEnd(
                          entry.kind === "light" || entry.kind === "sky" || entry.kind === "background"
                            ? "high"
                            : "low",
                        )
                        mark(true)
                      }
                    }}
                  >
                    <img src={photo(entry)} alt="" draggable={false} />
                    {entry.label}
                  </button>
                ))}
              </div>
            )}
          </section>
          <section className="dt-meter" aria-label="Area reading">
            <div className="dt-tabs" role="group" aria-label="Check tones">
              {(["high", "low"] as const).map((v) => (
                <button
                  key={v}
                  disabled={locked}
                  aria-pressed={v === end}
                  onClick={() => {
                    interacted.current = true
                    if (v !== end) {
                      choose(undefined)
                      setTrials(undefined)
                      setRecovery(undefined)
                      setEnd(v)
                      mark(true)
                    }
                  }}
                >
                  {v === "high" ? "Highlights" : "Shadows"}
                </button>
              ))}
            </div>
            {current && !drawing ? (
              <>
                <div className="dt-crop">
                  <div>
                    <img alt="Measured area" src={photo(current)} />
                    {warning && current[end] && (
                      <img
                        alt={high ? "Near-white pixels" : "Near-black pixels"}
                        className="dt-warning"
                        src={"data:image/png;base64," + current[end]}
                      />
                    )}
                  </div>
                  {current[end] && (
                    <button
                      type="button"
                      title="Show pixels near the limit"
                      aria-label="Show pixels near the limit"
                      aria-pressed={warning}
                      onClick={() => mark(!warning)}
                    >
                      <ScanLine size={16} />
                    </button>
                  )}
                </div>
                {recovery?.suggestion ? (
                  <div className="dt-stats" aria-live="polite">
                    <div>
                      <strong>{recovery.before.spread}</strong>
                      <small>Current tonal range</small>
                    </div>
                    <div>
                      <strong>{recovery.suggestion.after.spread}</strong>
                      <small>Preview tonal range</small>
                    </div>
                  </div>
                ) : (
                  <div className="dt-stats" aria-live="polite">
                    <div>
                      <strong>{percent(current.meter.RGB[ix])}</strong>
                      <small>Near {edge} here</small>
                    </div>
                    <div>
                      <strong>
                        {percent((choice ? sample! : (trials?.originalWhole ?? source)).meter.RGB[ix])}
                      </strong>
                      <small>{choice ? "Before, same area" : "Whole photo"}</small>
                    </div>
                  </div>
                )}
                <p aria-live="polite">
                  {recovery?.suggestion ? "Compare the texture in the marked area." : holdMessage || tip}
                </p>
                {trials ? (
                  <>
                    <div className="dt-trials" role="group" aria-label="Compare changes">
                      {[undefined, ...trials.options].map((v) => (
                        <button
                          key={v?.delta ?? 0}
                          aria-pressed={v === choice}
                          disabled={!!loading}
                          onClick={() => choose(v)}
                        >
                          <img alt="" src={photo(v ?? sample!)} />
                          {v ? (recovery ? control + " " : "") + amount(v) : "Current"}
                        </button>
                      ))}
                    </div>
                    <p>
                      {recovery?.suggestion
                        ? caution ||
                          (recovery.suggestion.faceShift === null
                            ? "No face measured. Check the whole photo."
                            : "This affects the whole photo. Check faces before applying.")
                        : caution ||
                          (!choice && trials.options.every((v) => barelyChanged(v.change))
                            ? "These whole-photo edits barely change the marked area."
                            : !choice && same
                              ? "The reading stays the same. Compare texture across the whole photo."
                              : "Changes affect the whole photo.")}
                    </p>
                    <Button variant="outline" disabled={!!loading} onClick={() => void compare(!exposure)}>
                      {exposure ? "Back to " + (high ? "highlights" : "shadows") : "Compare exposure instead"}
                    </Button>
                  </>
                ) : source.editable ? (
                  <>
                    {high && (!recovery || recovery.hold === "unavailable") && (
                      <Button variant="primary" disabled={!!loading} onClick={() => void recover()}>
                        Find more detail
                      </Button>
                    )}
                    <Button variant="outline" disabled={!!loading} onClick={() => void compare()}>
                      {high ? "Compare softer highlights" : "Compare lighter shadows"}
                    </Button>
                  </>
                ) : (
                  <small>
                    {area.storyProof
                      ? "This is the saved story proof. Open the catalog edit to compare changes."
                      : area.token
                        ? "This measures the proposed edit. Your approval is still pending."
                        : "You can measure this preview. Comparisons need an editable catalog photo."}
                  </small>
                )}
                <details>
                  <summary>Pixel values</summary>
                  {recovery?.suggestion && (
                    <>
                      <span>Tonal range uses the middle 80% of brightness values from 0 to 255.</span>
                      <div>
                        <span>Near {edge}</span>
                        <b>{percent(current.meter.RGB[ix])}</b>
                      </div>
                    </>
                  )}
                  {choice?.change && (
                    <div title="Share of pixels moving at least four levels in any color channel">
                      <span>Changed by 4+ levels</span>
                      <b>{percent(choice.change.percentChangedBy4)}</b>
                    </div>
                  )}
                  {(["Red", "Green", "Blue"] as const).map((c) => (
                    <div key={c}>
                      <span>{c}</span>
                      <b>{percent(current.meter[c][ix])}</b>
                    </div>
                  ))}
                  <span>
                    {current.pixels.toLocaleString()} preview pixels · {high ? "252–255" : "0–3"} per channel
                  </span>
                </details>
              </>
            ) : (
              <div className="dt-empty">
                <Scan size={29} strokeWidth={1.3} />
                <strong>
                  {boxNow
                    ? "Measuring area"
                    : !sight
                      ? "Checking this photo…"
                      : sight.areas.length
                        ? "Choose a detail"
                        : "Mark an area"}
                </strong>
                <p>
                  {!sight
                    ? "You can draw a box now."
                    : sight.areas.length
                      ? "Use a suggestion below the photo or draw around the detail that matters."
                      : sight.unavailable.length
                        ? "Automatic suggestions are limited here. Draw around a detail to measure it."
                        : "No confident suggestion. Draw around the part you want to check."}
                </p>
                {!boxNow && (
                  <Button variant="outline" onClick={() => select(rectangle(centered, centered))}>
                    Start in the center
                  </Button>
                )}
              </div>
            )}
          </section>
        </div>
      )}
      {error && (
        <div role="alert" className="dt-error">
          {error}{" "}
          <Button
            variant="outline"
            disabled={!!loading}
            onClick={() => {
              setSource(undefined)
              setSight(undefined)
              interacted.current = false
              setBox(undefined)
              choose(undefined)
              setTrials(undefined)
              setRecovery(undefined)
              setSample(undefined)
              fail("")
              work("Opening photo…")
              retry((n) => n + 1)
            }}
          >
            Reopen photo
          </Button>
        </div>
      )}
    </Modal>
  )
}
