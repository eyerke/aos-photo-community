import { renderTrial, type Trial } from "../lib/studioTrial.ts"
import { useEffect, useMemo, useState } from "react"
import { Check, ChevronLeft, ChevronRight, LockKeyhole, X } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { previewUrl, renderUrl } from "../lib/api.ts"
import { assistantFrom, limitedTrial, testFrames, type Capture } from "../lib/studioCapture.ts"
import { heldNames } from "../lib/studioBrief.ts"
import { fresh, type Entry, type Seed } from "../lib/studioConversations.ts"
import { preference, type Frame } from "../lib/studioTools.ts"
import { request, type Notebook } from "../lib/useStudioConversations.ts"
import "../styles/studio-capture.css"

type Result = { key: string; trial?: Trial; issue?: string }
type Props = {
  draft: Capture
  shoot: string
  frames: Frame[]
  rev: number
  book: Notebook
  close: (saved?: Entry, action?: "start" | "customize") => void
}
function message(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong. Try again."
}
function normalize(name: string) {
  return name.normalize("NFKC").trim().toLowerCase()
}

// A dry render has no token and cannot displace the pending approval.
// Never present the previous photo's result while a new request is in flight.
function useTrial(shoot: string, frame: string | undefined, seed: Seed, attempt: number) {
  const [result, show] = useState<Result>()
  const key = JSON.stringify([shoot, frame, seed, attempt])
  useEffect(() => {
    if (!frame || !Object.keys(seed.changes).length) return
    const stop = new AbortController()
    const timer = setTimeout(() => {
      renderTrial(shoot, frame, seed, stop.signal)
        .then((trial) => {
          if (!stop.signal.aborted) show({ key, trial })
        })
        .catch((e) => {
          if (!stop.signal.aborted) show({ key, issue: message(e) })
        })
    }, 165)
    return () => {
      stop.abort()
      clearTimeout(timer)
    }
  }, [frame, key, seed, shoot])
  return result?.key === key ? result : undefined
}

export function StudioCapture({ draft, shoot, frames, rev, book, close }: Props) {
  const [key] = useState(() => fresh("agent").id)
  const [name, rename] = useState(draft.title)
  const [off, omit] = useState<string[]>([])
  const [selectedId, go] = useState<string>()
  const [before, original] = useState(false)
  const [busy, wait] = useState(false)
  const [error, fail] = useState("")
  const [attempt, retry] = useState(0)
  const [saved, done] = useState<Entry>()
  const candidates = useMemo(() => testFrames(frames, draft.source.id), [frames, draft.source.id])
  const position = selectedId
    ? Math.max(
        0,
        candidates.findIndex((f) => f.id === selectedId),
      )
    : 0
  const test = candidates[position]
  const first = Math.max(0, Math.min(position - 2, candidates.length - 5))
  const seed = useMemo(
    () => ({
      ...draft.seed,
      changes: Object.fromEntries(Object.entries(draft.seed.changes).filter(([k]) => !off.includes(k))),
    }),
    [draft.seed, off],
  )
  const result = useTrial(shoot, test?.id, seed, attempt)
  const count = Object.keys(seed.changes).length
  const ready = !!count && !!result?.trial
  const limited = !!result?.trial && limitedTrial(seed.changes, result.trial.effective)
  const previous = test ? renderUrl(test.id, "after", rev) : draft.image
  const photo = ready && !before ? "data:image/jpeg;base64," + result!.trial!.proof : previous
  const locked = busy || !!saved
  function change(next: number) {
    original(false)
    go(candidates[next]?.id)
    retry((n) => n + 1)
  }
  async function save() {
    if (!count || !name.trim() || locked) return
    wait(true)
    fail("")
    try {
      const entry = assistantFrom(key, name, seed)
      const catalog = await book.checkBrief(draft.layers)
      const found = catalog.items.find((r) => r.id === key)
      if (found) {
        if (
          found.kind !== "agent" ||
          found.archived ||
          found.title !== entry.title ||
          JSON.stringify(found.setup.seed) !== JSON.stringify(seed)
        )
          throw Error("A previous save finished. Check Assistants in conversation history.")
        done(found)
        book.update(found)
        return
      }
      if (
        catalog.items.some((r) => r.kind === "agent" && !r.archived && normalize(r.title) === normalize(name))
      )
        throw Error("An assistant already has this name. Choose another.")
      const row = await request<Entry>(shoot, "save", {
        id: entry.id,
        kind: "agent",
        title: entry.title,
        setup: entry.setup,
        events: [],
        version: 0,
      })
      book.update(row)
      done(row)
    } catch (e) {
      fail(message(e))
    } finally {
      wait(false)
    }
  }
  return (
    <Modal
      open
      wide
      testId="studio-capture"
      title={saved ? "Assistant saved" : "Create an assistant"}
      onOpenChange={(open) => {
        if (!open && !busy) close(saved)
      }}
      onKeyDown={(e) => e.stopPropagation()}
    >
      <form
        className="sca-create"
        onSubmit={(e) => {
          e.preventDefault()
          if (saved) close(saved)
          else void save()
        }}
      >
        <button
          type="button"
          className="sca-exit"
          disabled={busy}
          aria-label="Close assistant builder"
          onClick={() => close(saved)}
        >
          <X />
        </button>
        <div className="sca-layout">
          <div className="sca-details">
            {saved ? (
              <div role="status" className="sca-saved">
                <strong>{saved.title}</strong>
                <p>Available across shoots on this Mac in Conversations under Assistants.</p>
                <button type="button" onClick={() => close(saved, "customize")}>
                  Add instructions, a profile or photos <ChevronRight />
                </button>
              </div>
            ) : (
              <label className="sca-name">
                Name
                <input
                  autoFocus
                  required
                  disabled={busy}
                  maxLength={96}
                  value={name}
                  placeholder="Evening portraits"
                  onChange={(e) => {
                    fail("")
                    rename(e.target.value)
                  }}
                />
              </label>
            )}
            <div className="sca-source">
              <img src={draft.image} alt="" />
              <div>
                <span>{seed.origin === "applied" ? "From the applied edit" : "From your preview"}</span>
                <strong>{draft.source.filename}</strong>
              </div>
            </div>
            <fieldset disabled={locked} className="sca-steps">
              <legend>{saved ? "Saved adjustments" : "Changes to keep"}</legend>
              {Object.entries(draft.seed.changes).map(([k, n]) => {
                const selected = !off.includes(k)
                if (saved && !selected) return null
                return (
                  <label key={k}>
                    <input
                      type="checkbox"
                      checked={selected}
                      onChange={() => {
                        original(false)
                        retry((n) => n + 1)
                        omit((old) => (old.includes(k) ? old.filter((x) => x !== k) : [...old, k]))
                        fail("")
                      }}
                    />
                    <span>{selected && <Check />}</span>
                    <span>{preference(k, n)}</span>
                    <small>{preference(k, n, true)}</small>
                  </label>
                )
              })}
            </fieldset>
            {!!seed.held.length && (
              <p className="sca-held">
                <LockKeyhole /> Keep {heldNames(seed.held)}
              </p>
            )}
            <p>
              {saved
                ? "Your photos and messages stay in this shoot."
                : "Each photo keeps its starting edit. Only checked changes and protected settings carry over."}
            </p>
          </div>
          <div className="sca-test">
            <div className="sca-caption">
              <strong>{test ? "Try on another photo" : "Source photo"}</strong>
              {test && (
                <div>
                  <button
                    type="button"
                    disabled={position === 0}
                    aria-label="Previous test photo"
                    onClick={() => change(position - 1)}
                  >
                    <ChevronLeft />
                  </button>
                  <small>
                    {position + 1} / {candidates.length}
                  </small>
                  <button
                    type="button"
                    disabled={position === candidates.length - 1}
                    aria-label="Next test photo"
                    onClick={() => change(position + 1)}
                  >
                    <ChevronRight />
                  </button>
                </div>
              )}
            </div>
            <div className="sca-canvas">
              <img
                src={photo}
                key={photo}
                alt={
                  test
                    ? test.filename + (ready && !before ? " with assistant" : " current edit")
                    : draft.source.filename
                }
              />
              {test && !!count && !result && <span role="status">Preparing preview…</span>}
            </div>
            {test && candidates.length > 1 && (
              <div className="sca-strip" role="group" aria-label="Test photos">
                {candidates.slice(first, first + 5).map((f, n) => (
                  <button
                    key={f.id}
                    aria-label={"Test on " + f.filename}
                    type="button"
                    title={f.filename}
                    aria-pressed={first + n === position}
                    onClick={() => {
                      if (position !== first + n) change(first + n)
                    }}
                  >
                    <img alt="" src={previewUrl(f.id)} />
                  </button>
                ))}
              </div>
            )}
            <div className="sca-under">
              {test && <span>{test.filename}</span>}
              {test && (
                <div role="group" aria-label="Compare test photo">
                  <button
                    type="button"
                    aria-pressed={before || !ready}
                    disabled={!ready}
                    onClick={() => original(true)}
                  >
                    Before
                  </button>
                  <button
                    type="button"
                    aria-pressed={!before && ready}
                    disabled={!ready}
                    onClick={() => original(false)}
                  >
                    Preview
                  </button>
                </div>
              )}
            </div>
            {!test ? (
              <p>Open another edited photo in this shoot to test the look.</p>
            ) : !count ? (
              <p role="status">Choose at least one adjustment.</p>
            ) : result?.issue ? (
              <p role="alert">
                {result.issue}{" "}
                <button type="button" onClick={() => change(position)}>
                  Retry
                </button>
              </p>
            ) : limited ? (
              <p role="status">Some adjustments reached their limits on this photo.</p>
            ) : null}
          </div>
        </div>
        <div className="sca-footer">
          <p role={error ? "alert" : undefined}>
            {error ||
              (saved
                ? "Stay here to keep your current " +
                  (seed.origin === "preview" ? "preview." : "Undo option.")
                : "The test photo stays unchanged.")}
          </p>
          <button type="button" disabled={busy} onClick={() => (saved ? close(saved, "start") : close())}>
            {saved ? "Start a chat" : "Cancel"}
          </button>
          <button className="sca-action" type="submit" disabled={busy || !name.trim() || !count}>
            {saved ? "Done" : busy ? "Saving…" : "Save assistant"}
          </button>
        </div>
      </form>
    </Modal>
  )
}
