import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react"

import { inspectionBox, type Inspection } from "../cull/geometry.ts"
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
  focus?: Inspection
  src: string
  alt: string
  testId?: string
  className?: string
  imgClassName?: string
  imgFilter?: string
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
  return <FittedImage key={props.src} {...props} />
}

function FittedImage({ focus, src, alt, testId, className, imgClassName, imgFilter, overlay, style, onError, onPlacement, children }: Props) {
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

  const placed = useMemo(() => natural.w > 0 && view.w > 0 ? inspectionBox(view.w, view.h, natural.w, natural.h, focus) : null, [natural,view,focus])

  useEffect(() => {
    if (!placed) {
      placementCb.current?.(null)
      return
    }
    placementCb.current?.({ ...placed, viewW:view.w, viewH:view.h, naturalW: natural.w, naturalH: natural.h })
  }, [placed, natural.w, natural.h, view.w, view.h])

  return (
    <div ref={box} className={cn("fit-photo", className)} style={style} data-photo-stage="">
      <img
        ref={photo}
        src={src}
        alt={alt}
        data-testid={testId}
        data-photo-img=""
        draggable={false}
        decoding="async"
        className={cn("fit-photo-img", imgClassName, failed && "invisible")}
        style={
          placed
            ? { filter: imgFilter, left: placed.left, top: placed.top, width: placed.width, height: placed.height }
            : { filter: imgFilter, left: 0, top: 0, width: "100%", height: "100%" }
        }
        onLoad={(event) => {
          const size = readNaturalSize(event.currentTarget)
          if (size) setNatural(size)
        }}
        onError={() => {
          setFailed(true)
          onError?.()
        }}
      />
      {placed && overlay && !failed && <img src={src} alt="" aria-hidden="true" draggable={false}
        className="fit-photo-img" data-testid="local-proof" style={{pointerEvents:"none",
          left:placed.left,top:placed.top,width:placed.width,height:placed.height,...overlay}}/>}
      {failed && (
        <span className="photo-missing" data-testid="photo-missing">
          Preview isn't available.
        </span>
      )}
      {placed && children}
    </div>
  )
}
