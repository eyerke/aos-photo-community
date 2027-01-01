import { useEffect, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { ArrowRight, Check, FolderOpen, LockKeyhole, Plus, RotateCcw } from "lucide-react"

import { Modal } from "../components/ui/dialog.tsx"
import { api } from "../lib/api.ts"
import { choosePhotoFolder } from "../lib/folders.ts"
import { percent, picture, type Desk, type Review } from "../lib/portraits.ts"
import { PortraitReview } from "./portrait-review.tsx"
import "../styles/portraits.css"

function Failure({ message, retry }: { message: string; retry: () => void }) {
  return <div className="pr-message" role="alert">{message}<button className="pr-btn" onClick={retry}>Reload</button></div>
}

function BatchCard({ batch }: { batch: Desk["batches"][number] }) {
  const [failed, setFailed] = useState(false)
  const { reviewed, total, id, cover } = batch
  return <Link className="pr-batch" to={`/review/${id}`}>
    <div className="pr-cover">
      {cover && !failed ? <img src={picture(id, cover)} alt="" loading="lazy" onError={() => setFailed(true)} /> :
        <span><FolderOpen size={24}/>Locate originals</span>}
    </div>
    <div className="pr-batch-details">
      <div>
        <h2>{batch.name}</h2>
        <p>{batch.profile} · {reviewed.toLocaleString()} of {total.toLocaleString()} reviewed</p>
      </div>
      <span className="pr-btn pr-primary">{!cover || failed ? "Open" : reviewed === total ? "See results" : reviewed ? "Resume" : "Start review"}<ArrowRight size={16}/></span>
    </div>
    <progress value={reviewed} max={total} aria-label="Review progress"/>
    <div className="pr-counts">
      <span><b>{batch.kept}</b> approved</span><span><b>{batch.adjusted}</b> need work</span><span><b>{batch.skipped}</b> skipped</span>
      {batch.untouched_fraction !== null && <strong>{percent(batch)} untouched</strong>}
    </div>
  </Link>
}

function NewReview({ profile: initial, extended, close }: { profile: string; extended: boolean; close: (started: boolean) => void }) {
  const [profile, setProfile] = useState(initial)
  const [name, setName] = useState("")
  const [source, setSource] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function choose() {
    setError("")
    try {
      const { path } = await choosePhotoFolder("source")
      if (path) {
        setSource(path)
        const parts = path.split("/").filter(Boolean)
        setName((/^raws?$/i.test(parts.at(-1) ?? "") ? parts.at(-2) : parts.at(-1)) ?? "")
      }
    } catch { setError("Couldn’t open the folder picker. Try again.") }
  }
  async function submit() {
    setBusy(true)
    try {
      await api("/portraits/start", {method: "POST", body: JSON.stringify({name, source, profile})})
      close(true)
    } catch (e) {
      setBusy(false)
      setError((e as Error).message)
    }
  }
  return <Modal open onOpenChange={open => { if (!open && !busy) close(false) }} title="New review">
    <form className="pr-create" onSubmit={e => {e.preventDefault(); if (source && !busy) void submit()}}>
      {extended && <label>Profile for this review<select className="studio-input" value={profile} onChange={event => setProfile(event.target.value)} disabled={busy}>
        <option value={initial}>{initial} · default</option>
        <option value="Portrait 205">Portrait 205 · extended Sony coverage</option></select></label>}
      {profile === "Portrait 205" && <p>Uses transferred lens corrections for the α7 III with 85mm ƒ/1.8 and α7R II with 35mm ƒ/1.4 ZA. Check the results before delivery.</p>}
      <p>Apply <b>{profile}</b> to the Sony RAWs in one folder. New XMPs are saved separately on this Mac. Your originals and existing edits stay untouched.</p>
      <button type="button" className="pr-btn" disabled={busy} onClick={choose} title={source}>
        <FolderOpen size={17}/>{source ? source.split("/").slice(-2).join("/") : "Choose RAW folder…"}
      </button>
      {source && <label>Review name<input className="studio-input" value={name} maxLength={90} onChange={e => setName(e.target.value)} required /></label>}
      {error && <p role="alert">{error}</p>}
      <footer>
        <button type="button" className="pr-btn" disabled={busy} onClick={() => close(false)}>Cancel</button>
        <button className="pr-btn pr-primary" disabled={!source || busy || !name.trim()}>Create review</button>
      </footer>
    </form>
  </Modal>
}

function Manager() {
  const [desk, setDesk] = useState<Desk>()
  const [refresh, setRefresh] = useState(0)
  const [error, setError] = useState("")
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(false)
  function reload() { setRefresh(i => i + 1) }
  useEffect(() => {
    let live = true
    let timer: number
    async function load() {
      try {
        const data = await api<Desk>("/portraits")
        if (!live) return
        setDesk(data)
        setError("")
        setBusy(false)
        if (data.job?.status === "running") timer = window.setTimeout(load, 2300)
      } catch (e) {
        if (live) setError((e as Error).message)
      }
    }
    void load()
    return () => { live = false; window.clearTimeout(timer) }
  }, [refresh])

  async function select(name: string) {
    if (!desk || busy || name === desk.current) return
    setBusy(true)
    try {
      await api("/portraits/select", {method: "POST", body: JSON.stringify({name, current: desk.current})})
      reload()
    } catch (e) { setError((e as Error).message) }
  }

  if (error) return <Failure message={error} retry={reload}/>
  if (!desk) return <p className="pr-message" role="status">Verifying profiles…</p>
  const running = desk.job?.status === "running"
  return <div className="pr-manager">
    <div className="pr-title">
      <h1>Review</h1>
      <button className="pr-btn" disabled={running || busy || !desk.current} onClick={() => setCreating(true)}><Plus size={16}/>New review</button>
    </div>
    {running && <div className="pr-job" role="status">{desk.job?.message || "Preparing review…"}<progress max={1} value={desk.job?.progress}/></div>}
    {desk.job?.status === "error" && <p role="alert">Couldn’t finish the last review. {desk.job.message}</p>}
    {desk.unavailable.length > 0 && <p role="alert">Check the profile, review sheet and sidecars for {desk.unavailable.join(", ")}. Unverified reviews are excluded.</p>}
    <div className="pr-columns">
      <section className="pr-batches" aria-label="Review batches">
        {desk.batches.map(batch => <BatchCard key={batch.id} batch={batch}/>)}
        {!desk.batches.length && <div className="pr-empty">
          <FolderOpen size={34}/><h2>{desk.current ? "Your first review" : "No reviews yet"}</h2>
          <p>{desk.current ? "Start with a folder of Sony RAWs. Approve the edits you’d deliver as they are." : "Choose a verified portrait profile to begin."}</p>
        </div>}
      </section>
      <aside className="pr-versions">
        <h2>Portrait profiles</h2>
        <p>Choose the version for your next review. Existing edits stay as they are.</p>
        <div role="group" aria-label="Profile for new reviews">
          {desk.profiles.map(p => <button key={p.name} disabled={busy || p.name === "Portrait 205"} title={p.name === "Portrait 205" ? "Available per new review" : undefined} aria-pressed={p.name === desk.current} onClick={() => select(p.name)}>
            <span><strong>{p.name}</strong>
              <small>{p.untouched_fraction === null ? (p.name === desk.current ? "Selected" : p.name === desk.previous ? "Previous" : "No ratings yet") :
                `${p.kept} of ${p.kept+p.adjusted} untouched · ${percent(p)}`}</small></span>
            {p.name === desk.current ? <span className="pr-selected"><Check size={14} strokeWidth={3}/></span> : <span className="pr-use">Use</span>}
          </button>)}
        </div>
        {desk.previous && <button className="pr-restore" disabled={busy} onClick={() => select(desk.previous!)}>
          <RotateCcw size={14}/>Return to {desk.previous}
        </button>}
        {desk.profiles.length ? <p className="pr-note"><LockKeyhole size={15}/>Frozen profiles. Decisions never retrain them.</p> :
          <p>No frozen profiles on this Mac. Personal styles are available in <Link to="/styles">Presets</Link>.</p>}
        <span className="sr-only" role="status">{desk.current} selected for future reviews</span>
      </aside>
    </div>
    {creating && desk.current && <NewReview extended={desk.profiles.some(p => p.name === "Portrait 205")} profile={desk.current} close={started => { setCreating(false); if (started) reload() }}/>}
  </div>
}

function Batch({ id }: { id: string }) {
  const [review, setReview] = useState<Review>()
  const [error, setError] = useState("")
  const [refresh, setRefresh] = useState(0)
  function reload() {
    setError("")
    setReview(undefined)
    setRefresh(i => i + 1)
  }
  useEffect(() => {
    let live = true
    api<Review>(`/portraits/${encodeURIComponent(id)}`).then(value => {
      if (live) setReview(value)
    }).catch(e => {if (live) setError(e.message)})
    return () => {live = false}
  }, [id, refresh])
  if (error) return <Failure message={error} retry={reload}/>
  if (!review) return <p className="pr-message" role="status">Opening review…</p>
  return <PortraitReview id={id} initial={review} reload={reload}/>
}

export default function PortraitPage() {
  const { batch } = useParams()
  return batch ? <Batch key={batch} id={batch}/> : <Manager/>
}
