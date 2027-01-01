import { useLayoutEffect, useRef, type KeyboardEvent } from "react"
import { ZoomIn, ZoomOut } from "lucide-react"
import { containBox } from "../cull/geometry.ts"

export type DetailPoint = { x: number; y: number }

const zoom = 3
const bound = (value: number) => Math.max(0, Math.min(1, value))
const center = { x: 0.5, y: 0.5 }
const fit = (img: HTMLImageElement) =>
  containBox(img.clientWidth, img.clientHeight, img.naturalWidth, img.naturalHeight)

// Keep the same point on the photograph in every preview. Ignore the matte
// around a portrait and recompute when the sheet, captions or view change.
function position(img: HTMLImageElement, point?: DetailPoint) {
  if (!point) {
    img.style.removeProperty("transform")
    return
  }
  const { width, height } = fit(img)
  const offset = (size: number, viewport: number, target: number) => {
    const limit = Math.max(0, (zoom * size - viewport) / 2)
    return Math.max(-limit, Math.min(limit, (0.5 - target) * zoom * size))
  }
  const x = offset(width, img.clientWidth, point.x)
  const y = offset(height, img.clientHeight, point.y)
  img.style.transform = "translate(" + x + "px," + y + "px) scale(" + zoom + ")"
}

export function ProofImage({ src, alt, point, inspect, overlay }: {
  src: string
  alt: string
  overlay?: string
  point?: DetailPoint
  inspect: (next?: DetailPoint) => void
}) {
  const image = useRef<HTMLImageElement>(null)
  const layer = useRef<HTMLSpanElement>(null)
  const drag = useRef<{ id: number; x: number; y: number; moved: boolean; start: DetailPoint } | null>(null)
  useLayoutEffect(() => {
    const img = image.current!
    const sync = () => {
      position(img, point)
      if (layer.current) layer.current.style.transform = img.style.transform
    }
    sync()
    if (!point) return
    const observer = new ResizeObserver(sync)
    observer.observe(img)
    return () => observer.disconnect()
  }, [point, overlay])

  function move(event: KeyboardEvent) {
    if (!point || event.metaKey || event.ctrlKey || event.altKey) return
    const step = event.shiftKey ? 0.15 : 0.05
    const dx = event.key === "ArrowLeft" ? -step : event.key === "ArrowRight" ? step : 0
    const dy = event.key === "ArrowUp" ? -step : event.key === "ArrowDown" ? step : 0
    if (!dx && !dy) return
    event.preventDefault()
    event.stopPropagation()
    inspect({ x: bound(point.x + dx), y: bound(point.y + dy) })
  }

  const hint = point ? "Drag or use the arrow keys to pan. Click to fit." : "Click a detail to zoom all previews."
  return (
    <button
      type="button" className="wb-inspect" title={hint}
      aria-label={(point ? "Fit all previews" : "Zoom all previews") + " · " + alt}
      aria-description={hint}
      onKeyDown={move}
      onPointerDown={e => {
        if (e.button !== 0 || !e.isPrimary) return
        drag.current = null
        if (!point) return
        e.currentTarget.setPointerCapture(e.pointerId)
        drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, start: point, moved: false }
      }}
      onPointerMove={e => {
        const d = drag.current
        if (!d || d.id !== e.pointerId || !e.currentTarget.hasPointerCapture(d.id)) return
        const dx = e.clientX - d.x, dy = e.clientY - d.y
        if (!d.moved && Math.hypot(dx, dy) < 3) return
        const { width, height } = fit(image.current!)
        if (!width || !height) return
        d.moved = true
        inspect({ x: bound(d.start.x - dx / (width * zoom)), y: bound(d.start.y - dy / (height * zoom)) })
      }}
      onPointerCancel={() => { drag.current = null }}
      onClick={e => {
        if (e.detail && drag.current?.moved) return
        if (point) return inspect()
        if (!e.detail) return inspect(center)
        const { left, top, width, height } = fit(image.current!)
        if (!width || !height) return
        const rect = e.currentTarget.getBoundingClientRect()
        const x = (e.clientX - rect.left - left) / width
        const y = (e.clientY - rect.top - top) / height
        // The loupe icon can sit in the matte on a portrait.
        inspect(x >= 0 && y >= 0 && x <= 1 && y <= 1 ? { x, y } : center)
      }}
      data-zoom={point ? zoom : undefined}
    >
      <img ref={image} alt={alt} src={src} draggable={false} onLoad={e => {
        position(e.currentTarget, point)
        if (layer.current) layer.current.style.transform = e.currentTarget.style.transform
      }} />
      {overlay && <span aria-hidden="true" ref={layer} className="wb-edge-map"
        style={{ backgroundImage: "url(data:image/png;base64," + overlay + ")" }} />}
      {point ? <ZoomOut size={28} /> : <ZoomIn size={28} />}
    </button>
  )
}
