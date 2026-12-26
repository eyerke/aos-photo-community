import { pastedFolder, singleFolder, useFolderDrop } from "../lib/useFolderDrop.ts"
import { Reconnect } from "../components/Reconnect.tsx"
import { PhotoFinder } from "../components/PhotoFinder.tsx"
import { Backup } from "../components/Backup.tsx"
import { useCallback, useEffect, useRef, useState } from "react"
import { Link, useNavigate, useSearchParams } from "react-router-dom"
import { readPins, readPlace, readPreference, storePreference } from "../lib/library.ts"
import { FolderSync, ArrowRight, Pin, LayoutGrid, List, ArrowUpRight, Images, Plus, Search, X, CircleAlert, LoaderCircle } from "lucide-react"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { Button } from "../components/ui/button.tsx"
import { api, previewUrl, type Job, type Shoot } from "../lib/api.ts"
import { formatInt } from "../lib/format.ts"

type ImportTask = Job & { name: string; shoot_id: string | null; skipped: number }

const stages: Record<string, string> = {
  ingested: "Imported",
  culled: "Culled",
  edited: "Edited",
  written: "Saved",
  delivered: "Delivered",
  learned: "Trained",
}

const views = ["All", "Pinned", "Imported", "Culled", "Edited"] as const
type LibraryView = typeof views[number]
const isEdited = (s: Shoot) => ["edited", "written", "delivered", "learned"].includes(s.status)
const nameOrder = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" })
const dateFormat = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" })

export function ShootsPage() {
  const navigate = useNavigate()
  const [params,setParams] = useSearchParams()
  const photos = params.get("view")==="photos"
  const [shoots, setShoots] = useState<Shoot[] | null>(null)
  const [folderError, setFolderError] = useState(false)
  const previewFolder = useCallback((path: string | null) => {
    setFolderError(!path)
    if (path) navigate("/import", {state: {finderPath: path}})
  }, [navigate])
  const drop = useFolderDrop(!photos, paths => previewFolder(singleFolder(paths)))
  useEffect(() => {
    if (photos) return
    function paste(event: ClipboardEvent) {
      if (event.defaultPrevented || document.querySelector('[role="dialog"],[role="alertdialog"],dialog[open]') ||
          (event.target instanceof Element && event.target.closest('input,textarea,select,[contenteditable],[role="textbox"]'))) return
      const text = event.clipboardData?.getData("text/plain") ?? ""
      if (!/^(\/|file:)/i.test(text)) return
      event.preventDefault()
      previewFolder(pastedFolder(text))
    }
    document.addEventListener("paste", paste)
    return () => document.removeEventListener("paste", paste)
  }, [photos, previewFolder])
  const [query, setQuery] = useState("")
  const [view, setView] = useState<LibraryView>("All")
  const [pins, setPins] = useState(readPins)
  const [place] = useState(readPlace)
  function togglePin(id: string) {
    const next = new Set(pins)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPins(next)
    storePreference("aos-library-pins", JSON.stringify([...next]))
  }
  const search = useRef<HTMLInputElement>(null)
  const [layout, setLayout] = useState(() => readPreference("aos-library-layout") === "list" ? "list" : "grid")
  const [sort, setSort] = useState(() => readPreference("aos-library-sort") || "recent")
  useEffect(() => {
    function find(event: KeyboardEvent) {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey ||
          document.querySelector('[role="dialog"]') || event.target instanceof HTMLInputElement || !search.current) return
      event.preventDefault()
      search.current.focus()
    }
    window.addEventListener("keydown", find)
    return () => window.removeEventListener("keydown", find)
  }, [])
  const [error, setError] = useState("")
  const [activity, setActivity] = useState<ImportTask[]>([])
  const [relink,setRelink] = useState<Shoot>()
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    const abort = new AbortController()
    let timer: number | undefined
    async function load(initial: boolean) {
      try {
        const { items } = await api<{ items: ImportTask[] }>("/imports", { signal: abort.signal })
        const running = items.some((item) => item.status === "running")
        // Refresh covers at the start and end of processing, never on every tick.
        if (initial || !running) {
          const data = await api<{ shoots: Shoot[] }>("/shoots", { signal: abort.signal })
          if (abort.signal.aborted) return
          setShoots(data.shoots)
        }
        if (abort.signal.aborted) return
        setError("")
        setActivity(items)
        if (running) timer = window.setTimeout(() => void load(false), 900)
      } catch {
        if (abort.signal.aborted) return
        setError("Reconnecting to the photo library…")
        timer = window.setTimeout(() => void load(true), 3000)
      }
    }
    void load(true)
    return () => {
      abort.abort()
      clearTimeout(timer)
    }
  }, [refresh])
  async function dismiss(id: string) {
    try {
      await api("/imports/" + id, { method: "DELETE" })
      setRefresh((r) => r + 1)
    } catch {
      setError("Couldn’t dismiss this notice. Try again.")
    }
  }
  const runningIds = new Set(activity.filter((j) => j.status === "running").map((j) => j.shoot_id))
  const library = shoots?.filter((s) => !runningIds.has(s.id)) ?? []
  const term = query.trim().toLowerCase()
  const matches = library.filter(s => s.name.toLowerCase().includes(term))
  const groups = {
    All: matches,
    Pinned: matches.filter(s => pins.has(s.id)),
    Imported: matches.filter(s => s.status === "ingested"),
    Culled: matches.filter(s => s.status === "culled"),
    Edited: matches.filter(isEdited),
  }
  const filtered = groups[view]
  const recent = place && library.find(s => s.id === place.shootId && s.frame_count >= place.position)
  if (sort === "name") filtered.sort((a, b) => nameOrder.compare(a.name, b.name))
  if (sort === "date") filtered.sort((a, b) => (b.shot_at || b.created_at).localeCompare(a.shot_at || a.created_at))
  if (view === "All" && pins.size) filtered.sort((a,b) => Number(pins.has(b.id)) - Number(pins.has(a.id)))
  const count = filtered.reduce((sum,s) => sum + s.frame_count, 0)
  const showTools = library.length > 1 || !!query || view !== "All"
  const empty = shoots?.length === 0 && !activity.length && !error
  return (
    <div className="studio-library">
      {drop.hover && <div className="library-drop" role="status">
        <span><Images size={21}/>Release to preview this folder</span>
      </div>}
      {!photos && folderError && <div className="library-drop-error" role="alert">
        Use one local folder path at a time.
        <button aria-label="Dismiss folder warning" onClick={()=>setFolderError(false)}><X size={16}/></button>
      </div>}
      {!empty && <div className="library-toolbar">
        <div className="library-title">
          <div className="library-modes">
            {["Shoots","Photos"].map(title => (title==="Photos")===photos
              ? <h1 key={title}>{title}</h1>
              : <button key={title} onClick={()=>setParams(photos?{}:{view:"photos"})}>{title}</button>)}
          </div>
          {!photos && library.length > 0 && <p aria-live="polite">
            {filtered.length} {filtered.length === 1 ? "shoot" : "shoots"} · {formatInt(count)} {count === 1 ? "photo" : "photos"}
          </p>}
        </div>
        {!photos && library.length > 0 && <div className="studio-views" role="group" aria-label="Library view">
          {([["grid", LayoutGrid], ["list", List]] as const).map(([id, Icon]) =>
            <button key={id} aria-label={id === "list" ? "List view" : "Grid view"} title={id === "list" ? "List view" : "Grid view"}
              aria-pressed={layout === id} onClick={() => { setLayout(id); storePreference("aos-library-layout", id) }}>
              <Icon/>
            </button>)}
        </div>}
        <Backup/>
        <Button variant="primary" data-testid="import-button" onClick={() => navigate("/import")}>
          <Plus size={15} /> Import
        </Button>
      </div>}
      {!photos && recent && place && <Link data-testid="library-continue" className="library-continue"
        state={place.review ? {review: place.review} : undefined}
        to={`/shoots/${recent.id}/${place.mode}/${encodeURIComponent(place.frameId)}`}>
        <PhotoThumb src={previewUrl(place.frameId)} eager />
        <div>
          <strong>{recent.name}</strong>
          <span>{place.mode === "loupe" ? "Loupe" : "Edit"} · Photo {formatInt(place.position)} of {formatInt(recent.frame_count)}</span>
        </div>
        <span>Continue <ArrowRight size={15} /></span>
      </Link>}
      {!photos && showTools && <div className="library-controls">
          <div className="library-filters" role="group" aria-label="Filter shoots">
            {views.map(key => <button key={key} aria-label={key} aria-pressed={view === key} onClick={() => setView(key)}>
              {key === "Pinned" && <Pin size={13} />}{key}<span>{groups[key].length}</span>
            </button>)}
          </div>
          <div className="studio-search" role="search">
            <Search size={15} />
            <input ref={search} type="search" aria-label="Search shoots" placeholder="Search shoots"
              value={query} onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) return
                if (e.key === "Escape") { setQuery(""); e.currentTarget.blur() }
                if (e.key === "Enter" && filtered.length === 1) navigate(`/shoots/${filtered[0].id}/cull`)
              }} />
            {!query ? <kbd>/</kbd> : <button type="button" aria-label="Clear search" onClick={() => { setQuery(""); search.current?.focus() }}><X size={15}/></button>}
          </div>
          <select className="library-sort" aria-label="Sort shoots" value={sort}
            onChange={(e) => { setSort(e.target.value); storePreference("aos-library-sort", e.target.value) }}>
            <option value="recent">Last imported</option>
            <option value="date">Date shot</option>
            <option value="name">Name</option>
          </select>
      </div>}
      {activity.map((item) => {
        const running = item.status === "running"
        const percent = Math.floor(item.progress * 100)
        return (
          <div key={item.id} className="import-task" data-testid="import-task">
            {running ? (
              <LoaderCircle size={17} className="motion-safe:animate-spin text-[var(--accent)]" />
            ) : (
              <CircleAlert size={17} className="text-[var(--warn)]" />
            )}
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">{item.name}</div>
              <p className="mt-1 text-xs text-[var(--muted)]">
                {item.skipped ? item.skipped + " files skipped" : item.message || "Queued"}
              </p>
              {running && <progress aria-label={item.name} className="import-meter mt-3" value={percent} max={100} />}
            </div>
            {running ? (
              <span className="tabular-nums">{percent}%</span>
            ) : (
              <button aria-label="Dismiss notice" onClick={() => void dismiss(item.id)}>
                <X size={16} />
              </button>
            )}
          </div>
        )
      })}
      {error && (
        <p role="alert" className="text-[var(--bad)]">
          {error}
        </p>
      )}
      {!shoots && !error && <div className="mt-8 h-48 animate-pulse rounded-lg bg-[var(--raised)]" aria-busy="true" />}
      {empty && (
        <div className="studio-empty welcome" data-testid="shoots-empty">
          <div className="welcome-stack" aria-hidden="true"><img src="/mark.svg" alt="" width={46}/></div>
          <h1><span className="sr-only">Shoots · </span>Start your first shoot</h1>
          <p>{drop.ready ? "Drop a folder from Finder or paste its path to preview." : "Choose a folder to sort, edit and export your photos."}<br/>Your originals stay where they are.</p>
          <div className="flex flex-wrap justify-center gap-3">
            <Button variant="primary" data-testid="import-button" onClick={() => navigate("/import")}>
              <Plus size={16}/> Import photos
            </Button>
            <Button data-testid="try-sample" onClick={() => navigate("/import?sample=1")}>Try sample shoot</Button>
          </div>
        </div>
      )}
      {!photos && showTools && !!library.length && !filtered.length && (
        <div className="studio-empty library-no-results">
          {view === "Pinned" && !term ? <><Pin size={25}/><strong>No pinned shoots yet</strong>
            <p>Use the pin on a shoot to keep it at the top of your library.</p></> :
            <><Search size={25}/><strong>No matching shoots.</strong></>}
          <Button onClick={() => {setQuery(""); setView("All")}}>{query && view === "All" ? "Clear search" : "Show all shoots"}</Button>
        </div>
      )}
      {photos && !empty && <PhotoFinder/>}
      {relink && <Reconnect shoot={relink} close={()=>setRelink(undefined)} refresh={()=>setRefresh(r=>r+1)}/>}
      {!photos && <div className={layout === "list" ? "library-list" : "studio-grid"}>
        {filtered?.map((s, index) => {
          const edited = isEdited(s)
          const pinned = pins.has(s.id)
          const date = new Date(s.shot_at || s.created_at)
          return (
            <article key={s.id} className={layout === "grid" && s.covers?.length === 3 ? "studio-triptych" : undefined}>
              <Link
                className="studio-cover"
                data-testid="shoot-row"
                aria-label={`Open ${s.name}`}
                to={`/shoots/${s.id}/cull`}
              >
                {layout === "grid" && s.covers?.length === 3 ? (
                  s.covers.map((id) => <PhotoThumb key={id} src={previewUrl(id)} eager alt="" />)
                ) : s.cover_id ? (
                  <PhotoThumb src={previewUrl(s.cover_id)} eager={index < 6} alt={s.name} />
                ) : (
                  <Images size={28} />
                )}
                <span className="sr-only">{s.name}</span>
                <span className="library-stage">{stages[s.status] || s.status}</span>
              </Link>
              <button className="library-pin library-reconnect" title="Reconnect originals"
                aria-label={`Reconnect originals for ${s.name}`} onClick={()=>setRelink(s)}><FolderSync size={15}/></button>
              <button className="library-pin" aria-label={`Pin ${s.name}`} title={pinned ? "Unpin shoot" : "Pin shoot"}
                aria-pressed={pinned} onClick={() => togglePin(s.id)}><Pin size={15} /></button>
              <div className="library-meta">
                <div className="min-w-0 flex-1">
                  <Link to={`/shoots/${s.id}/cull`} title={s.name} className="block truncate text-[15px] font-medium">
                    {s.name}
                  </Link>
                  <p className="mt-1 text-xs text-[var(--muted)]">
                    {formatInt(s.frame_count)} {s.frame_count === 1 ? "photo" : "photos"}
                    {Number.isFinite(date.getTime()) &&
                      "  ·  " + dateFormat.format(date)}
                  </p>
                </div>
                {layout === "list" && <span className="list-stage">{stages[s.status] || s.status}</span>}
                {edited && (
                  <Link className="studio-resume" to={`/shoots/${s.id}/edit?review=1`}>
                    Review
                  </Link>
                )}
                <Link className="studio-resume" to={`/shoots/${s.id}/${edited ? "edit" : "cull"}`}>
                  {edited ? "Edit" : "Cull"} <ArrowUpRight size={14} />
                </Link>
              </div>
            </article>
          )
        })}
      </div>}
    </div>
  )
}
