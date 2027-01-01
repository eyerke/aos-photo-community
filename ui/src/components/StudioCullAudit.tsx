import { useImperativeHandle, useRef, useState, type Ref } from "react"
import { createPortal } from "react-dom"
import { Check, ChevronLeft, ChevronRight } from "lucide-react"
import { previewUrl } from "../lib/api.ts"
import { PhotoThumb } from "./PhotoThumb.tsx"
import {
  auditReport,
  previewFlags,
  type AuditPage,
  type AuditPreview,
  type AuditRequest,
  type AuditTopic,
  type FlagProposal,
} from "../lib/studioCullAudit.ts"
import type { Frame } from "../lib/studioTools.ts"
import "../styles/studio-cull-audit.css"

const topics = { all: "All", stars: "Five stars", time: "Time gaps", bursts: "Bursts" }
const reasons = {
  all: "A photo can cover several gaps. Ratings can be automatic.",
  stars:
    "Ratings can be automatic. Manual rejections, locked, unscored, duplicate and misfire frames are skipped.",
  time: "One eligible score leader per uncovered ten-minute period on the camera clock. Check the timing, lighting and expression.",
  bursts: "One eligible score leader per missed burst. Some bursts have no eligible photo.",
}

export type AuditView = {
  revise?: () => Promise<AuditPreview | undefined>
  page: AuditPage
  topic: AuditTopic
  reviewing: boolean
  busy: boolean
}
export function StudioCullAudit({
  request,
  frames,
  disabled,
  inspect,
  commit,
  rebuild,
  ask,
  viewRef,
  dismiss,
  stage,
}: {
  request: AuditRequest
  frames: Frame[]
  disabled: boolean
  inspect: (items: Frame[], index: number) => void
  commit: (proposal: FlagProposal) => Promise<void>
  rebuild: (ids: string[]) => Promise<void>
  ask: (text: string) => void
  stage: HTMLDivElement | null
  dismiss: () => void
  viewRef: Ref<AuditView>
}) {
  const { summary, items, chosen, focus, preview } = request
  const [topic, setTopic] = useState<AuditTopic>(
    preview?.topic ??
      (focus === "all"
        ? summary.time
          ? "time"
          : summary.stars
            ? "stars"
            : summary.bursts
              ? "bursts"
              : "all"
        : focus),
  )
  const [page, go] = useState(Math.floor((preview?.index ?? 0) / 2))
  const [choice, compare] = useState(preview?.index ?? 0)
  const [origin, remember] = useState(preview?.page ?? 0)
  const [marked, mark] = useState(new Set(preview?.proposal.ids ?? chosen))
  const [review, setReview] = useState<FlagProposal | undefined>(preview?.proposal)
  const [busy, wait] = useState(false)
  const [error, issue] = useState("")
  const [notice, explain] = useState("")
  const submitting = useRef(false)
  const byId = new Map(frames.map((f) => [f.id, f]))
  const exchange = !!review?.leaving
  const options = items.filter((o) => !chosen || chosen.includes(o.id))
  const suggestions = new Map(options.map((o) => [o.id, o]))
  const group = review
    ? review.ids.map((id) => suggestions.get(id)!)
    : options.filter((o) => topic === "all" || o.reasons.includes(topic))
  const size = exchange ? 2 : 6
  const start = Math.min(page, Math.max(0, Math.ceil(group.length / size) - 1)) * size
  const visible = group.slice(start, start + size)
  const unavailable =
    options.some((o) => !byId.has(o.id)) ||
    [...(review?.leaving ?? []), ...(review?.retained ?? [])].some((id) => !byId.has(id))
  const controls = disabled || busy
  useImperativeHandle(viewRef, () => ({
    page: { visible: visible.map((o) => o.id), marked: [...marked], start: start + 1, total: group.length },
    reviewing: !!review,
    topic,
    busy: controls || unavailable || !!error,
    revise: exchange && !chosen && (stage || group.length === 1) ? () => revise(choice) : undefined,
  }))

  async function revise(index: number): Promise<AuditPreview | undefined> {
    if (controls || submitting.current || unavailable || error || !review?.leaving || chosen) return
    submitting.current = true
    wait(true)
    try {
      const preserve = [...(review.preserve ?? []), review.leaving[index]]
      const proposal = await previewFlags(request, frames, review.ids, true, preserve)
      if (
        review.leaving.some(
          (id, i) =>
            i !== index && (proposal.leaving?.[i] !== id || proposal.retained?.[i] !== review.retained?.[i]),
        )
      )
        throw Error("The other flags changed. Check again.")
      setReview(proposal)
      return { proposal, index, topic, page: origin }
    } catch (e) {
      // Never leave a vetoed proposal actionable if no substitute is available.
      issue(e instanceof Error ? e.message : "Check the saved flags again.")
      setReview(undefined)
      go(origin)
      compare(0)
    } finally {
      wait(false)
      submitting.current = false
    }
  }

  async function next(action: "rebuild" | "add" | "exchange" | "commit") {
    if (controls || submitting.current || !marked.size || unavailable || error) return
    submitting.current = true
    wait(true)
    explain("")
    try {
      if (action === "rebuild") await rebuild([...marked])
      else if (action === "commit") {
        if (review) await commit(review)
      } else {
        const proposal = await previewFlags(request, frames, [...marked], action === "exchange")
        compare(0)
        remember(page)
        go(0)
        setReview(proposal)
      }
    } catch (e) {
      const message = e instanceof Error ? e.message : "Check the latest flags before trying again."
      if (action === "exchange" && message.includes("make enough room")) explain(message)
      else issue(message)
    } finally {
      wait(false)
      submitting.current = false
    }
  }

  function photo(id: string, context: string, ids: string[], index: number) {
    const f = byId.get(id)!
    return (
      <button
        type="button"
        className="sy-audit-image"
        aria-label={context + " " + f.filename}
        title={f.filename}
        disabled={controls}
        onClick={() =>
          inspect(
            ids.map((key) => byId.get(key)!),
            index,
          )
        }
      >
        <PhotoThumb src={previewUrl(id)} />
      </button>
    )
  }

  const comparison =
    !unavailable && review?.leaving && review.retained && stage
      ? [review.ids[choice], review.leaving[choice], review.retained[choice]]
      : null
  const incoming = review && suggestions.get(review.ids[choice])
  return (
    <section aria-label="Culling check" className="sy-cull-check">
      {!review && !chosen && items.length > 0 && (
        <div role="group" aria-label="Possible omissions">
          {(Object.keys(topics) as AuditTopic[])
            .filter((k) => k === topic || k === "all" || summary[k])
            .map((k) => (
              <button
                type="button"
                key={k}
                disabled={controls}
                aria-pressed={topic === k}
                onClick={() => {
                  setTopic(k)
                  go(0)
                  explain("")
                }}
              >
                {topics[k]} {k === "all" ? summary.candidates : summary[k]}
              </button>
            ))}
        </div>
      )}
      {review ? (
        <div role="status">
          <strong>
            {exchange
              ? "Keep " + review.after + " flagged"
              : review.before + " → " + review.after + " flagged"}
          </strong>
          <div>This replaces the previous shortlist undo.</div>
        </div>
      ) : chosen ? (
        <strong>Agent suggestion · {chosen.length} to review</strong>
      ) : null}
      {comparison && stage && review && incoming ? (
        <>
          {createPortal(
            <section
              aria-label="Compare flags"
              className="sc-flag-swap"
              onKeyDown={(e) => {
                if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                  e.preventDefault()
                  e.stopPropagation()
                  if (!controls)
                    compare((i) =>
                      Math.min(review.ids.length - 1, Math.max(0, i + (e.key === "ArrowLeft" ? -1 : 1))),
                    )
                }
              }}
            >
              <div className="sc-flag-photos">
                {comparison.map((id, j) => (
                  <figure key={j}>
                    <figcaption>{["Bring back", "Set aside", "Still flagged"][j]}</figcaption>
                    {photo(id, ["Inspect", "Set aside", "Retained"][j], comparison, j)}
                    <small>{byId.get(id)!.filename}</small>
                    {j === 1 && !chosen && (
                      <button
                        type="button"
                        className="sc-keep-this"
                        disabled={controls || !!error}
                        onClick={(e) => {
                          if (e.detail < 2) void revise(choice)
                        }}
                      >
                        Keep this one
                      </button>
                    )}
                  </figure>
                ))}
              </div>
              {review.ids.length > 1 && (
                <div className="sc-flag-nav">
                  <button
                    type="button"
                    aria-label="Previous swap"
                    disabled={controls || choice === 0}
                    onClick={() => compare(choice - 1)}
                  >
                    <ChevronLeft size={17} />
                  </button>
                  <span aria-live="polite">
                    Swap {choice + 1} of {review.ids.length}
                  </span>
                  <button
                    type="button"
                    aria-label="Next swap"
                    disabled={controls || choice + 1 === review.ids.length}
                    onClick={() => compare(choice + 1)}
                  >
                    <ChevronRight size={17} />
                  </button>
                </div>
              )}
            </section>,
            stage,
          )}
          <div className="sy-swap-strip" role="group" aria-label="Returning photos">
            {review.ids.slice(6 * Math.floor(choice / 6), 6 * Math.floor(choice / 6) + 6).map((id, i) => {
              const pos = 6 * Math.floor(choice / 6) + i
              const f = byId.get(id)!
              return (
                <button
                  key={id}
                  disabled={controls}
                  title={f.filename}
                  aria-label={"Compare swap " + (pos + 1) + " for " + f.filename}
                  aria-pressed={choice === pos}
                  onClick={() => compare(pos)}
                >
                  <PhotoThumb src={previewUrl(id)} />
                </button>
              )
            })}
          </div>
          <div>The last two photos are from the same burst.</div>
          {(incoming.eyeWarning || incoming.eyesUncertain || incoming.soft || incoming.exposure) && (
            <div>
              Check {byId.get(incoming.id)!.filename} ·{" "}
              {[
                incoming.eyeWarning && "eyes",
                incoming.eyesUncertain && "uncertain eyes",
                incoming.soft && "focus",
                incoming.exposure,
              ]
                .filter(Boolean)
                .join(", ")}
            </div>
          )}
        </>
      ) : !unavailable && exchange && review ? (
        <div className="sy-audit-swaps">
          {visible.map((o, i) => {
            const leaving = review.leaving![start + i]
            const retained = review.retained![start + i]
            const ids = [o.id, leaving, retained]
            return (
              <div key={o.id} role="group" aria-label={"Swap " + (start + i + 1)}>
                {ids.map((id, j) => (
                  <div key={id}>
                    <span>{["Bring back", "Set aside", "Still in"][j]}</span>
                    {photo(id, ["Inspect", "Set aside", "Retained"][j], ids, j)}
                    <small title={byId.get(id)!.filename}>{byId.get(id)!.filename}</small>
                    {j === 1 && !chosen && (
                      <button
                        type="button"
                        className="sy-link"
                        disabled={controls || !!error}
                        onClick={(e) => {
                          if (e.detail < 2) void revise(start + i)
                        }}
                      >
                        Keep this one
                      </button>
                    )}
                  </div>
                ))}
                {(o.eyeWarning || o.eyesUncertain || o.soft || o.exposure) && (
                  <small>
                    Check {byId.get(o.id)!.filename} ·{" "}
                    {[
                      o.eyeWarning && "eyes",
                      o.eyesUncertain && "uncertain eyes",
                      o.soft && "focus",
                      o.exposure,
                    ]
                      .filter(Boolean)
                      .join(", ")}
                  </small>
                )}
              </div>
            )
          })}
          <div>
            “Still in” covers the same burst, scene and ten-minute period as the photo beside it. Check the
            expressions.
          </div>
        </div>
      ) : (
        !unavailable &&
        visible.length > 0 && (
          <div className="sy-cull-grid">
            {visible.map((o, i) => {
              const f = byId.get(o.id)!
              const stamp = f.captured_at?.match(/^\d{4}-(\d{2})-(\d{2})[T ](\d{2}:\d{2})/)
              const warning = [
                o.soft && "Check focus",
                o.eyeWarning && "Check eyes",
                o.eyesUncertain && "Eyes uncertain",
                o.exposure,
              ]
                .filter(Boolean)
                .join(" · ")
              const time = stamp ? stamp[1] + "/" + stamp[2] + " · " + stamp[3] : "Time unavailable"
              return (
                <div key={f.id}>
                  {photo(
                    f.id,
                    "Inspect",
                    visible.map((v) => v.id),
                    i,
                  )}
                  {review ? (
                    <small title={time}>{f.filename}</small>
                  ) : (
                    <label title={[f.filename, time, ...o.reasons.map((k) => topics[k])].join(" · ")}>
                      <input
                        type="checkbox"
                        aria-label={"Include " + f.filename}
                        disabled={controls || !!error || (!marked.has(f.id) && marked.size >= 250)}
                        checked={marked.has(f.id)}
                        onChange={(e) => {
                          const next = new Set(marked)
                          if (e.currentTarget.checked) next.add(f.id)
                          else next.delete(f.id)
                          mark(next)
                          explain("")
                        }}
                      />
                      <span className="sy-audit-number">{start + i + 1}</span>
                      <span aria-hidden="true">{time}</span>
                      {marked.has(f.id) && <Check aria-hidden="true" size={13} />}
                    </label>
                  )}
                  {warning && <div>{warning}</div>}
                </div>
              )
            })}
          </div>
        )
      )}
      {!comparison && group.length > size && (
        <div className="sy-cull-pages">
          <button
            type="button"
            aria-label="Previous"
            disabled={!page || controls}
            onClick={() => go(page - 1)}
          >
            <ChevronLeft size={16} />
          </button>
          <span aria-live="polite">
            {start + 1}–{start + visible.length} of {group.length}
          </span>
          <button
            type="button"
            aria-label="Next"
            disabled={start + size >= group.length || controls}
            onClick={() => go(page + 1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      )}
      {!group.length && topic !== "all" && <div>No eligible photos here.</div>}
      {marked.size === 250 && <div>Review up to 250 at once.</div>}
      {!!review?.preserve?.length && (
        <div role="status">
          {review.preserve.length} {review.preserve.length === 1 ? "photo" : "photos"} kept at your request.
        </div>
      )}
      {notice && <div role="status">{notice}</div>}
      {error || unavailable ? (
        <div role="alert">
          {error || "Photos changed. Check the shoot again."}
          <button disabled={controls} onClick={() => ask("Check my cull")}>
            Check again
          </button>
        </div>
      ) : (
        <>
          <div className="sy-choices">
            {chosen && (
              <button disabled={controls} onClick={dismiss}>
                Cancel
              </button>
            )}
            {review && !chosen && (
              <button
                disabled={controls}
                onClick={() => {
                  setReview(undefined)
                  compare(0)
                  go(origin)
                }}
              >
                Back
              </button>
            )}
            {items.length > 0 && (review || marked.size > 0) && (
              <button
                type="button"
                key={review ? "commit" : "preview"}
                className="sy-primary"
                disabled={controls || !marked.size}
                onKeyDown={(e) => {
                  if (e.repeat) e.preventDefault()
                }}
                onClick={(e) => {
                  if (e.detail < 2) void next(review ? "commit" : "add")
                }}
              >
                {review
                  ? (exchange ? "Swap " : "Add ") + marked.size + (marked.size === 1 ? " flag" : " flags")
                  : "Review " + marked.size + " selected"}
              </button>
            )}
            {!review && !chosen && marked.size > 0 && marked.size <= summary.flagged && (
              <button disabled={controls} onClick={() => void next("exchange")}>
                Stay at {summary.flagged}
              </button>
            )}
            {!review && !marked.size && !!summary.flaggedEyeWarnings && (
              <button disabled={controls} onClick={() => ask("Compare blink alternatives")}>
                Check expressions
              </button>
            )}
          </div>
          {!review && !chosen && (
            <details>
              <summary>How I checked</summary>
              <div>{reasons[topic]}</div>
              <div>{auditReport(summary).split("\n").slice(1).join(" ")}</div>
              {marked.size > 0 && marked.size <= summary.flagged && (
                <>
                  <div>
                    To rank the whole shoot again with these photos included, preview a new shortlist. Other
                    flags can change.
                  </div>
                  <button disabled={controls} onClick={() => void next("rebuild")}>
                    Rebuild at {summary.flagged}
                  </button>
                </>
              )}
            </details>
          )}
        </>
      )}
    </section>
  )
}
