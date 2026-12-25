import { ASPECTS, cropBoxOf, clamp, type CropBox, type CropRecipe } from "../edit/recipe.ts"
import { useLayoutEffect, useEffect, useRef, useState, type CSSProperties } from "react"

import { Button } from "../components/ui/button.tsx"
import { containBox } from "../cull/geometry.ts"

import { readNaturalSize } from "../lib/image.ts"

function turn(rotation: number, delta: number) {
  return (((rotation + delta) % 360) + 360) % 360
}

export function GeometryPanel({
  mode,
  recipe,
  healSize,
  healFeather,
  onHealSize,
  onHealFeather,
  onCommit,
  onDragging,
  onAutoStraighten,
  onSmartCrop,
  onResetCrop,
  onUndoHeal,
}: {
  mode: "crop" | "heal"
  recipe: CropRecipe
  healSize: number
  healFeather: number
  onHealSize: (value: number) => void
  onHealFeather: (value: number) => void
  onCommit: (next: CropRecipe) => void
  onDragging: (dragging: boolean) => void
  onAutoStraighten?: () => void
  onSmartCrop?: () => void
  onResetCrop?: () => void
  onUndoHeal?: () => void
}) {
  const [angle, setAngle] = useState(recipe.angle)
  const timer = useRef<number | null>(null)
  const recipeRef = useRef(recipe)
  useLayoutEffect(() => { recipeRef.current = recipe }, [recipe])
  const [baseAngle, setBaseAngle] = useState(recipe.angle)
  if (baseAngle !== recipe.angle) {
    setBaseAngle(recipe.angle)
    setAngle(recipe.angle)
  }
  useEffect(
    () => () => {
      if (timer.current) window.clearTimeout(timer.current)
    },
    [],
  )

  function commitAngle(next: number, immediate: boolean) {
    const clamped = clamp(next, -45, 45)
    setAngle(clamped)
    const apply = () => onCommit({ ...recipeRef.current, angle: clamped })
    if (timer.current) window.clearTimeout(timer.current)
    if (immediate) {
      timer.current = null
      apply()
      return
    }
    timer.current = window.setTimeout(() => {
      timer.current = null
      apply()
    }, 180)
  }

  if (mode === "heal") {
    return (
      <div className="space-y-4" data-testid="heal-panel">
        <p className="text-[12px] leading-relaxed text-[var(--muted)]">
          Click a dust spot or drag to size the circle. Drag the source ring to choose a clean patch. Q leaves this tool.
        </p>
        <label className="block text-[12px] text-[var(--muted)]">
          <span className="flex justify-between">
            Size <span className="num">{Math.round(healSize * 100)}%</span>
          </span>
          <input
            data-testid="heal-size"
            className="mt-1 w-full"
            type="range"
            min={1}
            max={20}
            step={0.5}
            value={Math.round(healSize * 1000) / 10}
            onChange={(event) => onHealSize(Number(event.target.value) / 100)}
          />
        </label>
        <label className="block text-[12px] text-[var(--muted)]">
          <span className="flex justify-between">
            Feather <span className="num">{Math.round(healFeather * 100)}%</span>
          </span>
          <input
            data-testid="heal-feather"
            className="mt-1 w-full"
            type="range"
            min={0}
            max={100}
            step={1}
            value={Math.round(healFeather * 100)}
            onChange={(event) => onHealFeather(Number(event.target.value) / 100)}
          />
        </label>
        <div className="flex items-center justify-between text-[12px] text-[var(--muted)]">
          <span data-testid="heal-count">{recipe.spots.length} spots</span>
          <span className="flex gap-3">
            <button
              type="button"
              className="text-[var(--faint)] hover:text-[var(--ink)]"
              data-testid="heal-undo"
              disabled={recipe.spots.length === 0}
              onClick={() => onUndoHeal?.()}
            >
              Undo
            </button>
            <button
              type="button"
              className="text-[var(--faint)] hover:text-[var(--ink)]"
              data-testid="heal-clear"
              disabled={recipe.spots.length === 0}
              onClick={() => onCommit({ ...recipe, spots: [] })}
            >
              Clear
            </button>
          </span>
        </div>
        <ul className="space-y-1 text-[12px]">
          {recipe.spots.map((spot, index) => (
            <li key={spot.id} className="flex items-center justify-between" data-testid="heal-spot">
              <span>Spot {index + 1}</span>
              <button
                type="button"
                className="text-[var(--faint)] hover:text-[var(--ink)]"
                data-testid="heal-remove"
                onClick={() => onCommit({ ...recipe, spots: recipe.spots.filter((item) => item.id !== spot.id) })}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  return (
    <div className="space-y-4" data-testid="crop-panel">
      <p className="text-[12px] leading-relaxed text-[var(--muted)]">
        Pick a ratio, then straighten. The rule-of-thirds grid stays up while you drag the angle. X swaps portrait and landscape. R leaves this tool.
      </p>
      <div className="flex flex-wrap gap-1.5">
        {ASPECTS.map((item) => (
          <Button
            key={item.id}
            size="sm"
            variant={recipe.aspect === item.id ? "primary" : "outline"}
            data-testid={item.testId}
            onClick={() => onCommit({ ...recipe, aspect: item.id, crop: item.id === "free" ? recipe.crop : null })}
          >
            {item.label}
          </Button>
        ))}
      </div>
      <Button size="sm" data-testid="portrait-swap" variant={recipe.portrait ? "primary" : "outline"} onClick={() => onCommit({ ...recipe, portrait: !recipe.portrait })}>
        {recipe.portrait ? "Portrait" : "Landscape"}
      </Button>
      <label className="block text-[12px] text-[var(--muted)]">
        <span className="flex justify-between">
          Straighten <span className="num">{angle.toFixed(1)}°</span>
        </span>
        <input
          data-testid="straighten-angle"
          className="mt-1 w-full"
          type="range"
          min={-45}
          max={45}
          step={0.1}
          value={angle}
          onPointerDown={() => onDragging(true)}
          onPointerUp={() => onDragging(false)}
          onPointerCancel={() => onDragging(false)}
          onChange={(event) => commitAngle(Number(event.target.value), false)}
          onBlur={(event) => {
            onDragging(false)
            commitAngle(Number(event.target.value), true)
          }}
        />
      </label>
      <div className="flex flex-wrap gap-1.5">
        <Button size="sm" data-testid="rotate-ccw" onClick={() => onCommit({ ...recipe, rotation: turn(recipe.rotation, 90) })}>
          90° CCW
        </Button>
        <Button size="sm" data-testid="rotate-cw" onClick={() => onCommit({ ...recipe, rotation: turn(recipe.rotation, -90) })}>
          90° CW
        </Button>
        <Button size="sm" data-testid="flip-h" variant={recipe.flip_h ? "primary" : "outline"} onClick={() => onCommit({ ...recipe, flip_h: !recipe.flip_h })}>
          Flip H
        </Button>
        <Button size="sm" data-testid="flip-v" variant={recipe.flip_v ? "primary" : "outline"} onClick={() => onCommit({ ...recipe, flip_v: !recipe.flip_v })}>
          Flip V
        </Button>
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Button size="sm" data-testid="crop-auto-straighten" onClick={() => onAutoStraighten?.()}>
          Auto-Straighten
        </Button>
        <Button size="sm" data-testid="crop-smart-crop" onClick={() => onSmartCrop?.()}>
          Smart Crop
        </Button>
        <Button size="sm" data-testid="reset-crop" onClick={() => onResetCrop?.()}>
          Reset Crop
        </Button>
      </div>
    </div>
  )
}

type Drag =
  | { kind: "new"; id: string; x: number; y: number }
  | { kind: "source"; id: string }
  | null

type CropDrag =
  | { kind: "move"; startX: number; startY: number; box: CropBox }
  | { kind: "handle"; handle: string; startX: number; startY: number; box: CropBox }
  | null

const HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"] as const

export function StageImage({
  src,
  alt,
  testId,
  className,
  frameClassName,
  style,
  onError,
  tool,
  recipe,
  healSize,
  healFeather,
  straightenDrag,
  onCommit,
}: {
  src: string
  alt: string
  testId?: string
  className?: string
  frameClassName?: string
  style?: CSSProperties
  onError?: () => void
  tool: "adjust" | "crop" | "heal"
  recipe: CropRecipe
  healSize: number
  healFeather: number
  straightenDrag: boolean
  onCommit: (next: CropRecipe) => void
}) {
  const host = useRef<HTMLDivElement>(null)
  const imgRef = useRef<HTMLImageElement>(null)
  const [view, setView] = useState({ w: 0, h: 0 })
  const [decoded, setDecoded] = useState({ src, w: 0, h: 0 })
  const natural = decoded.src === src ? decoded : {w:0, h:0}
  const drag = useRef<Drag>(null)
  const cropDrag = useRef<CropDrag>(null)
  const spotsRef = useRef(recipe.spots)
  useLayoutEffect(() => { if (!drag.current) spotsRef.current = recipe.spots }, [recipe.spots])

  useEffect(() => {
    const node = host.current
    if (!node) return
    const measure = () => {
      if (node.clientWidth > 0 && node.clientHeight > 0) setView({ w: node.clientWidth, h: node.clientHeight })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  const placed = natural.w > 0 && view.w > 0 ? containBox(view.w, view.h, natural.w, natural.h) : null

  function point(event: React.PointerEvent) {
    const host = event.currentTarget.getBoundingClientRect()
    return {
      x: clamp((event.clientX - host.left) / host.width, 0, 1),
      y: clamp((event.clientY - host.top) / host.height, 0, 1),
    }
  }

  function radii(spotR: number) {
    const long = Math.max(natural.w, natural.h)
    return { rx: (spotR * long) / natural.w, ry: (spotR * long) / natural.h }
  }

  function onPointerDown(event: React.PointerEvent<SVGSVGElement>) {
    if (tool !== "heal") return
    const target = event.target as SVGElement
    if (target.dataset.role === "source" && target.dataset.id) {
      drag.current = { kind: "source", id: target.dataset.id }
      event.currentTarget.setPointerCapture(event.pointerId)
      return
    }
    const { x, y } = point(event)
    const id = `h${Date.now().toString(36)}`
    drag.current = { kind: "new", id, x, y }
    event.currentTarget.setPointerCapture(event.pointerId)
    const spots = [...spotsRef.current, { id, x, y, r: healSize, feather: healFeather, sx: null, sy: null }]
    spotsRef.current = spots
    onCommit({ ...recipe, spots })
  }

  function onPointerMove(event: React.PointerEvent<SVGSVGElement>) {
    const current = drag.current
    if (!current || tool !== "heal") return
    const { x, y } = point(event)
    if (current.kind === "source") {
      const spots = spotsRef.current.map((spot) => (spot.id === current.id ? { ...spot, sx: x, sy: y } : spot))
      spotsRef.current = spots
      onCommit({ ...recipe, spots })
      return
    }
    const dx = (x - current.x) * natural.w
    const dy = (y - current.y) * natural.h
    const nextR = clamp(Math.hypot(dx, dy) / Math.max(natural.w, natural.h), 0.008, 0.25)
    const grown = Math.hypot(dx, dy) > 4 ? nextR : healSize
    const spots = spotsRef.current.map((spot) => (spot.id === current.id ? { ...spot, r: grown, feather: healFeather } : spot))
    spotsRef.current = spots
    onCommit({ ...recipe, spots })
  }

  function onPointerUp() {
    drag.current = null
  }

  const showGrid = tool === "crop"
  const showHeal = tool === "heal"
  const crop = placed && natural.w > 0 ? cropBoxOf(recipe, natural.w, natural.h) : null

  function cropPoint(event: React.PointerEvent<HTMLElement>) {
    const hostBox = host.current?.getBoundingClientRect()
    if (!hostBox || !placed) return { x: 0, y: 0 }
    return {
      x: clamp((event.clientX - hostBox.left - placed.left) / placed.width, 0, 1),
      y: clamp((event.clientY - hostBox.top - placed.top) / placed.height, 0, 1),
    }
  }

  function applyCropBox(box: CropBox) {
    const next = {
      left: clamp(Math.min(box.left, box.right - 0.04), 0, 0.96),
      top: clamp(Math.min(box.top, box.bottom - 0.04), 0, 0.96),
      right: clamp(Math.max(box.right, box.left + 0.04), 0.04, 1),
      bottom: clamp(Math.max(box.bottom, box.top + 0.04), 0.04, 1),
    }
    onCommit({ ...recipe, aspect: "free", crop: next })
  }

  function onCropPointerDown(event: React.PointerEvent<HTMLElement>, handle?: string) {
    if (tool !== "crop" || !crop) return
    event.preventDefault()
    event.stopPropagation()
    const { x, y } = cropPoint(event)
    cropDrag.current = handle
      ? { kind: "handle", handle, startX: x, startY: y, box: crop }
      : { kind: "move", startX: x, startY: y, box: crop }
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  function onCropPointerMove(event: React.PointerEvent<HTMLElement>) {
    const current = cropDrag.current
    if (!current || tool !== "crop") return
    const { x, y } = cropPoint(event)
    const dx = x - current.startX
    const dy = y - current.startY
    if (current.kind === "move") {
      const width = current.box.right - current.box.left
      const height = current.box.bottom - current.box.top
      const left = clamp(current.box.left + dx, 0, 1 - width)
      const top = clamp(current.box.top + dy, 0, 1 - height)
      applyCropBox({ left, top, right: left + width, bottom: top + height })
      return
    }
    const next = { ...current.box }
    if (current.handle.includes("w")) next.left = current.box.left + dx
    if (current.handle.includes("e")) next.right = current.box.right + dx
    if (current.handle.includes("n")) next.top = current.box.top + dy
    if (current.handle.includes("s")) next.bottom = current.box.bottom + dy
    applyCropBox(next)
  }

  function onCropPointerUp() {
    cropDrag.current = null
  }

  return (
    <div ref={host} className={frameClassName ? `${frameClassName} overflow-hidden` : "relative h-full w-full overflow-hidden"} style={style}>
      <img
        ref={imgRef}
        src={src}
        alt={alt}
        data-testid={testId}
        data-photo-img=""
        draggable={false}
        decoding="async"
        className={className ? `${className} fit-photo-img` : "fit-photo-img"}
        style={
          placed
            ? { position: "absolute", left: placed.left, top: placed.top, width: placed.width, height: placed.height, maxWidth: "none", maxHeight: "none", objectFit: "contain" }
            : { position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain" }
        }
        onLoad={(event) => {
          const size = readNaturalSize(event.currentTarget)
          if (size) setDecoded({src,...size})
        }}
        onError={onError}
      />
      {(showGrid || showHeal) && placed && (
        <div
          className="absolute"
          data-testid="fitted-photo-box"
          style={{ left: placed.left, top: placed.top, width: placed.width, height: placed.height, pointerEvents: showGrid || showHeal ? "auto" : "none" }}
        >
          {showGrid && crop && (
            <div
              className="absolute inset-0"
              data-testid="crop-overlay"
              onPointerMove={onCropPointerMove}
              onPointerUp={onCropPointerUp}
            >
              <div className="absolute bg-black/45" style={{ left: 0, top: 0, right: 0, height: `${crop.top * 100}%` }} />
              <div className="absolute bg-black/45" style={{ left: 0, top: `${crop.bottom * 100}%`, right: 0, bottom: 0 }} />
              <div className="absolute bg-black/45" style={{ left: 0, top: `${crop.top * 100}%`, width: `${crop.left * 100}%`, height: `${(crop.bottom - crop.top) * 100}%` }} />
              <div className="absolute bg-black/45" style={{ left: `${crop.right * 100}%`, top: `${crop.top * 100}%`, right: 0, height: `${(crop.bottom - crop.top) * 100}%` }} />
              <div
                className="absolute border border-white"
                data-testid="crop-frame"
                style={{
                  left: `${crop.left * 100}%`,
                  top: `${crop.top * 100}%`,
                  width: `${(crop.right - crop.left) * 100}%`,
                  height: `${(crop.bottom - crop.top) * 100}%`,
                }}
                onPointerDown={(event) => onCropPointerDown(event)}
              >
                <div className="absolute inset-0" data-testid="crop-grid" data-dragging={straightenDrag ? "true" : "false"}>
                  <div className="absolute bottom-0 left-1/3 top-0 w-px bg-white/70" />
                  <div className="absolute bottom-0 left-2/3 top-0 w-px bg-white/70" />
                  <div className="absolute left-0 right-0 top-1/3 h-px bg-white/70" />
                  <div className="absolute left-0 right-0 top-2/3 h-px bg-white/70" />
                </div>
                {HANDLES.map((handle) => (
                  <button
                    key={handle}
                    type="button"
                    aria-label={`Crop ${handle}`}
                    data-testid={`crop-handle-${handle}`}
                    className="crop-handle"
                    data-handle={handle}
                    onPointerDown={(event) => onCropPointerDown(event, handle)}
                  />
                ))}
              </div>
            </div>
          )}
          {showHeal && (
            <svg
              className="absolute inset-0 h-full w-full touch-none"
              style={{ pointerEvents: "auto" }}
              viewBox="0 0 1 1"
              preserveAspectRatio="none"
              data-testid="heal-overlay"
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={onPointerUp}
            >
              {recipe.spots.map((spot) => {
                const { rx, ry } = radii(spot.r)
                const sx = spot.sx ?? clamp(spot.x - rx * 2.4, 0.02, 0.98)
                const sy = spot.sy ?? spot.y
                return (
                  <g key={spot.id}>
                    <ellipse cx={spot.x} cy={spot.y} rx={rx} ry={ry} fill="none" stroke="white" strokeWidth={0.004} />
                    <circle
                      data-role="source"
                      data-id={spot.id}
                      data-auto={spot.sx == null ? "true" : "false"}
                      cx={sx}
                      cy={sy}
                      r={0.04}
                      fill="none"
                      stroke="#9ad7ff"
                      strokeWidth={0.004}
                      style={{ pointerEvents: "auto" }}
                    />
                  </g>
                )
              })}
            </svg>
          )}
        </div>
      )}
    </div>
  )
}
