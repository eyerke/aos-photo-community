import {uncertainEyes} from "./geometry.ts"
import {useState,useRef,useLayoutEffect} from "react"
import {ChevronLeft, ChevronRight, LockKeyhole, ScanEye, X} from "lucide-react"
import {PhotoThumb} from "../components/PhotoThumb.tsx"
import {previewUrl,type Frame} from "../lib/api.ts"
import "../styles/shortlist.css"

export type Shortlist = {
  selected:number; scenes:number; missing_scenes:number; added:number; removed:number; locked:number
  available_ids:string[]; selected_ids:string[]; added_ids:string[]; removed_ids:string[]; warning_ids:string[]; locked_ids:string[]
  revision:string
}

type Choice="pin"|"exclude"

export function ShortlistReview({plan,frames,overrides,change}:{
  plan:Shortlist;frames:Frame[];overrides:Record<string,Choice>;change:(id:string,choice?:Choice)=>void
}) {
  const [filter,setFilter]=useState("Picks")
  const [limit,setLimit]=useState(24)
  const [detail,inspect]=useState("")
  const [search,find]=useState("")
  const back=useRef<HTMLButtonElement>(null)
  const opened=useRef<string>("")
  const grid=useRef<HTMLDivElement>(null)
  useLayoutEffect(()=>{
    if(detail) back.current?.focus()
    else if(opened.current) {
      grid.current?.querySelectorAll("button").forEach(btn=>{
        if(btn.dataset.photo===opened.current) btn.focus()
      })
    }
    opened.current=detail
  },[detail])
  const selected=new Set(plan.selected_ids)
  const covered=new Set(frames.filter(f=>selected.has(f.id)).map(f=>f.scene_id||"S0001"))
  const uncovered=frames.filter(f=>!covered.has(f.scene_id||"S0001")).map(f=>f.id)
  const uncertain=frames.filter(f=>selected.has(f.id)&&uncertainEyes(f)).map(f=>f.id)
  const categories=[
    ["Picks",plan.selected_ids],["Added",plan.added_ids],["Set aside",plan.removed_ids],
    ["Check eyes",plan.warning_ids],["Uncertain eyes",uncertain],["Locked",plan.locked_ids],["Uncovered",uncovered],["All",frames.map(f=>f.id)],
  ] as const
  const ids=new Set(categories.find(([name])=>name===filter)?.[1])
  const term=search.trim().toLowerCase()
  const photos=frames.filter(frame=>ids.has(frame.id)&&frame.filename.toLowerCase().includes(term))
  const index=photos.findIndex(frame=>frame.id===detail)
  function move(delta:number){
    const next=photos[index+delta]
    if(next){
      setLimit(n=>Math.max(n,index+delta+1))
      inspect(next.id)
    }
  }
  const current=photos.find(frame=>frame.id===detail)
  const locked=new Set(plan.locked_ids)
  const added=new Set(plan.added_ids)
  const removed=new Set(plan.removed_ids)
  function status(f:Frame) {
    return [overrides[f.id]==="pin"?"Pinned":overrides[f.id]==="exclude"?"Left out":
      locked.has(f.id)?"Locked pick":added.has(f.id)?"Added":removed.has(f.id)?"Set aside":
      selected.has(f.id)?"Pick":"Outside shortlist",
      f.eyes==="closed"?"Closed-eye warning":f.eyes==="partial"?"Partial-eye warning":null,
      uncertainEyes(f)?"Eye state uncertain":null,
      f.blur?"Soft focus":null].filter(Boolean).join(" · ")
  }
  return <section aria-label="Preview shortlist" className="short-review">
    <div role="group" aria-label="Review proposed changes">
      {categories.filter(([name,items])=>name!=="Uncertain eyes" || items.length || name===filter).map(([name,items])=><button type="button" key={name} aria-pressed={name===filter}
        onClick={()=>{setFilter(name);inspect("");setLimit(24);find("")}}>{name} <span>{items.length}</span></button>)}
    </div>
    {current?<div className="short-detail" onKeyDown={event=>{
      if(event.key==="ArrowLeft"||event.key==="ArrowRight"){
        event.preventDefault()
        move(event.key==="ArrowLeft"?-1:1)
      }
    }}>
      <PhotoThumb key={current.id} src={previewUrl(current.id,"full")} alt={current.filename} eager/>
      <div className="short-actions">
        <button ref={back} type="button" onClick={()=>inspect("")}><X size={14}/> Back to photos</button>
        {plan.available_ids.includes(current.id) && (overrides[current.id]
          ? <button type="button" onClick={()=>change(current.id)}>Clear override</button>
          : <>
            <button type="button" onClick={()=>change(current.id,"exclude")}>Leave out</button>
            <button type="button" onClick={()=>change(current.id,"pin")}>Pin to shortlist</button>
          </>)}
      </div>
      <div className="short-step">
        <button type="button" aria-label="Previous preview" disabled={index===0} onClick={()=>move(-1)}><ChevronLeft size={16}/></button>
        <span aria-live="polite"><strong>{current.filename}</strong> · {index+1} of {photos.length}<br/>{status(current)}</span>
        <button type="button" aria-label="Next preview" disabled={index===photos.length-1} onClick={()=>move(1)}><ChevronRight size={16}/></button>
      </div>
    </div>:<>
      {filter==="Uncertain eyes"&&<p className="mb-2">Eye position was unclear in these picks. Check them at full size before delivery.</p>}
      {filter==="Uncovered"&&<p className="mb-2">Photos from scenes without a pick. Pin one to include its scene.</p>}
      {ids.size>12&&<input type="search" className="short-search" aria-label="Find a shortlist photo" placeholder="Find a filename in this group" value={search}
        onChange={e=>{find(e.target.value);setLimit(24)}}/>}
      <div ref={grid} className="short-photos" data-testid="shortlist-photos">
        {photos.slice(0,limit).map(f=><button key={f.id} data-photo={f.id} type="button" title={f.filename+" · "+status(f)}
          aria-label={f.filename+" · "+status(f)} onClick={()=>inspect(f.id)}>
          <PhotoThumb src={previewUrl(f.id)}/>
          <span>{overrides[f.id]==="pin"?"Pinned · ":overrides[f.id]?"Out · ":""}{f.filename}</span>
          {(locked.has(f.id)||f.eyes==="closed"||f.eyes==="partial")&&<i>
            {locked.has(f.id)&&<LockKeyhole size={12}/>}
            {(f.eyes==="closed"||f.eyes==="partial")&&<ScanEye size={14}/>}
          </i>}
        </button>)}
      </div>
      {!photos.length&&<p className="py-6 text-center">{term?"No matching filename.":"No photos in this group."}</p>}
      {photos.length>limit&&<button type="button" className="short-more" onClick={()=>setLimit(n=>n+24)}>Show more · {photos.length-limit} remaining</button>}
    </>}
  </section>
}
