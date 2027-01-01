import {useEffect, useRef, useState} from "react"
import {ChevronRight, FolderSearch, LockKeyhole, RefreshCw} from "lucide-react"
import {CatalogPicker} from "../components/CatalogPicker.tsx"
import {cancelJob,waitJob} from "../lib/api.ts"
import {picture, type Review} from "../lib/portraits.ts"
import {clock, describe, proof, send, signed, title, tools, type Lesson, type Moves} from "../lib/scenes.ts"

type Report={total:number; skipped:number; changed:{raw:string;values:Moves}[]; offers:Lesson[];input:string}
type Props={path:string;review:Review;exported:boolean;lock:(v:boolean)=>void;saved:(t:Lesson)=>void}

export function SceneFeedback({path,review,exported,lock,saved}:Props){
  const [report,set]=useState<Report>()
  const [progress,tick]=useState({value:0,label:""})
  const [catalog,select]=useState(false)
  const [file,pick]=useState("")
  const [busy,wait]=useState(false)
  const [job,watch]=useState("")
  const [error,fail]=useState("")
  const [index,show]=useState(0)
  const [trials,remember]=useState<number[]>([])
  const [browsing,browse]=useState(false)
  const [render,preview]=useState(false)
  const [after,setAfter]=useState("")
  const [loaded,ready]=useState("")
  const control=useRef<AbortController|null>(null)
  const revision=review.revision
  useEffect(()=>()=>control.current?.abort(),[])
  async function scan(){
    const {signal}=control.current=new AbortController()
    fail("");lock(true);wait(true);remember([]);show(0)
    tick({value:0,label:"Checking the export…"})
    try{
      const {job_id}=await send<{job_id:string}>(path+"/feedback",{revision,catalog:catalog?file.trim():null},signal)
      watch(job_id)
      const done=await waitJob(job_id,t=>tick({value:t.progress,label:t.message}),signal)
      if(!signal.aborted)set(done.result as Report)
    }catch(e){if(!signal.aborted)fail((e as Error).message)}
    finally{wait(false);lock(false)}
  }
  async function save(i:number){
    fail("");wait(true);lock(true)
    try{
      const suggestion=await send<Lesson>(path+"/trial",{revision,index:i,job})
      saved(suggestion);remember([...trials,i])
    }catch(e){fail((e as Error).message)}
    finally{wait(false);lock(false)}
  }
  const photos=new Map(review.records.map(r=>[r.raw,r]))
  const current=report?.changed[index]
  const photo=current&&photos.get(current.raw)
  const batch=path.split("/")[2]
  const supported=current&&tools.every(([field,,limit])=>Math.abs(current.values[field]||0)<=limit)
  useEffect(()=>{
    if(!render||!current||!supported)return
    const c=new AbortController()
    proof(path,revision,current.raw,current.values,c.signal).then(src=>{
      if(!c.signal.aborted)setAfter(src)
    }).catch(e=>{if(!c.signal.aborted){fail(e.message);preview(false)}})
    return ()=>c.abort()
  },[current,supported,path,render,revision])
  function jump(i:number){
    show(i);preview(false);setAfter("");fail("")
  }
  if(!report)return <div className="sc-scroll">
    <section className="sc-intro">
      <FolderSearch size={32} strokeWidth={1.5}/>
      <h1>What changed in Lightroom?</h1>
      {!exported?<p>Start with Finish in Lightroom in Review. After you edit, come back here to compare your changes with that export.</p>:
      busy?<div role="status"><p>{progress.label}</p><progress aria-label="Reading Lightroom edits" value={progress.value} max={1}/>
        <button className="pr-btn" disabled={!job} onClick={()=>cancelJob(job).catch(e=>fail(e.message))}>Cancel</button></div>:<>
        <p>Compare eight light, color and detail controls against your export. This check is read-only and stays on your Mac.</p>
        <div className="pr-mode">{["XMP sidecars","Classic catalog"].map((s,i)=>
          <button key={s} aria-pressed={catalog===!!i} onClick={()=>{select(!!i);fail("")}}>{s}</button>)}</div>
        {catalog?<><p>Close Lightroom Classic and choose the catalog containing these originals. Only matching master photos are compared.</p>
          <div className="sc-catalog"><input type="text" aria-label="Catalog path" placeholder="Path to .lrcat" value={file} onChange={e=>pick(e.target.value)}/>
          <CatalogPicker busy={busy||browsing} setBrowsing={browse} onPick={pick} onError={fail}/></div></>:
          <p>In Lightroom Classic, select the edited photos and press ⌘S to save metadata to the files first.</p>}
        <button className="pr-btn pr-primary" disabled={busy||browsing||(catalog&&!file.trim())} onClick={scan}>Compare edits</button>
      </>}
      {error&&<p role="alert">{error}</p>}
    </section>
  </div>
  const matched=report.total-report.skipped
  return <div className="sc-feedback">
    <div className="sc-title"><div><h1>Lightroom changes</h1>
      <p>{report.changed.length} changed · {matched-report.changed.length} with no detected change · {report.skipped} skipped · {report.input}</p>
    </div><button className="pr-btn" disabled={busy} onClick={()=>{set(undefined);watch("");jump(0)}}><RefreshCw size={14}/>Check again</button></div>
    {error&&<p role="alert">{error}</p>}
    <div className="sc-report">
      {current&&photo&&<>
        <div className="sc-names" aria-label="Changed photos">{report.changed.map(({raw,values},i)=>
          <button key={raw} aria-current={i===index} onClick={()=>jump(i)}><span>{photos.get(raw)?.name}
            <small>{values.Exposure2012?signed("Exposure2012",values.Exposure2012):describe(values)}</small></span><ChevronRight size={14}/></button>
        )}</div>
        <figure className="sc-original">
          <img key={current.raw} src={picture(batch,current.raw)} alt={"Exported edit of "+photo.name}
            onLoad={()=>ready(current.raw)} onError={()=>ready("failed-"+current.raw)}/>
          {render&&after&&<img className="sc-returned" src={after} alt="Studio Y simulation of the slider changes"/>}
          <figcaption>{render?after?"Studio Y · slider preview":"Rendering…":loaded===current.raw?"Studio Y export":loaded==="failed-"+current.raw?"Reconnect the original":"Loading…"}</figcaption>
        </figure>
      </>}
      <aside className="sc-insights">
        {current&&photo&&<><h2>{photo.name}</h2><p>{title(photo)} · {clock(photo)}</p>
          <h3>Changes since export</h3>
          {tools.map(([k,label])=>current.values[k]?<div key={k} className="sc-row">{label}<strong>{signed(k,current.values[k])}</strong></div>:null)}
          {supported&&<div className="sc-sim">
            <button className="pr-btn" aria-pressed={render} onClick={()=>{fail("");preview(!render)}}>
              {render?"Show export":"Preview changes"}</button>
            {render&&<p>Studio Y rendering of these controls only. Lightroom masks and other edits aren’t included.</p>}
          </div>}
        </>}
        <h3><LockKeyhole size={14}/> {review.profile} stays locked</h3>
        {!report.offers.length?<p>No recurring change passed the test on separate scenes. Nothing was added to your profile.</p>:
          report.offers.map((l,i)=><div key={i} className="sc-trial">
            <strong>{describe({[l.field]:l.change})}</strong>
            <p>{l.camera} · {l.scene} · {report.input}</p>
            <p>Based on {l.trained} scenes. {l.improved===undefined?"Rescan to verify this suggestion.":`${l.improved} of ${l.held} other scenes were closer to your settings.`}</p>
            <details className="sc-evidence"><summary>How it was checked</summary>
              <p>Average slider error fell from {l.before} to {l.after} on the other scenes in this shoot. This checks one control at a time. Saving only adds a preview option.</p>
            </details>
            <button className="pr-btn" disabled={busy||l.improved===undefined||trials.includes(i)} onClick={()=>save(i)}>
              {trials.includes(i)?"Available in Edit one":"Save to try in Edit one"}</button>
          </div>)}
      </aside>
    </div>
  </div>
}
