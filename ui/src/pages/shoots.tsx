import { useEffect, useRef, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { LayoutGrid, List, ArrowUpRight, Images, Plus, Search, X, CircleAlert, LoaderCircle } from "lucide-react"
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

export function ShootsPage() {
  const navigate = useNavigate()
  const [shoots, setShoots] = useState<Shoot[] | null>(null)
  const [query, setQuery] = useState("")
  const search = useRef<HTMLInputElement>(null)
  const [layout, setLayout] = useState(() => localStorage.getItem("aos-library-layout") === "list" ? "list" : "grid")
  const [sort, setSort] = useState(() => localStorage.getItem("aos-library-sort") || "recent")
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
  const filtered = library.filter((s) => s.name.toLowerCase().includes(query.toLowerCase().trim()))
  if (sort === "name") filtered.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
  if (sort === "date") filtered.sort((a, b) => (b.shot_at || b.created_at).localeCompare(a.shot_at || a.created_at))
  const count = filtered.reduce((sum,s) => sum + s.frame_count, 0)
  const empty = shoots?.length === 0 && !activity.length && !error
  return (
    <div className="studio-library">
      {!empty && <div className="library-toolbar">
        <div className="library-title">
          <h1>Shoots</h1>
          {library.length > 0 && <p aria-live="polite">
            {filtered.length} {filtered.length === 1 ? "shoot" : "shoots"} · {formatInt(count)} {count === 1 ? "photo" : "photos"}
          </p>}
        </div>
        {(library.length > 1 || query) && <>
          <label className="studio-search">
            <Search size={15} />
            <input ref={search} type="search" aria-label="Search shoots" placeholder="Search shoots"
              value={query} onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Escape") { setQuery(""); e.currentTarget.blur() } }} />
            {!query && <kbd>/</kbd>}
          </label>
          <select className="library-sort" aria-label="Sort shoots" value={sort}
            onChange={(e) => { setSort(e.target.value); localStorage.setItem("aos-library-sort", e.target.value) }}>
            <option value="recent">Last imported</option>
            <option value="date">Date shot</option>
            <option value="name">Name</option>
          </select>
        </>}
        {library.length > 0 && <div className="studio-views" role="group" aria-label="Library view">
          {([["grid", LayoutGrid], ["list", List]] as const).map(([id, Icon]) =>
            <button key={id} aria-label={id === "list" ? "List view" : "Grid view"} title={id === "list" ? "List view" : "Grid view"}
              aria-pressed={layout === id} onClick={() => { setLayout(id); localStorage.setItem("aos-library-layout", id) }}>
              <Icon/>
            </button>)}
        </div>}
        <Button variant="primary" data-testid="import-button" onClick={() => navigate("/import")}>
          <Plus size={15} /> Import
        </Button>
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
          <p>Choose a folder to sort, edit and export your photos.<br/>Your originals stay where they are.</p>
          <div className="flex flex-wrap justify-center gap-3">
            <Button variant="primary" data-testid="import-button" onClick={() => navigate("/import")}>
              <Plus size={16}/> Import photos
            </Button>
            <Button data-testid="try-sample" onClick={() => navigate("/import?sample=1")}>Try sample shoot</Button>
          </div>
        </div>
      )}
      {!!query && !!shoots?.length && !filtered?.length && (
        <div className="studio-empty">
          No matching shoots.<Button onClick={() => setQuery("")}>Clear search</Button>
        </div>
      )}
      <div className={layout === "list" ? "library-list" : "studio-grid"}>
        {filtered?.map((s, index) => {
          const edited = ["edited", "written", "delivered", "learned"].includes(s.status)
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
                <span className="library-stage">{stages[s.status] || s.status}</span>
              </Link>
              <div className="library-meta">
                <div className="min-w-0 flex-1">
                  <Link to={`/shoots/${s.id}/cull`} title={s.name} className="block truncate text-[15px] font-medium">
                    {s.name}
                  </Link>
                  <p className="mt-1 text-xs text-[var(--muted)]">
                    {formatInt(s.frame_count)} {s.frame_count === 1 ? "photo" : "photos"}
                    {Number.isFinite(date.getTime()) &&
                      "  ·  " + date.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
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
      </div>
    </div>
  )
}
