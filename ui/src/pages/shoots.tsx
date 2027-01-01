import { ImportNotice, ImportReady } from "../components/ImportReceipt.tsx"
import { forgetImport, readyImports, type ReadyImport, type ImportTask } from "../lib/importFlow.ts"
import { ShootWorkflow } from "../components/ShootWorkflow.tsx"
import { destination } from "../lib/shootFlow.ts"
import { PanelsTopLeft } from "lucide-react"
import { createPortal } from "react-dom"
import { HeaderSearch } from "../status.ts"
import { PanelDivider } from "../components/PanelDivider.tsx"
import { AlbumCover, AlbumStrip } from "../components/AlbumPreview.tsx"
import { pastedFolder, singleFolder, useFolderDrop } from "../lib/useFolderDrop.ts"
import { Reconnect } from "../components/Reconnect.tsx"
import { PhotoFinder } from "../components/PhotoFinder.tsx"
import { openPhotoSet, type PhotoSet } from "../lib/photoSearch.ts"
import { Backup } from "../components/Backup.tsx"
import { useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from "react"
import { Link, useNavigate, useSearchParams } from "react-router-dom"
import { readPins, readPlace, readPreference, storePreference } from "../lib/library.ts"
import { Star, PinOff, ChevronDown, FolderDown, Flag, SlidersHorizontal, Image, PanelLeft, FolderSync, ArrowRight, Pin, LayoutGrid, List, ArrowUpRight, Images, Plus, Search, X } from "lucide-react"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { Button } from "../components/ui/button.tsx"
import { api, previewUrl, type Shoot } from "../lib/api.ts"
import { formatInt } from "../lib/format.ts"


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
const viewIcons = { All: Images, Pinned: Pin, Imported: FolderDown, Culled: Flag, Edited: SlidersHorizontal }
const isEdited = (s: Shoot) => ["edited", "written", "delivered", "learned"].includes(s.status)
const nameOrder = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" })
const dateFormat = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" })

function SidebarShoots({shoots,pinned=false,togglePin}:{
  shoots:Shoot[]; pinned?:boolean; togglePin:(id:string)=>void
}) {
  const label=pinned?"Pinned shoots":"Recent shoots"
  const id=pinned?"library-pinned":"library-recent"
  const [open,setOpen]=useState(()=>readPreference(id)!=="hidden")
  if(!shoots.length)return null
  return <section className="sidebar-shoots">
    <h2><button aria-controls={id} aria-expanded={open} onClick={()=>{
      storePreference(id,open?"hidden":"visible")
      setOpen(!open)
    }}>{label}<ChevronDown size={14} aria-hidden/></button></h2>
    <div id={id} hidden={!open}>
      {shoots.map(s=><div className="shoot-shortcut" key={s.id}>
        <Link aria-label={s.name} to={destination(s)} title={s.name}>
          {s.cover_id ? <PhotoThumb src={previewUrl(s.cover_id)}/> : <Images size={16}/>}
          <span className="shortcut-text">
            <strong>{s.name}</strong>
            <small>{formatInt(s.frame_count)} {s.frame_count===1?"photo":"photos"}{stages[s.status] && " · "+stages[s.status]}</small>
          </span>
        </Link>
        <button type="button" aria-label={(pinned?"Unpin ":"Keep in sidebar ")+s.name}
          title={pinned?"Unpin shoot":"Pin shoot"} onClick={()=>togglePin(s.id)}>
          {pinned?<PinOff size={14}/>:<Pin size={14}/>}
        </button>
      </div>)}
    </div>
  </section>
}

export function ShootsPage() {
  const navigate = useNavigate()
  const [params,setParams] = useSearchParams()
  const photos = params.get("view")==="photos"
  const [orientations,setOrientations] = useState<Record<string,number>>({})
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
  const [photoSet,setPhotoSet]=useState<PhotoSet>("all")
  const [finderKey,setFinderKey]=useState(0)
  function choosePhotos(set:PhotoSet){
    setQuery("")
    setPhotoSet(set)
    openPhotoSet(set)
    setFinderKey(k=>k+1)
    if(!photos)setParams({view:"photos"})
  }
  const [sidebar, setSidebar] = useState(() => readPreference("studio-sidebar") !== "hidden")
  const search = useRef<HTMLInputElement>(null)
  const selectionAtResize = useRef<[number,number] | null>(null)
  const [wide, setWide] = useState(() => window.matchMedia("(min-width: 1000px)").matches)
  useEffect(() => {
    const media = window.matchMedia("(min-width: 1000px)")
    const update = () => {
      const input = document.activeElement
      selectionAtResize.current = input instanceof HTMLInputElement && input.hasAttribute("data-library-query")
        ? [input.selectionStart ?? 0, input.selectionEnd ?? 0] : null
      setWide(media.matches)
    }
    media.addEventListener("change", update)
    return () => media.removeEventListener("change", update)
  }, [])
  // The search input moves into a portal in wide windows. Preserve the user's
  // text selection and Enter shortcut across that DOM replacement.
  useLayoutEffect(() => {
    const range = selectionAtResize.current
    selectionAtResize.current = null
    if (!range) return
    const input = document.querySelector<HTMLInputElement>("input[data-library-query]")
    if (!input || (document.activeElement !== document.body && document.activeElement !== input)) return
    input.focus({preventScroll:true})
    input.setSelectionRange(...range)
  },[wide])
  const [pins, setPins] = useState(readPins)
  const [place] = useState(readPlace)
  function togglePin(id: string) {
    const next = new Set(pins)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPins(next)
    storePreference("aos-library-pins", JSON.stringify([...next]))
  }
  const [layout, setLayout] = useState(() => {
    const stored = readPreference("aos-library-layout")
    return stored === "list" || stored === "grid" ? stored : "workflow"
  })
  const [sort, setSort] = useState(() => readPreference("aos-library-sort") || "recent")
  useEffect(() => {
    function find(event: KeyboardEvent) {
      const findShortcut = (event.metaKey || event.ctrlKey) ? event.key.toLowerCase() === "f" : event.key === "/"
      if (!findShortcut || event.altKey || event.shiftKey ||
          document.querySelector('[role="dialog"]') || event.target instanceof HTMLInputElement || !search.current) return
      event.preventDefault()
      search.current.focus()
    }
    window.addEventListener("keydown", find)
    return () => window.removeEventListener("keydown", find)
  }, [])
  const [error, setError] = useState("")
  const [ready,setReady] = useState<ReadyImport[]>([])
  const [activity, setActivity] = useState<ImportTask[]>([])
  const [relink,setRelink] = useState<Shoot>()
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    const abort = new AbortController()
    let timer: number | undefined
    let previousRunning = ""
    async function load(initial: boolean) {
      try {
        const { items } = await api<{ items: ImportTask[] }>("/imports", { signal: abort.signal })
        const running = items.some((item) => item.status === "running")
        // Refresh covers at the start and end of processing, never on every tick.
        const activeKeys = items.filter(item=>item.status==="running").map(item=>item.id).join(",")
        if (initial || !running || activeKeys!==previousRunning) {
          const data = await api<{ shoots: Shoot[] }>("/shoots", { signal: abort.signal })
          if (abort.signal.aborted) return
          previousRunning = activeKeys
          setShoots(data.shoots)
          void readyImports(items,data.shoots,abort.signal).then(receipts=>{
            if (!abort.signal.aborted && previousRunning===activeKeys) setReady(receipts)
          })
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
      forgetImport(id)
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
  const showSidebar = wide && sidebar && library.length > 0
  const showTools = library.length > 1 || !!query || view !== "All"
  // Use a small sample of eager covers to choose a shared aspect without
  // requesting additional files or resizing rows during lazy scrolling.
  const shape = filtered.slice(0,3).reduce((sum,s)=>sum+(orientations[s.cover_id??""]??0),0)
  const empty = shoots?.length === 0 && !activity.length && !error
  const progress = place?.progress
  const resumeLabel = recent && place && (place.mode==="loupe"?"Loupe":"Edit") + " · " + (progress?.picks
    ? formatInt(progress.position)+" of "+formatInt(progress.total)+" flagged"
    : "Photo "+formatInt(place.position)+" of "+formatInt(recent.frame_count)+(progress ? " · "+progress.position+"/"+progress.total+" filtered":""))
  const resume = recent && place && <Link data-testid="library-continue" className="library-continue"
        state={place.review ? {review: place.review} : undefined}
        to={`/shoots/${recent.id}/${place.mode}/${encodeURIComponent(place.frameId)}`}>
        <PhotoThumb src={previewUrl(place.frameId)} eager />
        <div>
          <strong>{recent.name}</strong>
          <span>{resumeLabel}</span>
        </div>
        <span>Continue <ArrowRight size={15} /></span>
      </Link>
  const toggle = wide && library.length > 0 && <button className="sidebar-toggle" aria-label="Library sidebar"
          title={showSidebar ? "Hide sidebar" : "Show sidebar"} aria-expanded={showSidebar}
          aria-controls={showSidebar ? "library-sidebar" : undefined}
          onClick={() => {
            setSidebar(!sidebar)
            storePreference("studio-sidebar", sidebar ? "hidden" : "visible")
          }}><PanelLeft size={18}/></button>
  function filterButton(key:LibraryView) {
    const Icon = viewIcons[key]
    const total = groups[key].length
    return <button key={key} data-stage={key} aria-label={key} aria-pressed={!photos && view === key}
      onClick={() => {
        if (photos) setParams({})
        setView(key)
      }}>
      {(showSidebar || key === "Pinned") && <Icon size={18} aria-hidden="true"/>}
      {showSidebar && key === "All" ? "All shoots" : key}
      {(!showSidebar || total>0) && <span title={formatInt(total)}>{showSidebar && key!=="All" && key!=="Pinned" && total>99?"99+":formatInt(total)}</span>}
    </button>
  }
  const heading=photos
    ? photoSet==="five"?"5 stars":photoSet==="picked"?"Flagged":"Photos"
    : showSidebar && view!=="All" ? view+" shoots" : "Shoots"
  const current = recent || library[0]
  const pinnedShoots=library.filter(s=>pins.has(s.id))
  const shortcuts=library.filter(s=>s.id!==current?.id && !pins.has(s.id)).slice(0,5)
  const featured=recent && place ? place.frameId : current?.cover_id
  const [showStages,setShowStages]=useState(()=>readPreference("studio-workflow")!=="hidden")
  const slot = useContext(HeaderSearch)
  const inHeader = wide ? slot : null
  const searchBox = <div className="studio-search" role="search">
    <Search size={15} />
    <input ref={search} type="search" data-library-query="" aria-label="Search shoots" placeholder="Search shoots"
      value={query} onChange={(e) => setQuery(e.target.value)}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing) return
        if (e.key === "Escape") { setQuery(""); e.currentTarget.blur() }
        if (e.key === "Enter" && filtered.length === 1) navigate(destination(filtered[0]))
      }} />
    {!query ? <kbd>/</kbd> : <button type="button" aria-label="Clear search" onClick={() => { setQuery(""); search.current?.focus() }}><X size={15}/></button>}
  </div>
  const sortMenu = <select className="library-sort" aria-label="Sort shoots" value={sort}
    onChange={(e) => { setSort(e.target.value); storePreference("aos-library-sort", e.target.value) }}>
    <option value="recent">Last imported</option>
    <option value="date">Date shot</option>
    <option value="name">Name</option>
  </select>
  const showWorkflow = !photos && layout==="workflow" && filtered.length>0
  const receipts = new Map<string,React.ReactNode>()
  for (const item of ready) {
    const shoot=library.find(s=>s.id===item.shootId)
    if (!shoot || shoot.finished) continue
    // The experimental comparison has its own destination, outside the workflow.
    const key=item.workflow==="preview" ? "compare-"+item.id : shoot.id
    receipts.set(key,<ImportReady key={item.id} shoot={shoot} workflow={item.workflow} clear={()=>{
      forgetImport(item.id)
      setReady(current=>current.filter(other=>other.id!==item.id))
    }}/>)
  }
  return (
    <div className="library-window">
      {!photos && showTools && inHeader && createPortal(searchBox, inHeader)}
      {showSidebar && <aside className="library-sidebar" id="library-sidebar" aria-label="Photo library">
        <div className="library-caption"><h2>Library</h2>{toggle}</div>
        <div className="library-sections" role="group" aria-label="Browse library">
          {filterButton("All")}
          <button aria-label="Photos" aria-pressed={photos && photoSet==="all"} onClick={() => choosePhotos("all")}>
            <Image size={18} aria-hidden="true"/>Photos
            <span>{formatInt(library.reduce((sum,s)=>sum+s.frame_count,0))}</span>
          </button>
          {filterButton("Pinned")}
          <div className="photo-sets" role="group" aria-label="Photo collections">
            <button aria-pressed={photos && photoSet==="picked"} onClick={()=>choosePhotos(photos && photoSet==="picked"?"all":"picked")}>
              <Flag size={15} aria-hidden="true"/>Flagged
            </button>
            <button aria-pressed={photos && photoSet==="five"} onClick={()=>choosePhotos(photos && photoSet==="five"?"all":"five")}>
              <Star size={15} aria-hidden="true"/>5 stars
            </button>
          </div>
        </div>
        <div className="library-sections">
          <button className="rail-disclosure" aria-expanded={showStages} aria-controls="shoot-stages"
            onClick={()=>{
              setShowStages(!showStages)
              storePreference("studio-workflow",showStages?"hidden":"visible")
            }}>
            Workflow <ChevronDown size={14}/>
          </button>
          <div id="shoot-stages" hidden={!showStages} role="group" aria-label="Filter shoots">
            {views.slice(2).map(filterButton)}
          </div>
        </div>
        {(!!pinnedShoots.length || !!shortcuts.length) && <div className="library-shortcuts">
          <SidebarShoots pinned shoots={pinnedShoots} togglePin={togglePin}/>
          <SidebarShoots shoots={shortcuts} togglePin={togglePin}/>
        </div>}
        {current && featured && (recent || layout!=="workflow" || photos) && <div className="rail-resume">
          <Link className="shoot-bookmark" data-testid={recent?"library-continue":undefined}
            state={recent && place?.review ? {review:place.review} : undefined}
            to={recent && place ? `/shoots/${recent.id}/${place.mode}/${encodeURIComponent(place.frameId)}`
              : destination(current)}>
            <PhotoThumb className="bookmark-cover" src={previewUrl(featured)} eager/>
            <span className="bookmark-heading">{recent?"Continue":"Latest shoot"}<ArrowUpRight size={15}/></span>
            <strong>{current.name}</strong>
            <small>{recent && place ?
              resumeLabel :
              `${isEdited(current)?"Review":"Cull"} · ${formatInt(current.frame_count)} ${current.frame_count===1?"photo":"photos"}`}</small>
            {recent && place && <span className="bookmark-progress" aria-hidden="true">
              <span style={{width:100*(progress ? progress.position/progress.total : place.position/recent.frame_count)+"%"}}/>
            </span>}
          </Link>
        </div>}
      </aside>}
      {showSidebar && <PanelDivider side="library"/>}
      <div className="studio-library">
      {drop.hover && <div className="library-drop" role="status">
        <span><Images size={21}/>Release to preview this folder</span>
      </div>}
      {!photos && folderError && <div className="library-drop-error" role="alert">
        Use one local folder path at a time.
        <button aria-label="Dismiss folder warning" onClick={()=>setFolderError(false)}><X size={16}/></button>
      </div>}
      {!empty && <div className="library-toolbar">
        {!showSidebar && toggle}
        <div className="library-title">
          <div className="library-modes">
            {["Shoots","Photos"].map(title => (title==="Photos")===photos
              ? <h1 key={title}>{heading}</h1>
              : !showSidebar && <button key={title} onClick={()=>setParams(photos?{}:{view:"photos"})}>{title}</button>)}
          </div>
          {!photos && library.length > 0 && <p aria-live="polite">
            {filtered.length} {filtered.length === 1 ? "shoot" : "shoots"} · {formatInt(count)} {count === 1 ? "photo" : "photos"}
          </p>}
        </div>
        {!photos && showTools && showSidebar && sortMenu}
        {!photos && library.length > 0 && <div className="studio-views" role="group" aria-label="Library view">
          {([["workflow", PanelsTopLeft], ["grid", LayoutGrid], ["list", List]] as const).map(([id, Icon]) =>
            <button key={id} aria-label={id === "workflow" ? "Workflow view" : id === "list" ? "List view" : "Grid view"} title={id === "workflow" ? "Workflow view" : id === "list" ? "List view" : "Grid view"}
              aria-pressed={layout === id} onClick={() => { setLayout(id); storePreference("aos-library-layout", id) }}>
              <Icon/>
            </button>)}
        </div>}
        <Backup/>
        <Button variant="primary" data-testid="import-button" onClick={() => navigate("/import")}>
          <Plus size={15} /> New shoot
        </Button>
      </div>}
      {!photos && !showSidebar && resume}
      {!photos && showTools && !showSidebar && <div className="library-controls">
          <div className="library-filters" role="group" aria-label="Filter shoots">{views.map(filterButton)}</div>
          {!inHeader && searchBox}
          {sortMenu}
      </div>}
      {activity.map(item=><ImportNotice key={item.id} item={item}
        shoot={library.find(s=>s.id===item.shoot_id)} dismiss={()=>void dismiss(item.id)}/>)}
      {!showWorkflow && [...receipts.values()]}
      {error && (
        <p role="alert" className="text-[var(--bad)]">
          {error}
        </p>
      )}
      {!shoots && !error && <div className="mt-8 h-48 animate-pulse rounded-lg bg-[var(--raised)]" aria-busy="true" />}
      {empty && (
        <div className="studio-empty welcome" data-testid="shoots-empty">
          <div className="first-prints" aria-hidden="true">
            <img src="/welcome/mono.webp" alt=""/>
            <img src="/welcome/after.webp" alt=""/>
            <img src="/welcome/moment.webp" alt=""/>
          </div>
          <div className="first-shoot">
            <h1><span className="sr-only">Shoots · </span>Start your first shoot</h1>
            <p>{drop.ready ? "Drop a folder here or copy it in Finder and press ⌘V to preview." : "Choose a folder to sort, edit and export your photos."} Your originals stay where they are.</p>
            <div className="flex flex-wrap justify-center gap-3">
              <Button variant="primary" data-testid="import-button" onClick={() => navigate("/import")}>
                <Plus size={16}/> Import photos
              </Button>
              <Button data-testid="try-sample" onClick={() => navigate("/import?sample=1")}>Try sample shoot</Button>
            </div>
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
      {photos && !empty && <PhotoFinder searchSlot={inHeader} key={finderKey} onSet={setPhotoSet}/>}
      {relink && <Reconnect shoot={relink} close={()=>setRelink(undefined)} refresh={()=>setRefresh(r=>r+1)}/>}
      {showWorkflow && <ShootWorkflow receipts={receipts}
        shoots={filtered} pins={pins} pin={togglePin} reconnect={setRelink} searching={!!term || view!=="All"}
        update={(id,finished)=>setShoots(prev=>prev?.map(s=>s.id===id?{...s,finished:Number(finished)}:s)??null)}
      />}
      {!photos && layout !== "workflow" && <div className={layout === "list" ? "library-list" : "studio-grid"}
        data-layout={shape>=2?"portrait":shape<=-2?"landscape":"mixed"}>
        {filtered?.map((s, index) => {
          const edited = isEdited(s)
          const pinned = pins.has(s.id)
          const date = new Date(s.shot_at || s.created_at)
          return (
            <article key={s.id} className={layout === "grid" && (s.covers?.length ?? 0) > 1 ? "studio-triptych" : undefined}>
              <Link
                className="studio-cover"
                data-testid="shoot-row"
                aria-label={`Open ${s.name}`}
                to={destination(s)}
              >
                {layout === "grid" && s.covers && s.covers.length > 1 ? (
                  <AlbumCover key={s.covers.join(",")} ids={s.covers} eager={index<3}/>
                ) : s.cover_id ? (
                  <PhotoThumb src={previewUrl(s.cover_id)} eager={index < 6} alt={s.name}
                    onNatural={index<3 ? ({w,h})=>{
                      const id=s.cover_id
                      if(id)setOrientations(prev=>({...prev,[id]:Math.sign(h-w)}))
                    } : undefined} />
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
                  <Link to={destination(s)} title={s.name} className="block truncate text-[15px] font-medium">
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
                  <Link className="studio-resume" to={`/shoots/${s.id}/cull`}>
                    Cull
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
      {!photos && layout!=="list" && library.length===1 && filtered.length===1 &&
        filtered[0].covers && filtered[0].covers.length>0 && filtered[0].frame_count>filtered[0].covers.length &&
        <AlbumStrip key={filtered[0].id} shoot={filtered[0].id} covers={filtered[0].covers}/>}
      </div>
    </div>
  )
}
