import { useEffect, useState } from "react"

import { api } from "../lib/api.ts"

export type EyeCrop = {
  face_idx: number
  sharpness: number
  sharp: boolean
  eyes_open: boolean
  blink: boolean
  expression: number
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

export function EyeZoomStrip(props: { frameId: string; compact?: boolean }) {
  return <EyeDetails key={props.frameId} {...props}/>
}

function EyeDetails({ frameId, compact = false }: { frameId: string; compact?: boolean }) {
  const [payload, setPayload] = useState<EyeZoomPayload | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    api<EyeZoomPayload>(`/frames/${frameId}/eye-zoom`)
      .then((next) => {
        if (live) setPayload(next)
      })
      .catch((err: Error) => {
        if (live) setError(err.message)
      })
    return () => {
      live = false
    }
  }, [frameId])

  return (
    <section
      className={`flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-[var(--line)] bg-[#101012] ${compact ? "p-2" : "p-3"}`}
      data-testid="eye-zoom-strip"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-[12px] font-semibold tracking-tight text-[var(--ink)]">Eye-Zoom</h2>
        {payload?.detected ? (
          <span className="num text-[10px] text-[var(--muted)]">{payload.faces} {payload.faces === 1 ? "face" : "faces"}</span>
        ) : null}
      </div>
      {error && <p className="text-[12px] text-[var(--bad)]">{error}</p>}
      {!error && !payload && <p className="text-[12px] text-[var(--muted)]">Reading faces…</p>}
      {payload && !payload.detected && (
        <p className="text-[12px] text-[var(--muted)]" data-testid="eye-zoom-empty">
          No faces detected
        </p>
      )}
      {payload?.detected && (
        <div className="flex min-h-0 flex-col gap-2 overflow-auto">
          {payload.crops.map((crop) => (
            <article key={crop.face_idx} className="min-w-0 rounded-md border border-[var(--line)] bg-[#141416] p-2" data-testid="eye-zoom-face">
              <div className="grid grid-cols-2 gap-2">
                <figure className="relative aspect-square min-w-0 overflow-hidden rounded bg-black" data-photo-slot="">
                  <img
                    src={cropSrc(crop.face_url)}
                    alt=""
                    data-photo-img=""
                    className="absolute inset-0 h-full w-full object-contain"
                  />
                </figure>
                <figure className="relative aspect-square min-w-0 overflow-hidden rounded bg-black" data-photo-slot="">
                  <img
                    src={cropSrc(crop.eye_url)}
                    alt=""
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
                  className={`rounded px-1.5 py-0.5 text-[10px] ${crop.eyes_open ? "bg-[#12302f] text-[var(--good)]" : "bg-white/10 text-[var(--bad)]"}`}
                >
                  {crop.eyes_open ? "Eyes Open" : "Eyes Closed"}
                </span>
                <span className="num rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-[var(--muted)]">
                  {crop.sharpness.toFixed(1)}
                </span>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}
