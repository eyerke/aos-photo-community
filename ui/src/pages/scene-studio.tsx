import {useContext, useEffect, useMemo, useRef, useState} from "react"
import {createPortal} from "react-dom"
import {ChevronLeft, ChevronRight, LockKeyhole, Search} from "lucide-react"
import {HeaderSearch} from "../status.ts"
import {api} from "../lib/api.ts"
import type {Photo, Review} from "../lib/portraits.ts"
import {clock, tile, title, type Scenes} from "../lib/scenes.ts"
import {SceneEditor} from "./scene-editor.tsx"
import {SceneFeedback} from "./scene-feedback.tsx"
import "../styles/scene-studio.css"

type Props = {id:string; review:Review; initial?:string; close:(raw?:string)=>void}

function Collection({groups,path,open,current}:{groups:Photo[][];path:string;open:(raw:string)=>void;current:string}) {
  const [query,search]=useState("")
  const [filter,choose]=useState("Sequences")
  const [limit,more]=useState(12)
  const q=query.trim().toLowerCase()
  const results=groups.filter(g => q ? g.some(r=>r.name.toLowerCase().includes(q)) :
    filter==="Sequences"?g.length>1:filter==="Check first"?g.some(r=>r.priority==="First"&&!r.vote):true)
  const active=results.find(g=>g.some(r=>r.raw===current))
  const shown=active&&!q?[active,...results.filter(g=>g!==active)]:results
  // Only load visible sheets. Leaving the view stops scheduling cold RAW renders.
  const grid=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const waiting=new Set<HTMLImageElement>()
    let active=0,live=true
    const start=()=>{
      while(live&&active<2&&waiting.size){
        const img=waiting.values().next().value!
        waiting.delete(img)
        observer.unobserve(img)
        active++
        img.src=img.dataset.src!
        img.decode().catch(()=>{}).finally(()=>{active--;start()})
      }
    }
    const observer=new IntersectionObserver(entries=>{
      for(const entry of entries){
        const img=entry.target as HTMLImageElement
        if(entry.isIntersecting&&!img.hasAttribute("src"))waiting.add(img)
        else waiting.delete(img)
      }
      start()
    },{rootMargin:"120px"})
    grid.current?.querySelectorAll("img[data-src]").forEach(img=>observer.observe(img))
    return ()=>{live=false;observer.disconnect()}
  },[filter,limit,q,groups,current])
  return <section className="sc-scroll" aria-label="Scenes">
    <div className="sc-page">
      <div className="sc-title"><div><h1>Scenes</h1><p>{results.length} groups by capture time, camera and light</p></div>
        <div className="pr-mode">{["Sequences","Check first","All"].map(f=>
          <button key={f} aria-pressed={!q&&f===filter} onClick={()=>{choose(f);more(12);search("")}}>{f}</button>)}</div>
        <label className="sc-find"><Search size={16}/><input aria-label="Find a filename" type="search" value={query} placeholder="Find a filename"
          onChange={e=>{search(e.target.value);more(12)}}/></label>
      </div>
      <div className="sc-groups" ref={grid}>
        {shown.slice(0,limit).map(g=>{
          const first=g.find(r=>q?r.name.toLowerCase().includes(q):r.raw===current)??g[Math.floor(g.length/2)]
          const companions=g.filter(r=>r!==first)
          return <button key={g[0].raw} className="sc-group" title={g.map(r=>r.name).join(" · ")} onClick={()=>open(first.raw)}>
            <div className="sc-mosaic" data-size={Math.min(g.length,3)}>
              {[first,...(companions.length>1?[companions[0],companions.at(-1)!]:companions)].map(r=>
                <img key={r.raw} data-src={tile(path,r.raw)} alt={r.name} onError={e=>e.currentTarget.alt="Check "+r.name}/>)}
            </div>
            <span><strong>{title(first)}</strong><span>{g.length} {g.length===1?"photo":"photos"}</span></span>
            <small>{clock(g[0])} · {first.name}</small>
          </button>
        })}
      </div>
      {!results.length && <p>No matching scenes. Try a filename or show all.</p>}
      {results.length>limit&&<button className="pr-btn sc-more" onClick={()=>more(limit+12)}>Show more<ChevronRight size={15}/></button>}
    </div>
  </section>
}

export function SceneStudio({id,review,initial,close}:Props){
  const header=useContext(HeaderSearch)
  const [data,set]=useState<Scenes>()
  const [mode,show]=useState("Scenes")
  const [raw,move]=useState(initial||review.records[0].raw)
  const [busy,lock]=useState(false)
  const [error,fail]=useState("")
  const [dirty,mark]=useState(false)
  const path="/portraits/"+encodeURIComponent(id)+"/scenes"
  useEffect(()=>{
    const c=new AbortController()
    api<Scenes>(path,{signal:c.signal}).then(value=>{
      if(value.revision!==review.revision) throw Error("Review changed. Reopen this batch.")
      if(!c.signal.aborted) set(value)
    }).catch(e=>{if(!c.signal.aborted)fail(e.message)})
    return ()=>c.abort()
  },[path,review.revision])
  const groups=useMemo(()=>{
    const photos=new Map(review.records.map(r=>[r.raw,r]))
    return data?.groups.map(g=>g.map(k=>photos.get(k)!))??[]
  },[data?.groups,review.records])
  const group=groups.find(g=>g.some(r=>r.raw===raw))
  function leave(next:()=>void){
    if(!busy&&(!dirty||window.confirm("Discard the unsaved scene adjustments?"))){mark(false);next()}
  }
  return <div className="sc-studio">
    {header&&createPortal(<>
      <div className="pr-identity"><strong>{review.name}</strong><span><LockKeyhole size={12}/>{review.profile}</span></div>
      <div className="pr-mode" role="group" aria-label="Scene tools">
        {["Scenes","Edit one","Lightroom"].map(v=><button key={v} disabled={busy||!data} aria-pressed={mode===v}
          onClick={()=>{if(mode!==v)leave(()=>show(v))}}>{v}</button>)}
      </div>
      <button className="pr-undo sc-return" disabled={busy} aria-label="Back to photo review" title="Back to photo review" onClick={()=>leave(()=>close(mode==="Scenes"?initial:raw))}><ChevronLeft size={19}/></button>
    </>,header)}
    {error?<p className="pr-message" role="alert">{error}</p>:!data||!group?<p className="pr-message" role="status">Finding scenes…</p>:
      mode==="Scenes"?<Collection groups={groups} current={raw} path={path} open={r=>{move(r);show("Edit one")}}/>:
      mode==="Lightroom"?<SceneFeedback path={path} review={review} exported={data.exported} lock={lock}
        saved={item=>set({...data,lessons:[...data.lessons.filter(l=>l.id!==item.id),item]})} />:
      <SceneEditor key={raw} path={path} id={id} revision={review.revision} group={group} raw={raw} lessons={data.lessons}
        lock={lock} mark={mark} move={r=>leave(()=>move(r))}/>}
  </div>
}
