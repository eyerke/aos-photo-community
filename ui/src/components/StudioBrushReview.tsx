import { useEffect, useRef, useState } from "react"
import { Check, ChevronLeft, ChevronRight, LoaderCircle, RotateCw } from "lucide-react"
import { previewUrl } from "../lib/api.ts"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { asCount, post, type Frame } from "../lib/studioTools.ts"
import { checkBrushImages, validateBrush, type BrushPlan, type BrushProof, type BrushAmount } from "../lib/studioBrushReview.ts"
import type { LightingReceipt } from "./StudioLightSet.tsx"
import { useHoldForCurrent } from "./useHoldForCurrent.ts"
import "../styles/studio-brush-review.css"

const image = (bytes: string) => "data:image/jpeg;base64," + bytes
const ev = (value: number) => (value < 0 ? "" : "+") + value.toFixed(2) + " EV"
const message = (e: unknown) => (e instanceof Error ? e.message : "Check your current edit and try again.")
const modes = ["Face", "Photo", "Brush"] as const
const amounts = { less: "One step back", half: "About half" }
type View = (typeof modes)[number]
type Result = BrushProof | { error: string }
function ready(p?: Result): p is BrushProof {
  return !!p && "ticket" in p
}

function Compare({ p, view }: { p: BrushProof; view: View }) {
  const { peek, hold } = useHoldForCurrent()
  const current = view === "Face" ? p.detail : p.current
  const preview = view === "Face" ? p.afterDetail : p.preview
  const mask = view === "Brush" && (
    <img alt="Original brush footprint" src={"data:image/png;base64," + p.mask} />
  )
  return (
    <div className="br-pair" data-view={view}>
      <figure>
        <div className="br-image">
          <img alt="Current edit" src={image(current)} />
          {mask}
        </div>
        <figcaption>
          Current <span>{ev(p.old)}</span>
        </figcaption>
      </figure>
      <figure>
        <button className="br-image" {...hold}>
          <img
            alt={peek ? "Current edit" : "Gentler preview"}
            src={image(peek ? current : preview)}
            draggable={false}
          />
          {mask}
        </button>
        <figcaption>
          {peek ? "Current" : "Preview"} <span>{ev(peek ? p.old : p.new)}</span>
          <small>{peek ? "Release to preview" : "Hold to compare"}</small>
        </figcaption>
      </figure>
    </div>
  )
}

export function StudioBrushReview({
  plan,
  frames,
  verify,
  close,
  applied,
}: {
  plan: BrushPlan
  frames: Frame[]
  verify: () => Promise<unknown>
  close: () => void
  applied: (receipt: LightingReceipt) => void
}) {
  const { ids, token, sid } = plan
  const [index, turn] = useState(0)
  const [view, setView] = useState<View>("Face")
  const [settings, change] = useState<Record<string, BrushAmount>>({})
  const [results, show] = useState<Record<string, Result>>({})
  const [chosen, choose] = useState<string[]>([])
  const [review, confirm] = useState(false)
  const [saving, save] = useState(false)
  const [discard, warn] = useState(false)
  const [error, fail] = useState("")
  const submitted = useRef(false)
  const render = useRef(Promise.resolve())
  const endpoint = sid + "/lighting"
  const id = ids[index]
  const amount = settings[id] ?? plan.amount
  const current = results[id]
  const selected = chosen.includes(id)
  const single = ids.length === 1
  const names = new Map(frames.map((f) => [f.id, f.filename]))
  const name = (fid: string) => names.get(fid) ?? "Unavailable photo"
  const strip = useRef<HTMLDivElement>(null)

  // Serial renders avoid competing for the RAW preview lock when someone pages quickly.
  useEffect(() => {
    if (current || review || discard || error) return
    let stale = false
    render.current = render.current.then(async () => {
      if (stale) return
      let result: Result
      try {
        const data = await post<BrushProof>(endpoint, { action: "brushPreview", token, frame: id, amount })
        result = validateBrush(data, id, amount, plan.question)
        await checkBrushImages(data.current, data.preview, data.detail, data.afterDetail, data.mask)
      } catch (e) {
        result = { error: message(e) }
      }
      if (!stale) show((prev) => ({ ...prev, [id]: result }))
    })
    return () => {
      stale = true
    }
  }, [id, amount, endpoint, token, current, review, discard, error, plan.question])

  useEffect(() => {
    strip.current
      ?.querySelector('[aria-current="true"]')
      ?.scrollIntoView({ inline: "nearest", block: "nearest" })
  }, [index, review, discard])

  function adjust(next: BrushAmount) {
    if (submitted.current || review || error) return
    choose((old) => old.filter((fid) => fid !== id))
    change((old) => ({ ...old, [id]: next }))
    show((old) => {
      const copy = { ...old }
      delete copy[id]
      return copy
    })
  }
  function toggle(fid: string) {
    if (!ready(results[fid]) || submitted.current || error) return
    if (chosen.includes(fid)) {
      choose(chosen.filter((value) => value !== fid))
      if (chosen.length === 1) confirm(false)
    } else choose([...chosen, fid])
  }
  function exit() {
    if (submitted.current) return
    if (discard) warn(false)
    else if (review) confirm(false)
    else if (chosen.length && !error) warn(true)
    else close()
  }
  async function apply() {
    if (submitted.current || discard || error || (!single && (!review || !chosen.length))) return
    submitted.current = true
    save(true)
    try {
      const selected = (single ? ids : chosen).map((frame) => {
        const result = results[frame]
        if (!ready(result) || result.frame !== frame || result.amount !== (settings[frame] ?? plan.amount))
          throw Error("Review this strength again.")
        return { frame, ticket: result.ticket }
      })
      await verify()
      const r = await post<LightingReceipt>(endpoint, {
        action: "applyBrushReview",
        token,
        selected,
        confirm: true,
      })
      if (
        !r.token ||
        r.token === token ||
        r.count !== selected.length ||
        r.frames?.length !== r.count ||
        selected.some(({ frame }, i) => r.frames[i] !== frame)
      )
        throw Error("I couldn’t verify the saved photos.")
      applied(r)
    } catch (e) {
      fail(message(e))
      submitted.current = false
      save(false)
    }
  }
  function pager(direction: number) {
    if (!review && !saving && !discard && !error)
      turn((i) => Math.max(0, Math.min(ids.length - 1, i + direction)))
  }
  const total = single ? 1 : chosen.length
  const summary = review || single
  const included = chosen.length
    ? asCount(chosen.length) + " included"
    : "Only the photos you include will change"
  return (
    <Modal
      open
      xl
      focusTitle
      testId="studio-brush-review"
      title={
        discard
          ? "Discard these choices?"
          : review
            ? "Review " + asCount(chosen.length)
            : "Fine-tune face light"
      }
      onOpenChange={(open) => !open && exit()}
      onEscapeKeyDown={(e) => {
        e.preventDefault()
        exit()
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.metaKey || e.altKey || e.ctrlKey || review || discard || saving || error) return
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault()
          pager(e.key === "ArrowRight" ? 1 : -1)
        }
      }}
      footer={
        <div className="br-footer">
          {discard ? (
            <>
              <Button onClick={() => warn(false)}>Keep reviewing</Button>
              <Button variant="danger" onClick={close}>
                Discard choices
              </Button>
            </>
          ) : error ? (
            <Button onClick={close}>Back to chat</Button>
          ) : (
            <>
              <Button variant="ghost" disabled={saving} onClick={exit}>
                {review ? "Back" : "Cancel"}
              </Button>
              <span role="status">
                {saving
                  ? "Checking the saved edits…"
                  : review
                    ? "One undo restores the previous strength"
                    : single
                      ? "Only this brush changes"
                      : included}
              </span>
              {!summary && (
                <Button onClick={() => toggle(id)} aria-pressed={selected} disabled={!ready(current)}>
                  {selected && <Check size={14} />}
                  {selected ? "Included" : "Include"}
                </Button>
              )}
              <Button
                variant="primary"
                disabled={saving || (single ? !ready(current) : !chosen.length)}
                onClick={() => (summary ? void apply() : confirm(true))}
              >
                {saving
                  ? "Applying…"
                  : (summary ? "Apply to " : "Review ") + (total ? asCount(total) : "selection")}
              </Button>
            </>
          )}
        </div>
      }
    >
      {discard ? (
        <p>No changes have been applied. You’ll lose your choices for {asCount(chosen.length)}.</p>
      ) : error ? (
        <p role="alert">{error} Check the edit history before trying again.</p>
      ) : review ? (
        <div className="br-contact">
          {chosen.map((fid) => {
            const r = results[fid]
            if (!ready(r)) return null
            return (
              <article key={fid}>
                <button
                  disabled={saving}
                  aria-label={"Compare " + name(fid)}
                  onClick={() => {
                    turn(ids.indexOf(fid))
                    confirm(false)
                  }}
                >
                  <img src={image(r.detail)} alt="Current edit" />
                  <img src={image(r.afterDetail)} alt="Gentler preview" />
                </button>
                <div>
                  <span>
                    <strong>{name(fid)}</strong>
                    {ev(r.old)} → {ev(r.new)}
                  </span>
                  <Button
                    size="sm"
                    disabled={saving}
                    aria-label={"Remove " + name(fid)}
                    onClick={() => toggle(fid)}
                  >
                    Remove
                  </Button>
                </div>
              </article>
            )
          })}
        </div>
      ) : (
        <>
          <div className="br-bar">
            <strong>{name(id)}</strong>
            <div className="sl-options" role="group" aria-label="Compare face light">
              {modes.map((m) => (
                <button key={m} aria-pressed={m === view} onClick={() => setView(m)}>
                  {m}
                </button>
              ))}
            </div>
            {!single && (
              <div className="br-pages">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!index}
                  aria-label="Previous photo"
                  onClick={() => pager(-1)}
                >
                  <ChevronLeft size={16} />
                </Button>
                <span>
                  {index + 1} of {ids.length}
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={index === ids.length - 1}
                  aria-label="Next photo"
                  onClick={() => pager(1)}
                >
                  <ChevronRight size={16} />
                </Button>
              </div>
            )}
          </div>
          {ready(current) ? (
            <Compare key={current.ticket + view} p={current} view={view} />
          ) : (
            <div className="br-empty" role="status">
              {current ? (
                <>
                  <p>{current.error}</p>
                  <Button onClick={() => adjust(amount)}>
                    <RotateCw size={14} />
                    Check again
                  </Button>
                </>
              ) : (
                <>
                  <LoaderCircle size={18} className="animate-spin" />
                  Checking the original brush…
                </>
              )}
            </div>
          )}
          <div className="br-settings">
            <div className="sl-options" role="group" aria-label="Brush strength">
              {(["less", "half"] as const).map((a) => (
                <button
                  key={a}
                  aria-pressed={amount === a}
                  disabled={saving}
                  onClick={() => {
                    if (a !== amount) adjust(a)
                  }}
                >
                  {amounts[a]}
                </button>
              ))}
            </div>
            <span>
              {amount === "half"
                ? "Closest available step to half the original adjustment."
                : "One step closer to the original light on this face."}
            </span>
          </div>
          {!single && (
            <div ref={strip} className="br-strip" role="group" aria-label="Photos in the last face edit">
              {ids.map((fid, i) => {
                const r = results[fid]
                return (
                  <button
                    key={fid}
                    aria-current={i === index}
                    aria-label={name(fid) + (chosen.includes(fid) ? ", included" : "")}
                    title={name(fid)}
                    onClick={() => turn(i)}
                  >
                    {r && !ready(r) ? "!" : <img src={previewUrl(fid)} alt="" loading="lazy" />}
                    {chosen.includes(fid) && <Check aria-hidden size={12} />}
                  </button>
                )
              })}
            </div>
          )}
        </>
      )}
    </Modal>
  )
}
