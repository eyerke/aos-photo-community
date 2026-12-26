import { useEffect, useRef, useState } from "react"

import {sameBox} from "./geometry.ts"
import { api } from "../lib/api.ts"

export type EyeCrop = {
  bbox: number[]
  face_idx: number
  sharpness: number
  sharp: boolean
  eyes_open: boolean | null
  eyes?: "closed"|"partial"|"unknown"|"open"
  blink: boolean
  expression: number|null
  face_url: string
  eye_url: string
  main: boolean
}

export type EyeZoomPayload = {
  frame_id: string
  faces: number
  detected: boolean
  message: string | null
  sharpness: number
  sharp: boolean
  eyes_open: boolean | null
  blink: boolean
  expression: number | null
  crops: EyeCrop[]
}

function cropSrc(path: string) {
  return `/engine${path}`
}

type EyeProps = { selected?:number[]|null; frameId: string; compact?: boolean; onFocusFace?: (box: number[])=>void }

export function EyeZoomStrip(props: EyeProps) {
  return <EyeDetails key={props.frameId} {...props}/>
}

function EyeDetails({ selected, frameId, compact = false, onFocusFace }: EyeProps) {
  const active = useRef<HTMLButtonElement>(null)
  const [payload, setPayload] = useState<EyeZoomPayload | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    api<EyeZoomPayload>(`/frames/${frameId}/eye-zoom`, { signal: controller.signal })
      .then((next) => {
        if (!controller.signal.aborted) setPayload(next)
      })
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message)
      })
    return () => {
      controller.abort()
    }
  }, [frameId])

  useEffect(()=>{
    active.current?.closest("article")?.scrollIntoView({block:"nearest",inline:"nearest"})
  },[selected,payload])

  return (
    <section
      className={`flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-[var(--line)] bg-[#101012] ${compact ? "p-2" : "p-3"}`}
      data-testid="eye-zoom-strip"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-[12px] font-semibold tracking-tight text-[var(--ink)]">{compact ? "Eye zoom" : "Key faces"}</h2>
        {payload?.detected ? (
          <span className="num text-[10px] text-[var(--muted)]">{payload.faces} {payload.faces === 1 ? "face" : "faces"}</span>
        ) : null}
      </div>
      {error && <p className="text-[12px] text-[var(--bad)]">{error}</p>}
      {!error && !payload && <p className="text-[12px] text-[var(--muted)]">Reading faces…</p>}
      {payload && !payload.detected && (
        <p className="text-[12px] text-[var(--muted)]" data-testid="eye-zoom-empty">
          {payload.message || "No faces detected"}
        </p>
      )}
      {payload?.detected && (
        <div className="flex min-h-0 flex-col gap-2 overflow-auto">
          {payload.crops.map((crop,index) => (
            <article key={crop.face_idx} className="min-w-0 rounded-md border border-[var(--line)] bg-[#141416] p-2" data-testid="eye-zoom-face">
              <div className="relative grid grid-cols-2 gap-2">
                {onFocusFace && crop.bbox?.length === 4 && <button className="face-target"
                  ref={selected && sameBox(crop.bbox,selected) ? active : null}
                  aria-pressed={!!selected && sameBox(crop.bbox,selected)}
                  aria-label={`Zoom to face ${index+1}`} title="Zoom to face" onClick={()=>onFocusFace(crop.bbox)}><span>Zoom</span></button>}
                <figure className="relative aspect-square min-w-0 overflow-hidden rounded bg-black" data-photo-slot="">
                  <img
                    src={cropSrc(crop.face_url)}
                    alt="" loading="lazy" decoding="async"
                    data-photo-img=""
                    className="absolute inset-0 h-full w-full object-contain"
                  />
                </figure>
                <figure className="relative aspect-square min-w-0 overflow-hidden rounded bg-black" data-photo-slot="">
                  <img
                    src={cropSrc(crop.eye_url)}
                    alt="" loading="lazy" decoding="async"
                    data-photo-img=""
                    data-testid="eye-zoom-eye"
                    className="absolute inset-0 h-full w-full object-contain"
                  />
                </figure>
              </div>
              <div className="mt-2 flex flex-wrap gap-1">
                <span
                  data-testid="eye-zoom-sharp"
                  className={`rounded px-1.5 py-0.5 text-[10px] ${crop.sharp ? "bg-[#12302f] text-[var(--accent-tint)]" : "bg-white/10 text-[var(--warn)]"}`}
                >
                  {crop.sharp ? "Sharp" : "Soft"}
                </span>
                <span
                  data-testid="eye-zoom-eyes"
                  className={`rounded px-1.5 py-0.5 text-[10px] ${crop.eyes_open==null ? "bg-white/10 text-[var(--muted)]" : crop.eyes_open ? "bg-[#12302f] text-[var(--good)]" : "bg-white/10 text-[var(--bad)]"}`}
                >
                  {crop.eyes_open==null ? "Uncertain" : crop.eyes_open ? "Eyes open" : crop.eyes==="partial" ? "Partial" : "Eyes closed"}
                </span>
                <span className="num rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-[var(--muted)]">
                  {index+1} / {payload.crops.length}
                </span>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}
