import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import { Button } from "../components/ui/button.tsx"
import { api } from "../lib/api.ts"

type Point = [number, number]
type Curves = Record<string, Point[]>

const CHANNELS = [
  { id: "ToneCurvePV2012", label: "Luma" },
  { id: "ToneCurvePV2012Red", label: "R" },
  { id: "ToneCurvePV2012Green", label: "G" },
  { id: "ToneCurvePV2012Blue", label: "B" },
] as const

const PRESETS = [
  { id: "linear", label: "Linear" },
  { id: "medium-contrast", label: "Medium Contrast" },
  { id: "strong-contrast", label: "Strong Contrast" },
  { id: "matte-film", label: "Matte Film" },
] as const

function cloneCurves(curves: Curves): Curves {
  const next: Curves = {}
  for (const [key, points] of Object.entries(curves)) next[key] = points.map((point) => [point[0], point[1]])
  return next
}

export function ToneCurveEditor({
  frameId,
  onChanged,
}: {
  frameId: string
  onChanged: () => void
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [curves, setCurves] = useState<Curves | null>(null)
  const [channel, setChannel] = useState<(typeof CHANNELS)[number]["id"]>("ToneCurvePV2012")
  const drag = useRef<number | null>(null)

  const load = useCallback((signal?: AbortSignal) => {
    return api<{ curves: Curves }>(`/frames/${frameId}/tone-curve`, {signal}).then(payload => {
      if (!signal?.aborted) setCurves(payload.curves)
    })
  }, [frameId])

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal).catch(() => !controller.signal.aborted && setCurves(null))
    return () => controller.abort()
  }, [load])

  const points = useMemo(() => curves?.[channel] || [
    [0, 0],
    [255, 255],
  ], [curves, channel])

  const path = points

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext("2d")
    if (!ctx) return
    const size = canvas.width
    ctx.fillStyle = "#0b0b0c"
    ctx.fillRect(0, 0, size, size)
    ctx.strokeStyle = "#26262b"
    ctx.lineWidth = 1
    for (let i = 1; i < 4; i += 1) {
      const p = (size * i) / 4
      ctx.beginPath()
      ctx.moveTo(p, 0)
      ctx.lineTo(p, size)
      ctx.moveTo(0, p)
      ctx.lineTo(size, p)
      ctx.stroke()
    }
    ctx.strokeStyle = channel === "ToneCurvePV2012Red" ? "#e06a5f" : channel === "ToneCurvePV2012Green" ? "#5fb98a" : channel === "ToneCurvePV2012Blue" ? "#8eb4e8" : "#3fb2a8"
    ctx.lineWidth = 2
    ctx.beginPath()
    path.forEach((point, index) => {
      const x = (point[0] / 255) * size
      const y = size - (point[1] / 255) * size
      if (index === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    })
    ctx.stroke()
    ctx.fillStyle = "#f2f0ec"
    for (const point of path) {
      const x = (point[0] / 255) * size
      const y = size - (point[1] / 255) * size
      ctx.beginPath()
      ctx.arc(x, y, 4, 0, Math.PI * 2)
      ctx.fill()
    }
  }, [path, channel])

  async function commit(next: Curves) {
    setCurves(next)
    await api(`/frames/${frameId}/tone-curve`, { method: "PUT", body: JSON.stringify({ curves: next }) })
    onChanged()
  }

  function canvasPoint(event: React.PointerEvent<HTMLCanvasElement> | React.MouseEvent<HTMLCanvasElement>) {
    const canvas = canvasRef.current
    if (!canvas) return { x: 0, y: 0 }
    const rect = canvas.getBoundingClientRect()
    const x = Math.round(((event.clientX - rect.left) / rect.width) * 255)
    const y = Math.round((1 - (event.clientY - rect.top) / rect.height) * 255)
    return { x: Math.max(0, Math.min(255, x)), y: Math.max(0, Math.min(255, y)) }
  }

  function nearest(x: number, y: number) {
    let best = 0
    let dist = Infinity
    points.forEach((point, index) => {
      const d = (point[0] - x) ** 2 + (point[1] - y) ** 2
      if (d < dist) {
        dist = d
        best = index
      }
    })
    return { index: best, dist }
  }

  return (
    <section className="mb-4 rounded-md border border-[var(--line)] bg-[#141416] p-3" data-testid="tone-curve-editor" id="tone-curve-editor">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-[12px] font-medium text-[var(--ink)]">Tone Curve</h3>
        <button
          type="button"
          className="text-[11px] text-[var(--muted)]"
          data-testid="curve-reset"
          onClick={() => {
            void api(`/frames/${frameId}/tone-curve`, { method: "PUT", body: JSON.stringify({ reset: true }) }).then(() => {
              void load()
              onChanged()
            })
          }}
        >
          Reset Curve
        </button>
      </div>
      <div className="mb-2 flex flex-wrap gap-1">
        {CHANNELS.map((item) => (
          <button
            key={item.id}
            type="button"
            data-testid={`curve-channel-${item.label.toLowerCase()}`}
            className={`rounded px-2 py-0.5 text-[11px] ${channel === item.id ? "bg-[#12302f] text-[var(--accent-tint)]" : "bg-white/10 text-[var(--muted)]"}`}
            onClick={() => setChannel(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>
      <canvas
        ref={canvasRef}
        width={240}
        height={240}
        data-testid="curve-canvas"
        className="mx-auto block h-[180px] w-full max-w-[240px] rounded border border-[var(--line)]"
        onPointerDown={(event) => {
          if (!curves) return
          const { x, y } = canvasPoint(event)
          const hit = nearest(x, y)
          const next = cloneCurves(curves)
          if (hit.dist < 180) {
            drag.current = hit.index
          } else {
            next[channel] = [...(next[channel] || []), [x, y]].sort((a, b) => a[0] - b[0]) as Point[]
            drag.current = next[channel].findIndex((point) => point[0] === x && point[1] === y)
            setCurves(next)
          }
          event.currentTarget.setPointerCapture(event.pointerId)
        }}
        onPointerMove={(event) => {
          if (drag.current == null || !curves) return
          const { x, y } = canvasPoint(event)
          const next = cloneCurves(curves)
          const list = [...(next[channel] || [])]
          const index = drag.current
          if (!list[index]) return
          const lockedX = index === 0 || index === list.length - 1 ? list[index][0] : x
          list[index] = [lockedX, y]
          next[channel] = list.sort((a, b) => a[0] - b[0]) as Point[]
          setCurves(next)
        }}
        onPointerUp={() => {
          drag.current = null
          if (curves) void commit(curves)
        }}
        onDoubleClick={(event) => {
          if (!curves) return
          const { x, y } = canvasPoint(event)
          const hit = nearest(x, y)
          if (hit.index === 0 || hit.index === points.length - 1) return
          const next = cloneCurves(curves)
          next[channel] = (next[channel] || []).filter((_, index) => index !== hit.index)
          void commit(next)
        }}
      />
      <div className="mt-2 flex flex-wrap gap-1">
        {PRESETS.map((preset) => (
          <Button
            key={preset.id}
            size="sm"
            data-testid={`curve-preset-${preset.id}`}
            onClick={() => {
              const mapped = channel === "ToneCurvePV2012" ? "luma" : channel === "ToneCurvePV2012Red" ? "red" : channel === "ToneCurvePV2012Green" ? "green" : "blue"
              void api(`/frames/${frameId}/tone-curve`, {
                method: "PUT",
                body: JSON.stringify({ preset: preset.id, channel: mapped }),
              }).then(() => {
                void load()
                onChanged()
              })
            }}
          >
            {preset.label}
          </Button>
        ))}
      </div>
    </section>
  )
}
