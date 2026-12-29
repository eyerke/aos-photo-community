import { useCallback, useContext, useEffect, useEffectEvent, useRef, useState } from "react"
import { createPortal } from "react-dom"
import { Link } from "react-router-dom"
import {
  ArrowRight, Check, ChevronLeft, ChevronRight, Circle, CircleCheck, CircleDashed,
  Columns2, FolderDown, FolderOpen, Images, LockKeyhole, Search, SkipForward, SlidersHorizontal, Undo2,
} from "lucide-react"
import { SceneStudio } from "./scene-studio.tsx"
import { FinishInLightroom } from "./portrait-lightroom.tsx"
import { HeaderSearch } from "../status.ts"
import { typingTarget } from "../shortcuts.tsx"
import { api } from "../lib/api.ts"
import { choosePhotoFolder } from "../lib/folders.ts"
import { nextPhoto, percent, picture, visible, type Filter, type Photo, type Review, type Score, type Vote } from "../lib/portraits.ts"

const actions = [
  { vote: "skip", label: "Skip", key: "S", icon: SkipForward },
  { vote: "adjust", label: "Needs work", key: "N", icon: SlidersHorizontal },
  { vote: "keep", label: "Approve", key: "A", icon: Check },
] as const
type History = { raw: string; previous: Vote; filter: Filter; search: string }
type Mode = "Edited" | "Compare" | "RAW"

function PhotoStrip({ id, rows, position, move, disabled }: {
  id: string; rows: Photo[]; position: number; move: (raw: string) => void; disabled: boolean
}) {
  const start = Math.max(0, Math.min(position - 3, rows.length - 7))
  return <div className="pr-strip" role="group" aria-label="Nearby photos">
    <button aria-label="Previous photo" disabled={disabled || position <= 0} onClick={() => move(rows[position-1].raw)}><ChevronLeft size={18}/></button>
    {rows.slice(start, start + 7).map(row => {
      const action = actions.find(a => a.vote === row.vote)
      const Icon = action?.icon
      return <button className="pr-thumb" key={row.raw} disabled={disabled} title={row.name}
        aria-current={rows[position]?.raw === row.raw ? "true" : undefined}
        aria-label={row.name + (action ? " · " + action.label : "")} onClick={() => move(row.raw)}>
        <img src={picture(id, row.raw, "thumb")} alt="" fetchPriority="low"
          onError={e => {e.currentTarget.hidden = true}} />
        {Icon && <span data-vote={row.vote}><Icon size={10} strokeWidth={3}/></span>}
      </button>
    })}
    <button aria-label="Next photo" disabled={disabled || position + 1 >= rows.length} onClick={() => move(rows[position+1].raw)}><ChevronRight size={18}/></button>
  </div>
}

function Collect({ path, review, disabled }: {path: string; review: Review; disabled: boolean}) {
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState("")
  async function collect() {
    setSaving(true)
    try {
      const result = await api<{count:number; opened:boolean; folder:string}>(path + "/approved", {
        method: "POST", body: JSON.stringify({revision:review.revision}),
      })
      setMessage(result.opened ? "Opened in Finder" : "Saved in " + result.folder)
    } catch (e) { setMessage((e as Error).message) }
    finally { setSaving(false) }
  }
  return <div className="pr-collect">
    <button className="pr-btn" title="Collect approved sidecars in a separate folder on this Mac" onClick={collect} disabled={disabled || saving}>
      <FolderDown size={15}/>{saving ? "Checking edits…" : `Save ${review.kept} approved XMP${review.kept === 1 ? "" : "s"}`}
    </button>
    {message && <p role="status">{message}</p>}
  </div>
}

export function PortraitReview({ id, initial, reload }: { id: string; initial: Review; reload: () => void }) {
  const header = useContext(HeaderSearch)
  const [studio,setStudio] = useState(false)
  const [review, setReview] = useState(initial)
  const syncReceipt = useCallback((receipt: Review["lightroom"]) => {
    setReview(value => ({...value,lightroom:receipt,lightroom_job:null}))
  },[])
  const [filter, setFilter] = useState<Filter>("all")
  const [search, setSearch] = useState("")
  const [focus, setFocus] = useState<string | null>(() => initial.records.find(r => r.scene_adjusted && !r.vote)?.raw ?? initial.records.find(r => !r.vote)?.raw ?? null)
  const [mode, setMode] = useState<Mode>("Edited")
  const [peek, setPeek] = useState(false)
  const [loaded, setLoaded] = useState("")
  const [failed, setFailed] = useState("")
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [busy, setBusy] = useState(false)
  const locked = useRef(false)
  const find = useRef<HTMLInputElement>(null)
  const [history, setHistory] = useState<History[]>([])
  const query = search.trim().toLowerCase()
  const all = review.records
  const rows = visible(all, filter).filter(r => !query || r.name.toLowerCase().includes(query))
  const position = rows.findIndex(r => r.raw === focus)
  const photo = rows[position]
  const ready = photo && loaded === photo.raw
  const view = peek ? "RAW" : mode
  const broken = photo && failed === photo.raw
  const [exporting, setExporting] = useState(!!initial.lightroom_job)
  const blocked = busy || !!error || exporting
  const canDecide = ready && view !== "RAW" && !blocked && !broken
  const judged = review.kept + review.adjusted
  const remaining = all.length - review.reviewed
  const path = "/portraits/" + encodeURIComponent(id)
  const filters = [
    { id: "all", label: "All photos", count: all.length, icon: Images },
    { id: "", label: "To review", count: remaining, icon: Circle },
    { id: "first", label: "Check first", count: visible(all, "first").length, icon: CircleDashed },
    { id: "keep", label: "Approved", count: review.kept, icon: CircleCheck },
    { id: "adjust", label: "Needs work", count: review.adjusted, icon: SlidersHorizontal },
    { id: "skip", label: "Skipped", count: review.skipped, icon: SkipForward },
  ] as const

  function move(raw: string | null) {
    setFocus(raw)
    if (raw !== focus) setLoaded("")
    setFailed("")
    setPeek(false)
  }
  function choose(next: Filter, text = "") {
    setFilter(next)
    setSearch(text)
    const matches = visible(all, next).filter(r => r.name.toLowerCase().includes(text.trim().toLowerCase()))
    move((next === "all" ? matches.find(r => !r.vote) ?? matches[0] : matches[0])?.raw ?? null)
  }

  async function save(vote: Vote, undo?: History) {
    const target = undo ? all.find(r => r.raw === undo.raw) : photo
    if (!target || locked.current || blocked || (!undo && !canDecide)) return
    locked.current = true
    setBusy(true)
    try {
      const result = await api<Score & {revision:string}>(path + "/decision", {
        method: "POST", body: JSON.stringify({ revision: review.revision, raw: target.raw, vote }),
      })
      const records = all.map(r => r.raw === target.raw ? {...r, vote} : r)
      setReview({...review, ...result, records})
      if (undo) {
        setHistory(h => h.slice(0, -1))
        setSearch(undo.search)
        setFilter(undo.filter)
        move(undo.raw)
        setNotice("Decision undone")
      } else {
        if (target.vote !== vote) {
          setHistory(h => [...h, {raw: target.raw, previous: target.vote, filter, search}])
        }
        const next = nextPhoto(records.filter(r => r.name.toLowerCase().includes(query)), filter, target.raw)
        move(next)
        setNotice(target.name + " · " + (vote === "keep" ? "Approved" : vote === "adjust" ? "Needs work" : vote === "skip" ? "Skipped" : "Cleared"))
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      locked.current = false
      setBusy(false)
    }
  }
  function undoLast() {
    const last = history.at(-1)
    if (last) void save(last.previous, last)
  }
  async function locate() {
    try {
      const {path: source} = await choosePhotoFolder("source")
      if (!source) return
      await api(path + "/source", {method: "POST", body: JSON.stringify({source})})
      setReview(r => ({...r, linked:true}))
      setFailed("")
      setNotice("")
    } catch (e) {setNotice((e as Error).message)}
  }

  const onShortcut = useEffectEvent((e: KeyboardEvent) => {
    if (studio || typingTarget(e.target) || e.defaultPrevented || e.isComposing || e.altKey || e.shiftKey ||
        document.querySelector('[role="dialog"],[role="alertdialog"]')) return
    if (e.metaKey || e.ctrlKey) {
      if (e.code === "KeyZ" && history.length) {
        e.preventDefault()
        if (!e.repeat) undoLast()
      }
      return
    }
    if (e.code === "KeyJ" && !blocked) {
      e.preventDefault()
      find.current?.focus()
      find.current?.select()
      return
    }
    if (blocked || !photo || !review.linked) return
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      const item = rows[position + (e.key === "ArrowRight" ? 1 : -1)]
      if (item) move(item.raw)
    } else if (e.key === "\\") {
      if (!e.repeat) setPeek(true)
    } else if (e.code === "KeyC") {
      if (!e.repeat) setMode(mode === "Compare" ? "Edited" : "Compare")
    } else {
      const action = actions.find(a => a.key === e.key.toUpperCase())
      if (!action) return
      if (!e.repeat && canDecide) void save(action.vote)
    }
    e.preventDefault()
  })
  useEffect(() => {
    const down = (e: KeyboardEvent) => onShortcut(e)
    const up = (e: KeyboardEvent) => { if (e.key === "\\") setPeek(false) }
    const release = () => setPeek(false)
    window.addEventListener("keydown", down)
    window.addEventListener("keyup", up)
    window.addEventListener("blur", release)
    return () => {
      window.removeEventListener("keydown", down)
      window.removeEventListener("keyup", up)
      window.removeEventListener("blur", release)
    }
  }, [])

  if (studio) return <SceneStudio id={id} review={review} initial={photo?.raw} close={raw => {
    setStudio(false)
    if (raw) {
      setFilter("all")
      setSearch("")
      move(raw)
    }
  }}/>

  return <div className="pr-review">
    {header && createPortal(<>
      <div className="pr-identity"><strong>{review.name}</strong><span><LockKeyhole size={12}/>{review.profile}</span></div>
      <div className="pr-mode" role="group" aria-label="Photo view">
        {(["RAW", "Edited", "Compare"] as const).map(option =>
          <button key={option} aria-pressed={view === option} disabled={!photo || !review.linked}
            title={option === "RAW" ? "Hold \\ to see the original" : option === "Compare" ? "Compare (C)" : "Show saved edit"}
            onClick={() => setMode(option)}>{option === "Compare" && <Columns2 size={14}/>}{option}</button>)}
      </div>
      <div className="sc-actions">
        {review.parent && <Link className="pr-btn" to={"/review/"+review.parent}
          title={"Before the last " + review.changed + " changes"}>Previous version</Link>}
        <button className="pr-btn" disabled={!review.linked || blocked} onClick={() => setStudio(true)}><Images size={16}/>Scenes</button>
        <button className="pr-undo" title="Undo last decision (⌘Z)" disabled={blocked || !history.length} onClick={undoLast}><Undo2 size={16}/>Undo</button>
      </div>
    </>, header)}
    <section className="pr-studio" aria-label="Photo review">
      <div className="pr-canvas">
        {!photo ? <div className="pr-empty">
          <CircleCheck size={36}/>
          <h2>{query && !rows.length ? "No matching photos" : !remaining ? "Review complete" : "You’re caught up here"}</h2>
          <p>{!remaining && !query ? `${review.kept} approved untouched · ${review.adjusted} need work · ${review.skipped} skipped` :
            `${remaining} photos left in this review`}</p>
          <button className="pr-btn pr-primary" onClick={() => choose("all")}>{remaining ? "Continue review" : "Browse all"}<ArrowRight size={15}/></button>
        </div> : !review.linked || broken ? <div className="pr-empty">
          <FolderOpen size={32}/><h2>{broken ? "Check original and XMP" : "Locate your originals"}</h2>
          <p>{broken ? `Couldn’t verify or open ${photo.name}. Check the drive and saved edit.` :
            "Connect your drive and choose the RAW folder. Each original is verified before you see its edit."}</p>
          <button className="pr-btn pr-primary" onClick={locate}>Choose RAW folder…</button>
          {notice && <p role="status">{notice}</p>}
        </div> : <div key={photo.raw} className="pr-panes" data-view={view}>
          <figure className="pr-after">
            <img fetchPriority="high" src={picture(id, photo.raw)} alt={photo.name + " with " + review.profile}
              onLoad={() => setLoaded(photo.raw)} onError={() => setFailed(photo.raw)}/>
            <figcaption>{review.profile}</figcaption>
          </figure>
          {(ready || view !== "Edited") && <figure className="pr-before">
            <img src={picture(id, photo.raw, "before")} alt={"Neutral RAW preview of " + photo.name} onError={() => setFailed(photo.raw)}/>
            <figcaption>RAW</figcaption>
          </figure>}
          {!ready && <span className="pr-opening" role="status">Opening {photo.name}…</span>}
        </div>}
      </div>
      {photo && review.linked && <>
        <div className="pr-actions" role="group" aria-label="Delivery decision">
          {actions.map(({vote, key, label, icon:Icon}) => <button key={vote} className={vote === "keep" ? "pr-btn pr-primary" : "pr-btn"}
            aria-pressed={photo.vote === vote} aria-keyshortcuts={key} disabled={!canDecide}
            title={view === "RAW" ? "View the edit before deciding" : label}
            onClick={() => save(vote)}><Icon size={16}/>{label}<kbd aria-hidden="true">{key}</kbd></button>)}
        </div>
        <PhotoStrip id={id} rows={rows} position={position} disabled={busy} move={move}/>
      </>}
    </section>
    <aside className="pr-rail" aria-label="Review progress">
      <FinishInLightroom path={path} review={review} disabled={busy || !!error} setExporting={setExporting} syncReceipt={syncReceipt}/>
      <div className="pr-score">
        <h2>Deliver untouched</h2>
        <strong>{percent(review)}</strong>
        <p>{judged ? `${review.kept} of ${judged} rated photos` : "Approve your first edit to start"}</p>
        <span>Skips don’t affect this rate.</span>
      </div>
      <div className="pr-progress">
        <div><b>{review.reviewed.toLocaleString()} of {all.length.toLocaleString()}</b> reviewed</div>
        <progress value={review.reviewed} max={all.length} aria-label="Photos reviewed"/>
      </div>
      <div className="pr-filter" role="group" aria-label="Filter by decision">
        {filters.map(f => <button key={f.id} disabled={busy || !f.count} aria-pressed={!query && filter === f.id}
          onClick={() => choose(f.id)}><f.icon size={16}/>{f.label}<span>{f.count.toLocaleString()}</span></button>)}
      </div>
      <label className="pr-search"><Search size={15}/><input ref={find} aria-label="Find photo" title="Jump to a photo (J)" placeholder="Find photo" type="search" value={search}
        disabled={busy} onChange={e => choose("all", e.target.value)} onKeyDown={e => {
          if (e.key === "Enter" && photo) {
            setSearch("")
            setFilter("all")
            e.currentTarget.blur()
          }
          if (e.key === "Escape") {e.preventDefault(); choose("all"); e.currentTarget.blur()}
        }}/></label>
      {!!review.kept && (filter === "keep" || !remaining) && <Collect key={review.revision} path={path} review={review} disabled={blocked}/>}
      {error && <div role="alert">{error} <button className="pr-btn" onClick={reload}>Reload</button></div>}
      {photo && <div className="pr-info">
        <h3>{photo.name}</h3>
        <p>{photo.exposure > 0 ? "+" : ""}{photo.exposure.toFixed(2)} EV · {photo.temperature} K</p>
        {photo.reasons.length === 1 && <p className="pr-tip">{photo.reasons[0]}</p>}
        {photo.reasons.length > 1 && <details key={photo.raw}><summary>{photo.reasons[0]} +{photo.reasons.length - 1}</summary>
          {photo.reasons.slice(1).map(r => <p key={r}>{r}</p>)}</details>}
        {photo.vote && <button className="pr-restore" disabled={!canDecide} onClick={() => save("")}>Clear decision</button>}
      </div>}
      {!photo && <Link className="pr-restore" to="/review">View profiles<ArrowRight size={14}/></Link>}
      <span className="sr-only" role="status">{notice} · {review.kept} approved · {percent(review)} untouched</span>
    </aside>
  </div>
}
