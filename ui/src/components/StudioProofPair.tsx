import { useEffect, useState } from "react"
import { api, ApiError } from "../lib/api.ts"
import type { Trial } from "../lib/studioProofs.ts"
import { ProofImage, type DetailPoint } from "./ProofImage.tsx"

type Pair = { frame: string; ticket: string; batch: boolean; left: string; right: string; overlay?: string }
type Detail = { key: string; pair?: Pair; error?: string }
const src = (jpeg: string) => "data:image/jpeg;base64," + jpeg

// The small proofs zoom immediately. A larger pair replaces both images in
// one paint, only if both still belong to the photographed frame and version.
export function StudioProofPair({
  sid,
  token,
  current,
  name,
  version,
  vsBatch,
  compareBatch,
  stop,
}: {
  sid: string
  token: string
  current: Trial
  name: string
  version?: number
  vsBatch: boolean
  compareBatch: (batch: boolean) => void
  stop: (message: string) => void
}) {
  const [point, inspect] = useState<DetailPoint>()
  const [result, show] = useState<Detail>()
  const [retry, increment] = useState(0)
  const [marked, mark] = useState<string>()
  const { frame, ticket, initial } = current
  const zoomed = !!point
  const batch = vsBatch && !!initial
  const showing = marked === ticket && !batch
  const inspecting = showing || zoomed
  const key = JSON.stringify([token, ticket, batch, retry])
  const detail = result?.key === key ? result : undefined
  const pair = inspecting ? detail?.pair : undefined
  const overlay = showing ? pair?.overlay : undefined

  useEffect(() => {
    if (!inspecting || detail) return
    const controller = new AbortController()
    const { signal } = controller
    async function load() {
      try {
        const data = await api<Pair>("/studio/" + sid + "/adjust", {
          method: "POST",
          cache: "no-store",
          signal,
          body: JSON.stringify({ action: "proofDetail", frame, ticket, token, batch }),
        })
        if (signal.aborted) return
        if (
          data.frame !== frame ||
          data.ticket !== ticket ||
          data.batch !== batch ||
          !data.left ||
          !data.right
        )
          throw Error("Mismatched detail")
        const pictures = [data.left, data.right].map((jpeg) => {
          const img = new Image()
          img.src = src(jpeg)
          return img
        })
        if (data.overlay) {
          const map = new Image()
          map.src = "data:image/png;base64," + data.overlay
          pictures.push(map)
        }
        await Promise.all(pictures.map((img) => img.decode()))
        if (
          pictures.some(
            (img) =>
              img.naturalWidth !== pictures[0].naturalWidth ||
              img.naturalHeight !== pictures[0].naturalHeight,
          )
        )
          throw Error("Mismatched previews")
        if (!signal.aborted) show({ key, pair: data })
      } catch (e) {
        if (signal.aborted) return
        if (e instanceof ApiError && /changed|expired|replaced/.test(e.message))
          stop("This comparison changed or expired. Preview the set again.")
        else show({ key, error: "Showing smaller previews." })
      }
    }
    const timer = window.setTimeout(() => void load(), 90)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [sid, token, frame, ticket, batch, inspecting, key, detail, stop])

  return (
    <>
      <div className="sp-pair" data-detail={pair ? "large" : "small"}>
        <figure>
          <ProofImage
            src={src(pair?.left ?? (batch ? initial.proposed : current.current))}
            alt={(batch ? "Batch edit " : "Before ") + name}
            point={point}
            inspect={inspect}
          />
          <figcaption>
            {initial ? (
              <div className="sl-options" role="group" aria-label="Compare against">
                <button aria-pressed={!vsBatch} onClick={() => compareBatch(false)}>
                  Before
                </button>
                <button
                  aria-pressed={vsBatch}
                  onClick={() => {
                    mark(undefined)
                    compareBatch(true)
                  }}
                >
                  Batch{version && " · Version " + version}
                </button>
              </div>
            ) : (
              "Before"
            )}
          </figcaption>
        </figure>
        <figure>
          <ProofImage
            src={src(pair?.right ?? current.proposed)}
            overlay={overlay}
            alt={"After " + name}
            point={point}
            inspect={inspect}
          />
          <figcaption>
            {current.take ? "Version " + current.take : "After"}
            {current.adjusted && " · Fine-tuned"}
            {!!current.reasons.length && (
              <button
                className="sp-mark"
                aria-pressed={showing}
                onClick={() => {
                  if (!showing) compareBatch(false)
                  mark(showing ? undefined : ticket)
                }}
              >
                {showing ? "Hide areas" : "Show affected areas"}
              </button>
            )}
          </figcaption>
        </figure>
        {inspecting && (
          <div className="sp-zoom-status" role="status">
            {pair
              ? showing
                ? overlay
                  ? "New detail risks"
                  : "Map unavailable"
                : "3× preview"
              : detail?.error || "Loading detail…"}
            {detail?.error && <button onClick={() => increment((n) => n + 1)}>Retry</button>}
          </div>
        )}
      </div>
      {overlay && (
        <p className="sp-legend" role="status">
          <span>Blue · Shadows</span>
          <span>Orange · Highlights</span>
          <span>Purple · Both</span>
          Only new risks vs. Before, including individual color channels.
        </p>
      )}
    </>
  )
}
