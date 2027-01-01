import {StudioAgents} from "../components/StudioAgents.tsx"
import { useCallback, useEffect, useState } from "react"
import { Link, useLocation, useNavigate } from "react-router-dom"
import {
  ArrowUp,
  ArrowUpRight,
  Check,
  ChevronRight,
  FolderOpen,
  Plus,
  RefreshCcw,
  Sparkles,
  Undo2,
  X,
} from "lucide-react"
import { api, cancelJob, previewUrl, renderUrl, waitJob, type Shoot } from "../lib/api.ts"
import { choosePhotoFolder } from "../lib/folders.ts"
import { useKey, askStudio } from "../lib/providerSession.ts"
import "../styles/assistant.css"

import {
  type Frame,
  type Story,
  type Summary,
  type Library,
  type Draft,
  type Plan,
  type Session,
  type Rule,
  type Flows,
  type Proof,
  type RunAction,
  tabs,
  labels,
  scopes,
  steps,
  post,
  refUrl,
  storyUrl,
  asCount,
} from "../lib/studioTools.ts"

function Count({ value, set }: { value: number; set: (v: number) => void }) {
  return (
    <label>
      Photos{" "}
      <input
        type="number"
        min={1}
        max={100}
        aria-label="Story length"
        value={value || ""}
        onChange={(e) => set(Number(e.target.value))}
      />
    </label>
  )
}

export default function Assistant() {
  const location = useLocation()
  const [shoots, setShoots] = useState<Shoot[]>()
  const [sid, select] = useState<string>(location.state?.shoot || "")
  const [error, fail] = useState("")
  useEffect(() => {
    let stopped = false
    api<{ shoots: Shoot[] }>("/shoots")
      .then(({ shoots }) => {
        if (stopped) return
        setShoots(shoots)
        select((s) => (shoots.some((item) => item.id === s) ? s : shoots[0]?.id || ""))
      })
      .catch((e) => fail(e.message))
    return () => {
      stopped = true
    }
  }, [])
  if (error) return <p role="alert">{error}</p>
  if (!shoots) return <p role="status">Opening assistant…</p>
  return <Desk key={sid + location.key} sid={sid} select={select} shoots={shoots} />
}

function Desk({ sid, select, shoots }: { sid: string; select: (s: string) => void; shoots: Shoot[] }) {
  const location = useLocation()
  const onboarding = !!location.state?.onboarding
  const key = useKey()
  const [tab, show] = useState(
    location.state?.proposal?.intent || new URLSearchParams(location.search).get("tab") || "coverage",
  )
  const [prompt, write] = useState<string>(location.state?.ask || "")
  const [cloud, allow] = useState(false)
  const [plan, setPlan] = useState<Plan | undefined>(location.state?.proposal)
  const [busy, working] = useState("")
  const [error, fail] = useState("")
  const [info, summarize] = useState<Summary>()
  const [story, display] = useState<Story>()
  const [library, store] = useState<Library>()
  const [flows, configure] = useState<Flows>()
  const [agents, connect] = useState<Session>()
  const [frame, focus] = useState<string>(location.state?.frame || "")
  const [rev, refresh] = useState(0)
  const current =
    info?.frames.find((f) => f.id === frame) ??
    info?.frames.find((f) => f.edited && f.pick !== -1) ??
    info?.frames[0]
  const shoot = shoots.find((s) => s.id === sid)
  const update = useCallback(async () => {
    if (!sid) return
    const [i, s] = await Promise.all([
      api<Summary>("/studio/" + sid + "/summary"),
      api<Story>("/studio/" + sid + "/story"),
    ])
    summarize(i)
    display(s)
    refresh(Date.now())
  }, [sid])
  const poll = useCallback(async () => {
    const [a, f] = await Promise.all([api<Session>("/studio/agents"), api<Flows>("/studio/workflows")])
    connect(a)
    configure(f)
  }, [])
  useEffect(() => {
    let active = true
    void Promise.resolve()
      .then(async () => {
        if (active) await Promise.all([update(), poll(), api<Library>("/studio/looks").then(store)])
      })
      .catch((e) => {
        if (active) fail(e.message)
      })
    const watch = setInterval(() => {
      void poll().catch(() => {})
    }, 4500)
    return () => {
      active = false
      clearInterval(watch)
    }
  }, [update, poll])
  const run: RunAction = async (action, text = "Working…") => {
    if (busy) return
    fail("")
    working(text)
    try {
      await action()
    } catch (e) {
      fail(e instanceof Error ? e.message : String(e))
    } finally {
      working("")
    }
  }
  function open(next: string, proposal?: Plan) {
    fail("")
    show(next)
    setPlan(proposal)
  }
  const destinations: Record<string, [string, string]> = {
    profile: ["/review", "New portrait review"],
    import: ["/import", "Import photos"],
    styles: ["/styles", "Manage presets"],
    settings: ["/settings", "Open settings"],
    ...(sid
      ? {
          review: ["/shoots/" + sid + "/edit", "Review in editor"] as [string, string],
          finish: ["/shoots/" + sid + "/write", "Review Lightroom export"] as [string, string],
          retouch: ["/shoots/" + sid + "/retouch", "Retouch"] as [string, string],
          consistency: ["/shoots/" + sid + "/consistency", "Check consistency"] as [string, string],
        }
      : {}),
  }
  const route = plan && destinations[plan.intent]
  const picture = (id: string) =>
    info?.frames.find((f) => f.id === id)?.edited ? renderUrl(id, "after", rev) : previewUrl(id)
  const agent=agents?.active && agents.shoot===sid
  const nav=useNavigate()
  return (
    <div className="assistant" aria-busy={!!busy}>
      <header>
        <h1>{onboarding ? "Your Look Library" : "Studio assistant"}</h1>
        {shoot && !onboarding && (
          <select
            aria-label="Current shoot"
            value={sid}
            disabled={!!busy}
            onChange={(e) => select(e.target.value)}
          >
            {shoots.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        )}
      </header>
      {!onboarding && (
        <>
          <form
            className="ask"
            onSubmit={(event) => {
              event.preventDefault()
              run(async () => {
                const next: Plan = await askStudio(prompt, cloud)
                if(sid&&["point","mask","adjust","startFrame","group","advice","taste","starter","cull"].includes(next.intent)){
                  nav("/shoots/"+sid+"/cull?studio=full",{state:{studioRequest:{query:prompt,plan:{...next,target:current?.id},id:Date.now()}}})
                  return
                }
                open(Object.hasOwn(tabs, next.intent) ? next.intent : "coverage", next)
              }, "Planning…")
            }}
          >
            <Sparkles size={18} />
            <input
              aria-label="Ask Studio"
              placeholder="Ask about this shoot or describe a workflow…"
              maxLength={600}
              value={prompt}
              onChange={(e) => write(e.target.value)}
            />
            {key === "saved" || key === "session" ? (
              <label>
                <input type="checkbox" checked={cloud} onChange={(e) => allow(e.target.checked)} />
                OpenAI
              </label>
            ) : (
              <Link to="/settings?section=Providers">Connect AI</Link>
            )}
            <button
              className="primary"
              disabled={!prompt.trim() || !!busy}
              aria-label={cloud ? "Send question to OpenAI" : "Ask locally"}
            >
              <ArrowUp size={18} />
            </button>
          </form>
          {cloud && (
            <p>
              Only the text you enter goes to OpenAI when you send. Leave client details out. Provider rates
              may apply.
            </p>
          )}
          <nav aria-label="Assistant tools">
            {Object.entries(tabs).map(([id, label]) => (
              <button key={id} disabled={!!busy} aria-pressed={tab === id} onClick={() => open(id)}>
                {label}
                {id === "agents" && agent && agents.pending.length > 0 ? " · " + agents.pending.length : ""}
              </button>
            ))}
          </nav>
        </>
      )}
      {busy && (
        <p className="notice" role="status">
          {busy}
        </p>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {route && (
        <Link className="primary" to={route[0]}>
          {route[1]} <ArrowUpRight size={15} />
        </Link>
      )}
      {plan?.intent === "help" && (
        <p>
          I can check coverage, curate a story, adjust photos or prepare a card workflow. Try “Make this scene
          warmer.”
        </p>
      )}
      <fieldset disabled={!!busy} key={JSON.stringify(plan) || tab}>
        {tab === "coverage" && (
          <section>
            {info && shoot ? (
              <>
                <div className="line">
                  <h2>{shoot.name}</h2>
                  <span>
                    {asCount(info.total)} · {info.selected} shortlisted · {info.edited} edited ·{" "}
                    {info.rejected} rejected
                  </span>
                </div>
                <div className="strip">
                  {(story?.frames.length ? story.frames : info.frames).slice(0, 7).map((f) => (
                    <button
                      key={f.id}
                      onClick={() => {
                        focus(f.id)
                        open("proof" in f && f.proof ? "story" : "adjust")
                      }}
                    >
                      <img
                        src={"role" in f ? storyUrl(sid, f, picture(f.id)) : picture(f.id)}
                        alt={f.filename}
                      />
                    </button>
                  ))}
                </div>
                <div className="line actions">
                  <button className="primary" onClick={() => open("story")}>
                    {story?.frames.length ? "Review story" : "Build a story"} <ChevronRight size={15} />
                  </button>
                  <button onClick={() => open("adjust")}>Adjust photos</button>
                  <Link to={"/shoots/" + sid + "/cull"}>Cull</Link>
                  <Link to={"/shoots/" + sid + "/edit"}>Edit</Link>
                  <Link to={"/shoots/" + sid + "/write"}>Finish in Lightroom</Link>
                </div>
                <h3>Camera and lens coverage</h3>
                {info.pairs.map((p, i) => (
                  <div className="line ruled" key={i}>
                    <strong>{p.camera || "Unknown camera"}</strong>
                    <span>{p.lens || "Unknown lens"}</span>
                    <span>{asCount(p.count)}</span>
                  </div>
                ))}
              </>
            ) : (
              <Link className="primary" to="/import">
                Import a shoot
              </Link>
            )}
          </section>
        )}
        {!sid && (tab === "story" || tab === "adjust") && (
          <Link className="primary" to="/import">
            Import photos first
          </Link>
        )}
        {tab === "story" && story && (
          <StoryPanel
            {...{ sid, story, picture, run, display, working, plan }}
            initialFrame={frame}
            edit={(id) => {
              focus(id)
              open("adjust")
            }}
          />
        )}
        {tab === "looks" && library && (
          <Looks
            {...{ library, store, run }}
            done={onboarding ? location.state.from : undefined}
            adjust={current ? () => open("adjust", { intent: "adjust", control: "match" }) : undefined}
          />
        )}
        {tab === "adjust" && info && current && library && (
          <Adjust {...{ sid, info, current, focus, run, picture, update, library, store, plan, working }} />
        )}
        {tab === "workflow" && flows && <Workflows {...{ flows, poll, run, plan }} />}
        {tab==="agents"&&agents&&<StudioAgents key={sid} sid={sid} name={shoot?.name} state={agents} onChange={connect} onReview={(p)=>nav("/shoots/"+sid+"/cull?studio=full",{state:{reviewAgent:p.id}})}/>}
      </fieldset>
    </div>
  )
}

function StoryPanel({
  sid,
  initialFrame,
  story,
  picture,
  run,
  display,
  working,
  plan,
  edit,
}: {
  sid: string
  initialFrame: string
  story: Story
  picture: (id: string) => string
  run: RunAction
  display: (s: Story) => void
  working: (s: string) => void
  plan?: Plan
  edit: (id: string) => void
}) {
  const [count, set] = useState(plan?.count ?? 40)
  const [index, select] = useState(() =>
    Math.max(
      0,
      story.frames.findIndex((f) => f.id === initialFrame),
    ),
  )
  const [filter, search] = useState("")
  const active = story.frames[index]
  const [replace, confirm] = useState(false)
  const change = (action: string, other?: string) =>
    run(async () => {
      const result = await post<Story>(sid + "/story", {
        action,
        version: story.version,
        old: active?.id,
        new: other,
      })
      display(result)
      search("")
      select(
        other
          ? Math.max(
              0,
              result.frames.findIndex((f) => f.id === other),
            )
          : 0,
      )
    })
  return (
    <section>
      <div className="line">
        <h2>{active ? story.frames.length + " photographs" : "Tell the story"}</h2>
        <Count value={count} set={set} />
        <button
          className="primary"
          disabled={!Number.isInteger(count) || count < 1 || count > 100}
          onClick={() => {
            if (active && !replace) {
              confirm(true)
              return
            }
            run(async () => {
              const { job_id } = await post<{ job_id: string }>(sid + "/story", {
                action: "build",
                count,
                version: story.version,
              })
              await waitJob(job_id, (j) => working(j.message || "Considering the shoot…"))
              display(await api<Story>("/studio/" + sid + "/story"))
              select(0)
              confirm(false)
              search("")
            }, "Reading previews on this Mac…")
          }}
        >
          {active ? (replace ? "Replace story" : "Rebuild") : "Build story"}
        </button>
        {replace && <button onClick={() => confirm(false)}>Cancel</button>}
        {story.canUndo && (
          <button onClick={() => change("undo")}>
            <Undo2 size={15} />
            Undo swap
          </button>
        )}
      </div>
      {replace ? (
        <p>
          Replacing the story clears its swap history.{" "}
          {story.edition && "A new draft uses catalog previews instead of saved proofs. "}Photo flags and
          edits stay the same.
        </p>
      ) : (
        <p>
          {active
            ? story.seen +
              " considered · " +
              story.eligible +
              " eligible · " +
              story.vision +
              " analyzed with Apple Vision · " +
              story.missing +
              " unavailable. Categories are estimates."
            : "Build a chronological draft from this shoot. Rejected frames stay out. Ratings and edits stay as they are."}
        </p>
      )}
      {active && (
        <>
          <div className="feature">
            <div
              className="stage"
              role="group"
              aria-label="Story viewer"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                  e.preventDefault()
                  select(
                    Math.max(0, Math.min(story.frames.length - 1, index + (e.key === "ArrowRight" ? 1 : -1))),
                  )
                }
              }}
            >
              <img src={storyUrl(sid, active, picture(active.id))} alt={active.filename} />
              <button aria-label="Previous photo" disabled={!index} onClick={() => select(index - 1)}>
                ‹
              </button>
              <button
                aria-label="Next photo"
                disabled={index === story.frames.length - 1}
                onClick={() => select(index + 1)}
              >
                ›
              </button>
            </div>
            <div>
              <small>
                {index + 1} / {story.frames.length}
              </small>
              <h3>{active.filename}</h3>
              <p>
                {story.edition && story.edition + " proof · "}
                {active.role}
              </p>
              <button onClick={() => edit(active.id)}>
                {story.edition ? "Open catalog edit" : "Adjust this photo"} <ArrowUpRight size={15} />
              </button>
              {active.alternates.length > 0 && (
                <>
                  <h3>Swap with a nearby frame</h3>
                  <div className="near">
                    {active.alternates.map((f) => (
                      <button
                        key={f.id}
                        title={"Swap with " + f.filename}
                        onClick={() => change("swap", f.id)}
                      >
                        <img src={storyUrl(sid, f, picture(f.id))} alt={f.filename} />
                      </button>
                    ))}
                  </div>
                </>
              )}
              {story.feedback > 0 && <p>{story.feedback} swaps saved to this story only.</p>}
            </div>
          </div>
          <input
            className="find"
            type="search"
            placeholder="Find a moment, setting or filename"
            value={filter}
            onChange={(e) => search(e.target.value)}
          />
          <div className="tiles">
            {story.frames.map(
              (f, i) =>
                [f.role, f.filename, ...f.tags]
                  .join(" ")
                  .toLowerCase()
                  .includes(filter.trim().toLowerCase()) && (
                  <button
                    key={f.id}
                    aria-pressed={active.id === f.id}
                    onClick={() => select(i)}
                    title={f.filename}
                  >
                    <img loading="lazy" src={storyUrl(sid, f, picture(f.id))} alt={f.filename} />
                    <small>
                      {i + 1} · {f.role}
                    </small>
                  </button>
                ),
            )}
          </div>
        </>
      )}
    </section>
  )
}

function Looks({
  library,
  store,
  run,
  done,
  adjust,
}: {
  library: Library
  store: (v: Library) => void
  run: RunAction
  done?: string
  adjust?: () => void
}) {
  const [url, write] = useState("")
  const [draft, stage] = useState<Draft>()
  const [chosen, choose] = useState<string[]>([])
  const [reset, confirm] = useState(false)
  function change(action: string, ids: string[] = []) {
    run(async () => {
      store(
        await post<Library>("looks", {
          action,
          ids,
          version: library.version,
          ticket: action === "add" ? draft?.ticket : undefined,
        }),
      )
      confirm(false)
      stage(undefined)
      choose([])
    })
  }
  const known = new Set(library.photos.map((p) => p.id))
  return (
    <section>
      <h2>Start with a portfolio</h2>
      <p>
        Use a public page you have permission to import. This Mac contacts the website and its image hosts.
        Select finished photographs that feel like your work.
      </p>
      <form
        className="line"
        onSubmit={(event) => {
          event.preventDefault()
          run(async () => {
            stage(undefined)
            choose([])
            stage(await post<Draft>("discover", { url }))
          }, "Finding photographs…")
        }}
      >
        <input
          className="wide"
          aria-label="Portfolio website"
          autoComplete="off"
          value={url}
          onChange={(e) => {
            write(e.target.value)
            stage(undefined)
            choose([])
          }}
          placeholder="https://yourstudio.com/weddings"
          maxLength={2048}
        />
        <button className="primary" disabled={!url.trim()}>
          Find photos
        </button>
      </form>
      {draft ? (
        <>
          <div className="line">
            <h3>
              {draft.photos.length} found · {chosen.length} chosen
            </h3>
            <button
              onClick={() => {
                stage(undefined)
                choose([])
              }}
            >
              Cancel
            </button>
            <button className="primary" disabled={!chosen.length} onClick={() => change("add", chosen)}>
              Add to library
            </button>
          </div>
          <div className="tiles">
            {draft.photos.map((p, i) => (
              <button
                key={p.id}
                aria-pressed={chosen.includes(p.id)}
                disabled={known.has(p.id)}
                onClick={() =>
                  choose((prev) => (prev.includes(p.id) ? prev.filter((v) => v !== p.id) : prev.concat(p.id)))
                }
              >
                <img src={refUrl(p.id, draft.ticket)} alt={"Portfolio photograph " + (i + 1)} />
                {(known.has(p.id) || chosen.includes(p.id)) && (
                  <i>
                    <Check size={14} />
                  </i>
                )}
              </button>
            ))}
          </div>
        </>
      ) : (
        <>
          <div className="line">
            <h3>My references · {library.photos.length}</h3>
            {library.canUndo && (
              <button onClick={() => change("undo")}>
                <Undo2 size={16} />
                Undo
              </button>
            )}
            {library.photos.length > 0 && (
              <button onClick={() => (reset ? change("reset") : confirm(true))}>
                {reset ? "Clear active set" : "Reset"}
              </button>
            )}
            {reset && <button onClick={() => confirm(false)}>Cancel</button>}
            {library.photos.length > 0 && adjust && (
              <button onClick={adjust}>
                Match a photo <ChevronRight size={14} />
              </button>
            )}
            {done && (
              <Link className="primary" to={done}>
                Continue setup
              </Link>
            )}
          </div>
          <p>
            Selected previews stay local. The library suggests brightness by comparing similar edits. Removing
            a reference keeps it in local undo history. Profiles never retrain here.
          </p>
          <div className="tiles">
            {library.photos.map((p, i) => (
              <figure key={p.id} title={p.page}>
                <img src={refUrl(p.id)} alt={"Reference " + (i + 1)} />
                <button aria-label={"Remove reference " + (i + 1)} onClick={() => change("remove", [p.id])}>
                  <X size={14} />
                </button>
                <small>
                  {p.page.replace(/^https?:[/][/]/, "").split("/")[0]}
                  {p.mono ? " · B&W" : ""}
                </small>
              </figure>
            ))}
          </div>
        </>
      )}
    </section>
  )
}

function Adjust({
  sid,
  info,
  current,
  focus,
  run,
  picture,
  update,
  library,
  store,
  plan,
  working,
}: {
  sid: string
  info: Summary
  current: Frame
  focus: (id: string) => void
  run: RunAction
  picture: (id: string) => string
  update: () => Promise<void>
  library: Library
  store: (v: Library) => void
  plan?: Plan
  working: (s: string) => void
}) {
  const [control, choose] = useState(plan?.control || "Exposure2012")
  const [scope, select] = useState(plan?.scope || "frame")
  const limit = info.limits[control] || 1
  const [value, set] = useState(Math.min(limit, Math.max(-limit, plan?.delta ?? 0.2)))
  const [proof, display] = useState<Proof>()
  const [notice, notify] = useState("")
  const match = control === "match"
  const frame = current.id
  const sample = control === "Exposure2012" ? 0.01 : 1
  const clear = () => {
    display(undefined)
    notify("")
  }
  function commit(action: "apply" | "undo", token: string) {
    run(async () => {
      const result = await post<{ count: number }>(sid + "/adjust", { action, token, confirm: true })
      clear()
      await update()
      notify((action === "apply" ? "Updated " : "Restored ") + asCount(result.count) + " in this catalog.")
    })
  }
  return (
    <section>
      <div className="line">
        <h2>Adjust photos</h2>
        <select
          aria-label="Example photo"
          value={frame}
          onChange={(e) => {
            clear()
            focus(e.target.value)
          }}
        >
          {info.frames.map((f) => (
            <option key={f.id} value={f.id}>
              {f.filename}
              {f.edited ? " · Edited" : ""}
            </option>
          ))}
        </select>
        {info.undo && (
          <button onClick={() => commit("undo", info.undo!.token)}>
            <Undo2 size={16} />
            Undo {asCount(info.undo.count)}
          </button>
        )}
      </div>
      {notice && <p role="status">{notice}</p>}
      <div className="comparison">
        <figure>
          <img src={picture(frame)} alt="Current" />
          <figcaption>Current {proof && Number(proof.before.toFixed(2))}</figcaption>
        </figure>
        {proof && (
          <figure>
            <img src={"data:image/jpeg;base64," + proof.proof} alt="Proposed edit" />
            <figcaption>Proposed · {proof.after}</figcaption>
          </figure>
        )}
      </div>
      {current.edited ? (
        <>
          <div className="line">
            <select
              aria-label="Adjustment"
              value={control}
              onChange={(e) => {
                clear()
                choose(e.target.value)
                set(e.target.value === "Exposure2012" ? 0.2 : e.target.value === "Temperature" ? 200 : 4)
              }}
            >
              {Object.keys(labels).map((k) => (
                <option value={k} key={k}>
                  {labels[k]}
                </option>
              ))}
            </select>
            {!match && (
              <>
                <input
                  type="range"
                  aria-label="Amount"
                  min={-limit}
                  max={limit}
                  step={sample}
                  value={value}
                  onChange={(e) => {
                    clear()
                    set(+e.target.value)
                  }}
                />
                <output>
                  {value > 0 ? "+" : ""}
                  {value}
                  {control === "Exposure2012" ? " EV" : control === "Temperature" ? " K" : ""}
                </output>
              </>
            )}
            <select
              aria-label="Apply to"
              value={scope}
              onChange={(e) => {
                clear()
                select(e.target.value)
              }}
            >
              {Object.entries(scopes).filter(([k])=>k!=="group").map(([k, l]) => (
                <option key={k} value={k}>
                  {l}
                </option>
              ))}
            </select>
            {proof ? (
              <button className="primary" onClick={() => commit("apply", proof.token)}>
                Apply to {asCount(proof.count)}
              </button>
            ) : (
              <button
                className="primary"
                disabled={match ? !library.photos.length : !value}
                onClick={() =>
                  run(
                    async () =>
                      display(
                        await post<Proof>(sid + "/adjust", {
                          action: "preview",
                          scope,
                          frame,
                          control,
                          delta: value,
                        }),
                      ),
                    "Checking each photo and rendering the example…",
                  )
                }
              >
                Preview
              </button>
            )}
          </div>
          {proof ? (
            <>
              <p>
                {proof.weak ? "Limited evidence. Check this small change carefully. " : ""}
                {proof.count} of {proof.total} will change.{" "}
                {Object.entries(proof.skipped)
                  .filter(([, n]) => n > 0)
                  .map(([k, v]) => v + " " + k)
                  .join(" · ")}{" "}
                Undo restores the most recent change.
              </p>
              {proof.references && (
                <div className="strip">
                  {proof.references.map((r, i) => (
                    <img src={refUrl(r)} key={r} alt={"Matched reference " + (i + 1)} />
                  ))}
                </div>
              )}
              <details>
                <summary>Review affected files</summary>
                <p>
                  {info.frames
                    .filter((f) => proof.frames.includes(f.id))
                    .map((f) => f.filename)
                    .join(" · ")}
                </p>
              </details>
            </>
          ) : (
            <p>
              {match
                ? "Match exposure individually to similar references. Weak matches stay out of batch edits. "
                : "Relative changes preserve differences between frames. "}
              Imported recipes, manual slider changes, locks and rejected frames stay protected. No sidecars
              are written.
            </p>
          )}
          <div className="line actions">
            <button
              onClick={() =>
                run(async () => {
                  const next = await post<Library>(sid + "/reference", { version: library.version, frame })
                  store(next)
                  clear()
                  notify(
                    next.version === library.version
                      ? "Already in your Look Library."
                      : "Saved as a local reference.",
                  )
                })
              }
            >
              <Plus size={15} />
              Save as a reference
            </button>
            <Link to={"/shoots/" + sid + "/edit/" + frame}>
              Open editor <ArrowUpRight size={14} />
            </Link>
            <Link to={"/shoots/" + sid + "/write"}>Finish in Lightroom</Link>
          </div>
        </>
      ) : (
        <div className="line">
          <p>Start with a local edit on this photo before adjusting it.</p>
          <button
            className="primary"
            disabled={current.pick === -1 || !!current.misfire}
            onClick={() =>
              run(async () => {
                const { job_id } = await api<{ job_id: string }>("/shoots/" + sid + "/edit", {
                  method: "POST",
                  body: JSON.stringify({ frame_ids: [frame], unedited_only: true }),
                })
                await waitJob(job_id, (j) => working(j.message || "Editing…"))
                await update()
              })
            }
          >
            Edit this photo
          </button>
        </div>
      )}
    </section>
  )
}

export function Workflows({
  flows,
  poll,
  run,
  plan,
}: {
  flows: Flows
  poll: () => Promise<void>
  run: RunAction
  plan?: Plan
}) {
  const [mode, set] = useState(plan?.mode || "edit-story")
  const [count, length] = useState(plan?.count || 40)
  const [name, write] = useState("")
  const [disks, choose] = useState<string[]>(["", "", ""])
  const [proof, show] = useState<Rule>()
  const state = flows.state
  const spec = { source: disks[0], destinations: disks.slice(1), count, mode }
  const status = state.status
  function act(action: string, extra: object = {}) {
    run(async () => {
      await post("workflows", {
        ...spec,
        action,
        revision: state.revision,
        stamp: proof?.stamp,
        confirm: true,
        ...extra,
      })
      show(undefined)
      write("")
      await poll()
    })
  }
  return (
    <section>
      <h2>Card to gallery</h2>
      {status !== "idle" && (
        <div className="notice">
          <strong>
            {status} · {steps[state.config?.mode || ""]}
          </strong>
          <p>{state.note}</p>
          {state.shoot && <Link to={"/shoots/" + state.shoot + "/cull"}>Open shoot</Link>}
          {status === "running" ? (
            <button
              onClick={() =>
                run(async () => {
                  if (state.job) await cancelJob(state.job)
                  await poll()
                })
              }
            >
              Stop workflow
            </button>
          ) : (
            <button onClick={() => act("disable")}>
              {status === "armed" || status === "waiting" ? "Disable" : "Dismiss"}
            </button>
          )}
        </div>
      )}
      <p>
        Verify two independent copies first. Studio imports from the primary copy. Editing uses the starter
        profile. Nothing is written back to the card.
      </p>
      <fieldset disabled={["running", "armed", "waiting"].includes(status)}>
        {flows.recipes.map((r) => (
          <div key={r.id} className="line ruled">
            <button
              onClick={() => {
                set(r.mode)
                length(r.count)
                show(undefined)
              }}
            >
              {r.name} <ChevronRight size={14} />
            </button>
            <span>
              {steps[r.mode]} {r.mode.includes("story") && "· " + asCount(r.count)}
            </span>
            <button aria-label={"Remove " + r.name} onClick={() => act("remove", { id: r.id })}>
              <X size={14} />
            </button>
          </div>
        ))}
        <div className="line">
          <select
            aria-label="Workflow steps"
            value={mode}
            onChange={(e) => {
              set(e.target.value)
              show(undefined)
            }}
          >
            {Object.entries(steps).map(([value, title]) => (
              <option key={value} value={value}>
                {title}
              </option>
            ))}
          </select>
          {mode.includes("story") && (
            <Count
              value={count}
              set={(v) => {
                length(v)
                show(undefined)
              }}
            />
          )}
          <input
            aria-label="Workflow name"
            placeholder="Workflow name"
            value={name}
            maxLength={50}
            onChange={(e) => write(e.target.value)}
          />
          <button disabled={!name.trim()} onClick={() => act("save", { name })}>
            Save steps
          </button>
        </div>
        <h3>For this run</h3>
        {(["source", "primary", "secondary"] as const).map((kind, i) => (
          <div className="line" key={kind}>
            <label>{["Card or folder", "Primary", "Second copy"][i]}</label>
            <input
              className="wide"
              aria-label={kind + " folder"}
              value={disks[i]}
              placeholder={i ? "Choose a separate drive" : "Choose DCIM to trigger on reconnect"}
              onChange={(e) => {
                choose(disks.map((v, j) => (i === j ? e.target.value : v)))
                show(undefined)
              }}
            />
            <button
              aria-label={"Browse " + kind}
              onClick={() =>
                run(async () => {
                  const { path } = await choosePhotoFolder(kind)
                  if (path) {
                    choose(disks.map((v, j) => (i === j ? path : v)))
                    show(undefined)
                  }
                })
              }
            >
              <FolderOpen size={16} />
            </button>
          </div>
        ))}
        {proof ? (
          <>
            <p>
              {proof.media} files · {proof.ignored} ignored · {steps[mode]}.{" "}
              {proof.card ? "Reconnect runs once with this exact card inventory while Studio is open." : ""}
            </p>
            <div className="line">
              <button className="primary" onClick={() => act("run")}>
                Verify copies and run
              </button>
              {proof.card && <button onClick={() => act("arm")}>Run once on reconnect</button>}
              <button onClick={() => show(undefined)}>Cancel</button>
            </div>
          </>
        ) : (
          <button
            className="primary"
            disabled={!disks.every((d) => d.trim())}
            onClick={() =>
              run(
                async () => show(await post<Rule>("workflows", { ...spec, action: "check" })),
                "Checking media and drive identities…",
              )
            }
          >
            <RefreshCcw size={15} />
            Review workflow
          </button>
        )}
      </fieldset>
    </section>
  )
}
