import { useMemo, useEffect, useRef, useState } from "react"
import { Check, ChevronLeft, ChevronRight, CircleAlert, Columns2, Expand, Flag, ScanEye, SquareSplitHorizontal, Undo2 } from "lucide-react"
import { api, previewUrl, renderUrl } from "../lib/api.ts"
import { Modal } from "../components/ui/dialog.tsx"
import { DevelopCanvas, type ViewMode } from "./DevelopCanvas.tsx"
import type { Inspection } from "../cull/geometry.ts"
import "../styles/proof.css"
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

type Draft = { key: string; ids: Set<string> }

export function ProofSheet({
  shootId,
  draft,
  saveDraft,
  rev,
  selected,
  scope,
  explicit,
  close,
  edit,
  deliver,
  sidecars,
}: {
  draft: Draft | null
  saveDraft: (draft: Draft) => void
  shootId: string
  rev: number
  selected: string[]
  scope?: {id:string}[]
  explicit: boolean
  close: () => void
  edit: (id: string) => void
  deliver: (ids: string[]) => void
  sidecars: (ids:string[]) => void
}) {
  const [openingDraft] = useState(draft)
  const [rows, setRows] = useState<Proof[]>()
  const [error, setError] = useState("")
  const [filter, setFilter] = useState<(typeof filters)[number]>("All")
  const [reviewOnly, setReviewOnly] = useState<"warnings" | "eyes" | null>(null)
  const [query, setQuery] = useState("")
  const [viewer, setViewer] = useState<{ frames: Proof[]; index: number }>()
  const [before, setBefore] = useState(false)
  const [retry,setRetry] = useState(0)
  const [previous,setPrevious] = useState<Set<string>>()
  const grid = useRef<HTMLDivElement>(null)
  useEffect(() => { if (grid.current?.parentElement) grid.current.parentElement.scrollTop = 0 }, [filter, query, reviewOnly])
  // An explicit handoff must never inherit an unrelated whole-shoot draft.
  const scoped = !!scope || explicit || selected.length>1
  const draftKey = "aos-proof-" + shootId
  // Keep corrections across a trip to Develop only for this working set.
  const workingKey = useMemo(()=>scoped ? JSON.stringify([shootId, scope?.map(p=>p.id), explicit || selected.length>1 ? selected : null]) : "", [scoped, shootId, scope, explicit, selected])
  const [chosen, setChosen] = useState(new Set<string>())
  useEffect(() => {
    const request = new AbortController()
    api<{ frames: Proof[] }>(`/shoots/${shootId}/proof`, { signal: request.signal })
      .then(({ frames }) => {
        if (request.signal.aborted) return
        const ids = scope && new Set(scope.map(item=>item.id))
        const available = ids ? frames.filter(p=>ids.has(p.id)) : frames
        setRows(available)
        // A new filmstrip batch takes priority over a previous proof draft.
        let selection: Set<string> | undefined
        if (scoped && openingDraft?.key === workingKey) selection = openingDraft.ids
        else if (explicit || selected.length > 1) selection = new Set(selected)
        else if (!scoped) {
          try {
            const ids = JSON.parse(sessionStorage.getItem(draftKey) ?? "null")
            if (Array.isArray(ids)) selection = new Set(ids)
          } catch {
            /* session storage may be unavailable */
          }
        }
        const initial = new Set(available.filter((p) => !p.blocked && (selection ? selection.has(p.id) : p.pick === 1)).map((p) => p.id))
        setChosen(initial)
        if (available.length > 48 && initial.size && initial.size < available.length) setFilter("Selected")
      })
      .catch((err) => {
        if (!request.signal.aborted) setError(err.message)
      })
    return () => request.abort()
  }, [shootId, selected, draftKey, explicit, scoped, scope, retry, openingDraft, workingKey])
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
  function commit(next:Set<string>, undo=false) {
    setPrevious(undo ? undefined : chosen)
    setChosen(next)
    if (scoped) saveDraft({ key: workingKey, ids: next })
    else {
      try { sessionStorage.setItem(draftKey, JSON.stringify([...next])) } catch { /* Keep in-memory choices. */ }
    }
  }
  function toggle(items: Proof[], include: boolean) {
    const next = new Set(chosen)
    for (const p of items) {
      if (include) next.add(p.id)
      else next.delete(p.id)
    }
    commit(next)
  }
  const hiddenCount = chosen.size - visible.filter(p=>chosen.has(p.id)).length
  return (
    <Modal
      open
      xl
      title={scope ? "Proof sheet · "+scope.length+" in view" : "Proof sheet"}
      testId="proof-sheet"
      onOpenChange={(v) => {
        if (!v) close()
      }}
      footer={
        <div className="proof-footer">
          {previous && <button title="Undo proof selection" aria-label="Undo proof selection" className="proof-undo" onClick={()=>commit(previous,true)}><Undo2 size={15}/></button>}
          <span aria-live="polite" className="mr-auto text-xs text-[var(--muted)]">
            {chosen.size} selected{hiddenCount>0 && <button className="proof-hidden" onClick={()=>{setQuery("");setReviewOnly(null);setFilter("Selected")}}> · {hiddenCount} hidden</button>}{flagged > 0 && <button className="text-[var(--warn)]" onClick={() => { setQuery(""); setFilter("Selected"); setReviewOnly("warnings") }}> · {flagged} to review</button>}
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
        <div className="proof-loading" role="status">{error || "Checking originals and edited previews…"}
          {error && <Button size="sm" onClick={()=>{setError("");setRetry(n=>n+1)}}>Retry</Button>}
        </div>
      ) : (
        <>
          <div className="proof-controls" ref={grid}>
          <div className="proof-filters flex flex-wrap items-center gap-2 border-b border-[var(--line-strong)] pb-3">
            <div className="flex flex-wrap gap-2">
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
            </div>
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
                  commit(ids)
                  setQuery("")
                  setFilter("Selected")
                  setReviewOnly(null)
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
          <div className="proof-photos" data-size={Math.min(visible.length,4)}>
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
            <ProofViewer active={active} rev={rev} initialBefore={before}
              index={viewer.index} total={viewer.frames.length} step={step}
              included={chosen.has(active.id)} toggle={()=>toggle([active], !chosen.has(active.id))}
              undo={previous ? ()=>commit(previous,true) : undefined}
              close={()=>setViewer(undefined)} edit={()=>edit(active.id)}/>
          )}
        </>
      )}
    </Modal>
  )
}

function ProofViewer({active,rev,initialBefore,index,total,step,included,toggle,undo,close,edit}:{
  active: Proof; rev:number; initialBefore:boolean; index:number; total:number
  step:(delta:number)=>void; included:boolean; toggle:()=>void; undo?:(()=>void)
  close:()=>void; edit:()=>void
}) {
  const [mode,setMode] = useState<ViewMode>(initialBefore ? "before" : "after")
  const [scale,setScale] = useState<Inspection["scale"]>(0)
  const [peek,setPeek] = useState(false)
  useEffect(()=>{
    const release=()=>setPeek(false)
    function onUp(e:KeyboardEvent) { if(e.key==="\\") release() }
    function onKey(e:KeyboardEvent) {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.isComposing) return
      if (e.key==="ArrowLeft" || e.key==="ArrowRight") {
        e.preventDefault()
        step(e.key==="ArrowLeft" ? -1 : 1)
      }
      if(e.repeat) return
      if(e.key==="\\" && active.rendered) setPeek(true)
      if(e.key.toLowerCase()==="z") setScale(n=>n ? 0 : 1)
      if(e.key.toLowerCase()==="c" && active.rendered) setMode(m=>m==="side" ? "after" : "side")
      if(e.key.toLowerCase()==="i" && !active.blocked) toggle()
    }
    window.addEventListener("keydown",onKey)
    window.addEventListener("keyup",onUp)
    window.addEventListener("blur",release)
    return ()=>{
      window.removeEventListener("keydown",onKey)
      window.removeEventListener("keyup",onUp)
      window.removeEventListener("blur",release)
    }
  },[active,step,toggle])
  const view = peek || !active.rendered ? "before" : mode
  const original = active.rendered ? renderUrl(active.id,"before",rev) : previewUrl(active.id)
  return <Modal open xl title={active.filename} testId="proof-viewer" onOpenChange={open=>{if(!open) close()}}
    footer={<div className="proof-navigation">
      <Button size="sm" onClick={close}>Back to grid</Button>
      <div className="proof-step">
        <button aria-label="Previous photo" disabled={total===1} onClick={()=>step(-1)}><ChevronLeft size={17}/></button>
        <span aria-live="polite">{index+1} / {total}</span>
        <button aria-label="Next photo" disabled={total===1} onClick={()=>step(1)}><ChevronRight size={17}/></button>
      </div>
      <div className="proof-actions">
        {undo && <button className="proof-undo" aria-label="Undo proof selection" title="Undo proof selection" onClick={undo}><Undo2 size={15}/></button>}
        <Button size="sm" onClick={edit}>Develop</Button>
        <Button size="sm" variant={included ? "primary" : "outline"} aria-pressed={included}
          title="Include or remove from export (I)" disabled={!!active.blocked} onClick={toggle}>
          {included && <Check size={14}/>}{included ? "Included" : "Include in export"}
        </Button>
      </div>
    </div>}>
    <div className="proof-tools">
      <div role="group" aria-label="Comparison">
        <button disabled={!active.rendered} aria-pressed={view==="after"} onClick={()=>setMode("after")}>After</button>
        <button aria-pressed={view==="before"} onClick={()=>setMode("before")}>Before</button>
        <button disabled={!active.rendered} aria-label="Split" title="Drag to compare" aria-pressed={view==="split"} onClick={()=>setMode("split")}><SquareSplitHorizontal size={16}/></button>
        <button disabled={!active.rendered} aria-label="Side by side" title="Side by side (C)" aria-pressed={view==="side"} onClick={()=>setMode("side")}><Columns2 size={16}/></button>
      </div>
      <div role="group" aria-label="Zoom">
        {([0,1,2] as const).map(level=><button key={level} aria-pressed={scale===level}
          onClick={()=>setScale(level)}>{level ? level*100+"%" : "Fit"}</button>)}
      </div>
    </div>
    <div className="proof-stage">
      <DevelopCanvas key={active.id} frame={active.id} hidden={false} peek={peek && active.rendered}
        before={original} after={active.rendered ? renderUrl(active.id,"after",rev) : original}
        mode={view} scale={scale} onScale={setScale}/>
    </div>
    <div className="proof-warning" role="status" data-warning={!!active.blocked || !!active.issues.length}>
      {active.blocked || active.issues.length ? <CircleAlert size={14}/> : <Check size={14}/>}
      {active.blocked || active.issues.join(" · ") || "No warnings"}
    </div>
  </Modal>
}
