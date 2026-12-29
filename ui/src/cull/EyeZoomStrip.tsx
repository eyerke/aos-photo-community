import { useEffect, useRef, useState } from "react"

import {ProofCrop} from "./ProofReview.tsx"
import type {ProofReview} from "./useProofReview.ts"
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
  face_window?: number[]
  eye_window?: number[]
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

type EyeProps = {
  capture?: boolean
  proof?: ProofReview
  sources?: {bbox:number[];filename?:string}[]
  selected?:number[]|null; frameId: string; compact?: boolean; onFocusFace?: (box: number[])=>void }

export function EyeZoomStrip(props: EyeProps) {
  return <EyeDetails key={props.frameId} {...props}/>
}

function EyeDetails({ capture, proof, sources, selected, frameId, compact = false, onFocusFace }: EyeProps) {
  const active = useRef<HTMLButtonElement>(null)
  const [payload, setPayload] = useState<EyeZoomPayload | null>(null)
  const [attempt, retry] = useState(0)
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
  }, [frameId,attempt])

  useEffect(()=>{
    active.current?.closest("article")?.scrollIntoView({block:"nearest",inline:"nearest"})
  },[selected,payload,proof?.image])

  const showFaces = !proof || !!proof.image
  const matched = !!sources?.length && sources.length===proof?.regions.length &&
    sources.every(item=>payload?.crops.some(crop=>sameBox(item.bbox,crop.bbox)))
  return (
    <section
      className={`flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-[var(--line)] bg-[var(--well)] ${compact ? "p-2" : "p-3"}`}
      data-testid="eye-zoom-strip" data-source={proof ? "proof" : "original"}
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-[12px] font-semibold tracking-tight text-[var(--ink)]">{capture ? "Original eyes" : compact ? "Eye zoom" : "Key faces"}</h2>
        {payload?.detected ? (
          <span className="num text-[10px] text-[var(--muted)]">{payload.faces} {payload.faces === 1 ? "face" : "faces"}</span>
        ) : null}
      </div>
      {error && <p className="text-[12px] text-[var(--bad)]">{error} <button className="underline" onClick={()=>{setError(null);retry(n=>n+1)}}>Retry</button></p>}
      {!error && !payload && <p className="text-[12px] text-[var(--muted)]">Reading faces…</p>}
      {payload && !payload.detected && (
        <p className="text-[12px] text-[var(--muted)]" data-testid="eye-zoom-empty">
          {payload.message || "No faces detected"}
        </p>
      )}
      {payload?.detected && !showFaces && <p role="status">{proof?.image===null ? "Repair preview unavailable" : "Loading repair…"}</p>}
      {payload?.detected && showFaces && (
        <div className="flex min-h-0 flex-col gap-2 overflow-auto">
          {payload.crops.map((crop,index) => {
            // Soft crops warrant a human check even when the eye classifier is positive.
            const checkEyes=crop.eyes_open && !crop.sharp
            const source = proof && sources?.find(item=>sameBox(item.bbox,crop.bbox))
            return (
            <article key={crop.face_idx} className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--panel)] p-2" data-testid="eye-zoom-face">
              <div className="relative grid grid-cols-2 gap-2">
                {onFocusFace && crop.bbox?.length === 4 && <button className="face-target"
                  ref={selected && sameBox(crop.bbox,selected) ? active : null}
                  aria-pressed={!!selected && sameBox(crop.bbox,selected)}
                  aria-label={`Zoom to face ${index+1}`} title="Zoom to face" onClick={()=>onFocusFace(crop.bbox)}><span>Zoom</span></button>}
                <figure className="relative aspect-square min-w-0 overflow-hidden rounded bg-black" data-photo-slot="">
                  {proof?.image
                    ? <ProofCrop image={proof.image} area={crop.face_window} alt={`Repaired face detail for face ${index+1}`}/>
                    : <img
                    src={cropSrc(crop.face_url)}
                    alt="" loading="lazy" decoding="async"
                    data-photo-img=""
                    className="absolute inset-0 h-full w-full object-contain"
                  />}
                </figure>
                <figure className="relative aspect-square min-w-0 overflow-hidden rounded bg-black" data-photo-slot="">
                  {proof?.image
                    ? <ProofCrop image={proof.image} area={crop.eye_window} alt={`Repaired eye detail for face ${index+1}`}/>
                    : <img
                    src={cropSrc(crop.eye_url)}
                    alt="" loading="lazy" decoding="async"
                    data-photo-img=""
                    data-testid="eye-zoom-eye"
                    className="absolute inset-0 h-full w-full object-contain"
                  />}
                </figure>
              </div>
              <div className="mt-2 flex flex-wrap gap-1">
                {proof ? (
                  <span className="proof-source" data-repaired={!!source} title={source?.filename}>
                    {source?.filename ? "Eyes from "+source.filename : source ? "Eyes repaired" : matched ? "Unchanged" : "Preview"}
                  </span>
                ) : <>
                <span
                  data-testid="eye-zoom-sharp"
                  className={`rounded px-1.5 py-0.5 text-[10px] ${crop.sharp ? "bg-[var(--accent-soft)] text-[var(--accent-tint)]" : "bg-[var(--raised)] text-[var(--warn)]"}`}
                >
                  {crop.sharp ? "Sharp face" : "Soft face"}
                </span>
                <span
                  data-testid="eye-zoom-eyes"
                  title={checkEyes ? "AI suggests open eyes. Zoom in to confirm on this soft face." : undefined}
                  className={`rounded px-1.5 py-0.5 text-[10px] ${checkEyes || crop.eyes_open==null ? "bg-[var(--raised)] text-[var(--muted)]" : crop.eyes_open ? "bg-[var(--accent-soft)] text-[var(--good)]" : "bg-[var(--raised)] text-[var(--bad)]"}`}
                >
                  {checkEyes ? "Check eyes" : crop.eyes_open==null ? "Uncertain" : crop.eyes_open ? "Eyes open" : crop.eyes==="partial" ? "Partial" : "Eyes closed"}
                </span>
                </>}
                {payload.crops.length>1 && <span className="num rounded bg-[var(--raised)] px-1.5 py-0.5 text-[10px] text-[var(--muted)]">
                  {index+1} / {payload.crops.length}
                </span>}
              </div>
            </article>
          )})}
        </div>
      )}
    </section>
  )
}
