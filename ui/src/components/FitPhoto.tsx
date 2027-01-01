import {GpuLayer} from "../edit/GpuLayer.tsx"
import type {GpuDraft} from "../edit/gpuPreview.ts"
import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react"

import type { FaceProjection } from "../edit/faceFraming.ts"
import { inspectionBox, type PhotoFocus } from "../cull/geometry.ts"
import { cn } from "../lib/cn.ts"
import { readNaturalSize } from "../lib/image.ts"

export type FitPlacement = {
  left: number
  top: number
  width: number
  height: number
  naturalW: number
  naturalH: number
  viewW: number
  viewH: number
}

type Props = {
  focus?: PhotoFocus
  projection?: FaceProjection
  src: string
  alt: string
  testId?: string
  className?: string
  imgClassName?: string
  imgFilter?: string
  proofSrc?: string
  gpu?: {draft?:GpuDraft}
  overlay?: CSSProperties
  style?: CSSProperties
  onError?: () => void
  onPlacement?: (placement: FitPlacement | null) => void
  children?: ReactNode
}

/**
 * Fit a photograph into the stage with a uniform scale.
 * Width and height always come from the decoded pixels, never from a guessed box.
 */
export function FitPhoto(props: Props) {
  // Face comparisons remount per frame. Keep the measured crop through a
  // same-frame save instead of briefly showing the whole photo at fit size.
  const inspecting=props.focus && "face" in props.focus
  return <FittedImage key={inspecting ? "face" : props.src} {...props} />
}

function FittedImage({ projection, focus, src, alt, testId, className, imgClassName, imgFilter, overlay, proofSrc, gpu, style, onError, onPlacement, children }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const photo = useRef<HTMLImageElement>(null)
  const placementCb = useRef(onPlacement)
  const [view, setView] = useState({ w: 0, h: 0 })
  const [natural, setNatural] = useState({ w: 0, h: 0 })
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    placementCb.current = onPlacement
  }, [onPlacement])

  useEffect(() => {
    const node = box.current
    if (!node) return
    const measure = () => {
      if (node.clientWidth > 0 && node.clientHeight > 0) setView({ w: node.clientWidth, h: node.clientHeight })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  const placed = useMemo(() => natural.w > 0 && view.w > 0 ? inspectionBox(view.w, view.h, projection?.width ?? natural.w, projection?.height ?? natural.h, focus) : null, [natural,view,focus,projection])

  useEffect(() => {
    if (!placed) {
      placementCb.current?.(null)
      return
    }
    placementCb.current?.({ ...placed, viewW:view.w, viewH:view.h, naturalW: natural.w, naturalH: natural.h })
  }, [placed, natural.w, natural.h, view.w, view.h])

  // Clip the original to the edited frame as well as to the viewport.
  // Otherwise a tight crop reveals unedited pixels in the letterbox bars.
  const original = projection && placed ? {
    width:projection.sourceWidth,height:projection.sourceHeight,left:0,top:0,
    transformOrigin:"0 0",
    transform:`scale(${placed.width/projection.width},${placed.height/projection.height}) matrix(${projection.matrix.join(",")})`,
  } : undefined
  // The divider can move before ResizeObserver reports a new size. Anchor
  // every layer to the live center so a fit never jumps by half a resize step.
  const placement = placed && {
    left: `calc(50% + ${placed.left-view.w/2}px)`,
    top: `calc(50% + ${placed.top-view.h/2}px)`,
    width: placed.width, height: placed.height,
  }
  const image = <img
        ref={photo}
        src={src}
        alt={alt}
        data-testid={testId}
        data-photo-img=""
        draggable={false}
        decoding="async"
        className={cn("fit-photo-img", imgClassName, failed && "invisible")}
        style={
          original ?? (placed
            ? { filter: imgFilter, ...placement }
            : { filter: imgFilter, left: 0, top: 0, width: "100%", height: "100%",visibility:projection ? "hidden" : undefined })
        }
        onLoad={(event) => {
          const size = readNaturalSize(event.currentTarget)
          setFailed(false)
          if (size) setNatural(size)
        }}
        onError={() => {
          setFailed(true)
          onError?.()
        }}
      />
  return (
    <div ref={box} className={cn("fit-photo", className)} style={style} data-photo-stage="">
      {projection ? <div style={{overflow:"hidden",position:"absolute",...placement}}>{image}</div> : image}
      {placed && (proofSrc || overlay) && !failed && <img src={proofSrc??src} alt="" aria-hidden="true" draggable={false}
        className="fit-photo-img" data-testid={proofSrc?"refined-after":"local-proof"} style={{pointerEvents:"none",
          ...placement,...(proofSrc ? {} : overlay)}}/>}
      {gpu && placed && !failed && <GpuLayer photo={photo} source={src} placement={placement!} draft={proofSrc || overlay ? undefined : gpu.draft}/> }
      {failed && (
        <span className="photo-missing" data-testid="photo-missing">
          Preview isn't available.
        </span>
      )}
      {placed && children}
    </div>
  )
}
