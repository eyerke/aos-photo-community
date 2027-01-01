import { useEffect, useRef, useState } from "react"
import { Check, ChevronLeft, ChevronRight, LoaderCircle, Pause, RotateCcw } from "lucide-react"
import { StudioTone } from "./StudioTone.tsx"
import { toneCaption, toneScope } from "../lib/studioTone.ts"
import { StudioProofPair } from "./StudioProofPair.tsx"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { Input } from "./ui/input.tsx"
import { asCount, post, preference, type Frame, type Proof } from "../lib/studioTools.ts"
import { cueLabel, cueText, photoRequest, versionCount, type Trial } from "../lib/studioProofs.ts"
import { versionDelta } from "../lib/studioVersionMatch.ts"
import { ApiError } from "../lib/api.ts"
import type { LightingReceipt } from "./StudioLightSet.tsx"
import "../styles/studio-proofs.css"

const step = 6
type Result = Trial | { error: string }
const valid = (result?: Result): result is Trial => !!result && "ticket" in result
const image = (value: string) => "data:image/jpeg;base64," + value
const message = (e: unknown) => (e instanceof Error ? e.message : "Couldn’t check this photo. Try again.")

export function StudioProofs({
  sid,
  proof,
  frames,
  scanAll,
  verify,
  checkpoint,
  close,
  applied,
}: {
  sid: string
  proof: Proof
  frames: Frame[]
  scanAll: boolean
  verify?: () => Promise<unknown>
  checkpoint?: (input: {
    position: string
    marks: { frame: string; kind: "chosen" | "skipped" | "aside"; ticket: string | null }[]
  }) => Promise<void>
  close: () => void
  applied: (receipt: LightingReceipt) => void
}) {
  const ids = proof.frames
  const versions = proof.proofVersions
  const resume = proof.resume
  const marked = resume?.marks ?? {}
  const markedIds = Object.keys(marked)
  const names = new Map(frames.map((f) => [f.id, f.filename]))
  const name = (id: string) => names.get(id) ?? "Photo"
  const [results, store] = useState<Record<string, Result>>({})
  const [chosen, select] = useState<string[]>([])
  const [custom, setCustom] = useState(() => new Set(markedIds.filter((id) => marked[id].custom)))
  const [excluded, leaveOut] = useState(() => new Set(markedIds))
  const [skipped, setSkipped] = useState(
    () => new Set(markedIds.filter((id) => marked[id].kind === "skipped")),
  )
  const [saved, remember] = useState(() => markedIds.filter((id) => marked[id].kind === "chosen"))
  const [dirty, touch] = useState(false)
  const [running, run] = useState(scanAll)
  const [paused, pause] = useState(false)
  const [stopped, stop] = useState("")
  const [busy, setBusy] = useState("")
  const [filter, show] = useState<"all" | "flagged" | "missing" | "custom" | "skipped" | "saved">("all")
  const [before, original] = useState(false)
  const [vsBatch, compareBatch] = useState(true)
  const [focus, inspect] = useState<string>()
  const [offset, page] = useState(() => (resume ? Math.floor(ids.indexOf(resume.position) / step) * step : 0))
  const [review, confirm] = useState(false)
  const [saving, save] = useState(false)
  const [discard, ask] = useState(false)
  const [saveIssue, issue] = useState("")
  const [note, say] = useState("")
  const [lease, setLease] = useState<{ seconds: number }>()
  const [soon, warn] = useState(false)
  const [instruction, type] = useState("")
  const waiting = useRef(false)
  const mounted = useRef(false)
  const selected = new Set(chosen)
  const waitingChoices = new Set(saved)
  const restored = saved.every((id) => valid(results[id]))
  const rechecking = !paused && saved.some((id) => !results[id])
  const checked = Object.keys(results)
  const flagged = ids.filter((id) => {
    const item = results[id]
    return valid(item) && item.reasons.length
  })
  const errors = checked.filter((id) => !valid(results[id]))
  const clean = checked.filter((id) => {
    const item = results[id]
    // Bulk approval must never undo an explicit omission or include a
    // changed preview that still needs a fresh decision.
    return valid(item) && !item.reasons.length && !selected.has(id) && !excluded.has(id) && !custom.has(id)
  })
  const missing = ids.length - checked.length
  const list = review
    ? ids.filter((id) => selected.has(id))
    : filter === "saved"
      ? ids.filter((id) => waitingChoices.has(id))
      : filter === "flagged"
        ? flagged
        : filter === "missing"
          ? errors
          : filter === "custom"
            ? ids.filter((id) => custom.has(id))
            : filter === "skipped"
              ? ids.filter((id) => skipped.has(id))
              : ids
  const start = Math.min(offset, Math.max(0, Math.floor((list.length - 1) / step) * step))
  const visible = list.slice(start, start + step)
  const frame = focus ? results[focus] : undefined
  const current = valid(frame) ? frame : undefined
  const baseline = vsBatch ? current?.initial : undefined
  const difference = Object.entries(
    baseline && current ? versionDelta(current.changes, baseline.changes) : (current?.changes ?? {}),
  )
  const summary =
    proof.tone && review
      ? toneScope[proof.tone.scope] + " · " + chosen.length + " of " + proof.tone.total
      : versions && review
        ? versionCount(list.map((id) => results[id]).filter(valid))
        : ""
  const endpoint = sid + "/adjust"
  const pending =
    review || discard || focus || saving || paused || stopped
      ? undefined
      : visible.find((id) => !results[id]) ||
        saved.find((id) => !results[id]) ||
        (running ? ids.find((id) => !results[id]) : undefined)
  const scanning = !!pending || !!busy
  const index = focus ? list.indexOf(focus) : start
  const individual = !!focus
  const hasDecisions = !!(custom.size || chosen.length || excluded.size) && (!resume || dirty)
  const canPause = !!checkpoint && hasDecisions && !focus && !review && !stopped && !saving && !discard
  function change(id: string) {
    touch(true)
    if (waitingChoices.has(id)) {
      remember((prev) => prev.filter((key) => key !== id))
      if (filter === "saved" && saved.length === 1) show("all")
    }
  }

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    if (!lease) return
    const timer = setTimeout(() => warn(true), Math.max(0, lease.seconds * 1000 - 90000))
    const expiry = setTimeout(
      () => {
        if (!waiting.current) stop("This review expired. Preview the set again.")
      },
      lease.seconds * 1000 + 1000,
    )
    return () => {
      clearTimeout(timer)
      clearTimeout(expiry)
    }
  }, [lease])

  async function check(id: string, correction?: string, gentler?: string, take?: number, navigate = false) {
    if (waiting.current || stopped) return
    waiting.current = true
    setBusy(id)
    say("")
    try {
      const restore =
        !!marked[id] && !results[id] && correction === undefined && take === undefined && !gentler
      const test = await post<Trial>(endpoint, {
        action: "checkProof",
        saved: restore || undefined,
        token: proof.token,
        frame: id,
        instruction: correction || undefined,
        gentler,
        take,
      })
      if (!mounted.current) return
      if (
        test.frame !== id ||
        !test.ticket ||
        !test.current ||
        !test.proposed ||
        (restore
          ? versions
            ? !versions.available.includes(test.take ?? -1)
            : test.take !== undefined
          : test.take !== (take ?? versions?.take))
      )
        throw Error("Check this preview again.")
      const changed = !!correction || !!gentler || (take !== undefined && take !== versions?.take)
      // A new choice invalidates the previous ticket. Retain only the
      // original image for comparison, never its former write permission.
      const picture = new Image()
      picture.src = image(test.proposed)
      await picture.decode()
      picture.src = image(test.current)
      await picture.decode()
      if (!mounted.current) return
      store((prev) => {
        if (restore) return { ...prev, [id]: test }
        const full = prev[id]
        const initial =
          changed && valid(full)
            ? (full.initial ?? { proposed: full.proposed, changes: full.changes })
            : undefined
        if (test.strength && valid(full) && full.ticket === gentler) {
          return {
            ...prev,
            [id]: { ...test, initial, adjusted: true, batch: { reading: full.after, reasons: full.reasons } },
          }
        }
        return { ...prev, [id]: { ...test, initial, adjusted: !!correction } }
      })
      if (navigate) inspect(id)
      if (test.secondsLeft !== undefined) {
        warn(false)
        setLease({ seconds: test.secondsLeft })
      }
      if (correction !== undefined || gentler || take !== undefined) {
        change(id)
        select((prev) => prev.filter((k) => k !== id))
        leaveOut((prev) => new Set(prev).add(id))
        setCustom((prev) => {
          const next = new Set(prev)
          if (changed) next.add(id)
          else next.delete(id)
          return next
        })
        type("")
        compareBatch(true)
        say(
          test.strength
            ? "Light check cleared. Choose Include to use this version."
            : "Preview updated. Choose Include to use it.",
        )
      }
    } catch (e) {
      if (!mounted.current) return
      if (/expired|replaced|connection|reconnect.*engine/i.test(message(e))) stop(message(e))
      else if (correction !== undefined || gentler || take !== undefined) {
        // A dropped or undecodable response may have invalidated the
        // previous ticket. Never silently approve the old preview.
        if (e instanceof ApiError && e.status === 409) say(message(e))
        else {
          change(id)
          select((prev) => prev.filter((key) => key !== id))
          leaveOut((prev) => new Set(prev).add(id))
          setCustom((prev) => {
            const copy = new Set(prev)
            copy.delete(id)
            return copy
          })
          store((prev) => ({
            ...prev,
            [id]: { error: "Preview interrupted. Retry to restore the batch version." },
          }))
          inspect(undefined)
          type("")
          show("all")
          page(Math.floor(ids.indexOf(id) / step) * step)
          say("This photo was left out. Review it again before including it.")
        }
      } else {
        store((prev) => ({ ...prev, [id]: { error: message(e) } }))
        if (navigate) say(message(e))
      }
    } finally {
      waiting.current = false
      if (mounted.current) setBusy("")
    }
  }
  useEffect(() => {
    if (!pending || busy) return
    // A covered WKWebView can suspend animation frames. Keep an explicit
    // scan moving without tying read-only work to the display refresh.
    const task = window.setTimeout(() => void check(pending), 20)
    return () => window.clearTimeout(task)
  })
  function reset() {
    say("")
    type("")
    inspect(undefined)
    page(0)
    run(false)
  }
  function open(id: string) {
    if (!valid(results[id])) return
    say("")
    type("")
    run(false)
    inspect(id)
  }
  function switchVersion(n: number) {
    if (!current || busy || saving || review || instruction || !versions?.available.includes(n)) return
    if (n !== current.take || current.adjusted) void check(current.frame, undefined, undefined, n)
  }
  function correct() {
    if (!instruction.trim() || !current) return
    try {
      const request = photoRequest(instruction, versions?.available ?? [])
      void check(current.frame, request.correction, undefined, request.take ?? current.take)
    } catch (e) {
      say(message(e))
    }
  }
  function turn(dir: number) {
    if (index < 0 || discard || saving || instruction || (focus && busy)) return
    const next = index + (individual ? 1 : step) * dir
    if (next < 0 || next >= list.length) return
    if (individual && !results[list[next]]) void check(list[next], undefined, undefined, undefined, true)
    else if (individual) open(list[next])
    else page(next)
  }
  function back() {
    if (saving || (waiting.current && focus)) return
    if (stopped) {
      close()
      return
    }
    if (discard) {
      ask(false)
      return
    }
    if (focus) {
      if (index === -1 || !list.length) show("all")
      page(Math.floor((index === -1 ? ids.indexOf(focus) : index) / step) * step)
      inspect(undefined)
      type("")
      say("")
      return
    }
    if (review) {
      confirm(false)
      reset()
      return
    }
    if (hasDecisions) {
      issue("")
      ask(true)
      run(false)
      return
    }
    close()
  }
  function toggle(id: string) {
    if (!valid(results[id]) || saving || busy === id) return
    change(id)
    say("")
    if (review) {
      if (focus) inspect(undefined)
      if (chosen.length === 1) {
        confirm(false)
        reset()
      }
    }
    leaveOut((prev) => {
      const next = new Set(prev)
      if (selected.has(id)) next.add(id)
      else next.delete(id)
      return next
    })
    markSkip(id, selected.has(id))
    select((prev) => (prev.includes(id) ? prev.filter((k) => k !== id) : [...prev, id]))
  }
  function markSkip(id: string, skip: boolean) {
    setSkipped((prev) => {
      const copy = new Set(prev)
      if (skip) copy.add(id)
      else copy.delete(id)
      return copy
    })
    if (filter === "skipped" && !skip && skipped.size === 1) show("all")
  }
  function skip(id: string) {
    if (!valid(results[id]) || waiting.current || instruction || saving || review) return
    change(id)
    select((prev) => prev.filter((k) => k !== id))
    leaveOut((prev) => new Set(prev).add(id))
    markSkip(id, true)
    say("")
    if (
      index >= 0 &&
      index + 1 < list.length &&
      (!results[list[index + 1]] || valid(results[list[index + 1]]))
    )
      turn(1)
    else back()
  }
  function include(id: string) {
    const included = selected.has(id)
    return (
      <button
        className="sp-choose"
        aria-pressed={included}
        aria-label={"Include " + name(id)}
        disabled={saving || busy === id || !!instruction}
        onClick={() => toggle(id)}
      >
        {!review && <Check size={14} />}
        {included ? (review ? "Remove" : "Included") : "Include"}
      </button>
    )
  }
  async function saveForLater() {
    if (!checkpoint || waiting.current || saving || !discard) return
    waiting.current = true
    save(true)
    issue("")
    try {
      const marks = ids.filter(
        (id) =>
          selected.has(id) || excluded.has(id) || custom.has(id) || skipped.has(id) || waitingChoices.has(id),
      )
      await checkpoint({
        position: visible[0] ?? ids[0],
        marks: marks.map((frame) => {
          const result = results[frame]
          if (!valid(result) && !marked[frame]) throw Error("Retry the interrupted previews first.")
          return {
            frame,
            kind:
              selected.has(frame) || waitingChoices.has(frame)
                ? "chosen"
                : skipped.has(frame)
                  ? "skipped"
                  : "aside",
            ticket: valid(result) ? result.ticket : null,
          }
        }),
      })
    } catch (e) {
      if (mounted.current) issue(message(e))
    } finally {
      waiting.current = false
      if (mounted.current) save(false)
    }
  }
  async function commit() {
    if (stopped || waiting.current || !review || !chosen.length || focus) return
    const approved = list.map((frame) => ({ frame, ticket: (results[frame] as Trial).ticket }))
    waiting.current = true
    save(true)
    say("")
    let submitted = false
    try {
      if (verify) await verify()
      if (!mounted.current) return
      submitted = true
      const result = await post<{ frames: string[]; count: number; undo: { token: string } }>(endpoint, {
        action: "applyChecked",
        token: proof.token,
        confirm: true,
        selected: approved,
      })
      if (mounted.current) applied({ frames: result.frames, count: result.count, token: result.undo.token })
    } catch (e) {
      if (mounted.current) {
        stop(
          message(e) +
            (submitted ? " Check the catalog before starting another preview." : " No edits were applied."),
        )
        save(false)
      }
    } finally {
      waiting.current = false
    }
  }
  const range = (list.length > step || individual) && index >= 0
  const adjusted = custom.size > 0
  const toggleFilter = (key: typeof filter) => {
    show(key)
    reset()
  }
  const title = discard
    ? checkpoint
      ? "Save this review?"
      : "Leave this review?"
    : individual
      ? "Compare edits"
      : review
        ? "Apply to " + asCount(chosen.length) + "?"
        : versions
          ? "Choose per photo"
          : proof.tone
            ? proof.tone.side === "dark"
              ? "Darker photos"
              : "Brighter photos"
            : "Check the set"
  return (
    <Modal
      xl
      open
      focusTitle
      testId="studio-proofs"
      title={title}
      onOpenChange={(value) => {
        if (!value) back()
      }}
      onEscapeKeyDown={(event) => {
        event.preventDefault()
        back()
      }}
      onKeyDown={(event) => {
        event.stopPropagation()
        if (
          (event.metaKey || event.ctrlKey) &&
          event.key.toLowerCase() === "s" &&
          !event.altKey &&
          !event.shiftKey
        ) {
          event.preventDefault()
          if (canPause && !event.repeat) back()
          return
        }
        if (event.target instanceof HTMLInputElement || event.altKey || event.ctrlKey || event.metaKey) return
        if (current && !discard && !stopped && !event.repeat && /^[1-8]$/.test(event.key)) {
          event.preventDefault()
          switchVersion(Number(event.key))
        }
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
          event.preventDefault()
          turn(event.key === "ArrowRight" ? 1 : -1)
        }
      }}
      footer={
        stopped ? (
          <div className="sp-bar">
            <Button onClick={close}>Close review</Button>
          </div>
        ) : discard ? (
          <div className="sp-bar">
            <Button disabled={saving} onClick={() => ask(false)}>
              Keep reviewing
            </Button>
            <Button disabled={saving} variant={checkpoint ? "ghost" : "danger"} onClick={close}>
              {resume ? "Discard changes" : "Discard review"}
            </Button>
            {checkpoint && (
              <Button disabled={saving || !!busy} variant="primary" onClick={saveForLater}>
                {saving ? "Saving…" : "Save and close"}
              </Button>
            )}
          </div>
        ) : (
          <div className="sp-bar">
            <Button variant="ghost" disabled={saving || (!!focus && !!busy)} onClick={back}>
              {(focus || review) && <ChevronLeft size={14} />}
              {focus ? "Grid" : review ? "Back" : "Close"}
            </Button>
            {current ? (
              <>
                {!review && !skipped.has(current.frame) && (
                  <Button
                    variant="ghost"
                    disabled={!!busy || !!instruction}
                    onClick={() => skip(current.frame)}
                  >
                    Skip photo
                  </Button>
                )}
                {include(current.frame)}
              </>
            ) : review ? (
              <>
                <span>{(proof.tone?.total ?? ids.length) - chosen.length} left out · One undo</span>
                <Button variant="primary" disabled={saving || !!note} onClick={commit}>
                  {saving ? "Applying…" : "Apply to " + asCount(chosen.length)}
                </Button>
              </>
            ) : (
              <>
                {saved.length ? (
                  <Button
                    variant={chosen.length ? "ghost" : "primary"}
                    disabled={scanning || !restored}
                    onClick={() => {
                      touch(true)
                      select([...chosen, ...saved])
                      leaveOut((prev) => new Set([...prev].filter((id) => !waitingChoices.has(id))))
                      remember([])
                      if (filter === "saved") show("all")
                    }}
                  >
                    Include saved ({saved.length})
                  </Button>
                ) : (
                  <Button
                    variant="ghost"
                    disabled={!clean.length || scanning}
                    onClick={() => {
                      touch(true)
                      select([...chosen, ...clean])
                    }}
                  >
                    Include unflagged ({clean.length})
                  </Button>
                )}
                <Button
                  variant={saved.length && !chosen.length ? "ghost" : "primary"}
                  disabled={!chosen.length || scanning}
                  onClick={() => {
                    show("all")
                    reset()
                    original(false)
                    confirm(true)
                  }}
                >
                  {chosen.length ? "Review " + asCount(chosen.length) : "Review selection"}
                </Button>
              </>
            )}
          </div>
        )
      }
    >
      {stopped ? (
        <p role="alert">{stopped}</p>
      ) : discard && checkpoint ? (
        <div className="sp-save">
          <div className="sp-strip" aria-hidden>
            {(chosen.length + saved.length ? [...chosen, ...saved] : [...new Set([...custom, ...skipped])])
              .map((id) => results[id])
              .filter(valid)
              .slice(0, 5)
              .map((item) => (
                <img key={item.frame} src={image(item.proposed)} alt="" />
              ))}
          </div>
          <strong>
            {[
              asCount(ids.length),
              chosen.length + saved.length + " chosen",
              skipped.size + " skipped",
              custom.size && custom.size + " adjusted",
            ]
              .filter(Boolean)
              .join(" · ")}
          </strong>
          <p>Return to this chat to continue. Studio will recheck your choices before you apply them.</p>
          {saveIssue && (
            <p className="sp-note" role="alert">
              {saveIssue}
            </p>
          )}
        </div>
      ) : discard ? (
        <p>
          Your choices{adjusted ? " and individual adjustments" : ""} will be discarded. The original proposal
          for {asCount(ids.length)} will still be in chat.
        </p>
      ) : (
        <>
          {proof.tone && !focus && !review && (
            <StudioTone result={{ count: proof.count, tone: proof.tone, skipped: proof.skipped }} />
          )}
          <div className="sp-top">
            {focus ? (
              <>
                <strong>{name(focus)}</strong>
                {versions && current && !review && (
                  <div className="sp-versions" role="group" aria-label="Version for this photo">
                    Version
                    {versions.available.map((n) => (
                      <button
                        key={n}
                        type="button"
                        aria-label={"Preview version " + n}
                        aria-keyshortcuts={String(n)}
                        title={n === versions.take ? "Batch version" : "Preview version " + n}
                        aria-pressed={n === current.take}
                        disabled={!!busy || !!instruction}
                        onClick={() => switchVersion(n)}
                      >
                        {n}
                      </button>
                    ))}
                  </div>
                )}
                {busy && <LoaderCircle size={14} className="animate-spin" aria-label="Rendering preview" />}
              </>
            ) : (
              <>
                {!review ? (
                  <div className="sl-options" role="group" aria-label="Filter proofs">
                    <button aria-pressed={filter === "all"} onClick={() => toggleFilter("all")}>
                      All {ids.length}
                    </button>
                    {!!saved.length && (
                      <button aria-pressed={filter === "saved"} onClick={() => toggleFilter("saved")}>
                        Saved {saved.length}
                      </button>
                    )}
                    <button
                      aria-pressed={filter === "flagged"}
                      disabled={!flagged.length}
                      onClick={() => toggleFilter("flagged")}
                    >
                      Check light {flagged.length}
                    </button>
                    {errors.length > 0 && (
                      <button aria-pressed={filter === "missing"} onClick={() => toggleFilter("missing")}>
                        Unavailable {errors.length}
                      </button>
                    )}
                    {!!custom.size && (
                      <button aria-pressed={filter === "custom"} onClick={() => toggleFilter("custom")}>
                        Changed {custom.size}
                      </button>
                    )}
                    {!!skipped.size && (
                      <button aria-pressed={filter === "skipped"} onClick={() => toggleFilter("skipped")}>
                        Skipped {skipped.size}
                      </button>
                    )}
                  </div>
                ) : (
                  <span className="sp-tally">{summary || "Only the included photos will change"}</span>
                )}
                <div className="sl-options" role="group" aria-label="Compare the set">
                  <button aria-pressed={before} onClick={() => original(true)}>
                    Before
                  </button>
                  <button aria-pressed={!before} onClick={() => original(false)}>
                    After
                  </button>
                </div>
              </>
            )}
            {range && (
              <div className="sp-pager">
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label="Previous previews"
                  disabled={
                    index <= 0 ||
                    !!instruction ||
                    saving ||
                    (!!focus && !!busy) ||
                    (!!focus && !!results[list[index - 1]] && !valid(results[list[index - 1]]))
                  }
                  onClick={() => turn(-1)}
                >
                  <ChevronLeft size={16} />
                </Button>
                {index + 1}
                {!individual && visible.length > 1 ? "–" + (start + visible.length) : ""} of {list.length}
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label="Next previews"
                  disabled={
                    index + (individual ? 1 : step) >= list.length ||
                    !!instruction ||
                    saving ||
                    (!!focus && !!busy) ||
                    (!!focus && !!results[list[index + 1]] && !valid(results[list[index + 1]]))
                  }
                  onClick={() => turn(1)}
                >
                  <ChevronRight size={16} />
                </Button>
              </div>
            )}
          </div>
          {current ? (
            <div className="sp-detail">
              <StudioProofPair
                key={current.frame}
                sid={sid}
                token={proof.token}
                current={current}
                name={name(current.frame)}
                version={versions?.take}
                vsBatch={vsBatch}
                compareBatch={compareBatch}
                stop={stop}
              />
              <div className="sp-readings">
                {proof.tone && !baseline && (
                  <strong>{toneCaption(proof.tone, current.frame, current.changes, false)}</strong>
                )}
                {current.strength && <strong>{current.strength * 100}% slider strength</strong>}
                {difference.length ? (
                  <details key={current.ticket}>
                    <summary>
                      {difference.map(([k, v]) => preference(k, v)).join(" · ")}
                      <span> vs. {baseline ? "batch" : "before"}</span>
                    </summary>
                    {difference.map(([k, v]) => preference(k, v, true)).join(" · ")}
                  </details>
                ) : (
                  "Same slider changes as the batch"
                )}
                {!!current.reasons.length && (
                  <span>
                    Light check vs. before · {current.reasons.map((cue) => cueText(current, cue)).join(" · ")}
                  </span>
                )}
              </div>
              {current.batch && (
                <p>
                  Compared with the batch edit ·{" "}
                  {current.batch.reasons.map((cue) => cueText(current, cue)).join(" · ")}
                </p>
              )}
              {!!current.reasons.length && (
                <div className="sp-suggest">
                  <p>Check for lost detail in the preview.</p>
                  {!review && !custom.has(current.frame) && (
                    <Button
                      size="sm"
                      disabled={!!busy || !!instruction}
                      onClick={() => void check(current.frame, undefined, current.ticket)}
                    >
                      Try a gentler edit
                    </Button>
                  )}
                </div>
              )}
              {!review && (
                <form
                  className="sp-edit"
                  onSubmit={(e) => {
                    e.preventDefault()
                    correct()
                  }}
                >
                  <Input
                    aria-label="Adjust just this photo"
                    placeholder={
                      versions
                        ? "Try another version or ask for a change…"
                        : "Just this photo · e.g. lower highlights by 15"
                    }
                    maxLength={240}
                    disabled={!!busy}
                    value={instruction}
                    onChange={(event) => type(event.target.value)}
                  />
                  {custom.has(current.frame) && (
                    <Button type="button" disabled={!!busy} onClick={() => void check(current.frame, "")}>
                      <RotateCcw size={14} />
                      Reset
                    </Button>
                  )}
                  <Button type="submit" disabled={!!busy || !instruction.trim()}>
                    {busy ? "Checking…" : "Preview"}
                  </Button>
                </form>
              )}
              {!review && !note && (
                <p>
                  {versions
                    ? "Try a number key. Each request starts from the chosen version."
                    : "Each request starts from the batch edit and replaces your last correction."}
                </p>
              )}
            </div>
          ) : (
            <>
              <div className="sp-grid" data-count={visible.length}>
                {visible.map((id) => {
                  const result = results[id]
                  return (
                    <figure key={id} data-included={selected.has(id)} data-skipped={skipped.has(id)}>
                      {valid(result) ? (
                        <>
                          <button
                            className="sp-photo"
                            disabled={saving}
                            onClick={() => open(id)}
                            aria-label={"Compare " + name(id)}
                          >
                            <img src={image(before ? result.current : result.proposed)} alt={name(id)} />
                          </button>
                          <figcaption>
                            <div>
                              <strong>{name(id)}</strong>
                              <small>
                                {[
                                  skipped.has(id) && "Skipped",
                                  waitingChoices.has(id) && "Saved",
                                  result.take &&
                                    (review || result.take !== versions?.take) &&
                                    "Version " + result.take,
                                  result.adjusted && "Fine-tuned",
                                  proof.tone && toneCaption(proof.tone, id, result.changes, before),
                                  ...result.reasons.map((k) => cueLabel[k]),
                                ]
                                  .filter(Boolean)
                                  .join(" · ")}
                              </small>
                            </div>
                            {include(id)}
                          </figcaption>
                        </>
                      ) : (
                        <div className="sp-wait">
                          <strong>{name(id)}</strong>
                          {result ? (
                            <>
                              <span>{result.error}</span>
                              <Button
                                size="sm"
                                disabled={!!busy}
                                onClick={() => {
                                  show("all")
                                  pause(false)
                                  page(Math.floor(ids.indexOf(id) / step) * step)
                                  store((prev) => {
                                    const copy = { ...prev }
                                    delete copy[id]
                                    return copy
                                  })
                                }}
                              >
                                Retry
                              </Button>
                            </>
                          ) : busy === id ? (
                            <LoaderCircle size={18} className="animate-spin" />
                          ) : (
                            <span>{paused ? "Paused" : "Waiting"}</span>
                          )}
                        </div>
                      )}
                    </figure>
                  )
                })}
              </div>
              {!review && (
                <div className="sp-status">
                  <span role="status">
                    {checked.length - errors.length} of {ids.length} previews checked
                    {errors.length ? " · " + errors.length + " unavailable" : ""}
                  </span>
                  {paused && visible.some((id) => !results[id]) && (
                    <Button size="sm" onClick={() => pause(false)}>
                      Check this page
                    </Button>
                  )}
                  {missing > 0 &&
                    ids.length > step &&
                    (running || rechecking ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          run(false)
                          pause(true)
                        }}
                      >
                        <Pause size={13} />
                        Pause
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        onClick={() => {
                          pause(false)
                          run(!paused || !saved.some((id) => !results[id]))
                        }}
                      >
                        {paused ? "Resume" : "Check all " + ids.length}
                      </Button>
                    ))}
                  {!!chosen.length && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        touch(true)
                        select([])
                      }}
                    >
                      Clear selection
                    </Button>
                  )}
                  {canPause && (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-keyshortcuts="Meta+s Control+s"
                      title="Save for later (⌘S)"
                      onClick={back}
                    >
                      Save for later
                    </Button>
                  )}
                </div>
              )}
              <p className="sp-hint">
                {review
                  ? "Only included photos will change."
                  : saved.length
                    ? restored
                      ? "Your saved choices match the new previews. Include them together or choose individually."
                      : errors.some((id) => waitingChoices.has(id))
                        ? "Some saved choices couldn’t be verified. Retry them or choose individual photos."
                        : paused
                          ? "Saved choices are paused. Resume to check the remaining photos."
                          : "Checking saved choices against the current photos…"
                    : versions
                      ? "Version " +
                        versions.take +
                        " is the starting point. Open a photo to try another version."
                      : "Open a photo to compare or adjust it. Light checks flag possible detail loss in the rendered preview."}
              </p>
            </>
          )}
          {soon && !saving && (
            <p className="sp-note" role="status">
              This review is about to expire. If it expires, preview the set again.
            </p>
          )}
          {note && (
            <p role="status" className="sp-note">
              {note}
            </p>
          )}
        </>
      )}
    </Modal>
  )
}
