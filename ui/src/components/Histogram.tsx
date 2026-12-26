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
  let samples = 0
  for (let index = 0; index < pixels.length; index += 4) {
    if (!pixels[index + 3]) continue
    samples++
    const red = pixels[index] ?? 0
    const green = pixels[index + 1] ?? 0
    const blue = pixels[index + 2] ?? 0
    // Integer weights keep exact gray values on their bin boundaries.
    const luma = (2126 * red + 7152 * green + 722 * blue) / 10000
    next.r[Math.min(BINS - 1, (red * BINS) >> 8)] += 1
    next.g[Math.min(BINS - 1, (green * BINS) >> 8)] += 1
    next.b[Math.min(BINS - 1, (blue * BINS) >> 8)] += 1
    next.l[Math.floor(luma * BINS / 256)] += 1
  }
  return samples ? next : null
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

function summary(bins: Bins | null) {
  if (!bins) return "Loading histogram"
  const count = (from: number, to: number) => bins.l.slice(from, to).reduce((a, b) => a + b, 0)
  const total = count(0, BINS)
  const percent = (n: number) => Math.round(100 * n / total)
  return "RGB and luminance histogram. Sampled brightness from 0 to 255. " +
    `Below 64, ${percent(count(0, 16))}%. From 64 to 191, ${percent(count(16, 48))}%. ` +
    `Above 191, ${percent(count(48, BINS))}%.`
}

/** RGB and luminance from the preview that is currently on screen. */
export function Histogram({ src }: { src: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [bins, setBins] = useState<Bins | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, retry] = useState(0)

  useEffect(() => {
    let live = true
    let image: HTMLImageElement | undefined
    let timer: number | undefined
    function read(attemptIndex: number) {
      if (!live) return
      const current = new Image()
      image = current
      function recover() {
        if (!live || image !== current) return
        current.onload = current.onerror = null
        if (attemptIndex === 2) setFailed(true)
        else timer = window.setTimeout(() => read(attemptIndex+1), attemptIndex ? 400 : 100)
      }
      current.onload = async () => {
        try {
          // WebKit can fire load before a preview is ready for canvas readback.
          await current.decode()
          if (!live || image !== current) return
          const next = sampleBins(current)
          if (!next) return recover()
          setBins(next)
          setFailed(false)
        } catch {
          recover()
        }
      }
      current.onerror = recover
      current.src = src
    }
    read(0)
    return () => {
      live = false
      window.clearTimeout(timer)
      if (image) image.onload = image.onerror = null
    }
  }, [src, attempt])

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
      {failed && <button type="button" className="h-[72px] w-full text-[12px] text-[var(--muted)]"
        onClick={() => { setFailed(false); retry(n => n + 1) }}>Retry histogram</button>}
      {!failed && <canvas ref={canvas} className="h-[72px] w-full" role="img" aria-label={summary(bins)} />}
    </div>
  )
}
