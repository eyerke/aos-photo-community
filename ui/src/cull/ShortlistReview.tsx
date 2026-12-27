import {ZoomStage} from "./board.tsx"
import {hasEyeWarning, reviewFaces, uncertainEyes, type ZoomMode} from "./geometry.ts"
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

export function ShortlistReview({plan,frames,overrides,change,escapeRef}:{
  escapeRef:{current:(()=>boolean)|null}
  plan:Shortlist;frames:Frame[];overrides:Record<string,Choice>;change:(id:string,choice?:Choice)=>void
}) {
  const [filter,setFilter]=useState("Picks")
  const [limit,setLimit]=useState(24)
  const [detail,setDetail]=useState("")
  const [mode,setMode]=useState<ZoomMode>("fit")
  const [custom,setCustom]=useState({scale:1,x:.5,y:.5})
  const [faceIndex,setFaceIndex]=useState(0)
  function inspect(id:string) {
    setDetail(id)
    setMode("fit")
    setFaceIndex(0)
  }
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
  useLayoutEffect(()=>{
    escapeRef.current=()=>{
      if(!detail) return false
      if(mode==="fit") inspect("")
      else {
        setMode("fit")
        back.current?.focus({preventScroll:true})
      }
      return true
    }
    return ()=>{escapeRef.current=null}
  },[escapeRef,detail,mode])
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
  const faces=current ? reviewFaces(current) : []
  const face=faces[faceIndex]
  function cycle(delta:number){
    if(!faces.length) return
    setFaceIndex(i=>mode==="face" ? (i+delta+faces.length)%faces.length : delta<0 ? faces.length-1 : 0)
    setMode("face")
  }
  const locked=new Set(plan.locked_ids)
  const added=new Set(plan.added_ids)
  const removed=new Set(plan.removed_ids)
  function status(f:Frame) {
    return [overrides[f.id]==="pin"?"Pinned":overrides[f.id]==="exclude"?"Left out":
      locked.has(f.id)?"Locked pick":added.has(f.id)?"Added":removed.has(f.id)?"Set aside":
      selected.has(f.id)?"Pick":"Outside shortlist",
      f.eyes==="closed"?"Closed-eye warning":f.eyes==="partial"?"Partial-eye warning":hasEyeWarning(f)?"Group eye warning":null,
      uncertainEyes(f)?"Eye state uncertain":null,
      f.blur?"Soft focus":null].filter(Boolean).join(" · ")
  }
  return <section aria-label="Preview shortlist" className="short-review">
    <div role="group" aria-label="Review proposed changes">
      {categories.filter(([name,items])=>name!=="Uncertain eyes" || items.length || name===filter).map(([name,items])=><button type="button" key={name} aria-pressed={name===filter}
        onClick={()=>{setFilter(name);inspect("");setLimit(24);find("")}}>{name} <span>{items.length}</span></button>)}
    </div>
    {current?<div className="short-detail" onKeyDown={event=>{
      if(event.metaKey||event.ctrlKey||event.altKey) return
      if(event.key.toLowerCase()==="f" && faces.length){
        event.preventDefault()
        event.stopPropagation()
        if(!event.repeat) cycle(event.shiftKey?-1:1)
      }
      if(event.key==="ArrowLeft"||event.key==="ArrowRight"){
        event.preventDefault()
        move(event.key==="ArrowLeft"?-1:1)
      }
    }}>
      <div className="short-stage">
        <ZoomStage detailId={current.id} src={previewUrl(current.id,"full")} thumbnail={previewUrl(current.id)}
          alt={current.filename} mode={mode} onMode={setMode} custom={custom} onCustom={setCustom}
          zoomToken={0} nudge={null} faceBox={face?.box} testId="shortlist-preview"/>
        {(faces.length>0 || mode!=="fit") && <div className="short-face-controls">
          {mode==="face" && faces.length>1 && <button type="button" aria-label="Previous face" title="Previous face (Shift F)" onClick={()=>cycle(-1)}><ChevronLeft size={16}/></button>}
          <button key="toggle" type="button" title={mode==="fit"?"Inspect faces (F)":"Fit photo (Esc)"}
            onClick={()=>mode==="fit"?cycle(1):setMode("fit")}>
            {mode==="fit"?<><ScanEye size={15}/>Inspect {faces.length} {faces.length===1?"face":"faces"}</>:<>Fit</>}
          </button>
          <span role="status" data-testid="shortlist-face-state">{mode==="face" && face &&
            <>Face {faceIndex+1} / {faces.length} · {["Closed","Partial","Uncertain","Open"][face.priority]}</>}</span>
          {mode==="face" && faces.length>1 && <button type="button" aria-label="Next face" title="Next face (F)" onClick={()=>cycle(1)}><ChevronRight size={16}/></button>}
        </div>}
      </div>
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
          {(locked.has(f.id)||hasEyeWarning(f))&&<i>
            {locked.has(f.id)&&<LockKeyhole size={12}/>}
            {(hasEyeWarning(f))&&<ScanEye size={14}/>}
          </i>}
        </button>)}
      </div>
      {!photos.length&&<p className="py-6 text-center">{term?"No matching filename.":"No photos in this group."}</p>}
      {photos.length>limit&&<button type="button" className="short-more" onClick={()=>setLimit(n=>n+24)}>Show more · {photos.length-limit} remaining</button>}
    </>}
  </section>
}
