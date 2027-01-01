import { useEffect, useState } from "react"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { api, previewUrl } from "../lib/api.ts"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import "../styles/alternatives.css"

type Jump = {
  camera: string
  identified: boolean
  seconds: number
  pairs: { a: string; b: string; delta: number }[]
}
type Report = { issues: Jump[]; photos: Record<string, { filename: string; captured_at: string }> }
function pairAt(issues: Jump[], index: number) {
  for (const issue of issues) {
    if (index < issue.pairs.length) return { issue, pair: issue.pairs[index] }
    index -= issue.pairs.length
  }
  return {}
}

function interval(seconds: number) {
  const s = Math.abs(seconds)
  return [Math.floor(s / 3600) + " h", (Math.floor(s / 60) % 60) + " min", (s % 60) + " s"]
    .filter((part) => !part.startsWith("0 "))
    .join(" ")
}

export function CaptureTimeCheck({ sid, close }: { sid: string; close: () => void }) {
  const [report, show] = useState<Report>()
  const [index, select] = useState(0)
  const [error, setError] = useState("")
  const [retry, retryCheck] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    void api<Report>("/shoots/" + sid + "/clocks", {
      method: "POST",
      signal,
      body: JSON.stringify({ action: "check-series" }),
    })
      .then((r) => {
        if (!signal.aborted) show(r)
      })
      .catch((e) => {
        if (!signal.aborted) setError(e.message)
      })
    return () => controller.abort()
  }, [sid, retry])
  const issues = report?.issues ?? []
  const count = issues.reduce((sum, item) => sum + item.pairs.length, 0)
  const { issue, pair } = pairAt(issues, index)
  const step = (d: number) => select((i) => Math.max(0, Math.min(i + d, count - 1)))
  return (
    <Modal
      open
      xl
      focusTitle
      title="Check capture times"
      testId="capture-time-check"
      onOpenChange={(open) => {
        if (!open) close()
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (!pair || e.altKey || e.ctrlKey || e.metaKey) return
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault()
          step(e.key === "ArrowLeft" ? -1 : 1)
        }
      }}
      footer={
        <div className="alt-footer">
          <span>Read only · No times or flags changed</span>
          <Button className="ml-auto" onClick={close}>
            Close
          </Button>
        </div>
      }
    >
      <div className="alt-compare">
        {error ? (
          <div role="alert">
            {error}{" "}
            <Button
              size="sm"
              onClick={() => {
                setError("")
                retryCheck((n) => n + 1)
              }}
            >
              Try again
            </Button>
          </div>
        ) : !report ? (
          <div role="status" className="alt-note">
            Checking consecutive photos on this Mac…
          </div>
        ) : !issue || !pair ? (
          <div className="alt-note" role="status">
            <strong>No repeating jumps found</strong>
            <p>
              This check needs consecutive file numbers, capture times and local image analysis. It can miss
              clock differences.
            </p>
          </div>
        ) : (
          <>
            <div className="alt-meta">
              <strong>{issue.camera}</strong>
              <span>{issue.pairs.length} similar pairs in this sequence</span>
            </div>
            <div className="time-nav">
              <strong>Capture times jump by about {interval(issue.seconds)}</strong>
              <div className="alt-pages">
                <Button size="sm" aria-label="Previous pair" disabled={!index} onClick={() => step(-1)}>
                  <ChevronLeft size={16} />
                </Button>
                <span role="status" aria-live="polite">
                  {index + 1} of {count}
                </span>
                <Button
                  size="sm"
                  aria-label="Next pair"
                  disabled={index === count - 1}
                  onClick={() => step(1)}
                >
                  <ChevronRight size={16} />
                </Button>
              </div>
            </div>
            <div className="alt-pair">
              {[pair.a, pair.b].map((id) => {
                const photo = report.photos[id]
                return (
                  <figure key={id}>
                    <PhotoThumb
                      eager
                      alt={photo.filename}
                      src={previewUrl(id, "original")}
                      className="time-shot"
                    />
                    <figcaption className="alt-caption">
                      <strong>{photo.filename}</strong>
                      <span className="num">{photo.captured_at.replace("T", " ")}</span>
                    </figcaption>
                  </figure>
                )
              })}
            </div>
            <p className="time-note" aria-live="polite">
              The next file is dated{" "}
              <strong>
                {interval(pair.delta)} {pair.delta < 0 ? "earlier" : "later"}
              </strong>
              . These photos may belong to the same burst. A single clock adjustment would keep this gap.
            </p>
            {!issue.identified && (
              <p className="time-note">
                No camera serial available. Two cameras of the same model can look like one sequence.
              </p>
            )}
          </>
        )}
      </div>
    </Modal>
  )
}
