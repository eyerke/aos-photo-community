import { useState } from "react"

import { cn } from "../lib/cn.ts"
import { readNaturalSize } from "../lib/image.ts"

type Props = {
  src: string
  fallbackSrc?: string
  alt?: string
  className?: string
  eager?: boolean
  stripIndex?: number
  onNatural?: (size: { w: number; h: number }) => void
}

/** Square cell. The whole frame is visible, portrait or landscape, centered on a dark field. */
export function PhotoThumb(props: Props) {
  return <Thumbnail key={props.src} {...props} />
}

function Thumbnail({ src, fallbackSrc, alt = "", className, eager = false, stripIndex, onNatural }: Props) {
  const [current, setCurrent] = useState(src)
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading")

  return (
    <span className={cn("photo-thumb", className)} data-photo-thumb="contain" data-photo-slot="" data-thumb-status={status}>
      {status !== "ready" && <span className="photo-thumb-skeleton" aria-hidden="true" />}
      {status === "error" ? (
        <span className="photo-thumb-error">No preview</span>
      ) : (
        <img
          src={stripIndex===undefined ? current : undefined}
          data-strip-src={stripIndex===undefined ? undefined : current}
          data-strip-index={stripIndex}
          alt={alt}
          draggable={false}
          decoding="async"
          data-photo-img=""
          loading={eager ? "eager" : "lazy"}
          onLoad={(event) => {
            const size = readNaturalSize(event.currentTarget)
            setStatus("ready")
            if (size) onNatural?.(size)
          }}
          onError={() => {
            if (fallbackSrc && current !== fallbackSrc) {
              setCurrent(fallbackSrc)
              setStatus("loading")
              return
            }
            setStatus("error")
          }}
        />
      )}
    </span>
  )
}
