import { useEffectEvent, useEffect, useRef, useState } from "react"
import { ArrowRight, Columns2, LoaderCircle, Pipette, Plus, X } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { post, preference } from "../lib/studioTools.ts"
import { adjustedLabel, castLabel, moveNeutral, type NeutralPoint } from "../lib/studioBalance.ts"
import { StudioXmpProof } from "./StudioXmpProof.tsx"
import { StudioColorProof, type BalanceReceipt, type ColorState } from "./StudioColorProof.tsx"
import "../styles/studio-detail.css"
import "../styles/studio-balance.css"

export type BalanceRequest = {
  sid: string
  frame: string
  filename: string
  points?: NeutralPoint[]
  version?: string
  lightroom?: boolean
  proof?: boolean
  review?: string
}
type Source = { image: string; version: string; lightroomColor?: ColorState }
type Option = {
  name: "balanced" | "subtle"
  image: string
  samples: number[][]
  ticket: string
  changes: Record<string, number>
}
const messages = {
  mixed:
    "These spots point to different light. Check that both should be neutral, or keep the original color.",
  neutral: "The sample is already close to neutral.",
  protected: "The white balance controls are protected. Your edit is unchanged.",
  pressure: "The closer match put more detail at risk elsewhere in the photo.",
  uncertain: "I couldn’t find a clear improvement. Try a different spot.",
  preview: "Compare the color across the whole photo, especially faces.",
}
type Report = { samples: number[][]; options: Option[]; status: keyof typeof messages }
const center = { x: 0.5, y: 0.5 }
const message = (e: unknown) => (e instanceof Error ? e.message : "I couldn’t check that spot.")
const rgb = (value: number[]) => value.join(", ")

function position(button: HTMLButtonElement, x: number, y: number): NeutralPoint {
  const box = button.getBoundingClientRect()
  return { x: (x - box.left) / box.width, y: (y - box.top) / box.height }
}

// Magnify the already loaded photo without sending pointer movements to the engine.
// The square approximates the engine's patch (2.8% of the short edge).
function magnify(glass: HTMLCanvasElement | null, button: HTMLButtonElement, point: NeutralPoint) {
  const img = button.querySelector("img")
  const ctx = glass?.getContext("2d")
  if (!glass || !img?.naturalWidth || !ctx) return
  const width = img.naturalWidth,
    height = img.naturalHeight
  const crop = Math.min(width, height) * 0.14
  const size = glass.width
  ctx.clearRect(0, 0, size, size)
  ctx.drawImage(img, point.x * width - crop / 2, point.y * height - crop / 2, crop, crop, 0, 0, size, size)
  for (const [stroke, thickness] of [
    ["#1119", 5],
    ["#fff", 2],
  ] as const) {
    ctx.strokeStyle = stroke
    ctx.lineWidth = thickness
    ctx.strokeRect(size * 0.4, size * 0.4, size * 0.2, size * 0.2)
  }
  glass.dataset.side = point.x < 0.5 ? "right" : "left"
  glass.hidden = false
}

export type BalanceProps = {
  request: BalanceRequest
  close: () => void
  applied: (receipt: BalanceReceipt) => void
}

export function StudioBalance(props: BalanceProps) {
  return props.request.proof ? <StudioXmpProof {...props} /> : <BalancePanel {...props} />
}

function BalancePanel({request, close, applied}: BalanceProps) {
  const { sid, frame } = request
  const [source, load] = useState<Source>()
  const [color, checkColor] = useState(!!request.lightroom)
  const [points, mark] = useState<NeutralPoint[]>(request.points ?? [])
  const [target, aim] = useState(0)
  const [cursor, move] = useState<NeutralPoint>()
  const [report, show] = useState<Report>()
  const [choice, choose] = useState<Option>()
  const [pair, compare] = useState(false)
  const [busy, work] = useState("Opening photo…")
  const [error, warn] = useState("")
  const [stale, stop] = useState(false)
  const [saving, save] = useState(false)
  const mounted = useRef(false)
  const glass = useRef<HTMLCanvasElement>(null)
  function hideGlass() {
    if (glass.current) glass.current.hidden = true
  }
  const writing = useRef(false)
  const endpoint = sid + "/balance"
  const locked = !!busy || stale || saving
  async function read<T>(params: object) {
    for (let i = 0; ; i++) {
      try {
        return await post<T>(endpoint, { ...params, frame })
      } catch (err) {
        if (i >= 3 || !mounted.current || !/preview busy|render is busy/i.test(message(err))) throw err
        await new Promise((resolve) => setTimeout(resolve, 200 * (i + 1)))
      }
    }
  }
  async function measure(data: Source, spots: NeutralPoint[]) {
    hideGlass()
    work("Checking the light…")
    mark(spots)
    move(undefined)
    show(undefined)
    choose(undefined)
    warn("")
    try {
      const result = await read<Report>({ action: "compare", version: data.version, points: spots })
      if (!mounted.current) return
      show(result)
      choose(result.options[0])
    } catch (e) {
      if (!mounted.current) return
      warn(message(e))
      if (/changed|reopen|expired/i.test(message(e))) stop(true)
    } finally {
      if (mounted.current) work("")
    }
  }
  const start = useEffectEvent(() => {
    void read<Source>({ action: "open" })
      .then((data) => {
        if (!mounted.current) return
        if (request.version && request.version !== data.version)
          throw Error("This photo changed since the request. Ask for a new color check.")
        load(data)
        if (request.points?.length) return measure(data, request.points)
        work("")
      })
      .catch((e) => {
        if (mounted.current) {
          warn(message(e))
          stop(true)
          work("")
        }
      })
  })
  useEffect(() => {
    mounted.current = true
    const id = requestAnimationFrame(() => start())
    return () => {
      mounted.current = false
      cancelAnimationFrame(id)
    }
  }, [])
  function sample(p: NeutralPoint) {
    if (!source || locked) return
    const next = [...points]
    next[target] = p
    void measure(source, next)
  }
  function select(index: number) {
    hideGlass()
    aim(index)
    move(undefined)
    choose(undefined)
    warn("")
  }
  async function commit() {
    if (!choice || !source || locked || writing.current) return
    writing.current = true
    save(true)
    try {
      const result = await post<BalanceReceipt>(endpoint, {
        action: "apply",
        frame,
        version: source.version,
        ticket: choice.ticket,
        confirm: true,
      })
      if (mounted.current) applied(result)
    } catch (e) {
      if (!mounted.current) return
      warn(message(e) + " Check the catalog before starting another preview.")
      stop(true)
      save(false)
    }
  }
  const options = report?.options ?? []
  if (color && source)
    return <StudioColorProof source={source} endpoint={endpoint} filename={request.filename} frame={frame}
      review={request.review} close={close} applied={applied} back={() => checkColor(false)} />
  const label = choice?.name === "subtle" ? "Gentle" : "Balanced"
  const paired = pair && choice && source && !stale
  const controls =
    choice &&
    Object.entries(choice.changes)
      .map(([key, val]) => preference(key, val))
      .join(" · ")
  return (
    <Modal
      open
      xl
      title="White balance"
      focusTitle
      testId="studio-balance"
      onOpenChange={(value) => {
        if (!value && !saving) close()
      }}
      onKeyDown={(e) => e.stopPropagation()}
      footer={
        <div className="wb-footer">
          <Button variant="ghost" disabled={saving} onClick={close}>
            {stale ? "Close" : "Keep current edit"}
          </Button>
          {source?.lightroomColor && !stale && !pair && (
            <Button disabled={locked} onClick={() => {
              mark([])
              aim(0)
              show(undefined)
              choose(undefined)
              warn("")
              checkColor(true)
            }}>{source.lightroomColor === "available" ? "Compare Lightroom color" : "Review XMP color"}</Button>
          )}
          {choice && !stale && (
            <>
              <Button variant="ghost" disabled={locked} onClick={() => compare(!pair)}>
                {pair ? (
                  <>
                    <Pipette size={15} /> Back to samples
                  </>
                ) : (
                  <>
                    <Columns2 size={15} /> Side by side
                  </>
                )}
              </Button>
              <Button variant="primary" disabled={locked} onClick={commit}>
                {saving ? "Applying…" : "Apply to 1 photo"}
              </Button>
            </>
          )}
        </div>
      }
    >
      {paired && (
        <div className="wb-pair">
          {[source, choice].map((data, index) => (
            <figure key={index}>
              <img src={"data:image/jpeg;base64," + data.image} alt={index ? label : "Current edit"} />
              <figcaption className="wb-caption">
                <strong>{index ? label : "Current edit"}</strong>
                <span>{index ? controls : request.filename}</span>
              </figcaption>
            </figure>
          ))}
        </div>
      )}
      <div className="dt-layout wb-layout" hidden={!!paired}>
        <section>
          <div className="dt-mat">
            {source && (
              <button
                type="button"
                className="dt-photo wb-photo"
                disabled={locked}
                aria-label="Sample a neutral spot"
                aria-describedby="wb-guide wb-keys"
                onPointerMove={(e) => {
                  if (locked || choice || e.pointerType === "touch") return
                  if (cursor) move(undefined)
                  magnify(glass.current, e.currentTarget, position(e.currentTarget, e.clientX, e.clientY))
                }}
                onPointerLeave={hideGlass}
                onBlur={hideGlass}
                onClick={(e) => {
                  if (!e.detail) return sample(cursor ?? points[target] ?? center)
                  sample(position(e.currentTarget, e.clientX, e.clientY))
                }}
                onKeyDown={(e) => {
                  if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) return
                  e.preventDefault()
                  const next = moveNeutral(cursor ?? points[target] ?? center, e.key, e.shiftKey)
                  move(next)
                  if (!choice) magnify(glass.current, e.currentTarget, next)
                }}
              >
                <img
                  src={"data:image/jpeg;base64," + (choice ?? source).image}
                  alt={request.filename}
                  draggable={false}
                />
                {points.map((p, i) => (
                  <span
                    key={i}
                    className="wb-pin"
                    data-current={target === i}
                    style={{ left: p.x * 100 + "%", top: p.y * 100 + "%" }}
                  >
                    {i + 1}
                  </span>
                ))}
                {cursor && (
                  <span
                    className="wb-cursor"
                    style={{ left: cursor.x * 100 + "%", top: cursor.y * 100 + "%" }}
                  />
                )}
              </button>
            )}
            {!locked && !choice && (
              <canvas hidden ref={glass} className="wb-glass" aria-hidden="true" width={260} height={260} />
            )}
          </div>
          <div className="wb-caption">
            <span>{request.filename}</span>
            <span>{choice ? label : "Current edit"}</span>
          </div>
        </section>
        <section className="wb-controls">
          <h3>{target === 1 && !points[1] ? "Check the other light" : "Find a neutral color"}</h3>
          <p id="wb-guide">
            Click something you know is white or gray, like a shirt or a card. Avoid glare and deep shadows.
          </p>
          <span id="wb-keys" className="sr-only">
            Use the arrow keys to move, Shift for larger steps, and Enter to sample.
          </span>
          {points.map((_, i) => {
            const a = report?.samples[i],
              b = choice?.samples[i]
            return (
              <div className="wb-sample" key={i} data-active={target === i}>
                <button type="button" disabled={locked} onClick={() => select(i)} aria-pressed={target === i}>
                  <span>{i + 1}</span>
                  {a ? (
                    <>
                      <span
                        className="wb-dot"
                        style={{ backgroundColor: "rgb(" + rgb(a) + ")" }}
                        title={"RGB " + rgb(a)}
                      />
                      {castLabel(a)}
                      {b && (
                        <>
                          <ArrowRight size={12} />
                          <span
                            className="wb-dot"
                            style={{ backgroundColor: "rgb(" + rgb(b) + ")" }}
                            title={"RGB " + rgb(b)}
                          />
                          {adjustedLabel(a, b)}
                        </>
                      )}
                    </>
                  ) : (
                    <>Spot {i + 1}</>
                  )}
                </button>
                {points.length === 2 && (
                  <button
                    disabled={locked}
                    aria-label={"Remove spot " + (i + 1)}
                    onClick={() => {
                      aim(0)
                      void measure(source!, [points[1 - i]])
                    }}
                  >
                    <X size={14} />
                  </button>
                )}
              </div>
            )
          })}
          {points.length === 1 && report && (
            <Button size="sm" disabled={locked} variant="ghost" onClick={() => select(target ? 0 : 1)}>
              {target ? (
                "Cancel second spot"
              ) : (
                <>
                  <Plus size={13} />
                  Check a second spot
                </>
              )}
            </Button>
          )}
          {!!options.length && (
            <div role="group" aria-label="Compare white balance" className="dt-tabs">
              <button disabled={locked} aria-pressed={!choice} onClick={() => choose(undefined)}>
                Before
              </button>
              {[...options].reverse().map((o) => (
                <button
                  key={o.ticket}
                  disabled={locked}
                  aria-pressed={o === choice}
                  onClick={() => {
                    aim(points[target] ? target : 0)
                    choose(o)
                  }}
                >
                  {o.name === "subtle" ? "Gentle" : "Balanced"}
                </button>
              ))}
            </div>
          )}
          {choice && <strong className="wb-values">{controls}</strong>}
          <div role="status" className="wb-status">
            {busy ? (
              <>
                <LoaderCircle className="animate-spin" size={14} />
                {busy}
              </>
            ) : (
              report && messages[report.status]
            )}
          </div>
          {error && <p role="alert">{error}</p>}
          {report && (
            <details>
              <summary>RGB readings</summary>
              {choice && (
                <div>
                  {Object.entries(choice.changes)
                    .map(([key, val]) => preference(key, val, true))
                    .join(" · ")}
                </div>
              )}
              {report.samples.map((a, i) => (
                <div key={i}>
                  {i + 1} · {rgb(a)}
                  {choice ? " → " + rgb(choice.samples[i]) : ""}
                </div>
              ))}
              <p>
                Median values from rendered pixels, measured before resizing. The samples guide a whole-photo
                edit.
              </p>
            </details>
          )}
        </section>
      </div>
    </Modal>
  )
}
