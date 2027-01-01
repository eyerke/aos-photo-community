import { useEffect, useRef, useState, type PointerEvent } from "react"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { api } from "../lib/api.ts"

type Point = [number, number]
type Mode = "erase" | "restore" | "hide"
type Stroke = { spot?: number; mode: Mode; points: Point[]; radius: number }
type Preview = {
  spots?: { x: number; y: number; radius: number }[]
  reviewed: string
  preview: string
  revision: string
  width: number
  height: number
  vision: boolean
}
type Saved = { filename: string; folder: string }

const looks = ["none", "matte", "noir", "amber", "slate", "punch"]
const titles: Record<string, string> = {
  psd: "Layered Photoshop copy",
  dust: "Review dust spots",
  denoise: "Reduce noise",
  soften: "Touch up skin",
  filter: "Filters",
  blemish: "Brush over a blemish",
  erase: "Paint over what you want to remove",
  cutout: "Remove background",
}
export function FinishCopy({
  id,
  close,
  start,
  prompt = "",
  draft,
}: {
  id: string
  close: () => void
  start?: string
  prompt?: string
  draft?: { noise: number; skin: number; filter: string; amount: number; format: string }
}) {
  const [noise, setNoise] = useState(
    draft?.noise ?? (start === "denoise" || /denoise|noise reduction/i.test(prompt) ? 55 : 0),
  )
  const [skin, setSkin] = useState(
    draft?.skin ?? (start === "soften" || /(soften|smooth|retouch).*skin/i.test(prompt) ? 35 : 0),
  )
  const [layered, setLayered] = useState(start === "psd" || /psd|photoshop/i.test(prompt))
  const [look, setLook] = useState(
    draft?.filter ||
      looks.slice(1).find((n) => prompt.toLowerCase().includes(n)) ||
      (start === "filter" ? "matte" : "none"),
  )
  const [amount, setAmount] = useState(draft?.amount ?? 75)
  const [dust, showDust] = useState(start === "dust")
  const [details, showDetails] = useState(
    ["soften", "filter", "dust", "denoise", "psd", "blemish"].includes(start || ""),
  )
  const format = layered ? "PSD" : "PNG"
  const title = titles[start || ""] || "Finish a copy"

  const [base, setBase] = useState<Preview>()
  const [proof, setProof] = useState<Preview>()
  const [saved, setSaved] = useState<Saved>()
  const [busy, setBusy] = useState("Preparing photo…")
  const [error, setError] = useState("")
  const [cutout, setCutout] = useState(false)
  const [double, setDouble] = useState(false)
  const [mode, setMode] = useState<Mode | null>(start === "erase" || start === "blemish" ? "erase" : null)
  const [zoom, setZoom] = useState(1)
  const [cursor, setCursor] = useState<Point>()
  const [lastProof, setLastProof] = useState<Preview>()
  const [size, setSize] = useState(start === "blemish" ? 0.5 : 3)
  const [strokes, setStrokes] = useState<Stroke[]>([])
  const [drawing, setDrawing] = useState<Stroke>()
  const drag = useRef<number | null>(null)
  const [before, setBefore] = useState(false)
  const path = `/frames/${id}/finish`
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => {
      void api<Preview>(path, {
        method: "POST",
        body: JSON.stringify({ scan_dust: true }),
        signal: controller.signal,
      })
        .then(async (data) => {
          setBase(data)
          if (data.width * data.height > 50000000 || start === "enlarge" || start === "cutout")
            setLayered(false)
          if (start === "enlarge" && data.width * data.height <= 26000000) setDouble(true)
          if (start !== "cutout" || !data.vision || controller.signal.aborted) return
          setCutout(true)
          setBusy("Removing the background…")
          setProof(
            await api<Preview>(path, {
              method: "POST",
              body: JSON.stringify({ cutout: true, revision: data.revision }),
              signal: controller.signal,
            }),
          )
        })
        .catch((err) => setError(err.message))
        .finally(() => setBusy(""))
    }, 0)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [path, start])

  function resetProof() {
    if (proof) setLastProof(proof)
    setProof(undefined)
    setBefore(false)
    setError("")
  }
  async function render(save: boolean) {
    if (!base || busy || drawing || (save && !proof)) return
    setBusy(save ? "Saving " + format + "…" : "Rendering preview…")
    setError("")
    try {
      const active = strokes.filter((s) => s.mode === "erase" || cutout)
      const request = {
        method: "POST",
        body: JSON.stringify({
          cutout,
          double,
          noise,
          skin,
          layered,
          look,
          amount,
          strokes: active.map((s) => ({ mode: s.mode, radius: s.radius, points: s.points })),
          save,
          revision: base.revision,
          reviewed: proof?.reviewed,
        }),
      }
      if (save) setSaved(await api<Saved>(path, request))
      else {
        setProof(await api<Preview>(path, request))
        setBefore(false)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t render this copy.")
    } finally {
      setBusy("")
    }
  }
  function point(e: PointerEvent<SVGSVGElement>): Point {
    const box = e.currentTarget.getBoundingClientRect()
    const clamp = (x: number) => Math.max(0, Math.min(x, 1))
    return [clamp((e.clientX - box.left) / box.width), clamp((e.clientY - box.top) / box.height)]
  }
  const changed =
    !!noise ||
    !!skin ||
    layered ||
    look !== "none" ||
    strokes.some((s) => s.mode === "erase") ||
    cutout ||
    double
  const scale = double ? 2 : 1
  const canPaint = !!mode && !busy && !saved && !before
  const underlay = before ? base : (proof ?? (cutout && mode === "hide" ? lastProof : undefined) ?? base)
  const colors = { erase: "#ff855d", restore: "#64e6c3", hide: "#ff6289" }
  return (
    <Modal
      open
      xl
      focusTitle
      title={title}
      onOpenChange={(open) => {
        if (!open && !busy.startsWith("Saving")) close()
      }}
      footer={
        <div className="flex flex-wrap items-center justify-end gap-3">
          <span className="mr-auto text-xs text-[var(--muted)]" role="status">
            {busy ||
              (saved
                ? saved.filename
                : base && `${base.width * scale} × ${base.height * scale} · sRGB ${format}`)}
          </span>
          {proof && (
            <Button size="sm" disabled={!!busy} aria-pressed={before} onClick={() => setBefore(!before)}>
              {before ? "Show result" : "Compare original"}
            </Button>
          )}
          <Button disabled={busy.startsWith("Saving")} onClick={close}>
            {saved ? "Done" : "Cancel"}
          </Button>
          {saved ? (
            <Button
              variant="primary"
              onClick={() => void api("/finish/reveal", { method: "POST" }).catch((e) => setError(e.message))}
            >
              Show in Finder
            </Button>
          ) : (
            <Button
              variant="primary"
              disabled={!base || !!busy || !changed || !!drawing || before}
              onClick={() => void render(!!proof)}
            >
              {proof ? "Save " + format : "Preview changes"}
            </Button>
          )}
        </div>
      }
    >
      {base && (
        <div className="finish-copy">
          <div className="finish-stage">
            <div className="finish-scroll">
              <div style={{ width: zoom * 100 + "%", display: "grid", placeItems: "center" }}>
                <div
                  style={{
                    width: `min(100%, ${(base.width / base.height) * 47 * zoom}vh)`,
                    aspectRatio: `${base.width}/${base.height}`,
                  }}
                >
                  <img
                    draggable={false}
                    alt={proof && !before ? "Finished preview" : "Current edit"}
                    src={"data:image/png;base64," + underlay?.preview}
                  />
                  <svg
                    data-testid="erase-canvas"
                    viewBox={`0 0 ${base.width} ${base.height}`}
                    style={{ pointerEvents: canPaint ? "auto" : "none" }}
                    onPointerDown={(e) => {
                      if (!canPaint || !mode || e.button !== 0 || drag.current !== null) return
                      if (strokes.length >= 64) return setError("Preview up to 64 strokes at a time.")
                      e.currentTarget.setPointerCapture(e.pointerId)
                      drag.current = e.pointerId
                      resetProof()
                      setDrawing({ mode, points: [point(e)], radius: size / 200 })
                    }}
                    onPointerLeave={() => setCursor(undefined)}
                    onPointerCancel={() => {
                      drag.current = null
                      setDrawing(undefined)
                    }}
                    onPointerMove={(e) => {
                      setCursor(point(e))
                      if (drag.current !== e.pointerId || !drawing) return
                      const next = point(e)
                      if (drawing.points.length < 2048)
                        setDrawing({ ...drawing, points: [...drawing.points, next] })
                    }}
                    onPointerUp={(e) => {
                      if (drag.current !== e.pointerId || !drawing) return
                      setStrokes([...strokes, drawing])
                      setDrawing(undefined)
                      drag.current = null
                    }}
                    onLostPointerCapture={(e) => {
                      if (drag.current === e.pointerId) {
                        drag.current = null
                        setDrawing(undefined)
                      }
                    }}
                  >
                    {!proof && !before && (
                      <g
                        opacity=".58"
                        stroke="#ff745c"
                        fill="none"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        {(drawing ? [...strokes, drawing] : strokes).map((stroke, i) => (
                          <polyline
                            key={i}
                            display={!cutout && stroke.mode !== "erase" ? "none" : undefined}
                            stroke={colors[stroke.mode]}
                            strokeWidth={stroke.radius * 2 * Math.min(base.width, base.height)}
                            points={[stroke.points[0], ...stroke.points]
                              .map(([x, y]) => x * base.width + "," + y * base.height)
                              .join(" ")}
                          />
                        ))}
                      </g>
                    )}
                    {canPaint && cursor && (
                      <circle
                        cx={cursor[0] * base.width}
                        cy={cursor[1] * base.height}
                        r={(size / 200) * Math.min(base.width, base.height)}
                        stroke="white"
                        fill="#2223"
                        vectorEffect="non-scaling-stroke"
                      />
                    )}
                  </svg>
                  {dust &&
                    !proof &&
                    !before &&
                    !busy &&
                    !saved &&
                    !drawing &&
                    base.spots?.map((spot, i) => {
                      const selected = strokes.some((s) => s.spot === i)
                      return (
                        <button
                          key={i}
                          className="sy-dust"
                          aria-label={"Dust spot " + (i + 1)}
                          aria-pressed={selected}
                          style={{ left: spot.x * 100 + "%", top: spot.y * 100 + "%" }}
                          onClick={() => {
                            if (!selected && strokes.length >= 64)
                              return setError("Review up to 64 marks at once.")
                            setStrokes(
                              selected
                                ? strokes.filter((s) => s.spot !== i)
                                : [
                                    ...strokes,
                                    {
                                      mode: "erase",
                                      points: [[spot.x, spot.y]],
                                      radius: spot.radius,
                                      spot: i,
                                    },
                                  ],
                            )
                            resetProof()
                          }}
                        >
                          {selected ? "✓" : i + 1}
                        </button>
                      )
                    })}
                </div>
              </div>
            </div>
            <div className="finish-zoom" role="group" aria-label="Preview zoom">
              {[1, 2, 4].map((n) => (
                <button key={n} aria-pressed={zoom === n} onClick={() => setZoom(n)}>
                  {n === 1 ? "Fit" : n + "×"}
                </button>
              ))}
            </div>
          </div>
          {saved ? (
            <div className="break-words">
              <strong>Copy saved</strong>
              <p>{saved.folder}</p>
            </div>
          ) : (
            <fieldset disabled={!!busy || !!drawing}>
              <div className="sy-finish">
                <button aria-expanded={details} onClick={() => showDetails(!details)}>
                  Light, skin &amp; detail <span>{details ? "−" : "+"}</span>
                </button>
                {details && (
                  <>
                    <label>
                      Filter{" "}
                      <select
                        value={look}
                        onChange={(e) => {
                          setLook(e.target.value)
                          resetProof()
                        }}
                      >
                        {looks.map((n) => (
                          <option value={n} key={n}>
                            {n[0].toUpperCase() + n.slice(1)}
                          </option>
                        ))}
                      </select>
                    </label>
                    {look !== "none" && (
                      <label>
                        Amount{" "}
                        <input
                          type="range"
                          min={1}
                          max={100}
                          value={amount}
                          onChange={(e) => {
                            setAmount(+e.target.value)
                            resetProof()
                          }}
                        />
                        <output>{amount}</output>
                      </label>
                    )}
                    <label>
                      Noise{" "}
                      <input
                        type="range"
                        aria-label="Noise reduction"
                        min={0}
                        max={100}
                        value={noise}
                        onChange={(e) => {
                          setNoise(+e.target.value)
                          resetProof()
                        }}
                      />
                      <output>{noise}</output>
                    </label>
                    <label>
                      Skin{" "}
                      <input
                        type="range"
                        aria-label="Skin softening"
                        min={0}
                        max={100}
                        value={skin}
                        onChange={(e) => {
                          setSkin(+e.target.value)
                          resetProof()
                        }}
                      />
                      <output>{skin}</output>
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        checked={dust}
                        onChange={(e) => {
                          showDust(e.target.checked)
                          resetProof()
                        }}
                      />
                      Dust spots ({base.spots?.length || 0})
                    </label>
                    {dust && (
                      <p>
                        {base.spots?.length
                          ? "Select numbered spots to remove. Check skin and fabric carefully."
                          : "No obvious spots. Use the eraser for individual marks."}
                      </p>
                    )}
                  </>
                )}
                <label>
                  <input
                    type="checkbox"
                    disabled={cutout || double || base.width * base.height > 50000000}
                    checked={layered}
                    onChange={(e) => {
                      setLayered(e.target.checked)
                      resetProof()
                    }}
                  />
                  Layered Photoshop file
                </label>
              </div>
              <label>
                <input
                  type="checkbox"
                  checked={cutout}
                  disabled={!base.vision || layered}
                  onChange={(e) => {
                    setCutout(e.target.checked)
                    if (mode !== "erase") setMode(null)
                    resetProof()
                    setLastProof(undefined)
                  }}
                />{" "}
                Remove background
              </label>
              <p>{base.vision ? "Keep your subject on a clear background." : "Needs Apple Vision on Mac."}</p>
              <div className="finish-brush" role="group" aria-label="Brush tools">
                {(["erase", "hide", "restore"] as const).map((key) => (
                  <button
                    key={key}
                    disabled={key !== "erase" && !cutout}
                    aria-pressed={mode === key}
                    onClick={() => {
                      setMode(mode === key ? null : key)
                      setBefore(false)
                      setCursor(undefined)
                    }}
                  >
                    {{ erase: "Eraser brush", hide: "Hide", restore: "Restore" }[key]}
                  </button>
                ))}
              </div>
              <p>
                {mode === "hide"
                  ? "Paint away leftover background."
                  : mode === "restore"
                    ? "Paint back edges from the photo."
                    : "Fill small distractions from nearby pixels."}
              </p>
              {mode && (
                <label>
                  Brush size{" "}
                  <input
                    type="range"
                    min={0.5}
                    step={0.5}
                    max={18}
                    value={size}
                    onChange={(e) => setSize(+e.target.value)}
                  />
                </label>
              )}
              {strokes.length > 0 && (
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    onClick={() => {
                      setStrokes(strokes.slice(0, -1))
                      resetProof()
                      setLastProof(undefined)
                    }}
                  >
                    Undo stroke
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => {
                      setStrokes([])
                      resetProof()
                      setLastProof(undefined)
                    }}
                  >
                    Clear
                  </Button>
                </div>
              )}
              <label>
                <input
                  type="checkbox"
                  checked={double}
                  disabled={layered || base.width * base.height > 26000000}
                  onChange={(e) => {
                    setDouble(e.target.checked)
                    resetProof()
                  }}
                />{" "}
                Enlarge 2×
              </label>
              <p>
                {base.width * base.height > 26000000
                  ? "Crop to 26 MP or less to enlarge."
                  : "Double the width and height."}
              </p>
            </fieldset>
          )}
        </div>
      )}
      {error && (
        <p className="mt-3 text-[var(--warn)]" role="alert">
          {error}
        </p>
      )}
    </Modal>
  )
}
