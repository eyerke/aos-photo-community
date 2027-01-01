import { previewUrl } from "../lib/api.ts"
import { useState } from "react"
import { Link } from "react-router-dom"
import { Check, Copy, Radio, Unplug, SlidersHorizontal, Images, ChartNoAxesColumn, ShieldCheck, ChevronRight } from "lucide-react"
import { actionName, preference, post, type Plan, type Session } from "../lib/studioTools.ts"
import "../styles/studio-agents.css"

const accessLevels = [
  { key: "summary", title: "Shoot summary", hint: "Counts, cameras and story progress", Icon: ChartNoAxesColumn },
  { key: "details", title: "Photo details", hint: "Summary plus ratings, selections and edit settings", Icon: SlidersHorizontal },
  { key: "visual", title: "Small previews", hint: "Photo details plus images up to 768 px", Icon: Images },
]

export function AgentQueue({items, busy, review, dismiss, compact = false, folded = false}:{
  items: Plan[]
  busy: boolean
  review: (p: Plan) => void
  dismiss: (p: Plan) => void
  folded?: boolean
  compact?: boolean
}) {
  if (!items.length) return null
  const row = (p: Plan) => {
    const moves = p.editRevision && p.changes ? Object.entries(p.changes) : []
    const title = moves.length ? moves.slice(0, 2).map(([key,v]) => preference(key,v)).join(" · ") +
      (moves.length > 2 ? " +" + (moves.length - 2) : "") : actionName(p)
    return <div key={p.id} className="sy-agent-row">
      <div className="sy-agent-intent">
        {p.editRevision && p.group?.length && <div className="sy-agent-photos" aria-hidden="true">
          {p.group.slice(0,3).map(id => <img key={id} loading="lazy" alt="" src={previewUrl(id)} />)}
        </div>}
        <div><strong>{title}</strong>
        {!!moves.length && <p>{p.revised && "Revised · "}{p.group?.length} {p.group?.length === 1 ? "photo" : "photos"}</p>}
      </div></div>
      <div className="sy-agent-actions">
        <button disabled={busy} onClick={() => dismiss(p)}>Dismiss</button>
        <button className="sy-agent-review" aria-label={compact ? "Review proposal" : "Review"} disabled={busy}
          onClick={() => review(p)}>Review <ChevronRight size={14} /></button>
      </div>
    </div>
  }
  if (folded) return <details className="sy-agent-inbox" data-compact="true">
    <summary>{items.length} {items.length === 1 ? "request" : "requests"} from your agent</summary>
    {items.map(row)}
  </details>
  return <section className="sy-agent-inbox" data-compact={compact} aria-label="Agent proposals">
    <h3>{compact ? "From your agent" : "Ready to review"} · {items.length}</h3>
    {row(items[0])}
    {compact && items.length > 1 ? <details><summary>Show {items.length-1} more</summary>{items.slice(1).map(row)}</details>
      : items.slice(1).map(row)}
  </section>
}

export function StudioAgents({
  sid,
  name,
  state,
  onChange,
  onReview,
}: {
  sid: string
  name?: string
  state: Session
  onChange: (s: Session) => void
  onReview: (p: Plan) => void
}) {
  const [access, choose] = useState("summary")
  const [library, remember] = useState(false)
  const [busy, work] = useState(false)
  const [error, fail] = useState("")
  const [copied, copy] = useState(false)
  async function send(action: string, id?: string) {
    work(true)
    fail("")
    try {
      onChange(
        await post<Session>("agents", {
          action,
          id,
          confirm: true,
          library,
          shoot: sid,
          details: access !== "summary",
          previews: access === "visual",
        }),
      )
      if (action === "disconnect") { choose("summary"); remember(false) }
    } catch (e) {
      fail(e instanceof Error ? e.message : "Check the connection and try again.")
    } finally {
      work(false)
    }
  }
  const config = JSON.stringify(state.config, null, 2)
  const active = state.active
  const current = accessLevels[state.previews ? 2 : state.details ? 1 : 0]
  const shoot = active && state.shoot !== sid ? state.shootName || "Another shoot" : name || "Current shoot"
  return (
    <section className="sy-agents" aria-label="External agents">
      <div className="sy-connection" data-active={active}>
        <Radio size={16} /> {active ? "Connected" : "MCP"} <span>·</span> <strong>{shoot}</strong>
      </div>
      <h2>{active ? "Agent access" : "Connect an agent"}</h2>
      {active && state.library && state.shoot && state.shoot !== sid ? (
        <Link className="sy-agent-open" to={"/shoots/" + encodeURIComponent(state.shoot) + "/cull?studio=full"}>
          Open connected shoot{state.pending.length ? ` · ${state.pending.length} to review` : ""} <ChevronRight size={15}/>
        </Link>
      ) : active && state.shoot === sid && <p>In OpenAI chat, start with “MCP: summarize this shoot” to review a tool call.</p>}
      {active ? (
        <div className="sy-agent-session">
          <div>
            <strong>{current.title}</strong>
            {state.library ? <p>All shoots · Until disconnected</p> : <p>Until {new Date(state.until * 1000).toLocaleTimeString([], {hour:"numeric",minute:"2-digit"})} · {state.used} of 300 calls</p>}
          </div>
          <button disabled={busy} onClick={() => void send("disconnect")}><Unplug size={15}/>Disconnect</button>
        </div>
      ) : (
        <>
          <p>Choose what to share. You approve every edit.</p>
          <fieldset disabled={busy} aria-label="What to share">
            {accessLevels.map(({key,title,hint,Icon}) => (
              <label key={key}>
                <Icon size={19} strokeWidth={1.7}/>
                <span><strong>{title}</strong><small>{hint}</small></span>
                <input type="radio" name="studio-permission" value={key} checked={access===key}
                  onChange={()=>choose(key)}/>
              </label>
            ))}
          </fieldset>
          <label>
            <Radio size={19}/>
            <span><strong>Keep library access on</strong>
              <small>{library ? "Agents can see shoot names, switch shoots and reopen the app until you disconnect." : "Off · Only this shoot for 30 minutes"}</small>
            </span>
            <input type="checkbox" disabled={busy} checked={library} onChange={e=>remember(e.target.checked)}/>
          </label>
        </>
      )}
      {active && state.shoot===sid && <AgentQueue items={state.pending} busy={busy} review={onReview}
        dismiss={p=>void send("dismiss",p.id)} />}
      <div className="sy-agent-privacy">
        <ShieldCheck size={17}/><p>Any local client using this bridge can send shared data to its provider. Originals and file paths stay private.</p>
      </div>
      {error && <p role="alert">{error}</p>}
      {!active && <button className="sy-permit" disabled={busy || !sid} onClick={()=>void send("connect")}>
        {library ? "Allow access to all shoots" : "Allow access to this shoot"}
      </button>}
      <details>
        <summary>Client setup</summary>
        <p>
          Copy this configuration into a local MCP client. Reload its tools after connecting. For library access, ask your agent to list shoots and select one by name.
        </p>
        <button
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(config)
              copy(true)
            } catch {
              fail("Select the configuration below and copy it manually.")
            }
          }}
        >
          {copied ? <Check size={15} /> : <Copy size={15} />}
          {copied ? "Copied" : "Copy configuration"}
        </button>
        <details><summary>View configuration</summary><pre>{config}</pre></details>
      </details>
    </section>
  )
}
