import { useEffect, useState } from "react"

import { api } from "../lib/api.ts"
import "../styles/snapshots-audit.css"

export type ShootAudit = {
  shoot_id: string
  shoot_name: string
  generated_at: string
  total_frames: number
  picked: number
  rejected: number
  unrated: number
  duplicate_burst_savings: number
  sharpness: {
    tack_sharp: number
    acceptable: number
    soft_blur: number
    unmeasured: number
  }
  eyes: {
    faces_detected: boolean
    frames_with_faces: number
    eyes_open: number
    blink_or_closed: number
  }
  exposure: {
    mean: number | null
    spread: number | null
    group_count: number
    mean_group_exposure_spread: number | null
  }
  cloud_savings: {
    local_cost_usd: number
    editable_rate_usd: number
    estimated_cloud_cost_usd: number
    estimated_savings_usd: number
    note: string
    estimate: boolean
  }
}

function money(value: number): string {
  return `$${value.toFixed(2)}`
}

async function downloadReport(shootId: string, kind: "json" | "csv") {
  const response = await fetch(`/engine/shoots/${shootId}/audit.${kind}`)
  if (!response.ok) throw new Error("The audit report could not be downloaded.")
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = `shoot-audit.${kind}`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

export function ShootAuditModal({
  shootId,
  open,
  onClose,
}: {
  shootId: string
  open: boolean
  onClose: () => void
}) {
  const [report, setReport] = useState<ShootAudit | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open || !shootId) return
    let live = true
    api<ShootAudit>(`/shoots/${shootId}/audit`)
      .then((payload) => {
        if (live) {setError(null); setReport(payload)}
      })
      .catch((err: Error) => {
        if (live) setError(err.message)
      })
    return () => {
      live = false
    }
  }, [open, shootId])

  useEffect(() => {
    if (!open) return
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open, onClose])

  if (!open) return null

  const eyesNote = report?.eyes.faces_detected
    ? `${report.eyes.eyes_open} open · ${report.eyes.blink_or_closed} blink/closed`
    : "No face detections on this shoot"

  return (
    <div className="snap-audit-overlay" data-testid="shoot-audit-overlay" onClick={onClose}>
      <div
        className="snap-audit"
        role="dialog"
        aria-modal="true"
        aria-labelledby="shoot-audit-title"
        data-testid="shoot-audit-modal"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="snap-audit-head">
          <h2 id="shoot-audit-title">Shoot audit</h2>
          <button type="button" data-testid="shoot-audit-close" onClick={onClose}>
            Close
          </button>
        </div>
        <div className="snap-audit-body">
          {error && (
            <p className="snap-error" data-testid="shoot-audit-error">
              {error}
            </p>
          )}
          {!report && !error && <p className="snap-empty">Reading local shoot metrics…</p>}
          {report && (
            <>
              <div className="snap-metric" data-testid="audit-total">
                <span>Frames</span>
                <strong>{report.total_frames}</strong>
                <em>
                  {report.picked} flagged · {report.rejected} rejected · {report.unrated} unrated
                </em>
              </div>
              <div className="snap-metric" data-testid="audit-duplicates">
                <span>Burst savings</span>
                <strong>{report.duplicate_burst_savings}</strong>
                <em>Near-duplicate rejects kept out of delivery</em>
              </div>
              <div className="snap-metric" data-testid="audit-sharpness">
                <span>Sharpness</span>
                <strong>{report.sharpness.tack_sharp} tack</strong>
                <em>
                  {report.sharpness.acceptable} acceptable · {report.sharpness.soft_blur} soft/blur
                </em>
              </div>
              <div className="snap-metric" data-testid="audit-eyes">
                <span>Eyes</span>
                <strong>{report.eyes.faces_detected ? report.eyes.eyes_open : "—"}</strong>
                <em>{eyesNote}</em>
              </div>
              <div className="snap-metric" data-testid="audit-exposure">
                <span>Exposure variance</span>
                <strong>{report.exposure.spread == null ? "—" : report.exposure.spread.toFixed(2)}</strong>
                <em>
                  {report.exposure.group_count} lighting groups
                  {report.exposure.mean_group_exposure_spread == null
                    ? ""
                    : ` · mean spread ${report.exposure.mean_group_exposure_spread.toFixed(2)}`}
                </em>
              </div>
              <div className="snap-metric snap-audit-savings" data-testid="audit-cloud-savings">
                <span>Cloud savings estimate</span>
                <strong>{money(report.cloud_savings.estimated_savings_usd)}</strong>
                <em>
                  Local {money(report.cloud_savings.local_cost_usd)} vs {money(report.cloud_savings.estimated_cloud_cost_usd)} at $
                  {report.cloud_savings.editable_rate_usd.toFixed(2)}/photo
                </em>
              </div>
              <p className="snap-audit-note" data-testid="audit-cloud-note">
                {report.cloud_savings.note}
              </p>
            </>
          )}
        </div>
        <div className="snap-audit-foot">
          <span className="snap-meta">Computed on this machine from library metadata.</span>
          <div className="snap-actions">
            <button
              type="button"
              data-testid="audit-download-json"
              disabled={!report}
              onClick={() => void downloadReport(shootId, "json").catch((err: Error) => setError(err.message))}
            >
              Download JSON
            </button>
            <button
              type="button"
              data-testid="audit-download-csv"
              disabled={!report}
              onClick={() => void downloadReport(shootId, "csv").catch((err: Error) => setError(err.message))}
            >
              Download CSV
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
