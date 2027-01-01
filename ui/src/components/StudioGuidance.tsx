import { levels, useGuidance, type Level } from "../lib/useGuidance.ts"
import { useEffect, useState } from "react"
import { api } from "../lib/api.ts"
import { post, changesFor, preference, type Plan, type Proof } from "../lib/studioTools.ts"
import "../styles/studio-guidance.css"

export function Guidance() {
  const { level, choose, error } = useGuidance()
  return (
    <div className="sy-level">
      <strong>How much help would you like?</strong>
      <div role="group" aria-label="Editing experience">
        {(Object.keys(levels) as Level[]).map((key) => (
          <button key={key} aria-pressed={level === key} onClick={() => void choose(key)}>
            {levels[key][0]}
          </button>
        ))}
      </div>
      <p role="status">{error || levels[level][1]}</p>
    </div>
  )
}
export type Tip = { text: string; control?: string; delta?: number; label?: string }
export function Consider({
  sid,
  frame,
  send,
  level,
  disabled,
}: {
  sid: string
  frame: string
  send: (q: string, p: Plan) => void
  level: Level
  disabled: boolean
}) {
  const [tip, set] = useState<Tip>()
  useEffect(() => {
    const request = new AbortController()
    const timer = setTimeout(
      () =>
        void api<Tip>("/studio/" + sid + "/next/" + frame, { signal: request.signal })
          .then((r) => {
            if (!request.signal.aborted) set(r)
          })
          .catch(() => {
            if (!request.signal.aborted) set({ text: "I couldn’t check the new photo yet. Try “What next?”" })
          }),
      320,
    )
    return () => {
      clearTimeout(timer)
      request.abort()
    }
  }, [sid, frame])
  if (!tip || (!tip.label && level !== "guided")) return null
  return (
    <div className="sy-consider">
      <strong>What to consider next</strong>
      <p>{tip.text}</p>
      {tip.label && (
        <button
          className="sy-link"
          disabled={disabled}
          onClick={() =>
            send(tip.label!, {
              intent: "adjust",
              target: frame,
              scope: "frame",
              control: tip.control,
              delta: tip.delta,
            })
          }
        >
          Preview · {tip.label}
        </button>
      )}
    </div>
  )
}

type Profile = { version: number; items: Record<string, { delta: number; when: number }> }
export function MyStyle({
  sid,
  send,
  frame,
  proof,
}: {
  sid: string
  send: (q: string, p: Plan) => void
  frame?: string
  proof?: Proof
}) {
  const [state, set] = useState<Profile>(),
    [error, fail] = useState(""),
    [busy, work] = useState(false)
  const [choice, select] = useState(""),
    [note, update] = useState("")
  const offered = proof ? changesFor(proof) : {}
  const path = sid + "/taste"
  useEffect(() => {
    void post<Profile>(path, { action: "read" })
      .then(set)
      .catch((e) => fail(e.message))
  }, [path])
  async function save(action: string, control?: string) {
    if (busy || !state) return
    work(true)
    fail("")
    update("")
    try {
      const next = await post<Profile>(path, {
        action,
        frame,
        confirm: true,
        version: state.version,
        token: proof?.token,
        control,
        delta: control ? offered[control] : undefined,
      })
      set(next)
      select("")
      update(
        action === "remember"
          ? "Saved for future previews."
          : action === "rollback"
            ? "Previous choices restored."
            : "No preferences active.",
      )
    } catch (e) {
      fail(e instanceof Error ? e.message : "Open your preferences again.")
    } finally {
      work(false)
    }
  }
  const values = Object.entries(state?.items || {})
  return (
    <section className="sy-taste" aria-label="My editing preferences">
      <strong>My style {state?.version ? " · v" + state.version : ""}</strong>
      {values.map(([k, v]) => (
        <div key={k}>
          {preference(k, v.delta, true)} <small>{new Date(v.when * 1000).toLocaleDateString()}</small>
        </div>
      ))}
      {!values.length && <p>Nothing saved yet.</p>}
      <small>
        Only on this Mac. Preview these changes when you want them. No automatic edits or training.
      </small>
      {state && Object.keys(offered).length > 0 && (
        <>
          <label>
            Remember one change from this edit
            <select aria-label="Preference to save" value={choice} onChange={(e) => select(e.target.value)}>
              <option value="">Choose a change</option>
              {Object.entries(offered).map(([k, n]) => (
                <option key={k} value={k}>
                  {preference(k, n, true)}
                </option>
              ))}
            </select>
          </label>
          {offered[choice] && (
            <button className="sy-primary" disabled={busy} onClick={() => void save("remember", choice)}>
              Save
              {state.items[choice]
                ? " instead of " + preference(choice, state.items[choice].delta, true)
                : " for later"}
            </button>
          )}
        </>
      )}
      {values.length > 0 && (
        <button
          className="sy-link"
          disabled={busy}
          onClick={() =>
            send("Preview my style", {
              intent: "adjust",
              scope: "frame",
              changes: Object.fromEntries(values.map(([k, v]) => [k, v.delta])),
              answer: "Your saved changes · v" + state?.version,
            })
          }
        >
          Preview on current photo
        </button>
      )}
      {state && state.version > 0 && (
        <button disabled={busy} onClick={() => void save("rollback")}>
          Restore previous style
        </button>
      )}
      {values.length > 0 && (
        <button disabled={busy} onClick={() => void save("reset")}>
          Reset preferences
        </button>
      )}
      {error && <span role="alert">{error}</span>}
      {note && <span role="status">{note}</span>}
    </section>
  )
}
