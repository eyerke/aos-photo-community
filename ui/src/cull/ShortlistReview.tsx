import {ZoomStage} from "./board.tsx"
import {hasEyeWarning, reviewFaces, uncertainEyes, type ZoomMode} from "./geometry.ts"
import {useState,useRef,useLayoutEffect,type CSSProperties,type ReactNode} from "react"
import {Search,ChevronLeft, ChevronRight, LockKeyhole, ScanEye, X} from "lucide-react"
import {PhotoThumb} from "../components/PhotoThumb.tsx"
import {previewUrl,type Frame} from "../lib/api.ts"
import type {KeepImpact} from "../lib/shortlistKeep.ts"
import "../styles/shortlist.css"

export type Shortlist = {
  personal_available?: boolean
  personal_name?: string
  personal?: {version:string;shoots:number;measured:number;changed:number;ready?:boolean;toReview?:number}
  personal_review?: string[]
  wedding?: {labels:Record<string,string>; summary:{coverage?:Record<string,{shoot:number;shortlist:number}>;moments:Record<string,number>; unclassified:number; restored:number; uncovered:number; measured:number}; moment_added:string[]; moment_removed:string[]; moment_outside:string[]}
  story?: {measured:number; unavailable:number; uncertain:number; chapters:Record<string,number>}
  selected:number; scenes:number; missing_scenes:number; added:number; removed:number; locked:number
  available_ids:string[]; selected_ids:string[]; added_ids:string[]; removed_ids:string[]; warning_ids:string[]; locked_ids:string[]
  must_keep?:KeepImpact|null
  five_star_ids?:string[]
  revision:string
  spread?:boolean
  previous_ids?:string[]
  frame_count?:number
  capacity?:number|null
  differences?:{score_only:string[];timeline_only:string[];warning_ids:string[];uncertain_ids:string[]}|null
  same_count?:{method:"timeline"|"score";selected:number;replaced:number;eyeWarnings:number;eyesUncertain:number;currentEyesUncertain:number;scenes:number;covered:number}|null
  timeline?:{periods:number; covered:number; gaps:string[]; untimed:number;slots:boolean[]}
}

type Choice="pin"|"exclude"

export function ShortlistReview({plan,frames,overrides,change,escapeRef,exitComparison,exitImpact,heading,action}:{
  action?: ReactNode
  heading?: string
  exitImpact?: ()=>void
  exitComparison?: ()=>void
  escapeRef:{current:(()=>boolean)|null}
  plan:Shortlist;frames:Frame[];overrides:Record<string,Choice>;change:(id:string,choice?:Choice)=>void
}) {
  const diff=exitComparison ? plan.differences : null
  const impact=plan.must_keep
  const required=new Set(impact?.ids)
  const focusImpact=useRef<HTMLButtonElement>(null)
  useLayoutEffect(()=>{
    focusImpact.current?.focus({preventScroll:true})
    focusImpact.current?.scrollIntoView({block:"nearest"})
  },[])
  const [filter,setFilter]=useState(exitImpact ? (!impact ? "Outside" : impact.recovered_ids?.length ? "Brought back" : "Required") : diff ? (plan.spread?"Timeline only":"Score only") : "Shortlist")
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
  const [searching,toggleSearch]=useState(false)
  const searchButton=useRef<HTMLButtonElement>(null)
  function endSearch(){
    toggleSearch(false)
    find("")
    requestAnimationFrame(()=>searchButton.current?.focus())
  }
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
      if(!detail && searching) { endSearch();return true }
      if(!detail) return false
      if(mode==="fit") inspect("")
      else {
        setMode("fit")
        back.current?.focus({preventScroll:true})
      }
      return true
    }
    return ()=>{escapeRef.current=null}
  },[escapeRef,detail,mode,searching])
  const selected=new Set(plan.selected_ids)
  const covered=new Set(frames.filter(f=>selected.has(f.id)).map(f=>f.scene_id||"S0001"))
  const uncovered=frames.filter(f=>!covered.has(f.scene_id||"S0001")).map(f=>f.id)
  const uncertain=frames.filter(f=>selected.has(f.id)&&uncertainEyes(f)).map(f=>f.id)
  const impactGroups: [string,string[]][]=impact ? [
    ["Required",impact.ids],["Brought back",impact.recovered_ids??[]],["Displaced",impact.displaced_ids??[]],
    ["Also added",impact.extra_ids??[]],["Check eyes",impact.warning_ids],["Check quality",impact.exception_ids],
  ] : [["Outside",plan.five_star_ids?.filter(id=>!selected.has(id))??[]]]
  const categories=exitImpact ? impactGroups.filter(([,group])=>group.length) : diff ? [
    ["Score only",diff.score_only],["Timeline only",diff.timeline_only],["Check eyes", diff.warning_ids],["Uncertain eyes",diff.uncertain_ids],
  ] as const : [
    ["Shortlist",plan.selected_ids],
    ...(plan.personal_review?.length ? [["Your exceptions",plan.personal_review]] as const : []),
    ...(plan.wedding ? [["Consider",plan.wedding.moment_outside],["For coverage",plan.wedding.moment_added],["Replaced",plan.wedding.moment_removed]] as const : []),
    ["Added",plan.added_ids],["Set aside",plan.removed_ids],
    ["Check eyes",plan.warning_ids],["Uncertain eyes",uncertain],["Locked",plan.locked_ids],["Uncovered",uncovered],["Time gaps",plan.timeline?.gaps??[]],["All",frames.map(f=>f.id)],
  ] as const
  const ids=new Set(categories.find(([name])=>name===filter)?.[1])
  const term=search.trim().toLowerCase()
  const photos=frames.filter(frame=>ids.has(frame.id)&&(frame.filename.toLowerCase().includes(term) || plan.wedding?.labels[frame.id]?.toLowerCase().includes(term)))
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
    return [required.has(f.id)?"Required":overrides[f.id]==="pin"?"Pinned":overrides[f.id]==="exclude"?"Left out":
      locked.has(f.id)?"Locked flag":added.has(f.id)?"Added":removed.has(f.id)?"Set aside":
      selected.has(f.id)?"On shortlist":"Outside shortlist",
      f.eyes==="closed"?"Closed-eye warning":f.eyes==="partial"?"Partial-eye warning":hasEyeWarning(f)?"Group eye warning":null,
      uncertainEyes(f)?"Eye state uncertain":null,
      plan.wedding?.labels[f.id] ? "Possible " + plan.wedding.labels[f.id] : null,
      f.blur?"Soft focus":null].filter(Boolean).join(" · ")
  }
  const exit=exitImpact??exitComparison
  const visible=categories.filter(([name,items])=>(name!=="Time gaps" && name!=="Uncertain eyes") || items.length || name===filter)
  const primary=exit?visible:visible.slice(0,3)
  const secondary=exit?[]:visible.slice(3)
  function chooseGroup(name:string){
    setFilter(name)
    inspect("")
    setLimit(24)
    find("")
    toggleSearch(false)
    if(grid.current)grid.current.scrollTop=0
  }
  return <section aria-label="Preview shortlist" className="short-review" data-focused={!!exit}>
    {!current&&<div className="short-bar">
      {heading&&<strong>{heading}</strong>}
      {!searching&&<div className="short-tabs" role="group" aria-label={exitImpact?"Review required photos":diff?"Compare different photos":"Review proposed changes"}>
        {primary.map(([name,items])=><button type="button" key={name} aria-pressed={name===filter}
          onClick={()=>chooseGroup(name)}>{name} <span>{items.length}</span></button>)}
        {!!secondary.length&&<select aria-label="More filters" className="short-extra"
          value={secondary.some(([name])=>name===filter)?filter:""} onChange={e=>chooseGroup(e.currentTarget.value)}>
          <option value="" disabled>More</option>
          {secondary.map(([name,items])=><option key={name} value={name}>{name} {items.length}</option>)}
        </select>}
      </div>}
      {searching?<div className="short-find">
        <Search size={16} aria-hidden/>
        <input autoFocus type="search" aria-label="Find a shortlist photo" placeholder={plan.wedding ? "Filename or moment" : "Find a filename"} value={search}
          onChange={e=>{find(e.target.value);setLimit(24);if(grid.current)grid.current.scrollTop=0}}/>
        <button type="button" onClick={endSearch} aria-label="Close search"><X size={16}/></button>
      </div>:<>
        {action}
        <button type="button" ref={searchButton} className="short-find-button" aria-label="Search photos" title="Search photos" onClick={()=>toggleSearch(true)}><Search size={16}/></button>
      </>}
      {exit&&<button type="button" className="short-return" ref={focusImpact} aria-label="Back to shortlist" onClick={exit}><ChevronLeft size={16}/>Back</button>}
    </div>}
    {exitImpact&&impact&&!impact.recovered_ids&&<p>The target is only possible with these required photos.</p>}
    {diff && <p className="short-diff-note">
      {filter==="Uncertain eyes" ? "Unclear readings in the two sets. Inspect faces before choosing." : filter==="Check eyes"?"Eye warnings in the two sets.":
        "Pin a favorite to keep it in both versions."}
    </p>}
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
        {!required.has(current.id) && plan.available_ids.includes(current.id) && (overrides[current.id]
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
      {!diff&&filter==="Uncertain eyes"&&<p className="mb-2">Eye position was unclear in these photos. Check them at full size before delivery.</p>}
      {filter==="Time gaps"&&<p className="mb-2">No flagged photo in these 10-minute periods. Open a photo to pin it.</p>}
      {filter==="Uncovered"&&<p className="mb-2">Photos from scenes without a photo on the shortlist. Pin one to include its scene.</p>}
      <div ref={grid} className="short-gallery">
      <div className="short-photos" data-testid="shortlist-photos">
        {photos.slice(0,limit).map(f=><button key={f.id}
          style={{"--frame-ratio": f.width&&f.height&&f.width>0&&f.height>0 ? Math.min(3,Math.max(0.35,f.width/f.height)):1} as CSSProperties}
          data-photo={f.id} type="button" title={f.filename+" · "+status(f)}
          aria-label={f.filename+" · "+status(f)} onClick={()=>inspect(f.id)}>
          <PhotoThumb src={previewUrl(f.id)}/>
          <span>{overrides[f.id]==="pin"?"Pinned · ":overrides[f.id]?"Out · ":""}{filter==="Time gaps"&&f.captured_at?f.captured_at.slice(11,16)+" · ":""}{f.filename}</span>
          {(locked.has(f.id)||hasEyeWarning(f))&&<i>
            {locked.has(f.id)&&<LockKeyhole size={12}/>}
            {(hasEyeWarning(f))&&<ScanEye size={14}/>}
          </i>}
        </button>)}
      </div>
      {!photos.length&&<p className="py-6 text-center">{term?(plan.wedding ? "No matching filename or moment." : "No matching filename."):"No photos in this group."}</p>}
      {photos.length>limit&&<button type="button" className="short-more" onClick={()=>setLimit(n=>n+24)}>Show more · {photos.length-limit} remaining</button>}
      </div>
    </>}
  </section>
}
