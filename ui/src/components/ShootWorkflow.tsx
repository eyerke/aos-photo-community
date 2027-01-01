import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react"
import { Link } from "react-router-dom"
import { ArrowRight, Check, ChevronRight, CircleCheck, FolderSync, Images, Pin, RotateCcw, Files, ScanSearch, TriangleAlert, ChevronLeft, Columns2, Undo2, X, Sparkles } from "lucide-react"
import { api, previewUrl, renderUrl, type Shoot } from "../lib/api.ts"
import { formatInt } from "../lib/format.ts"
import { readPreference, storePreference } from "../lib/library.ts"
import { destination, hasEdits, reviewPlan, type WorkflowDetail, type ReviewItem } from "../lib/shootFlow.ts"
import { printLayout } from "../lib/printLayout.ts"
import { PhotoThumb } from "./PhotoThumb.tsx"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"

type Props = {
  shoots: Shoot[]
  pins: Set<string>
  pin: (id: string) => void
  reconnect: (shoot: Shoot) => void
  update: (id: string, finished: boolean) => void
  searching: boolean
  receipts: ReadonlyMap<string,ReactNode>
}
const count = (n: number, item = "photo") => formatInt(n) + " " + item + (n === 1 ? "" : "s")
const base = (s: Shoot) => "/shoots/" + s.id
const picks = (s: Shoot) => s.pick_count ?? 0
function next(s: Shoot) {
  if (hasEdits(s)) return "Review edits"
  return s.status === "culled" || picks(s) ? "Review photos" : "Start culling"
}
// Keep the chosen workflow when returning from an editor. A new import or
// changed sort order takes priority, and no filenames go into storage.
let lastWorkflow: { id:string; first:string } | undefined
function Cover({ shoot, children, remember }: { shoot: Shoot; children?: ReactNode; remember?: (id:string)=>void }) {
  const ids = [...new Set([shoot.cover_id, ...(shoot.covers ?? [])].filter((id):id is string=>!!id))]
    .slice(0,3)
  // Compose the contact sheet from the original aspect ratios. Keep the
  // photographer’s cover first, even if a different image would fit better.
  const [ratios,setRatios] = useState<Record<string,number>>({})
  const {ratio, stacked, composition} = printLayout(ids.map(id=>ratios[id]))
  const cover = <Link className="flow-cover" to={destination(shoot)} data-testid="shoot-row" aria-label={"Open " + shoot.name}
    style={composition} data-frames={ids.length} data-wide={stacked}>
    {ids.length ? ids.map(id=><span key={id} className="flow-print">
      <PhotoThumb src={previewUrl(id)} eager={!children} onNatural={({w,h})=>setRatios(prev=>({...prev,[id]:w/h}))}/>
    </span>) : <Images size={25}/>}
    <span className="sr-only">{shoot.name}</span>
  </Link>
  if (!children) return cover
  return <article onClickCapture={()=>remember?.(shoot.id)} style={{"--print-aspect":ratio} as CSSProperties}>
    {cover}{children}
  </article>
}

export function ShootWorkflow({ shoots, pins, pin, reconnect, update, searching, receipts }: Props) {
  const [finished, setFinished] = useState(false)
  const [focus, setFocus] = useState(() => lastWorkflow?.first === shoots[0]?.id ? lastWorkflow?.id ?? "" : "")
  const [justFinished, setJustFinished] = useState<Shoot>()
  const [restoring, setRestoring] = useState(false)
  const [restoreFailed, setRestoreFailed] = useState(false)
  const top = useRef<HTMLDivElement>(null)
  const done = shoots.filter(s => s.finished).length
  const showingDone = !searching && done > 0 && (finished || done === shoots.length)
  const list = searching ? shoots : shoots.filter(s => !!s.finished === showingDone)
  const active = list.find(s => s.id === focus) ?? list[0]
  const remember = (id:string) => { lastWorkflow = {id,first:shoots[0].id} }
  const rest = list.filter(s => s !== active)
  const position = list.indexOf(active)
  function browse(step:number) {
    const target = list[(position + step + list.length) % list.length]
    setFocus(target.id)
    remember(target.id)
  }
  function controls(s: Shoot) {
    const pinned = pins.has(s.id)
    return <div className="flow-tools">
      <button title="Reconnect originals" aria-label={"Reconnect originals for " + s.name} onClick={()=>reconnect(s)}><FolderSync/></button>
      <button aria-pressed={pinned} title={pinned ? "Unpin" : "Pin shoot"} aria-label={"Pin " + s.name}
        onClick={()=>{lastWorkflow=undefined;setFocus("");pin(s.id)}}><Pin/></button>
    </div>
  }
  async function reopen(s:Shoot) {
    if (restoring) return
    setRestoring(true)
    setRestoreFailed(false)
    try {
      await api(base(s)+"/workflow", {method:"POST",body:JSON.stringify({finished:false})})
      update(s.id,false)
      setFocus(s.id)
      setFinished(false)
      remember(s.id)
      setJustFinished(undefined)
    } catch { setRestoreFailed(true) }
    finally { setRestoring(false) }
  }
  if (!active) return null
  const justImported=receipts.has(active.id)
  return <div ref={top} className="shoot-flow" data-testid="shoot-workflow">
    {[...receipts].map(([id,notice])=>id!==active.id && notice)}
    {!searching && done > 0 && <div className="flow-switch" role="group" aria-label="Shoot progress">
      <button disabled={done === shoots.length} aria-pressed={!showingDone} onClick={()=>setFinished(false)}>In progress · {shoots.length-done}</button>
      <button aria-pressed={showingDone} onClick={()=>setFinished(true)}>Finished · {done}</button>
    </div>}
    {justFinished && !showingDone && !searching && shoots.some(s=>s.id===justFinished.id && s.finished) &&
      <div className="flow-receipt" role="status">
        <CircleCheck size={17}/><span>{restoreFailed ? "Couldn’t reopen. Try again." : justFinished.name+" marked finished"}</span>
        <button disabled={restoring} onClick={()=>void reopen(justFinished)}>Reopen shoot</button>
        <button aria-label="Dismiss" onClick={()=>setJustFinished(undefined)}><X size={15}/></button>
      </div>}
    <article className="flow-feature" data-testid={justImported?"background-ready":undefined} onClickCapture={()=>remember(active.id)}>
      <div className="flow-album">
        <Cover key={active.id} shoot={active}/>
        {list.length > 1 && <div className="flow-browse" role="group" aria-label="Browse shoots"
          onKeyDown={event=>{
            if(event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return
            if(event.key!=="ArrowLeft" && event.key!=="ArrowRight") return
            event.preventDefault()
            event.stopPropagation()
            browse(event.key==="ArrowLeft"?-1:1)
          }}>
          <button aria-label="Previous shoot" title="Previous shoot (←)" onClick={()=>browse(-1)}><ChevronLeft/></button>
          <span aria-live="polite" aria-atomic="true"><span className="sr-only">{active.name}, </span>
            {formatInt(position+1)} of {formatInt(list.length)}
          </span>
          <button aria-label="Next shoot" title="Next shoot (→)" onClick={()=>browse(1)}><ChevronRight/></button>
        </div>}
      </div>
      <div className="flow-info">
        {justImported && <span className="sr-only" role="status">{active.name} · {count(active.frame_count)} ready</span>}
        <FocusShoot justImported={justImported} key={active.id} shoot={active} tools={controls(active)} update={value=>{
          const advance = value && !searching && rest.length>0
          const target = advance ? rest[0] : active
          setJustFinished(advance ? active : undefined)
          setRestoreFailed(false)
          setFinished(value && !advance)
          setFocus(target.id)
          remember(target.id)
          update(active.id, value)
        }}/>
      </div>
    </article>
    {rest.length > 0 && <section className="flow-rest">
      <h2>{searching ? "Other matches" : showingDone ? "Other finished shoots" : "Also in progress"}</h2>
      {Array.from({length:Math.ceil(rest.length/3)},(_,row)=><div key={row} className="flow-row">
        {rest.slice(row*3,row*3+3).map(s=><Cover key={s.id} shoot={s} remember={remember}>
          <button className="flow-name" title={"Show workflow for " + s.name} onClick={()=>{
            setFocus(s.id)
            requestAnimationFrame(()=>{
              const feature = top.current?.querySelector<HTMLElement>(".flow-feature")
              feature?.scrollIntoView({block:"nearest"})
              feature?.querySelector<HTMLElement>(".flow-cover")?.focus({preventScroll:true})
            })
          }}>
            <strong>{s.name}</strong>
            <span>{s.finished ? "Finished · " : ""}{count(s.frame_count)}
              {hasEdits(s) && s.edited_count ? " · "+formatInt(s.edited_count)+" edited" : !!picks(s) && " · "+formatInt(picks(s))+" flagged"}</span>
          </button>
          {controls(s)}
          <Link className="flow-next" aria-label={next(s)+" for "+s.name} to={destination(s)}><span>{next(s)}</span><ChevronRight size={16}/></Link>
        </Cover>)}
      </div>)}
    </section>}
  </div>
}

function loadChecked(key: string): Set<string> {
  try {
    const ids: unknown = JSON.parse(readPreference(key) ?? "[]")
    if (Array.isArray(ids)) return new Set(ids.filter(i=>typeof i==="string"))
  } catch { /* A missing preference must never hide a check. */ }
  return new Set()
}

function FocusShoot({ shoot:s, tools, update, justImported }: { justImported:boolean; shoot: Shoot; tools: ReactNode; update: (finished: boolean) => void }) {
  const edited = hasEdits(s)
  const amount = picks(s)
  const [detail, setDetail] = useState<WorkflowDetail>()
  const [failed, setFailed] = useState(false)
  const [retry, setRetry] = useState(0)
  const [review, setReview] = useState(false)
  const key = "studio-checked-" + s.id
  const [checked,setChecked] = useState(()=>loadChecked(key))
  const [undo,setUndo] = useState<ReviewItem>()
  const [saving,setSaving] = useState(false)
  const [error,setError] = useState("")
  const path = base(s)
  const endpoint = path + "/workflow"
  useEffect(()=>{
    const controller = new AbortController()
    api<WorkflowDetail>(endpoint,{signal:controller.signal}).then(data=>{
      if (!controller.signal.aborted) setDetail(data)
    }).catch(()=>{if(!controller.signal.aborted)setFailed(true)})
    return ()=>controller.abort()
  },[endpoint,retry])
  const { checks, selected } = useMemo(()=>detail ? reviewPlan(detail,amount) : {checks:[],selected:[]},[detail,amount])
  const pending = checks.filter(item=>!checked.has(item.reviewId))
  const done = !!s.finished
  const staged = !!selected.length
  const reviewed = checks.length > 0 && pending.length === 0
  const missing = amount - selected.length
  const partial = edited && !!detail && missing>0
  const ready = edited && staged && !pending.length && !partial
  const reviewFirst = justImported && ready && !done
  const stage = reviewFirst ? 2 : ready ? 3 : !edited && !amount ? 0 : !edited || partial ? 1 : 2
  const skipsCull = s.workflow==="edit_only" && !amount
  const editPath = path + "/edit" + (partial ? "?scope=remaining" : !edited && amount ? "?scope=picks" : "")
  const plan = {beside:true, fromWorkflow:true, selection:selected.map(f=>f.id)}
  const StatusIcon = done ? CircleCheck : failed ? TriangleAlert : ready ? Files : !edited || partial ? Sparkles : ScanSearch
  const title = done ? "Finished" : !edited ? amount ? "Ready to edit" :
    s.status==="culled" ? "No photos flagged" : "Choose photos to edit" :
    !detail ? (failed ? "Summary unavailable" : "Reading edits…") :
    partial ? "Editing in progress" :
    !staged ? "Check your selection" : pending.length ? count(pending.length)+" to check" :
    reviewed ? "Checks complete" : count(selected.length,"edit")+" ready"
  const summary = count(selected.length)+" edited"
  const text = done ? "You can reopen this shoot at any time." :
    !edited ? amount ? "Apply your profile to "+count(amount,"flagged photo")+"." :
    "Start with AI suggestions or flag photos yourself." :
    !detail ? (failed ? "Open the proof sheet or try again." : "Checking the selected photos.") :
    partial ? summary+". "+count(missing,"flagged photo")+(missing===1?" needs":" need")+" an edit or source check." :
    !staged ? "No edits available. Check the flags and original files." :
    pending.length ? (pending.length===1 ? pending[0].issue : summary+" · "+(checks.length-pending.length)+" of "+checks.length+" checks complete") :
    reviewFirst ? "Review your edits or continue to Lightroom." :
    (reviewed ? summary+". " : "")+"Review the selection before writing XMP sidecars."
  const stages = [
    {name:skipsCull?"Preselected":"Cull", to:path+"/cull", hint:"Open culling"},
    {name:"AI edit", to:editPath, hint:"Open the editor"},
    {name:"Review", to:edited ? destination(s) : "", hint:edited?"Review all edited photos":"Edit photos first"},
    {name:"Lightroom", to:staged ? path+"/write" : "", hint:staged?"Review XMP files before writing":"Requires eligible edits"},
  ]
  function undoCheck() {
    if (!undo) return
    const rest = new Set(checked)
    rest.delete(undo.reviewId)
    record(rest)
    setUndo(undefined)
  }
  function record(ids: Set<string>) {
    setChecked(ids)
    storePreference(key,JSON.stringify(checks.filter(c=>ids.has(c.reviewId)).map(c=>c.reviewId)))
  }
  async function toggle() {
    if (saving) return
    setSaving(true)
    setError("")
    try {
      await api(endpoint, {method:"POST",body:JSON.stringify({finished:!done})})
      update(!done)
    } catch { setError("Couldn’t update this shoot. Try again.") }
    finally { setSaving(false) }
  }
  return <>
    <div className="flow-title">
      <h2 title={s.name}>{s.name}</h2>
      <div className="flow-utilities">
        {tools}
        <button className="flow-finish" type="button" aria-label={done?"Reopen shoot":"Mark finished"}
          disabled={saving} onClick={()=>void toggle()}
          title={(done ? "Reopen shoot" : "Mark finished")+" · Library status only. No files will be written."}>
          {done ? <RotateCcw/> : <CircleCheck/>}
        </button>
      </div>
    </div>
    <p className="flow-meta"><span>{count(s.frame_count)}</span>{detail?.profile && <span>{detail.profile}</span>}</p>
    {!done && <ol aria-label="Workflow progress" className="flow-progress">
      {stages.map(({name,to,hint},i)=>{
        const complete = i<stage
        const label = <><span className="step-track" aria-hidden/><span className="step-label">{complete && <Check size={13} aria-hidden/>}{name}</span></>
        return <li key={name} data-complete={complete} aria-current={i===stage?"step":undefined}>
          {to ? <Link to={to} state={i===3 ? plan : undefined} title={hint}>{label}</Link>
            : <span aria-disabled="true" title={hint}>{label}</span>}
        </li>
      })}
    </ol>}
    <div className="flow-plan">
    {title && <div className="flow-status" aria-live="polite">
      <span className="flow-symbol"><StatusIcon size={21} aria-hidden/></span>
      <div><h3>{title}</h3><p>{text}</p></div>
    </div>}
    <div className="flow-actions">
      {done ? <Button variant="primary" asChild><Link to={destination(s)}>{next(s)}</Link></Button>
        : partial || (!edited && amount>0) ? <Button variant="primary" asChild>
            <Link to={editPath}><Sparkles size={16}/>{partial ? "Edit remaining photos" : "Edit "+count(amount,"flagged photo")}</Link>
          </Button>
        : pending.length ? <Button variant="primary" data-testid="review-checks" onClick={()=>setReview(true)}>
            Review {count(pending.length)}<ArrowRight size={16}/>
          </Button>
        : !ready && <Button variant="primary" asChild><Link to={destination(s)}>{next(s)}<ArrowRight size={16}/></Link></Button>}
      {reviewFirst && <Button asChild variant="primary"><Link to={destination(s)}>Review edits<ArrowRight size={15}/></Link></Button>}
      {staged && !done && <Button asChild variant={ready && !reviewFirst?"primary":"outline"}>
        <Link data-testid="workflow-lightroom" to={path+"/write"} state={plan}
          title={"Review sidecars for "+count(selected.length)}>Finish in Lightroom<ArrowRight size={15}/></Link>
      </Button>}
      {!done && ready && !reviewFirst && <Link className="flow-handoff" to={destination(s)}>Review all</Link>}
      {!done && !edited && amount>0 && <Link className="flow-handoff" to={path+"/cull"}>Review photos</Link>}
      {failed && <button onClick={()=>{setFailed(false);setRetry(n=>n+1)}}>Retry</button>}
    </div>
    </div>
    <div className="flow-links">
      {!done && partial && !!pending.length && <button data-testid="review-checks" onClick={()=>setReview(true)}>Review {count(pending.length)}</button>}
      {undo && !done && <button onClick={undoCheck} title={"Restore "+undo.filename}><Undo2 size={14}/>Undo check</button>}
      {checks.length>pending.length && !done && <button onClick={()=>{setUndo(undefined);record(new Set())}}>Reset checks</button>}
    </div>
    {error && <p role="alert">{error}</p>}
    {review && pending.length>0 && <CheckPhotos path={path} items={pending} total={checks.length} close={()=>setReview(false)}
      undo={undo} restore={undoCheck}
      accept={item=>{setUndo(item);record(new Set(checked).add(item.reviewId));if(pending.length===1)setReview(false)}}/>}
  </>
}

type ViewMode = "Edit" | "Original" | "Compare" | "Reference"

function CheckPhotos({items,path,total,close,accept,undo,restore}:{
  items:ReviewItem[];path:string;total:number;close:()=>void;accept:(item:ReviewItem)=>void
  undo?:ReviewItem;restore:()=>void
}) {
  const [current,setCurrent] = useState(items[0].id)
  const [mode,setMode] = useState<ViewMode>("Edit")
  const [loaded,setLoaded] = useState("")
  const [failed,setFailed] = useState("")
  const [attempt,setAttempt] = useState(0)
  const [zoom,setZoom] = useState("")
  const index = Math.max(0,items.findIndex(f=>f.id===current))
  const item = items[index]
  const reference = mode==="Reference" && item.reference
  const photo = reference || item
  const revision = parseInt(photo.key.slice(0,10),16)
  const edit = renderUrl(photo.id,"after",revision)
  const original = renderUrl(photo.id,"before",revision)
  const split = mode==="Compare"
  const src = mode==="Original" ? original : edit
  const view = [item.reviewId,mode,attempt].join(":")
  const countLoaded = useRef(new Set<string>())
  const ready = loaded===view && failed!==view
  const canApprove = ready && (mode==="Edit" || split)
  const choices:ViewMode[] = ["Edit","Original","Compare"]
  if (item.reference) choices.push("Reference")

  function change(next:ViewMode) {
    if (next===mode) return
    if (mode==="Reference" || next==="Reference") setZoom("")
    setMode(next)
    reset()
  }
  function reset() {
    countLoaded.current.clear()
    setFailed("")
    setLoaded("")
  }
  function move(id:string) {
    if(id===item.id) return
    setZoom("")
    setMode("Edit")
    setCurrent(id)
    reset()
  }
  function step(delta:number) {
    move(items[(index + delta + items.length) % items.length].id)
  }
  function approve() {
    if (!canApprove) return
    step(1)
    accept(item)
  }
  function undoLast() {
    if (!undo) return
    move(undo.id)
    restore()
  }
  return <Modal open xl title="Quick review" testId="workflow-review" focusTitle
    onOpenChange={open=>{if(!open)close()}} onKeyDown={event=>{
      if ((event.metaKey || event.ctrlKey) && event.key==="z" && undo && !event.shiftKey) {
        event.preventDefault()
        undoLast()
        return
      }
      if (event.altKey || event.metaKey || event.ctrlKey || event.repeat) return
      if(event.key==="ArrowLeft" || event.key==="ArrowRight"){
        event.preventDefault()
        step(event.key==="ArrowRight"?1:-1)
      } else if (event.key==="\\") {
        event.preventDefault()
        change(mode==="Original" ? "Edit" : "Original")
      }
    }} footer={<div className="flow-review-actions">
      <div className="flow-pager">
        <button disabled={items.length<2} aria-label="Previous check" onClick={()=>step(-1)}><ChevronLeft size={18}/></button>
        <span aria-live="polite">{index+1} of {items.length}</span>
        <button disabled={items.length<2} aria-label="Next check" onClick={()=>step(1)}><ChevronRight size={18}/></button>
      </div>
      {undo && <button aria-label="Undo check" title={"Restore "+undo.filename+" (⌘Z)"} onClick={undoLast}><Undo2 size={17}/></button>}
      <Button asChild><Link to={path+"/edit/"+item.id}>Edit photo</Link></Button>
      <Button disabled={!canApprove} variant="primary" onClick={approve}><Check size={16}/>Looks good</Button>
    </div>}>
    <div className="flow-review">
      <div className="flow-review-bar">
        <div className="flow-switch" role="group" aria-label="Preview">
          {choices.map(m=><button key={m} aria-pressed={mode===m} onClick={()=>change(m)}
            title={m==="Compare"?"Compare original and edit":m==="Original"?"Show original (\\)":m}>
            {m==="Compare" && <Columns2 size={14}/>}{m}</button>)}
        </div>
        <button aria-label="Close" onClick={close}><X size={18}/></button>
      </div>
      <div className="flow-preview" data-split={split}>
        {failed===view ? <div role="alert"><p>Preview unavailable. Check the originals.</p>
          <button onClick={()=>{reset();setAttempt(n=>n+1)}}>Retry preview</button></div>
          : <button key={view} className="flow-zoom" aria-label="Zoom photo" aria-pressed={!!zoom}
              title={zoom ? "Click to fit" : "Click a detail to zoom"} aria-busy={!ready}
              onClick={e=>{
                if (zoom) return setZoom("")
                if (!e.detail) return setZoom("center")
                const pane=(e.target as HTMLElement).closest(".flow-pane")
                if (!pane) return
                const bounds=pane.getBoundingClientRect()
                setZoom(((e.clientX-bounds.left)/bounds.width*100)+"% "+((e.clientY-bounds.top)/bounds.height*100)+"%")
              }}>
              {(split?[original,edit]:[src]).map((url,i)=>
                <span key={url} className="flow-pane">
                  <img alt={photo.filename} src={url} draggable={false} style={{transformOrigin:zoom}}
                    onLoad={()=>{
                      countLoaded.current.add(url)
                      if(countLoaded.current.size===(split?2:1)) setLoaded(view)
                    }} onError={()=>setFailed(view)}/>
                  {split && <span>{i===0?"Original":"Edit"}</span>}
                </span>)}
            </button>}
      </div>
      <div className="flow-reason" aria-live="polite">
        <span>{reference ? "Reference · " : ""}{photo.filename}</span>
        <strong>{reference ? "Compare with "+item.filename : item.issue}</strong>
      </div>
      <progress aria-label="Checks complete" value={total-items.length} max={total}/>
    </div>
  </Modal>
}
