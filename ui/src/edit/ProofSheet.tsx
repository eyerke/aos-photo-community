import { useEffect, useRef, useState } from "react"
import { ChevronLeft, ChevronRight, CircleAlert, Expand, Flag, ScanEye } from "lucide-react"
import { api, previewUrl, renderUrl } from "../lib/api.ts"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"

type Proof = {
  id: string
  filename: string
  pick: number | null
  blocked: string | null
  issues: string[]
  rendered: boolean
  highlights: number | null
  shadows: number | null
}
const filters = ["All", "Picks", "Selected", "Review", "Blocked"] as const
const matches = (p: Proof, filter: string) => {
  if (filter === "Picks") return p.pick === 1
  if (filter === "Review") return p.issues.length > 0 && !p.blocked
  if (filter === "Blocked") return !!p.blocked
  return true
}

export function ProofSheet({
  shootId,
  rev,
  selected,
  close,
  edit,
  deliver,
  sidecars,
}: {
  shootId: string
  rev: number
  selected: string[]
  close: () => void
  edit: (id: string) => void
  deliver: (ids: string[]) => void
  sidecars: (ids:string[]) => void
}) {
  const [rows, setRows] = useState<Proof[]>()
  const [error, setError] = useState("")
  const [filter, setFilter] = useState<(typeof filters)[number]>("All")
  const [reviewOnly, setReviewOnly] = useState<"warnings" | "eyes" | null>(null)
  const [query, setQuery] = useState("")
  const [viewer, setViewer] = useState<{ frames: Proof[]; index: number }>()
  const [before, setBefore] = useState(false)
  const reviewing = !!viewer
  useEffect(() => {
    if (!reviewing) return
    function navigate(e: KeyboardEvent) {
      if (e.metaKey || e.ctrlKey || e.altKey || !["ArrowLeft", "ArrowRight"].includes(e.key)) return
      e.preventDefault()
      e.stopPropagation()
      step(e.key === "ArrowLeft" ? -1 : 1)
    }
    window.addEventListener("keydown", navigate, true)
    return () => window.removeEventListener("keydown", navigate, true)
  }, [reviewing])
  const grid = useRef<HTMLDivElement>(null)
  useEffect(() => { if (grid.current?.parentElement) grid.current.parentElement.scrollTop = 0 }, [filter, query, reviewOnly])
  const draftKey = "aos-proof-" + shootId
  const [chosen, setChosen] = useState(new Set<string>())
  useEffect(() => {
    const request = new AbortController()
    api<{ frames: Proof[] }>(`/shoots/${shootId}/proof`, { signal: request.signal })
      .then(({ frames }) => {
        if (request.signal.aborted) return
        setRows(frames)
        // A new filmstrip batch takes priority over a previous proof draft.
        let selection: Set<string> | undefined
        if (selected.length > 1) selection = new Set(selected)
        else {
          try {
            const ids = JSON.parse(sessionStorage.getItem(draftKey) ?? "null")
            if (Array.isArray(ids)) selection = new Set(ids)
          } catch {
            /* session storage may be unavailable */
          }
        }
        const initial = new Set(frames.filter((p) => !p.blocked && (selection ? selection.has(p.id) : p.pick === 1)).map((p) => p.id))
        setChosen(initial)
        if (frames.length > 48 && initial.size && initial.size < frames.length) setFilter("Selected")
      })
      .catch((err) => {
        if (!request.signal.aborted) setError(err.message)
      })
    return () => request.abort()
  }, [shootId, selected, draftKey])
  const all = rows ?? []
  const search = query.trim().toLowerCase()
  const results = search ? all.filter((p) => p.filename.toLowerCase().includes(search)) : all
  const visible = results.filter((p) => filter === "Selected"
    ? chosen.has(p.id) && (reviewOnly === "eyes" ? p.issues.includes("Check eyes") : !reviewOnly || p.issues.length > 0)
    : matches(p, filter))
  const active = viewer?.frames[viewer.index]
  function step(delta: number) {
    setViewer((v) => v && ({ ...v, index: (v.index + v.frames.length + delta) % v.frames.length }))
  }
  function source(p: Proof) {
    return p.rendered ? renderUrl(p.id, before ? "before" : "after", rev) : previewUrl(p.id)
  }
  const possible = visible.filter((p) => !p.blocked)
  const checked = possible.length > 0 && possible.every((p) => chosen.has(p.id))
  const eyes = all.filter((p) => chosen.has(p.id) && p.issues.includes("Check eyes")).length
  const flagged = all.filter((p) => chosen.has(p.id) && p.issues.length).length
  function toggle(items: Proof[], include: boolean) {
    const next = new Set(chosen)
    for (const p of items) {
      if (include) next.add(p.id)
      else next.delete(p.id)
    }
    setChosen(next)
    try {
      sessionStorage.setItem(draftKey, JSON.stringify([...next]))
    } catch {
      /* Keep in-memory choices. */
    }
  }
  return (
    <Modal
      open
      xl
      title="Proof sheet"
      testId="proof-sheet"
      onOpenChange={(v) => {
        if (!v) close()
      }}
      footer={
        <div className="flex flex-wrap items-center gap-3">
          <span aria-live="polite" className="mr-auto text-xs text-[var(--muted)]">
            {chosen.size} selected{flagged > 0 && <button className="text-[var(--warn)]" onClick={() => { setQuery(""); setFilter("Selected"); setReviewOnly("warnings") }}> · {flagged} to review</button>}
          </span>
          <Button onClick={close}>Close</Button>
          <Button data-testid="proof-sidecars" disabled={!chosen.size} onClick={()=>sidecars(all.filter(p=>chosen.has(p.id)).map(p=>p.id))}>Lightroom…</Button>
          <Button
            variant="primary"
            data-testid="proof-export"
            disabled={!chosen.size}
            onClick={() => deliver(all.filter((p) => chosen.has(p.id)).map((p) => p.id))}
          >
            Export {chosen.size}…
          </Button>
        </div>
      }
    >
      {!rows ? (
        <p role="status">{error || "Checking original files and measuring edited previews…"}</p>
      ) : (
        <>
          <div className="proof-controls" ref={grid}>
          <div className="flex flex-wrap items-center gap-2 border-b border-[var(--line-strong)] pb-3">
            {filters.map((name) => (
              <Button
                size="sm"
                key={name}
                variant={filter === name ? "primary" : "ghost"}
                aria-pressed={filter === name}
                onClick={() => { setFilter(name); setReviewOnly(null) }}
              >
                {name}{" "}
                <span className="num">{results.filter((p) => name === "Selected" ? chosen.has(p.id) : matches(p, name)).length}</span>
              </Button>
            ))}
            <input className="proof-search ml-auto" type="search" placeholder="Find a file" aria-label="Find a file" value={query} onChange={(e) => setQuery(e.target.value)} />
            <Button size="sm" aria-pressed={before} onClick={() => setBefore(!before)}>
              <ScanEye size={15} />
              {before ? "Show edits" : "Show originals"}
            </Button>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 py-3 text-xs">
            <div className="flex items-center gap-3">
              <Button size="sm" disabled={!visible.length} onClick={() => setViewer({frames: visible, index: 0})}>
                <Expand size={14} /> Review large
              </Button>
              {reviewOnly ? <button className="text-[var(--warn)]" onClick={() => setReviewOnly(null)}>{reviewOnly === "eyes" ? "Eyes only" : "Warnings only"} ×</button>
                : eyes > 0 ? <button className="inline-flex items-center gap-1 text-[var(--warn)]" onClick={() => {setQuery(""); setFilter("Selected"); setReviewOnly("eyes")}}>
                    <ScanEye size={15}/> Check eyes · {eyes}
                  </button> : <span>{before ? "Originals" : "Edits"} · {visible.length} shown</span>}
            </div>
            <div className="flex items-center gap-4">
              <button
                className="text-[var(--muted)] hover:text-[var(--ink)]"
                onClick={() => {
                  const picks = all.filter((p) => p.pick === 1 && !p.blocked)
                  const ids = new Set(picks.map((p) => p.id))
                  setChosen(ids)
                  setQuery("")
                  setFilter("Selected")
                  setReviewOnly(null)
                  try {
                    sessionStorage.removeItem(draftKey)
                  } catch {
                    /* optional */
                  }
                }}
              >
                Use picks
              </button>
              <button
                className="text-[var(--accent-tint)] disabled:opacity-50"
                disabled={!possible.length}
                onClick={() => toggle(possible, !checked)}
              >
                {checked ? "Deselect visible" : "Select visible"}
              </button>
            </div>
          </div>
          </div>
          {!visible.length && <p className="py-12 text-center">{reviewOnly && !search ? "No selected photos need review." : "No photos in this view."} <button className="text-[var(--accent-tint)]" onClick={() => {setQuery(""); setFilter("All"); setReviewOnly(null)}}>Show all</button></p>}
          <div className="proof-photos">
            {visible.map((p, index) => (
              <article
                key={p.id}
                className={`relative overflow-hidden rounded-md border bg-[var(--base)] ${chosen.has(p.id) ? "border-[var(--accent-tint)]" : "border-[var(--line-strong)]"}`}
              >
                <button className="block w-full bg-black" aria-label={`Develop ${p.filename}`} onClick={() => edit(p.id)}>
                  <img
                    className="w-full object-contain"
                    loading="lazy"
                    src={source(p)}
                    alt={p.filename}
                  />
                </button>
                <button className="proof-expand" aria-label={`Inspect ${p.filename}`} onClick={() => setViewer({ frames: visible, index })}>
                  <Expand size={16} />
                </button>
                <div className="space-y-2 p-3">
                  <label className="flex items-center gap-2 text-[var(--ink)]">
                    <input
                      type="checkbox"
                      className="size-4 accent-[var(--accent)]"
                      disabled={!!p.blocked}
                      checked={chosen.has(p.id)}
                      onChange={(e) => toggle([p], e.target.checked)}
                    />
                    <span className="truncate">{p.filename}</span>
                    {p.pick === 1 && (
                      <Flag className="ml-auto shrink-0 text-[var(--accent-tint)]" size={14} aria-label="Pick" />
                    )}
                    {p.pick === -1 && <span className="ml-auto text-xs text-[var(--muted)]">Reject</span>}
                  </label>
                  {(p.blocked || p.issues.length > 0) && <div
                    className="flex items-center gap-1.5 text-xs"
                    style={{ color: p.blocked ? "var(--bad)" : p.issues.length ? "var(--warn)" : "var(--good)" }}
                  >
                    <CircleAlert className="shrink-0" size={14} />
                    {p.blocked || p.issues.join(" · ")}
                  </div>}
                </div>
              </article>
            ))}
          </div>
          {viewer && active && (
            <Modal open xl title={active.filename} testId="proof-viewer" onOpenChange={(open) => { if (!open) setViewer(undefined) }}
              footer={<div className="flex flex-wrap items-center gap-2">
                <Button onClick={() => setViewer(undefined)}>Back to grid</Button>
                <Button aria-label="Previous photo" onClick={() => step(-1)}><ChevronLeft size={16}/></Button>
                <span className="num text-xs" aria-live="polite">{viewer.index + 1} / {viewer.frames.length}</span>
                <Button aria-label="Next photo" onClick={() => step(1)}><ChevronRight size={16}/></Button>
                <Button className="ml-auto" disabled={!active.rendered} aria-pressed={before} onClick={() => setBefore(!before)}>{before ? "Show edit" : "Show original"}</Button>
                <Button onClick={() => edit(active.id)}>Develop</Button>
                <Button variant={chosen.has(active.id) ? "primary" : "outline"} aria-pressed={chosen.has(active.id)} disabled={!!active.blocked}
                  onClick={() => toggle([active], !chosen.has(active.id))}>{chosen.has(active.id) ? "Included" : "Include in export"}</Button>
              </div>}>
              <div className="proof-stage">
                <img key={source(active)} src={source(active)} alt={active.filename}/>
                <span aria-live="polite">{active.blocked || active.issues.join(" · ") || "No warnings"}</span>
              </div>
            </Modal>
          )}
        </>
      )}
    </Modal>
  )
}
