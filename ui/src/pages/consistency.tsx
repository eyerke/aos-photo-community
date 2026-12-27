import { ArrowLeftRight, ArrowUpRight, ChevronLeft, ChevronRight, Search, SlidersHorizontal, Undo2 } from "lucide-react"
import { useEffect, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { Button } from "../components/ui/button.tsx"
import { api, previewUrl, renderUrl, type Prediction } from "../lib/api.ts"
import { formatSlider } from "../lib/format.ts"
import { copy } from "../copy.ts"

type LightingGroup = {
  id: string
  kind: string
  count: number
  frames: { id: string; filename?: string; width?: number | null; height?: number | null }[]
  exposure_spread: number
  temperature_spread: number
  tint_spread: number
}

type Consistency = {
  band_compliance_pct: number
  consistency_score: number
  cross_shoot_drift: number
  brightness_spread: number
  slider_spread: Record<string, number>
  outliers: string[]
  skin_chroma_spread?: number | null
  neutral_spread?: number | null
  skin_note: string
  neutral_note: string
  empty?: string
  can_undo?: boolean
  groups?: LightingGroup[]
  d01: { status: string; formula: string; note: string }
}

type Photo = LightingGroup["frames"][number]
type Action = "match" | "smooth" | "undo"
const title = (group: LightingGroup) => (group.kind === "burst" ? "Burst " : "Scene ") + group.id
const count = (n: number) => n === 1 ? "1 photo" : n + " photos"

export function ConsistencyPage() {
  const {shootId = ""} = useParams()
  return <Review key={shootId} shootId={shootId}/>
}

function Review({shootId}: {shootId:string}) {
  const base = "/shoots/" + shootId
  const [report,setReport] = useState<Consistency>()
  const [rev,setRev] = useState(0)
  const [issue,setIssue] = useState("")
  const [pending,setPending] = useState(true)
  const [busy,setBusy] = useState<Action>()
  const [notice,setNotice] = useState("")
  const [groupId,choose] = useState("")
  const [query,search] = useState("")
  const [outside,filter] = useState(false)
  const [limit,show] = useState(40)

  useEffect(() => {
    const request = new AbortController()
    api<Consistency>(base+"/consistency", {signal:request.signal,cache:"no-store"})
      .then(data => {if (!request.signal.aborted) setReport(data)})
      .catch(() => {if (!request.signal.aborted) setIssue(copy["E-CON-01"])})
      .finally(() => {if (!request.signal.aborted) setPending(false)})
    return () => request.abort()
  },[base,rev])

  function reload() {
    setPending(true)
    setIssue("")
    setRev(r=>r+1)
  }

  async function apply(action:Action, id = "", body?:object) {
    if (pending || busy) return
    setBusy(action)
    setIssue("")
    setNotice("")
    const endpoint = action === "undo" ? "undo" : encodeURIComponent(id)+"/"+action
    try {
      const result = await api<{count?:number;restored?:number}>(base+"/lighting-groups/"+endpoint,{
        method:"POST", body:JSON.stringify(body),
      })
      if (action === "undo") setNotice(result.restored ? "Restored the last lighting adjustment." : "Nothing to restore.")
      else setNotice(result.count ? (action === "match" ? "Matched " : "Smoothed ") + count(result.count) + "." : "No photos changed.")
      reload()
    } catch (err) {
      setIssue(err instanceof Error ? err.message : copy["E-CON-01"])
    } finally {setBusy(undefined)}
  }

  if (issue) return <div className="light-state"><p role="alert">{issue}</p><Button onClick={reload}>Reload measurements</Button></div>
  if (!report) return <div className="light-state" role="status">Reading lighting groups…</div>
  if (report.empty || !report.groups?.length) return <div className="light-state">
    <SlidersHorizontal size={25}/><h1>Consistency</h1>
    <p data-testid="consistency-empty">{copy["EM-CON-01"]}</p>
    <Button asChild variant="primary"><Link to={base+"/edit"}>Open editor</Link></Button>
  </div>

  const groups = report.groups
  const outliers = new Set(report.outliers)
  const term = query.trim().toLowerCase()
  const visible = groups.filter(g => (!outside || !outliers.size || g.frames.some(f=>outliers.has(f.id))) &&
    (!term || title(g).toLowerCase().includes(term) || g.frames.some(f=>f.filename?.toLowerCase().includes(term))))
  const active = visible.find(g=>g.id===groupId) ?? visible.find(g=>g.count>1) ?? visible[0]
  const disabled = pending || !!busy
  return <div className="light-page" data-testid="consistency">
    <header>
      <h1>Consistency</h1>
      <div className="light-stats">
        <span data-testid="d01-score" title="D-01 · Similarity of tone and color settings within scenes">{groups.some(g=>g.count>1) && report.consistency_score != null ?
          <>Score <b>{report.consistency_score}/100</b></> : <>Groups <b>{groups.length}</b></>}<span className="sr-only">D-01</span></span>
        <span title="Share of slider values inside your style range">In range <b>{+report.band_compliance_pct.toFixed(1)}%</b></span>
        <span>Drift from style <b>{report.cross_shoot_drift.toFixed(2)} EV</b></span>
      </div>
      {report.can_undo && <Button size="sm" disabled={disabled} data-testid="lighting-undo" onClick={()=>void apply("undo")}><Undo2 size={14}/>Undo</Button>}
    </header>
    <div className="light-layout" data-testid="lighting-groups">
      <aside>
        <h2>Lighting groups <span>{visible.length}</span></h2>
        <label><Search size={14}/><input type="search" aria-label="Find group or photo" placeholder="Group or filename" value={query} onChange={e=>{search(e.target.value);show(40)}}/></label>
        {!!outliers.size && <button className="light-filter" aria-pressed={outside} onClick={()=>filter(!outside)}>Outside style range · {outliers.size}</button>}
        <div className="light-list">
          {visible.slice(0,limit).map(g=><button key={g.id} disabled={disabled} aria-pressed={g===active} onClick={()=>choose(g.id)} data-testid="lighting-group">
            <PhotoThumb src={previewUrl(g.frames[0].id)}/>
            <span>{title(g)}<small>{count(g.count)}</small></span>
          </button>)}
          {visible.length>limit && <Button onClick={()=>show(limit+40)}>Show more</Button>}
        </div>
      </aside>
      <section className="light-work" aria-label="Compare lighting">
        {notice && <p role="status" data-testid="consistency-notice">{notice}</p>}
        {active ? <Comparison key={active.id} {...{base,rev,disabled,busy,apply,outliers}} group={active}/> :
          <div className="light-state">No lighting groups found.<Button onClick={()=>{search("");filter(false)}}>Clear filters</Button></div>}
        <details className="studio-disclosure mt-5"><summary>Detailed measurements</summary>
          <div data-testid="consistency-charts" className="light-measures">
            <section data-testid="chart-white-balance-spread"><h3>White balance spread</h3>{report.neutral_spread == null ? "Based on slider settings. Neutral areas haven’t been measured." : report.neutral_note}</section>
            <section data-testid="chart-skin"><h3>Skin tone spread</h3>{report.skin_chroma_spread == null ? "Skin tone variation hasn’t been measured." : report.skin_note}</section>
            <section data-testid="chart-brightness-spread"><h3>Brightness spread</h3>{report.brightness_spread} EV across the shoot</section>
            <section data-testid="chart-slider-spread"><h3>Slider spread</h3>{Object.entries(report.slider_spread).map(([k,v])=><div key={k}>{k.replace("2012","")} <b>{v}{k==="Temperature"?" K":k==="Exposure2012"?" EV":""}</b></div>)}</section>
          </div>
        </details>
      </section>
    </div>
  </div>
}

function Comparison({group,base,rev,disabled,busy,apply,outliers}: {
  group:LightingGroup; base:string; rev:number; disabled:boolean; busy?:Action
  apply:(action:Action,id?:string,body?:object)=>Promise<void>; outliers:Set<string>
}) {
  const {frames} = group
  const [ref,pin] = useState(0)
  const [index,select] = useState(1)
  const [exposure,setExposure] = useState(55)
  const [wb,setWb] = useState(55)
  const [before,setBefore] = useState(false)
  const reference = frames[ref]
  const current = frames[index]
  const [pair,setPair] = useState<{key:string;values:(Prediction|null)[];error?:boolean}>()
  const key = [reference.id,current?.id,rev].join("/")
  const [loaded,markLoaded] = useState<Record<number,string>>({})
  const view = key + (before ? "/before" : "/after")
  const [retry,refresh] = useState(0)
  useEffect(()=>{
    const request = new AbortController()
    const ids = current?.id ? [reference.id,current.id] : [reference.id]
    Promise.all(ids.map(id=>api<{prediction:Prediction|null}>("/frames/"+id,{signal:request.signal,cache:"no-store"})))
      .then(items=>{if(!request.signal.aborted) setPair({key,values:items.map(item=>item.prediction)})})
      .catch(()=>{if(!request.signal.aborted) setPair({key,values:[],error:true})})
    return ()=>request.abort()
  },[key,reference.id,current?.id,retry])

  const data = pair?.key===key ? pair : undefined
  const ready = data?.values.length===2 && data.values.every((p,i)=>p?.after_path && loaded[i]===view)
  function photo(frame:Photo,slot:number) {
    const prediction = data?.values[slot]
    const edited = !!prediction?.after_path
    const src = edited ? renderUrl(frame.id,before?"before":"after",rev) : previewUrl(frame.id,"screen")
    return <figure>
      <figcaption><span>{!current?"Photo":slot?"Compare":"Reference"}</span>
        <Link title={frame.filename} to={base+"/edit/"+frame.id}><span>{frame.filename}</span><ArrowUpRight size={13}/></Link>
      </figcaption>
      <Link data-testid="lighting-thumb" to={base+"/edit/"+frame.id}>
        {data ? <PhotoThumb eager src={src} alt={"Edit "+frame.filename}
          onNatural={()=>{if (edited) markLoaded(prev=>({...prev,[slot]:view}))}}/> :
          <span className="photo-thumb animate-pulse" aria-label="Loading preview"/>}
      </Link>
      <div className="light-values">
        {outliers.has(frame.id) && <span title="Outside style range">Outside range</span>}
        {!data?"Loading…":data.error?"Preview only":!edited?"Unedited · Open in Edit":before?"Original":
          ["Exposure2012","Temperature","Tint"].map(name=>{
            const row = prediction.sliders.find(s=>s.name===name)
            return row && <span key={name}>{name==="Tint"?"Tint ":""}{formatSlider(name,row.value)}</span>
          })}
      </div>
    </figure>
  }
  return <>
    <div className="light-head"><h2>{title(group)} <span>{count(group.count)}</span></h2>
      <div className="light-switch">{["Before","After"].map((s,i)=><button key={s} aria-pressed={before===(i===0)} onClick={()=>setBefore(!i)}>{s}</button>)}</div>
    </div>
    <div className="light-pair">{photo(reference,0)}{current && photo(current,1)}</div>
    {data?.error && <p role="alert">Couldn’t load the edits. <Button onClick={()=>{setPair(undefined);refresh(n=>n+1)}}>Retry</Button></p>}
    {current ? <>
      <div className="light-controls">
        <Button size="sm" disabled={disabled} data-testid="swap-reference" onClick={()=>{pin(index);select(ref)}}><ArrowLeftRight size={14}/>Swap reference</Button>
        {frames.length>2 && <select aria-label="Compare photo" value={index} onChange={e=>select(Number(e.target.value))}>
          {frames.map((f,i)=>i!==ref && <option value={i} key={f.id}>{f.filename}</option>)}
        </select>}
        {frames.length>2 && [-1,1].map(step=><Button size="sm" key={step} aria-label={step<0?"Previous comparison":"Next comparison"} onClick={()=>{
          let next = (index+step+frames.length)%frames.length
          if(next===ref) next=(next+step+frames.length)%frames.length
          select(next)
        }}>{step<0?<ChevronLeft size={15}/>:<ChevronRight size={15}/>}</Button>)}
      </div>
      <div className="light-actions">
        <div><h3>Match reference</h3><p>Copy exposure and white balance to the other edited photos in this group.</p></div>
        <Button variant="primary" data-testid="match-lighting" disabled={disabled||!ready} onClick={()=>{setBefore(false);void apply("match",group.id,{reference_id:reference.id})}}>{busy==="match"?"Matching…":"Match lighting"}</Button>
        <div><h3>Smooth group</h3><p>Reduce differences gradually across edited photos.</p></div>
        <Button data-testid="apply-lighting" disabled={disabled||!ready||!(wb||exposure)} onClick={()=>{setBefore(false);void apply("smooth",group.id,{exposure:exposure/100,white_balance:wb/100})}}>{busy==="smooth"?"Smoothing…":"Smooth group"}</Button>
        <div className="light-ranges">{([["Exposure",exposure,setExposure],["White balance",wb,setWb]] as const).map(([label,n,set])=>
          <label key={label}>{label}<b>{n}%</b><input type="range" min={0} max={100} value={n} disabled={disabled} data-testid={(label==="Exposure"?"exposure":"wb")+"-smooth"} onChange={e=>set(+e.target.value)}/></label>)}</div>
      </div>
    </>:<p className="mt-4 text-[var(--muted)]">Only one photo in this group. Open the photo to adjust it individually.</p>}
  </>
}
