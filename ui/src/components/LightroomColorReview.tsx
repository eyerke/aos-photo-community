import { useState } from "react"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { renderUrl } from "../lib/api.ts"
import { asCount } from "../lib/studioTools.ts"
import { PhotoThumb } from "./PhotoThumb.tsx"
import { StudioColorSet, type ColorCheck } from "./StudioColorSet.tsx"
import type { LightingReceipt } from "./StudioLightSet.tsx"

export type ColorHint = { priority: number; token: string }
type Photo = { id: string; color_review?: ColorHint }
const pageSize = 12

export function LightroomColorReview({sid, chosen, disabled, refresh}: {
  sid: string
  chosen: Photo[]
  disabled: boolean
  refresh: (change?: LightingReceipt) => void
}) {
  const [request, setRequest] = useState<ColorCheck>()
  const [page, setPage] = useState(0)
  const flagged = chosen.flatMap(item => item.color_review ? [{ id:item.id, ...item.color_review }] : [])
    .sort((a, b) => b.priority - a.priority)
  if (!flagged.length) return null
  const pages = Math.ceil(flagged.length / pageSize)
  const current = Math.min(page, pages - 1)
  const start = current * pageSize
  const batch = flagged.slice(start, start + pageSize)
  const range = batch.length === 1 ? String(start + 1) : (start + 1) + "–" + (start + batch.length)
  const label = pages > 1 ? range + " of " + asCount(flagged.length) : asCount(batch.length)
  function open() {
    setRequest({sid, scope:"shoot", targets:Object.fromEntries(batch.map(f => [f.id, f.token]))})
  }
  return <section className="xmp-color" aria-label="Lightroom color">
    <button type="button" className="xmp-compare" disabled={disabled} onClick={open} aria-haspopup="dialog">
      <span className="xmp-stack" aria-hidden="true">
        {batch.slice(0, 3).reverse().map(f => <PhotoThumb key={f.id} src={renderUrl(f.id, "after", 0)}/>)}
      </span>
      <span>
        <strong>Check color · {label}</strong>
        Possible warm cast. Compare with As Shot.
      </span>
      <ChevronRight size={16}/>
    </button>
    {pages > 1 && <div className="xmp-color-pages">
      <button type="button" disabled={disabled || !current} onClick={() => setPage(current - 1)} aria-label="Previous color checks"><ChevronLeft size={15}/></button>
      <span aria-live="polite">Group {current + 1} of {pages}</span>
      <button type="button" disabled={disabled || current + 1 === pages} onClick={() => setPage(current + 1)} aria-label="Next color checks"><ChevronRight size={15}/></button>
    </div>}
    {request && <StudioColorSet request={request}
      close={() => setRequest(undefined)}
      refresh={() => { setRequest(undefined); refresh() }}
      applied={receipt => { setRequest(undefined); refresh(receipt) }}/>}
  </section>
}
