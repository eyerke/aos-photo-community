import { useCallback, useMemo, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react"
import { ClientFavorites } from "./ClientFavorites.tsx"
import { Heart, Check, ChevronLeft, ChevronRight, CircleAlert, Columns2, Expand, Flag, ScanEye, SquareSplitHorizontal, Undo2, Grid2X2, Grid3X3, ArrowRight } from "lucide-react"
import { api, previewUrl, renderUrl, type Frame, type Prediction } from "../lib/api.ts"
import { Modal } from "../components/ui/dialog.tsx"
import { DevelopCanvas, type ViewMode } from "./DevelopCanvas.tsx"
import { usableBox, type Inspection } from "../cull/geometry.ts"
import { FaceCompare, type FaceBox } from "./FaceCompare.tsx"
import { useFaceFraming } from "./useFaceFraming.ts"
import { type CropRecipe, recipeFrom } from "./recipe.ts"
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
const hasRepair = (p: Proof) => p.issues.includes("Review eye repair")
const needsEyes = (p: Proof) => hasRepair(p) || p.issues.includes("Check eyes")
const filters = ["All", "Flagged", "Selected", "Review", "Blocked"] as const
const matches = (p: Proof, filter: string) => {
  if (filter === "Flagged") return p.pick === 1
  if (filter === "Review") return p.issues.length > 0 && !p.blocked
  if (filter === "Blocked") return !!p.blocked
  return true
}

export type ProofView = {
  filter: (typeof filters)[number]
  reviewOnly: "warnings" | "eyes" | null
  query: string
  originals: boolean
  large: boolean
  scrollTop: number
}
export type ProofDraft = { key: string; ids: Set<string>; view?: ProofView }

export function ProofSheet({
  shootId,
  photos,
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
  draft: ProofDraft | null
  saveDraft: (draft: ProofDraft) => void
  shootId: string
  photos: Frame[]
  rev: number
  selected: string[]
  scope?: {id:string}[]
  explicit: boolean
  close: () => void
  edit: (id: string) => void
  deliver: (ids: string[]) => void
  sidecars: (ids:string[],key:string,view:ProofView) => void
}) {
  const [favorites, setFavorites] = useState(false)
  // An explicit handoff must never inherit an unrelated whole-shoot draft.
  const scoped = !!scope || explicit || selected.length>1
  const draftKey = "aos-proof-" + shootId
  const workingKey = useMemo(()=>scoped ? JSON.stringify([shootId, scope?.map(p=>p.id), explicit || selected.length>1 ? selected : null]) : "", [scoped, shootId, scope, explicit, selected])
  const [openingDraft] = useState(draft)
  const resume = openingDraft?.key === workingKey ? openingDraft.view : undefined
  const [rows, setRows] = useState<Proof[]>()
  const [error, setError] = useState("")
  const [filter, setFilter] = useState<ProofView["filter"]>(resume?.filter ?? "All")
  const [reviewOnly, setReviewOnly] = useState<ProofView["reviewOnly"]>(resume?.reviewOnly ?? null)
  const [query, setQuery] = useState(resume?.query ?? "")
  const [viewer, setViewer] = useState<{ frames: Proof[]; index: number }>()
  const [originals, setBefore] = useState(resume?.originals ?? false)
  const [peek, setPeek] = useState(false)
  const [large,setLarge]=useState(resume?.large ?? false)
  const before = originals || peek
  const formats=useMemo(()=>new Map(photos.map(f=>[f.id,
    f.height && f.width ? Math.max(.58,Math.min(2,f.width / f.height)) : 1.5])),[photos])
  useEffect(()=>{
    const release=()=>setPeek(false)
    if(viewer || favorites){release();return}
    const up=(event:KeyboardEvent)=>{if(event.key==="\\")release()}
    window.addEventListener("keyup",up)
    window.addEventListener("blur",release)
    document.addEventListener("visibilitychange",release)
    return ()=>{
      window.removeEventListener("keyup",up)
      window.removeEventListener("blur",release)
      document.removeEventListener("visibilitychange",release)
    }
  },[viewer,favorites])
  const [retry,setRetry] = useState(0)
  const [previous,setPrevious] = useState<Set<string>>()
  const grid = useRef<HTMLDivElement>(null)
  const prints = useRef<HTMLDivElement>(null)
  function focusPrint(index:number) {
    const target=prints.current?.children[index]?.querySelector<HTMLButtonElement>(".proof-develop")
    if (!target) return
    target.focus({preventScroll:true})
    target.parentElement?.scrollIntoView({block:"nearest"})
  }
  const anchor = useRef<string | null>(null)
  useEffect(() => {
    anchor.current = null
    if (grid.current?.parentElement) grid.current.parentElement.scrollTop = 0
  }, [filter, query, reviewOnly])
  const scrollTo = useRef(resume?.scrollTop)
  useLayoutEffect(()=>{
    if(!rows || !grid.current?.parentElement || scrollTo.current==null) return
    grid.current.parentElement.scrollTop=scrollTo.current
    scrollTo.current=undefined
  },[rows])
  const [chosen, setChosen] = useState(new Set<string>())
  useEffect(() => {
    const request = new AbortController()
    api<{ frames: Proof[]; preselected?:boolean }>(`/shoots/${shootId}/proof`, { signal: request.signal })
      .then(({ frames, preselected }) => {
        if (request.signal.aborted) return
        const ids = scope && new Set(scope.map(item=>item.id))
        const available = ids ? frames.filter(p=>ids.has(p.id)) : frames
        setRows(available)
        // A new filmstrip batch takes priority over a previous proof draft.
        let selection: Set<string> | undefined
        if ((scoped || resume) && openingDraft?.key === workingKey) selection = openingDraft.ids
        else if (explicit || selected.length > 1) selection = new Set(selected)
        else if (!scoped) {
          try {
            const ids = JSON.parse(sessionStorage.getItem(draftKey) ?? "null")
            if (Array.isArray(ids)) selection = new Set(ids)
          } catch {
            /* session storage may be unavailable */
          }
        }
        // A later cull takes priority over the folder's initial "edit all" intent.
        const allPreselected = preselected && !frames.some(p => p.pick === 1)
        const initial = new Set(available.filter((p) => !p.blocked && (selection ? selection.has(p.id) : allPreselected ? p.pick !== -1 : p.pick === 1)).map((p) => p.id))
        setChosen(initial)
        if (!resume && available.length > 48 && initial.size && initial.size < available.length) setFilter("Selected")
      })
      .catch((err) => {
        if (!request.signal.aborted) setError(err.message)
      })
    return () => request.abort()
  }, [shootId, selected, draftKey, explicit, scoped, scope, retry, openingDraft, workingKey, resume])
  const all = rows ?? []
  const search = query.trim().toLowerCase()
  const results = search ? all.filter((p) => p.filename.toLowerCase().includes(search)) : all
  const visible = results.filter((p) => filter === "Selected"
    ? chosen.has(p.id) && (reviewOnly === "eyes" ? needsEyes(p) : !reviewOnly || p.issues.length > 0)
    : matches(p, filter))
  const active = viewer?.frames[viewer.index]
  function closeViewer() {
    setViewer(undefined)
    // Include/exclude can remove a photo from the Selected filter mid-review.
    // Return to the same photo when possible, or its nearest visible neighbor.
    const at = visible.findIndex(p=>p.id===active?.id)
    const next = at>=0 ? at : Math.min(viewer?.index ?? 0, visible.length-1)
    window.requestAnimationFrame(()=>focusPrint(next))
  }
  function step(delta: number) {
    setViewer((v) => v && ({ ...v, index: (v.index + v.frames.length + delta) % v.frames.length }))
  }
  function source(p: Proof) {
    return p.rendered ? renderUrl(p.id, before ? "before" : "after", rev) : previewUrl(p.id)
  }
  const possible = visible.filter((p) => !p.blocked)
  const checked = possible.length > 0 && possible.every((p) => chosen.has(p.id))
  const eligiblePicks = all.filter(p => p.pick === 1 && !p.blocked)
  const eyes = all.filter((p) => chosen.has(p.id) && needsEyes(p)).length
  const flagged = all.filter((p) => chosen.has(p.id) && p.issues.length).length
  function commit(next:Set<string>, undo=false) {
    anchor.current = null
    setPrevious(undo ? undefined : chosen)
    setChosen(next)
    if (scoped || resume) saveDraft({ key: workingKey, ids: next })
    if (!scoped) {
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
  function selectThrough(index: number, include: boolean, extend: boolean) {
    const start = extend && anchor.current ? visible.findIndex(p => p.id === anchor.current) : -1
    const first = start < 0 ? index : start
    // A filtered-out or blocked photo must never be added by a range gesture.
    toggle(visible.slice(Math.min(first,index), Math.max(first,index)+1).filter(p=>!p.blocked), include)
    anchor.current = visible[first].id
  }
  const shownSelection = visible.filter(p=>chosen.has(p.id))
  const hiddenCount = chosen.size - shownSelection.length
  return (
    <Modal
      open
      xl
      focusTitle
      title={scope ? "Proof sheet · "+scope.length+" in view" : "Proof sheet"}
      testId="proof-sheet"
      onKeyDown={event=>{
        const target = event.target as HTMLElement
        if(event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || event.nativeEvent.isComposing ||
          viewer || favorites || target.closest("input[type=search],textarea,[contenteditable=true]"))return
        if(visible.length && target.matches("h2,.proof-develop")){
          const current=Number(target.dataset.index ?? -1)
          const item=visible[current]
          const key=event.key
          if(key==="ArrowLeft" || key==="ArrowRight" || key==="Home" || key==="End"){
            event.preventDefault()
            event.stopPropagation()
            const next=key==="Home" ? 0 : key==="End" ? visible.length-1 :
              key==="ArrowRight" ? current+1 : current===-1 ? visible.length-1 : current-1
            focusPrint(Math.max(0,Math.min(visible.length-1,next)))
            return
          }
          if(item && (key===" " || key.toLowerCase()==="i")){
            event.preventDefault()
            event.stopPropagation()
            if(event.repeat)return
            if(key===" ")setViewer({frames:visible,index:current})
            else if(!item.blocked){
              selectThrough(current,!chosen.has(item.id),false)
              if(filter==="Selected")window.requestAnimationFrame(()=>focusPrint(Math.min(current,visible.length-2)))
            }
            return
          }
        }
        if(event.key!=="\\")return
        event.preventDefault()
        event.stopPropagation()
        if(!event.repeat)setPeek(true)
      }}
      onOpenChange={(v) => {
        if (!v) close()
      }}
      footer={
        <div className="proof-footer">
          {previous && <button title="Undo proof selection" aria-label="Undo proof selection" className="proof-undo" onClick={()=>commit(previous,true)}><Undo2 size={15}/></button>}
          <span aria-live="polite" className="mr-auto text-xs text-[var(--muted)]">
            {chosen.size} selected{hiddenCount>0 && <button className="proof-hidden" onClick={()=>{setQuery("");setReviewOnly(null);setFilter("Selected")}}> · {hiddenCount} hidden</button>}{flagged > 0 && <button className="text-[var(--warn)]" onClick={() => { setQuery(""); setFilter("Selected"); setReviewOnly("warnings") }}> · {flagged} to review</button>}
            {hiddenCount>0 && shownSelection.length>0 && <button className="proof-exclude" title="Keep only selected photos matching the filter"
              onClick={()=>commit(new Set(shownSelection.map(p=>p.id)))}>Exclude hidden</button>}
          </span>
          <Button onClick={close}>Close</Button>
          <Button
            data-testid="proof-export"
            disabled={!chosen.size}
            onClick={() => deliver(all.filter((p) => chosen.has(p.id)).map((p) => p.id))}
          >
            Export {chosen.size}…
          </Button>
          <Button variant="primary" data-testid="proof-sidecars" disabled={!chosen.size}
            title="Review the selected files and XMP destination before writing"
            onClick={()=>sidecars(all.filter(p=>chosen.has(p.id)).map(p=>p.id), workingKey,
              {filter,reviewOnly,query,originals,large,scrollTop:grid.current?.parentElement?.scrollTop ?? 0})}>Lightroom… <ArrowRight size={14}/></Button>
        </div>
      }
    >
      {!rows ? (
        <div className="proof-loading" role="status">{error || "Checking originals and edited previews…"}
          {error && <Button size="sm" onClick={()=>{setError("");setRetry(n=>n+1)}}>Retry</Button>}
        </div>
      ) : (
        <>
          {favorites && <ClientFavorites shootId={shootId} photos={all} scoped={!!scope}
            close={()=>setFavorites(false)} apply={ids=>{
              commit(ids)
              setFilter("Selected")
              setReviewOnly(null)
              setQuery("")
              setFavorites(false)
            }}/>}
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
            <Button size="sm" aria-pressed={before} title="Hold backslash to see originals" aria-keyshortcuts={"\\"}
              onClick={() => {setPeek(false);setBefore(!before)}}>
              <ScanEye size={15} />
              {before ? "Show edits" : "Show originals"}
            </Button>
            <button className="proof-density" title={large?"Smaller photos":"Larger photos"}
              aria-label="Larger proof photos" aria-pressed={large} onClick={()=>setLarge(!large)}>
              {large?<Grid3X3 size={17}/>:<Grid2X2 size={17}/>}
            </button>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 py-3 text-xs">
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" disabled={!visible.length} onClick={() => setViewer({frames: visible, index: 0})}>
                <Expand size={14} /> Review large
              </Button>
              <Button size="sm" variant="ghost" onClick={()=>setFavorites(true)}>
                <Heart size={14} aria-hidden/> Client favorites
              </Button>
              {reviewOnly ? <button className="text-[var(--warn)]" onClick={() => setReviewOnly(null)}>{reviewOnly === "eyes" ? "Eyes only" : "Warnings only"} ×</button>
                : eyes > 0 ? <button className="inline-flex items-center gap-1 text-[var(--warn)]" onClick={() => {setQuery(""); setFilter("Selected"); setReviewOnly("eyes")}}>
                    <ScanEye size={15}/> Check eyes · {eyes}
                  </button> : <span>{before ? "Originals" : "Edits"} · {visible.length} shown</span>}
            </div>
            <div className="flex items-center gap-4">
              <button
                className="text-[var(--muted)] hover:text-[var(--ink)] disabled:opacity-40"
                disabled={!eligiblePicks.length}
                title={eligiblePicks.length ? "Replace the selection with all available flagged photos" : "No flagged photos are available"}
                onClick={() => {
                  const ids = new Set(eligiblePicks.map(p => p.id))
                  commit(ids)
                  setQuery("")
                  setFilter("Selected")
                  setReviewOnly(null)
                }}
              >
                Select flagged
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
          <div className="proof-photos" ref={prints} data-large={large}>
            {visible.map((p, index) => (
              <article
                key={p.id}
                style={{"--frame-ratio":formats.get(p.id) ?? 1.5} as CSSProperties}
                data-chosen={chosen.has(p.id)}
                className="relative"
              >
                <button className="proof-develop block w-full" data-index={index} aria-label={`Develop ${p.filename}`}
                  title="Develop · Space to inspect · I to change selection · ← → to browse"
                  aria-keyshortcuts="Space I ArrowLeft ArrowRight" onClick={() => edit(p.id)}>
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
                  <label className="flex items-center gap-2 text-[var(--ink)]" title={p.blocked || "Shift-click to select a range of visible photos"}>
                    <input
                      type="checkbox"
                      className="photo-choice"
                      disabled={!!p.blocked}
                      checked={chosen.has(p.id)}
                      onChange={e=>selectThrough(index, e.target.checked, (e.nativeEvent as MouseEvent).shiftKey)}
                    />
                    <span className="truncate">{p.filename}</span>
                    {p.pick === 1 && (
                      <Flag className="ml-auto shrink-0 text-[var(--accent-tint)]" size={14} aria-label="Flagged" />
                    )}
                    {p.pick === -1 && <span className="ml-auto text-xs text-[var(--muted)]">Rejected</span>}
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
            <ProofViewer photos={all} active={active} rev={rev} initialBefore={before}
              index={viewer.index} total={viewer.frames.length} step={step}
              included={chosen.has(active.id)} toggle={()=>toggle([active], !chosen.has(active.id))}
              undo={previous ? ()=>commit(previous,true) : undefined}
              close={closeViewer} edit={()=>edit(active.id)}/>
          )}
        </>
      )}
    </Modal>
  )
}

function ProofViewer({photos,active,rev,initialBefore,index,total,step,included,toggle,undo,close,edit}:{
  photos: Proof[]; active: Proof; rev:number; initialBefore:boolean; index:number; total:number
  step:(delta:number)=>void; included:boolean; toggle:()=>void; undo?:(()=>void)
  close:()=>void; edit:()=>void
}) {
  const [mode,setMode] = useState<ViewMode>(initialBefore ? "before" : "after")
  const [scale,setScale] = useState<Inspection["scale"]>(0)
  const [peek,setPeek] = useState(false)
  const [targets,setTargets] = useState<{id:string;boxes:FaceBox[];names:string[];recipe:CropRecipe}>()
  const [face,setFace] = useState<number>()
  // Keep donor labels in capture order even if a crop removes an earlier face.
  useEffect(()=>{
    if(!hasRepair(active) || !active.rendered) return
    const request = new AbortController()
    api<Frame & {prediction:Prediction|null}>("/frames/"+active.id,{signal:request.signal}).then(frame=>{
      if(request.signal.aborted || !frame.prediction) return
      const boxes:FaceBox[] = []
      const names:string[] = []
      for(const source of frame.blink_patch?.sources ?? []) {
        if(!usableBox(source.bbox)) continue
        boxes.push(source.bbox)
        const donor = photos.find(photo=>photo.id===source.donor_frame_id)
        names.push(donor ? "Eyes from "+donor.filename : "Eyes repaired")
      }
      if(boxes.length) setTargets({id:active.id,boxes,names,recipe:recipeFrom(frame.prediction.crop)})
    }).catch(()=>{ /* Full-size comparison remains available. */ })
    return ()=>request.abort()
  },[active,photos])
  const sources = targets?.id===active.id ? targets : undefined
  const framed=useFaceFraming(active.id,sources?.boxes ?? [],sources?.recipe)
  const repairs = sources && framed.boxes.length ? framed : undefined
  const inspecting = !!repairs && face!=null
  const moveFace = useCallback((delta:number)=>{
    if(repairs) setFace(i=>((i ?? 0)+delta+repairs.boxes.length)%repairs.boxes.length)
  },[repairs])
  const changePhoto = useCallback((delta:number)=>{
    if(total<2) return
    setFace(undefined)
    setTargets(undefined)
    step(delta)
  },[step,total])
  function chooseView(next:ViewMode) {
    setFace(undefined)
    setMode(next)
  }
  useEffect(()=>{
    const release=()=>setPeek(false)
    function onUp(e:KeyboardEvent) { if(e.key==="\\") release() }
    function onKey(e:KeyboardEvent) {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.isComposing) return
      if (e.key==="ArrowLeft" || e.key==="ArrowRight") {
        e.preventDefault()
        const delta=e.key==="ArrowLeft" ? -1 : 1
        if(inspecting) moveFace(delta)
        else changePhoto(delta)
      }
      if(e.repeat) return
      if(e.key==="\\" && active.rendered) setPeek(true)
      if(e.key.toLowerCase()==="f" && repairs) setFace(inspecting ? undefined : 0)
      if(e.key.toLowerCase()==="z") {setFace(undefined); setScale(n=>n ? 0 : 1)}
      if(e.key.toLowerCase()==="c" && active.rendered) chooseView(mode==="side" ? "after" : "side")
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
  },[active,changePhoto,toggle,inspecting,repairs,mode,moveFace])
  const view = peek || !active.rendered ? "before" : mode
  const original = active.rendered ? renderUrl(active.id,"before",rev) : previewUrl(active.id)
  return <Modal open xl title={active.filename} testId="proof-viewer"
    onEscapeKeyDown={event=>{if(inspecting){event.preventDefault();setFace(undefined)}}}
    onOpenChange={open=>{if(!open) close()}}
    footer={<div className="proof-navigation">
      <Button size="sm" onClick={close}>Back to grid</Button>
      <div className="proof-step">
        <button aria-label="Previous photo" disabled={total===1} onClick={()=>changePhoto(-1)}><ChevronLeft size={17}/></button>
        <span aria-live="polite">{index+1} / {total}</span>
        <button aria-label="Next photo" disabled={total===1} onClick={()=>changePhoto(1)}><ChevronRight size={17}/></button>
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
        <button disabled={!active.rendered} aria-pressed={(!inspecting || peek) && view==="after"} onClick={()=>chooseView("after")}>After</button>
        <button aria-pressed={(!inspecting || peek) && view==="before"} onClick={()=>chooseView("before")}>Before</button>
        <button disabled={!active.rendered} aria-label="Split" title="Drag to compare" aria-pressed={(!inspecting || peek) && view==="split"} onClick={()=>chooseView("split")}><SquareSplitHorizontal size={16}/></button>
        <button disabled={!active.rendered} aria-label="Side by side" title="Side by side (C)" aria-pressed={(!inspecting || peek) && view==="side"} onClick={()=>chooseView("side")}><Columns2 size={16}/></button>
      </div>
      {repairs && <button className="proof-repair" aria-pressed={inspecting} aria-label="Check repair"
        title="Check repaired faces (F)" onClick={()=>setFace(inspecting ? undefined : 0)}>
        <ScanEye size={15}/><span>{inspecting ? "Full photo" : "Check repair"}</span>
      </button>}
      <div role="group" aria-label="Zoom">
        {([0,1,2] as const).map(level=><button key={level} aria-pressed={!inspecting && scale===level}
          onClick={()=>{setFace(undefined);setScale(level)}}>{level ? level*100+"%" : "Fit"}</button>)}
      </div>
    </div>
    <div className="proof-stage">
      {repairs && face!=null && !peek && <FaceCompare repairsOnly key={"repairs-"+active.id} id={active.id} rev={rev}
        projection={repairs.projection} boxes={repairs.boxes} index={face} repairLabel={sources?.names[repairs.indices[face]]} move={moveFace} close={()=>setFace(undefined)}/>}
      <DevelopCanvas key={active.id} repaired={hasRepair(active)} frame={active.id} hidden={inspecting && !peek} peek={peek && active.rendered}
        before={original} after={active.rendered ? renderUrl(active.id,"after",rev) : original}
        mode={view} scale={scale} onScale={setScale}/>
    </div>
    <div className="proof-warning" role="status" data-warning={!!active.blocked || !!active.issues.length}>
      {active.blocked || active.issues.length ? <CircleAlert size={14}/> : <Check size={14}/>}
      {active.blocked || active.issues.join(" · ") || "No warnings"}
    </div>
  </Modal>
}
