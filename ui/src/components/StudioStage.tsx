import { useEffect, useRef, useState, lazy, Suspense } from "react"
import {
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Columns2,
  Flag,
  ImagePlus,
  Images,
  MemoryStick,
  PanelRightOpen,
  Radio,
  RotateCcw,
  SlidersHorizontal,
  Star,
  Undo2,
  X,
} from "lucide-react"
import { api, previewUrl, renderUrl } from "../lib/api.ts"
import {
  post,
  scopes,
  storyUrl,
  asCount,
  type Proof,
  type Frame,
  type Summary,
  type Flows,
  type Plan,
  type Story,
  type Session,
  type RunAction,
} from "../lib/studioTools.ts"
import { StudioAgents } from "./StudioAgents.tsx"
import "../styles/studio-stage.css"

const Card = lazy(() => import("../pages/assistant.tsx").then((m) => ({ default: m.Workflows })))
export type Mode = "card" | "cull" | "edit" | "story" | "finish" | "agents"
type Props = {
  compareHost?: (element: HTMLDivElement | null) => void
  lock: (value: boolean) => void
  mark: (value: boolean) => void
  onApplied: (proof: Proof | undefined, id: string, undo: boolean) => void
  sid: string
  name?: string
  mode: Mode
  setMode: (m: Mode) => void
  info?: Summary
  story?: Story
  frame?: Frame
  choose: (id: string) => void
  send: (q: string, p?: Plan) => void
  refresh: () => Promise<unknown>
  changed: (ids: string[]) => Promise<void>
  revision: number
  previewFrame: (id: string) => void
  suggestion?: { proof: Proof; frame: string; previous: string; compareSaved?:boolean; against?: { id: number; url: string } }
  busy: boolean
  agents?: Session
  updateAgents: (s: Session) => void
  reviewAgent: (p: Plan) => void
  workflow?: Plan
  open: (link: string) => void
}
const tabs = [
  ["card", "Import", MemoryStick],
  ["cull", "Choose", Flag],
  ["edit", "Edit", SlidersHorizontal],
  ["story", "Story", Images],
  ["finish", "Lightroom", PanelRightOpen],
] as const
const everyday = [
  ["Exposure2012", "Brightness"],
  ["Temperature", "Warmth"],
  ["Vibrance", "Color"],
  ["Contrast2012", "Contrast"],
  ["Highlights2012", "Bright areas"],
  ["Shadows2012", "Dark areas"],
]
const more = [
  ["Tint", "Green to pink"],
  ["Texture", "Fine detail"],
  ["Clarity2012", "Crispness"],
  ["Saturation", "Color strength"],
]
type Values = Record<string, number>
function transform(v: Values) {
  const lum = 2 ** (v.Exposure2012 || 0)
  const color = 1 + ((v.Vibrance || 0) + (v.Saturation || 0)) / 100
  const tint = (v.Temperature || 0) / 800
  const contrast =
    1 +
    ((v.Contrast2012 || 0) +
      (v.Clarity2012 || 0) * 0.45 +
      (v.Texture || 0) * 0.2 +
      (v.Highlights2012 || 0) * 0.25 -
      (v.Shadows2012 || 0) * 0.25) /
      100
  return (
    "brightness(" +
    (lum + ((v.Highlights2012 || 0) + (v.Shadows2012 || 0)) / 570) +
    ") contrast(" +
    contrast +
    ") saturate(" +
    color +
    ") sepia(" +
    Math.abs(tint) * 0.18 +
    ") hue-rotate(" +
    ((tint < 0 ? -Math.abs(tint) * 15 : 0) - (v.Tint || 0) * 0.65) +
    "deg)"
  )
}
function Batch({ plan, open }: { plan?: Plan; open: (s: string) => void }) {
  const [flows, load] = useState<Flows>(),
    [error, fail] = useState(""),
    [busy, work] = useState("")
  async function poll() {
    load(await api<Flows>("/studio/workflows"))
  }
  useEffect(() => {
    const check = () => void poll().catch((e) => fail(e.message))
    check()
    const timer = setInterval(check, 3000)
    return () => clearInterval(timer)
  }, [])
  const run: RunAction = async (action, msg) => {
    if (busy) return
    fail("")
    work(msg || "Checking folders…")
    try {
      await action()
    } catch (e) {
      fail(e instanceof Error ? e.message : "Check your folders.")
    } finally {
      work("")
    }
  }
  return (
    <div className="assistant sc-import">
      <button className="sc-secondary" onClick={() => open("/import")}>
        <ImagePlus />
        Import a folder instead
      </button>
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert">{error}</p>}
      {flows && (
        <fieldset disabled={!!busy}>
          <Suspense fallback="Opening card tools…">
            <Card {...{ flows, poll, run, plan }} />
          </Suspense>
        </fieldset>
      )}
    </div>
  )
}

export function StudioStage(props: Props) {
  const {
    sid,
    name,
    mode,
    setMode,
    info,
    story,
    frame,
    choose,
    send,
    open,
    agents,
    updateAgents,
    reviewAgent,
    compareHost,
  } = props
  const [requestedFilter, setFilter] = useState("all")
  const allFrames = info?.frames || []
  const index = new Map(allFrames.map((f) => [f.id, f]))
  const filtered =
    mode === "cull" && requestedFilter !== "all"
      ? allFrames.filter((f) =>
          requestedFilter === "flagged"
            ? f.pick === 1
            : requestedFilter === "stars"
              ? f.rating === 5
              : f.edited,
        )
      : allFrames
  // A photo opened from the chat remains visible even outside the active filter.
  const filter =
    mode === "cull" && filtered.length && frame && !filtered.some((f) => f.id === frame.id)
      ? "all"
      : requestedFilter
  const batch =
    mode === "edit" && props.suggestion?.proof.samples?.length && frame?.id === props.suggestion.frame
      ? new Set(props.suggestion.proof.frames)
      : undefined
  const frames = batch
    ? Array.from(batch).flatMap(id => index.get(id) ?? [])
    : mode === "story" && story?.frames.length
      ? story.frames.map((f) => index.get(f.id)).filter((f): f is Frame => !!f)
      : filter === "all"
        ? allFrames
        : filtered
  const pos = Math.max(
    0,
    frames.findIndex((f) => f.id === frame?.id),
  )
  const current = frames[pos]
  const [scope, group] = useState("shortlist")
  const [notice, inform] = useState("")
  const [saving, setSaving] = useState(false)
  function save(s: boolean) {
    setSaving(s)
    props.lock(s)
  }
  const [draft, setDraft] = useState(false)
  function mark(s: boolean) {
    setDraft(s)
    props.mark(s)
  }
  const step = (m: Mode) => {
    if (saving || props.busy) return
    if (draft) {
      inform("Apply or reset your changes before switching.")
      return
    }
    inform("")
    if (current && current.id !== frame?.id) choose(current.id)
    if (m === "story" && story?.frames.length && !story.frames.some((f) => f.id === frame?.id))
      choose(story.frames[0].id)
    if (m === "cull") setFilter("all")
    setMode(m)
  }
  const focus = (id: string) => {
    if (saving || props.busy) return
    if (draft) {
      inform("Apply or reset your changes before changing photos.")
      return
    }
    inform("")
    if (batch) {
      if (id !== current?.id) props.previewFrame(id)
      return
    }
    choose(id)
  }
  const selected = mode === "story" ? story?.frames.find((f) => f.id === current?.id) : undefined
  function source(row: Frame, thumbnail = false) {
    const target = thumbnail
      ? previewUrl(row.id)
      : row.edited
        ? renderUrl(row.id, "after", props.revision)
        : previewUrl(row.id)
    const item = mode === "story" ? story?.frames.find((f) => f.id === row.id) : undefined
    return item ? storyUrl(sid, item, target) : target
  }
  async function flag(changes: object) {
    if (saving || props.busy || !current) return
    save(true)
    try {
      await api("/frames/" + current.id + "/flag", { method: "POST", body: JSON.stringify(changes) })
      await props.refresh()
      window.dispatchEvent(new CustomEvent("studio:flags", { detail: { shoot: sid } }))
    } catch (e) {
      inform(e instanceof Error ? e.message : "Reopen the shoot.")
    } finally {
      save(false)
    }
  }
  const start = Math.max(0, Math.min(pos - 8, frames.length - 17))
  const ordered = frames.slice(start, start + 17)
  const stages = mode === "card" || mode === "agents" || mode === "finish" || !current
  return (
    <section
      className="sc"
      aria-label="Studio workspace"
      onKeyDown={(e) => {
        if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || stages) return
        const i = e.key === "ArrowLeft" ? pos - 1 : e.key === "ArrowRight" ? pos + 1 : -1
        if (i >= 0 && frames[i]) {
          e.preventDefault()
          focus(frames[i].id)
        }
      }}
    >
      <header className="sc-top" data-tauri-drag-region="deep">
        <div className="sc-shoot" title={name}>
          {name || "Studio"}
        </div>
        <nav aria-label="Shoot workflow">
          {tabs.map(([id, label, Icon]) => (
            <button
              key={id}
              disabled={!sid && id !== "card"}
              onClick={() => step(id)}
              aria-pressed={mode === id}
              title={label}
            >
              <Icon />
              {label}
            </button>
          ))}
        </nav>
        <button
          title="External agents"
          aria-label="MCP agents"
          className="sc-mcp"
          data-active={agents?.active}
          aria-pressed={mode === "agents"}
          onClick={() => step("agents")}
        >
          <Radio />
          MCP
        </button>
      </header>
      {mode==="cull" && <div ref={compareHost} className="sc-compare-host" />}
      {notice && (
        <button className="sc-note" role="status" onClick={() => inform("")}>
          {notice}
          <X />
        </button>
      )}
      {stages ? (
        <div className="sc-pane">
          {mode === "card" ? (
            <Batch plan={props.workflow} open={open} />
          ) : mode === "agents" ? (
            agents && (
              <StudioAgents
                sid={sid}
                name={name}
                state={agents}
                onChange={updateAgents}
                onReview={reviewAgent}
              />
            )
          ) : mode === "finish" && info ? (
            <section className="sc-finish">
              <small>{name}</small>
              <h2>Finish in Lightroom</h2>
              <div className="sc-samples">
                {(story?.frames.length ? story.frames.slice(0, 4) : allFrames.slice(0, 4)).map((f) => (
                  <img
                    key={f.id}
                    alt={f.filename}
                    src={"role" in f ? storyUrl(sid, f, previewUrl(f.id)) : previewUrl(f.id)}
                  />
                ))}
              </div>
              <p>
                {asCount(info.edited)} edited in this catalog. Save the settings beside each original so you
                can continue editing in Lightroom.
              </p>
              {story?.edition && (
                <p>Story proofs show {story.edition}. This step uses the separate catalog edits.</p>
              )}
              <label>
                Include
                <select value={scope} onChange={(e) => group(e.target.value)}>
                  {["shortlist", "story", "stars", "shoot"].map((k) => (
                    <option key={k} value={k}>
                      {scopes[k]}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="sc-primary"
                onClick={() =>
                  send("Check " + scopes[scope].toLowerCase() + " for Lightroom", { intent: "finish", scope })
                }
              >
                Check for existing edits
              </button>
              <button className="sc-secondary" onClick={() => open("/shoots/" + sid + "/write")}>
                Review files and catalog conflicts
              </button>
            </section>
          ) : (
            <section className="sc-empty">
              <h2>{info ? "No photos here yet" : "Opening your shoot…"}</h2>
              {info && <button onClick={() => step("cull")}>See all photos</button>}
            </section>
          )}
        </div>
      ) : (
        <>
          <div className="sc-meta">
            <div>
              <strong>{current.filename}</strong>
              <small>
                {batch
                  ? "Preview · " + frames.length + " chosen"
                  : mode === "edit" && current.id === props.suggestion?.frame
                    ? "Unsaved preview"
                    : selected && story?.edition
                      ? story.edition + " proof"
                      : current.edited
                        ? "Current edit"
                        : "Original preview"}
              </small>
            </div>
            {mode === "cull" ? (
              <>
                <select
                  aria-label="Show photos"
                  value={filter}
                  onChange={(e) => {
                    const k = e.target.value
                    setFilter(k)
                    const f = allFrames.find(
                      (r) =>
                        k === "all" ||
                        (k === "stars" ? r.rating === 5 : k === "flagged" ? r.pick === 1 : r.edited),
                    )
                    if (f) choose(f.id)
                  }}
                >
                  <option value="all">All {allFrames.length}</option>
                  <option value="flagged">Flagged {info?.selected}</option>
                  <option value="stars">Five stars</option>
                  <option value="edited">Edited {info?.edited}</option>
                </select>
                <button
                  onClick={() => send("Help me choose the best photos", { intent: "cull", scope: "shoot" })}
                >
                  {filter === "all" ? "Auto cull" : "Cull whole shoot"}
                </button>
                <button
                  onClick={() => send("Edit my flagged photos", { intent: "starter", scope: "shortlist" })}
                >
                  Edit flagged
                </button>
              </>
            ) : mode === "story" ? (
              <>
                <button
                  onClick={() =>
                    send(story?.frames.length ? "Rebuild a 40-photo story" : "Build a 40-photo story", {
                      intent: "story",
                      count: 40,
                    })
                  }
                >
                  {story?.frames.length ? "Rebuild" : "Build story"}
                </button>
                {selected && (
                  <button onClick={() => send("Why is this photo in my story?", { intent: "storyFrame" })}>
                    Compare nearby
                  </button>
                )}
              </>
            ) : (
              <small>
                {current.camera} · {current.lens}
              </small>
            )}
          </div>
          <div className="sc-surface" tabIndex={0} aria-label="Photo viewer">
            {mode === "edit" && current.edited ? (
              <Live
                key={
                  current.id + (props.suggestion?.frame === current.id ? props.suggestion.proof.token + (props.suggestion.against?.id ?? (props.suggestion.compareSaved ? "saved" : "")) : "")
                }
                row={current}
                source={source(current)}
                {...{ props, mark, save, saving }}
              />
            ) : (
              <>
                <div className="sc-image">
                  <img src={source(current)} alt={current.filename} />
                </div>
                <div className="sc-quick">
                  {mode === "cull" ? (
                    <>
                      <button
                        title="Reject"
                        aria-label="Reject photo"
                        aria-pressed={current.pick === -1}
                        onClick={() => void flag({ pick: current.pick === -1 ? 0 : -1 })}
                      >
                        <X />
                      </button>
                      <div className="sc-stars">
                        {[1, 2, 3, 4, 5].map((n) => (
                          <button
                            key={n}
                            aria-label={n + " star" + (n === 1 ? "" : "s")}
                            onClick={() => void flag({ rating: current.rating === n ? 0 : n })}
                          >
                            <Star fill={current.rating >= n ? "currentColor" : "none"} />
                          </button>
                        ))}
                      </div>
                      <button
                        title="Flag"
                        aria-label="Flag photo"
                        aria-pressed={current.pick === 1}
                        onClick={() => void flag({ pick: current.pick === 1 ? 0 : 1 })}
                      >
                        <Flag fill={current.pick === 1 ? "currentColor" : "none"} />
                      </button>
                      <button onClick={() => step("edit")}>Edit photo</button>
                    </>
                  ) : mode === "edit" ? (
                    <>
                      <button
                        onClick={() =>
                          send("Start an edit for this photo", { intent: "startFrame", target: current.id })
                        }
                      >
                        Start this edit
                      </button>
                      <button
                        onClick={() =>
                          send("Edit all flagged photos", { intent: "starter", scope: "shortlist" })
                        }
                      >
                        Edit flagged photos
                      </button>
                    </>
                  ) : (
                    <>
                      <span>{selected?.role}</span>
                      <button onClick={() => step("edit")}>
                        {story?.edition ? "Open in Edit" : "Edit photo"}
                      </button>
                    </>
                  )}
                </div>
              </>
            )}
          </div>
          <div className="sc-bottom">
            <button
              disabled={pos === 0}
              aria-label="Previous frame"
              onClick={() => focus(frames[pos - 1].id)}
            >
              <ChevronLeft />
            </button>
            <div className="sc-strip" aria-label={batch ? "Reviewed photos" : "Photos"} role="group">
              {ordered.map((f) => (
                <button
                  key={f.id}
                  title={f.filename}
                  aria-label={"View frame " + f.filename}
                  aria-current={current.id === f.id}
                  onClick={() => focus(f.id)}
                >
                  <img alt="" src={source(f, true)} />
                </button>
              ))}
            </div>
            <button
              aria-label="Next frame"
              disabled={pos === frames.length - 1}
              onClick={() => focus(frames[pos + 1].id)}
            >
              <ChevronRight />
            </button>
            <small>
              {pos + 1} / {frames.length}
            </small>
          </div>
        </>
      )}
    </section>
  )
}

function Live({
  props,
  row,
  source,
  mark,
  save,
  saving,
}: {
  props: Props
  row: Frame
  source: string
  mark: (v: boolean) => void
  save: (s: boolean) => void
  saving: boolean
}) {
  const { sid, info, suggestion, changed, busy } = props
  const [values, set] = useState<Values>({})
  const [tab, advanced] = useState(false)
  const [scope, group] = useState("frame")
  const [proof, accept] = useState<{ key: string; data: Proof }>()
  const [error, fail] = useState("")
  const [compare, split] = useState(suggestion?.frame === row.id && !!(suggestion.against || suggestion.compareSaved))
  const [division, move] = useState(50)
  const [prior, peek] = useState(false)
  const [marked, overlay] = useState(false)
  const dirty = Object.values(values).some((v) => !!v)
  const request = JSON.stringify({
    action: "preview",
    frame: row.id,
    scope,
    changes: Object.fromEntries(Object.entries(values).filter(([, n]) => !!n)),
  })
  const queued = suggestion?.frame === row.id ? suggestion : undefined
  const latest = proof?.key === request ? proof.data : undefined
  const proposed = dirty ? latest : queued?.proof
  const against = dirty ? undefined : queued?.against
  const before = dirty ? source : against?.url ?? queued?.previous ?? source
  const running = useRef(false)
  const applied = useRef(false)
  const [note, report] = useState("")
  useEffect(() => {
    if (!dirty) return
    let live = true
    let timer: ReturnType<typeof setTimeout>
    async function run(retries = 0) {
      if (!live) return
      if (running.current) {
        timer = setTimeout(() => void run(retries), 60)
        return
      }
      running.current = true
      try {
        const result = await post<Proof>(sid + "/adjust", JSON.parse(request))
        if (live) {
          accept({ key: request, data: result })
          fail("")
        }
      } catch (e) {
        const message = e instanceof Error ? e.message : "Preview unavailable"
        if (live && /busy/i.test(message) && retries < 3) timer = setTimeout(() => void run(retries + 1), 180)
        else if (live) fail(message)
      } finally {
        running.current = false
      }
    }
    timer = setTimeout(() => void run(), 125)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [request, dirty, sid])
  function update(next: Values) {
    mark(Object.values(next).some(Boolean))
    set(next)
    fail("")
    accept(undefined)
    report("")
  }
  async function apply(undo = false) {
    const token = undo ? info?.undo?.token : latest?.token
    if (!token || applied.current) return
    applied.current = true
    save(true)
    try {
      const result = await post<{ count: number; frames?: string[] }>(sid + "/adjust", {
        action: undo ? "undo" : "apply",
        token,
        confirm: true,
      })
      update({})
      split(false)
      peek(false)
      await changed(result.frames || latest?.frames || [row.id])
      props.onApplied(latest, row.id, undo)
      report((undo ? "Restored " : "Updated ") + asCount(result.count))
    } catch (e) {
      fail(e instanceof Error ? e.message : "Reopen this photo.")
    } finally {
      applied.current = false
      save(false)
    }
  }
  const original = proposed || dirty ? before : previewUrl(row.id)
  const proposedUrl = proposed ? "data:image/jpeg;base64," + proposed.proof : before
  const comparison = compare && !prior
  return (
    <>
      <div className="sc-image sc-live">
        <img src={original} alt={against ? "Version " + against.id : "Before adjustment"} />
        <img
          alt={"Current preview of " + row.filename}
          src={proposedUrl}
          style={{
            opacity: prior ? 0 : 1,
            clipPath: comparison ? "inset(0 0 0 " + division + "%)" : undefined,
            filter: dirty && !latest && !error ? transform(values) : undefined,
          }}
        />
        {proposed?.mask && marked && !prior && (
          <img alt="Estimated area" src={"data:image/png;base64," + proposed.mask} />
        )}
        {comparison && (
          <>
            <i style={{ left: division + "%" }} />
            <input
              type="range"
              aria-label="Move comparison"
              value={division}
              min="0"
              max="100"
              onChange={(e) => move(+e.target.value)}
            />
          </>
        )}
        <div className="sc-compare">
          {proposed?.mask && (
            <button
              aria-pressed={marked}
              onClick={() => {
                split(false)
                peek(false)
                overlay(!marked)
              }}
            >
              Show area
            </button>
          )}
          <button onClick={() => peek(!prior)} aria-pressed={prior}>
            {prior ? "Show edit" : against ? "Version " + against.id : "Before"}
          </button>
          <button
            title="Compare"
            aria-label="Compare on canvas"
            aria-pressed={compare}
            onClick={() => {
              split(!compare)
              peek(false)
              overlay(false)
            }}
          >
            <Columns2 />
          </button>
        </div>
        {queued && !dirty && (comparison && (queued.proof.takes?.length ?? 0) > 1 ? (
          <div className="sc-take-split">
            <span>{against ? "Version " + against.id : "Saved edit"}</span>
            <span>Version {queued.proof.take}</span>
          </div>
        ) : (
          <div className="sc-label">
            {prior ? (against ? "Version " + against.id : "Saved edit") :
              (queued.proof.takes?.length ?? 0) > 1 ? "Version " + queued.proof.take : "Preview"}
          </div>
        ))}
      </div>
      {!queued && (
        <div className="sc-live-tools">
          <div className="sc-controls">
            <button aria-pressed={tab} onClick={() => advanced(!tab)}>
              {tab ? "Basics" : "More"}
            </button>
            <select
              disabled={saving || !!queued}
              aria-label="Adjust which photos"
              value={scope}
              onChange={(e) => {
                group(e.target.value)
                fail("")
                accept(undefined)
              }}
            >
              {Object.entries(scopes)
                .filter(([k]) => k !== "group")
                .map(([k, label]) => (
                  <option value={k} key={k}>
                    {label}
                  </option>
                ))}
            </select>
            <span role="status" title={error}>
              {error ||
                note ||
                (dirty && !latest
                  ? "Refining preview…"
                  : latest
                    ? latest.count + " of " + latest.total + " ready"
                    : queued
                      ? "Compare the suggestion"
                      : "")}
            </span>
            {dirty ? (
              <>
                <button
                  title="Reset adjustments"
                  aria-label="Reset adjustments"
                  disabled={saving}
                  onClick={() => update({})}
                >
                  <RotateCcw />
                </button>
                <button
                  className="sc-primary"
                  disabled={!!error || busy || saving || !latest}
                  onClick={() => void apply()}
                >
                  <CircleCheck />
                  {latest ? "Apply to " + asCount(latest.count) : "Apply"}
                </button>
              </>
            ) : (
              info?.undo && (
                <button disabled={busy || saving} onClick={() => void apply(true)}>
                  <Undo2 />
                  Undo {asCount(info.undo.count)}
                </button>
              )
            )}
          </div>
          <div className="sc-sliders">
            {(tab ? more : everyday).map(([key, label]) => {
              const max = info?.limits[key] ?? 1
              const value = values[key] || 0
              return (
                <label key={key} title={key === "Temperature" ? "Left is cooler, right is warmer" : label}>
                  <span>{label}</span>
                  <input
                    type="range"
                    aria-label={label}
                    min={-max}
                    max={max}
                    step={key === "Exposure2012" ? 0.01 : key === "Temperature" ? 10 : 1}
                    value={value}
                    disabled={busy || saving || !!queued}
                    onDoubleClick={() => update({ ...values, [key]: 0 })}
                    onChange={(e) => {
                      peek(false)
                      update({ ...values, [key]: Number(e.target.value) })
                    }}
                  />
                  <output>
                    {value > 0 ? "+" : ""}
                    {value || "0"}
                  </output>
                </label>
              )
            })}
          </div>
          {error && <p role="alert">{error}</p>}
        </div>
      )}
    </>
  )
}
