import { useEffect, useRef, useState } from "react"

type Bins = { r: number[]; g: number[]; b: number[]; l: number[] }

const BINS = 64
const SAMPLE_LONG = 192

function empty(): Bins {
  return { r: Array(BINS).fill(0), g: Array(BINS).fill(0), b: Array(BINS).fill(0), l: Array(BINS).fill(0) }
}

function sampleBins(image: HTMLImageElement): Bins | null {
  const srcW = image.naturalWidth
  const srcH = image.naturalHeight
  if (srcW <= 0 || srcH <= 0) return null
  const scale = Math.min(1, SAMPLE_LONG / Math.max(srcW, srcH))
  const width = Math.max(1, Math.round(srcW * scale))
  const height = Math.max(1, Math.round(srcH * scale))
  const canvas = document.createElement("canvas")
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext("2d", { willReadFrequently: true })
  if (!context) return null
  context.drawImage(image, 0, 0, width, height)
  const pixels = context.getImageData(0, 0, width, height).data
  const next = empty()
  for (let index = 0; index < pixels.length; index += 4) {
    const red = pixels[index] ?? 0
    const green = pixels[index + 1] ?? 0
    const blue = pixels[index + 2] ?? 0
    const luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    next.r[Math.min(BINS - 1, (red * BINS) >> 8)] += 1
    next.g[Math.min(BINS - 1, (green * BINS) >> 8)] += 1
    next.b[Math.min(BINS - 1, (blue * BINS) >> 8)] += 1
    next.l[Math.min(BINS - 1, (luma * BINS) / 256)] += 1
  }
  return next
}

function drawHistogram(canvas: HTMLCanvasElement, bins: Bins) {
  const cssW = canvas.clientWidth || 280
  const cssH = canvas.clientHeight || 72
  const dpr = Math.max(1, window.devicePixelRatio || 1)
  canvas.width = Math.round(cssW * dpr)
  canvas.height = Math.round(cssH * dpr)
  const context = canvas.getContext("2d")
  if (!context) return
  context.setTransform(dpr, 0, 0, dpr, 0, 0)
  context.clearRect(0, 0, cssW, cssH)
  const peak = Math.max(1, ...bins.r, ...bins.g, ...bins.b, ...bins.l)
  const channels: { key: keyof Bins; color: string; width: number; alpha: number }[] = [
    { key: "r", color: "#e06a5f", width: 1, alpha: 0.8 },
    { key: "g", color: "#5fb98a", width: 1, alpha: 0.8 },
    { key: "b", color: "#8eb4e8", width: 1, alpha: 0.8 },
    { key: "l", color: "#f2f0ec", width: 1.4, alpha: 0.95 },
  ]
  for (const channel of channels) {
    context.beginPath()
    bins[channel.key].forEach((count, index) => {
      const x = (index / (BINS - 1)) * cssW
      const y = cssH - (count / peak) * (cssH - 2) - 1
      if (index === 0) context.moveTo(x, y)
      else context.lineTo(x, y)
    })
    context.strokeStyle = channel.color
    context.globalAlpha = channel.alpha
    context.lineWidth = channel.width
    context.stroke()
  }
  context.globalAlpha = 1
}

/** RGB and luminance from the preview that is currently on screen. */
export function Histogram({ src }: { src: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [bins, setBins] = useState<Bins | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let live = true
    const image = new Image()
    image.onload = () => {
      const next = sampleBins(image)
      if (!live) return
      if (!next) {
        setFailed(true)
        return
      }
      setBins(next)
      setFailed(false)
    }
    image.onerror = () => {
      if (live) setFailed(true)
    }
    image.src = src
    return () => {
      live = false
    }
  }, [src])

  useEffect(() => {
    const node = canvas.current
    if (!node || !bins) return
    const paint = () => drawHistogram(node, bins)
    paint()
    const observer = new ResizeObserver(paint)
    observer.observe(node)
    return () => observer.disconnect()
  }, [bins])

  return (
    <div data-testid="histogram" className="mb-3 rounded border border-[var(--line)] bg-black p-2">
      <p className="mb-1 text-[10px] uppercase tracking-[0.14em] text-[var(--faint)]">RGB and luminance</p>
      {failed && <p className="text-[12px] text-[var(--muted)]">Histogram waits for a preview.</p>}
      {!failed && <canvas ref={canvas} className="h-[72px] w-full" role="img" aria-label="RGB and luminance histogram" />}
    </div>
  )
}
