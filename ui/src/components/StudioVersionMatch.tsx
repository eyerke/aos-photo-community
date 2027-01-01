import { renderTrial, type Trial } from "../lib/studioTrial.ts"
import { useEffect, useState, useRef } from "react"
import { ChevronLeft, ChevronRight, LockKeyhole, RefreshCw } from "lucide-react"
import { renderUrl } from "../lib/api.ts"
import { heldNames, protection, type Part } from "../lib/studioBrief.ts"
import { asCount, preference, type Frame } from "../lib/studioTools.ts"
import {
  borrowHolds,
  borrowTargets,
  sourceBrief,
  versions,
  type LookDraft,
  type LookPicker,
} from "../lib/studioBorrow.ts"
import { versionDelta, versionMoves, versionRecipes, type VersionRun } from "../lib/studioVersionMatch.ts"
import type { Entry } from "../lib/studioConversations.ts"
import type { Notebook } from "../lib/useStudioConversations.ts"
import { PartPicker } from "./StudioMatchParts.tsx"
import "../styles/studio-version-match.css"

type Props = {
  source: Entry
  items: Entry[]
  runs: VersionRun[]
  take?: number
  book: Notebook
  shoot: string
  frames: Frame[]
  rev: number
  picker: LookPicker
  back: () => void
  busy: boolean
  wait: (b: boolean) => void
  reload: () => void
  preview: (draft: LookDraft) => Promise<void>
}
type Result = { trial?: Trial; issue?: string }
const jpeg = (url: string) => "data:image/jpeg;base64," + url
function reason(e: unknown) {
  return e instanceof Error ? e.message : "Couldn’t compare on this photo. Try again."
}

// Keep keyboard focus on the controls while replacing the image. A late
// response from the previous destination never fills a newer comparison.
function useProofs(
  shoot: string,
  frame: string,
  run: VersionRun,
  held: string[],
  take: number,
  against: number,
  key: string,
) {
  const [results, update] = useState<{ key: string; items: Record<number, Result> }>()
  const current = useRef([take, against])
  useEffect(() => {
    current.current = [take, against]
  }, [take, against])
  const options = JSON.stringify(held)
  useEffect(() => {
    const stop = new AbortController()
    const locked: string[] = JSON.parse(options)
    const pending = versionRecipes(run, locked)
    // Prioritize the visible option, then fill the strip serially. An
    // eight-version chat should never block the renderer with eight jobs.
    async function render() {
      while (pending.size && !stop.signal.aborted) {
        const n = current.current.find((v) => pending.has(v)) ?? pending.keys().next().value!
        const equivalents = pending.get(n)!
        for (const number of equivalents) pending.delete(number)
        const changes = versionMoves(run, n, locked)
        if (!changes) continue
        let result: Result
        try {
          const trial = await renderTrial(
            shoot,
            frame,
            { v: 1, origin: "preview", changes, held: locked },
            stop.signal,
          )
          const image = new Image()
          image.src = jpeg(trial.proof)
          await image.decode()
          result = { trial }
        } catch (e) {
          result = { issue: reason(e) }
        }
        if (!stop.signal.aborted)
          update((prior) => {
            const items: Record<number, Result> = prior?.key === key ? { ...prior.items } : {}
            for (const number of equivalents) items[number] = result
            return { key, items }
          })
      }
    }
    const delay = window.setTimeout(() => void render(), 95)
    return () => {
      window.clearTimeout(delay)
      stop.abort()
    }
  }, [shoot, frame, run, options, key])
  return results?.key === key ? results.items : {}
}

export function StudioVersionMatch(props: Props) {
  const { source, runs, items, book, picker, frames, back, busy, reload } = props
  const [through, changeRun] = useState<number | undefined>(runs.length === 1 ? runs[0].through : undefined)
  const run = runs.find((r) => r.through === through)
  const names = new Map(frames.map((f) => [f.id, f.filename]))
  const [part, setPart] = useState<Part>(
    picker.target.part === "all" ? picker.request.part : picker.target.part,
  )
  let issue = ""
  let group: string[] = []
  let linked: Entry[] = []
  let held: string[] = []
  try {
    if (book.context.missing || book.context.blocked.length)
      throw Error("Check the chat instructions before using saved versions.")
    const context = sourceBrief(source, items)
    linked = context.layers
    if (run) {
      group = borrowTargets(picker.target, frames, run.frame)
      held = borrowHolds(picker.target, book.context.preserve, [...context.preserve, ...run.stack.held])
    }
  } catch (e) {
    issue = reason(e)
  }
  return (
    <section className="sv-match" aria-label="Compare saved versions">
      <div className="sv-source">
        <button disabled={busy} onClick={back}>
          <ChevronLeft /> Looks
        </button>
        <span>{source.title}</span>
        {runs.length > 1 ? (
          <select
            aria-label="Source comparison"
            disabled={busy}
            value={through ?? ""}
            onChange={(e) => changeRun(Number(e.target.value))}
          >
            <option value="" disabled>
              Choose a comparison
            </option>
            {runs.map((r, i) => (
              <option key={r.through} value={r.through}>
                {names.get(r.frame) ?? "Unavailable"} · {r.stack.takes.length} versions ·{" "}
                {i === 0 ? "Latest" : "Reply " + r.through}
              </option>
            ))}
          </select>
        ) : (
          run && <small>From {names.get(run.frame) ?? "unavailable photo"}</small>
        )}
      </div>
      {issue ? (
        <div className="sb-empty" role="alert">
          {issue}
          <button onClick={reload}>Refresh</button>
        </div>
      ) : run ? (
        <VersionChooser
          {...props}
          key={run.through}
          run={run}
          linked={linked}
          group={group}
          held={held}
          part={part}
          setPart={setPart}
          names={names}
        />
      ) : (
        <div className="sv-choices">
          <p>Which comparison did you mean?</p>
          {runs.map((r, i) => (
            <button key={r.through} disabled={busy} onClick={() => changeRun(r.through)}>
              <img alt="" loading="lazy" src={renderUrl(r.frame, "after", props.rev)} />
              <span>
                <strong>{names.get(r.frame) ?? "Unavailable"}</strong>
                <small>
                  {r.stack.takes.length} versions · {i === 0 ? "Latest" : "Reply " + r.through}
                </small>
              </span>
              <ChevronRight />
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

type Chooser = Props & {
  linked: Entry[]
  run: VersionRun
  group: string[]
  held: string[]
  part: Part
  setPart: (p: Part) => void
  names: Map<string, string>
}
function VersionChooser(props: Chooser) {
  const {
    group,
    held,
    part,
    run,
    source,
    shoot,
    names,
    rev,
    linked,
    setPart,
    busy,
    wait,
    preview,
    picker,
    reload,
  } = props
  const initialLeft = props.take === undefined ? undefined : picker.request.against
  const [index, go] = useState(0)
  const [take, choose] = useState(props.take ?? run.stack.take)
  const frame = group[index]
  const locked = protection(held, part)
  const [attempt, retry] = useState(0)
  const [against, compare] = useState(initialLeft === 0 ? -2 : (initialLeft ?? -1))
  const [split, move] = useState(50)
  const [before, showBefore] = useState(false)
  const [error, fail] = useState("")
  const key = JSON.stringify([shoot, frame, locked, attempt, rev])
  const results = useProofs(shoot, frame, run, locked, take, against, key)
  const selected = results[take]
  const trial = selected?.trial
  const total = run.stack.takes.length
  const invalid = !run.stack.takes[take - 1]
  const invalidLeft = against === take || against > total || against < -1
  const issue = invalidLeft
    ? "Choose two different versions from 1 to " + total + "."
    : invalid
      ? "Choose a version from 1 to " + total + "."
      : !versionMoves(run, take, locked)
        ? "Those settings are protected. Try another version or adjustment."
        : selected?.issue || results[against]?.issue
  const current = before || !trial
  const label = current ? "Current edit" : "Version " + take
  const left =
    against === 0
      ? renderUrl(frame, "after", rev)
      : results[against]?.trial?.proof
        ? jpeg(results[against].trial!.proof)
        : undefined
  const leftLabel = against === 0 ? "Current edit" : "Version " + against
  const comparing = !!left && !current && against !== take
  const waiting = against > 0 && !left
  const difference =
    trial && comparing && against > 0
      ? versionDelta(trial.effective, results[against].trial!.effective)
      : undefined
  const readout = trial && !before && !waiting && Object.entries(difference ?? trial.effective)
  const showVersions = group.length > 1 && new Set(versionRecipes(run, locked).values()).size > 1
  async function review(byPhoto = false) {
    if (!trial || busy || error || issue || waiting) return
    wait(true)
    try {
      await preview({
        id: source.id,
        versions: versions(linked),
        part,
        byPhoto,
        comparison: { through: run.through, take, sample: frame, proof: trial.proof },
      })
    } catch (e) {
      fail(reason(e))
    } finally {
      wait(false)
    }
  }
  return (
    <div className="sv-grid">
      <div className="sv-photo">
        <div className="sv-canvas sy-wipe">
          {comparing && <img src={left} alt={leftLabel + " comparison"} />}
          <img
            src={current ? renderUrl(frame, "after", rev) : jpeg(trial.proof)}
            alt={label + " on " + names.get(frame)}
            style={comparing ? { clipPath: "inset(0 0 0 " + split + "%)" } : undefined}
          />
          {comparing ? (
            <>
              <span>{leftLabel}</span>
              <span className="sv-right">{label}</span>
              <i style={{ left: split + "%" }} aria-hidden="true">
                <ChevronLeft />
                <ChevronRight />
              </i>
              <input
                type="range"
                aria-label="Move comparison"
                value={split}
                min={0}
                max={100}
                onChange={(e) => move(Number(e.target.value))}
              />
            </>
          ) : (
            <span>{label}</span>
          )}
          {trial && !comparing && (
            <button
              type="button"
              aria-label="Show current edit"
              aria-pressed={before}
              onClick={() => showBefore(!before)}
            >
              {before ? "Show version " + take : "Before"}
            </button>
          )}
          {!trial && !issue && <small role="status">Rendering on this Mac…</small>}
        </div>
        <div className="sv-nav">
          {group.length > 1 ? (
            <>
              <button
                aria-label="Previous example photo"
                disabled={busy || index === 0}
                onClick={() => go(index - 1)}
              >
                <ChevronLeft />
              </button>
              <select
                aria-label="Destination photo"
                value={index}
                disabled={busy}
                onChange={(e) => go(Number(e.target.value))}
              >
                {group.map((id, i) => (
                  <option key={id} value={i}>
                    {names.get(id)} · {i + 1} of {group.length}
                  </option>
                ))}
              </select>
              <button
                aria-label="Next example photo"
                disabled={busy || index === group.length - 1}
                onClick={() => go(index + 1)}
              >
                <ChevronRight />
              </button>
            </>
          ) : (
            <span>{names.get(frame)}</span>
          )}
        </div>
      </div>
      <div className="sv-aside">
        <div className="sv-options">
          <h3>{invalid ? "Choose a version" : "Version " + take + " of " + total}</h3>
          <div className="sv-rail" data-count={total} role="group" aria-label="Versions on this photo">
            {run.stack.takes.map((_, i) => {
              const n = i + 1,
                variant = results[n]?.trial
              return (
                <button
                  key={n}
                  aria-pressed={take === n}
                  aria-label={"Try version " + n}
                  disabled={busy}
                  onClick={() => {
                    if (invalidLeft) compare(-1)
                    else if (against === n && n !== take) compare(trial ? take : -1)
                    choose(n)
                    showBefore(false)
                  }}
                >
                  {variant ? (
                    <img alt="" src={jpeg(variant.proof)} />
                  ) : !versionMoves(run, n, locked) ? (
                    <LockKeyhole />
                  ) : results[n]?.issue ? (
                    <RefreshCw />
                  ) : null}
                  <span>{n}</span>
                </button>
              )
            })}
          </div>
          <label className="sv-compare">
            Compare with
            <select
              aria-label="Compare with"
              value={against}
              onChange={(e) => {
                compare(Number(e.target.value))
                showBefore(false)
                move(50)
              }}
              disabled={busy}
            >
              {invalidLeft && (
                <option value={against} disabled>
                  Choose version
                </option>
              )}
              <option value={-1}>Off</option>
              <option value={0}>Current edit</option>
              {run.stack.takes.map(
                (_, i) =>
                  i + 1 !== take && (
                    <option key={i} value={i + 1} disabled={!results[i + 1]?.trial}>
                      Version {i + 1}
                    </option>
                  ),
              )}
            </select>
          </label>
          {!issue && waiting && trial && (
            <p role="status">
              {results[against]?.issue ||
                (!versionMoves(run, against, locked)
                  ? "Comparison protected. Choose another version."
                  : "Preparing the comparison…")}
            </p>
          )}
          {readout &&
            (readout.length ? (
              <details>
                <summary>
                  {readout.map(([k, n]) => preference(k, n)).join(" · ")}
                  {difference && <small> vs. version {against}</small>}
                </summary>
                <p>{readout.map(([k, n]) => preference(k, n, true)).join(" · ")}</p>
              </details>
            ) : (
              <p role="status">These versions make the same changes on this photo.</p>
            ))}
          {group.length < picker.target.ids.length && <p>The source photo stays unchanged.</p>}
        </div>
        <div className="sb-bottom">
          {picker.target.part === "all" ? (
            <PartPicker part={part} choose={setPart} base={held} disabled={busy} />
          ) : (
            <strong>{part === "light" ? "Light only" : "Color only"}</strong>
          )}
          {!!locked.length && (
            <p>
              <LockKeyhole />
              Keep {heldNames(locked)}
            </p>
          )}
          {(error || issue) && (
            <p role="alert">
              {error || issue}{" "}
              {error ? (
                <button onClick={reload}>Refresh</button>
              ) : selected?.issue || results[against]?.issue ? (
                <button onClick={() => retry((n) => n + 1)}>Retry</button>
              ) : null}
            </p>
          )}
          {showVersions && (
            <button
              className="sv-by-photo"
              disabled={!!issue || !!error || !trial || busy || waiting}
              onClick={() => review(true)}
            >
              Choose a version per photo <ChevronRight size={14} />
            </button>
          )}
          <button
            className="sb-preview"
            disabled={!!issue || !!error || !trial || busy || waiting}
            onClick={() => review()}
          >
            {busy ? "Preparing preview…" : "Preview " + asCount(group.length)}
          </button>
        </div>
      </div>
    </div>
  )
}
