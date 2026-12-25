import { LABEL_COLOR } from "./review.ts"
import { Check, FlagOff, Star, Undo2, X } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import type { Frame } from "../lib/api.ts"
import type { Decision, usePhotoDecision } from "./usePhotoDecision.tsx"

export function PhotoControls({frame,flag}:{frame:Frame;flag:(body:Decision)=>void}) {
  return <>
    <div className="review-stars" role="group" aria-label="Rating">
      {[1,2,3,4,5].map(star=><button key={star} aria-label={`Rate ${star} stars`} aria-pressed={frame.rating===star}
        data-lit={star <= (frame.rating ?? 0)} title={frame.rating===star?"Clear rating":`${star} stars`}
        onClick={()=>flag({rating:frame.rating===star?0:star})}><Star/></button>)}
    </div>
    <div className="review-flags">
      <button data-testid="reject" aria-label="Reject" aria-pressed={frame.pick===-1} title="Reject (X)" onClick={()=>flag({pick:-1})}><X/>Reject</button>
      <button aria-label="Clear flag" title="Clear flag (U)" onClick={()=>flag({pick:0})}><FlagOff/></button>
      <button data-testid="pick" aria-label="Pick" aria-pressed={frame.pick===1} title="Pick (P)" onClick={()=>flag({pick:1})}><Check/>Pick</button>
    </div>
  </>
}

export function EditReview({frame,count,decision,disabled}:{frame:Frame;count:number;decision:ReturnType<typeof usePhotoDecision>;disabled:boolean}) {
  const [open,setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  useEffect(()=>{
    if (!open) return
    function outside(e:PointerEvent) {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    function escape(e:KeyboardEvent) {
      if (e.key==="Escape") {
        e.stopPropagation()
        setOpen(false)
        trigger.current?.focus()
      }
    }
    document.addEventListener("pointerdown",outside)
    document.addEventListener("keydown",escape,true)
    return ()=>{
      document.removeEventListener("pointerdown",outside)
      document.removeEventListener("keydown",escape,true)
    }
  },[open])
  const status = frame.pick===1 ? "Picked" : frame.pick===-1 ? "Rejected" : "Unflagged"
  return <div ref={root} className="edit-review" onBlur={e=>{
    if(e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setOpen(false)
  }}>
    <button className="review-trigger" ref={trigger} aria-expanded={open} onClick={()=>setOpen(!open)}
      title={frame.filename+" · Rate or flag this photo"} data-testid="edit-review"
      aria-label={`Rate or flag ${frame.filename}, ${status}, ${frame.rating || 0} stars`}>
      <span data-testid="selection-count">{count>1 ? count+" selected" : frame.filename}</span>
      {frame.pick===1 ? <Check className="is-pick"/> : frame.pick===-1 ? <X className="is-reject"/> : null}
      <Star className={frame.rating ? "is-rated" : ""}/>{frame.rating || ""}
      {frame.label && <i style={{backgroundColor:LABEL_COLOR[frame.label]}} title={frame.label}/>}
    </button>
    {open && <div className="decision-bar edit-decisions" role="group" aria-label="Review current photo" aria-busy={!!decision.pending}>
      <strong data-multiple={count>1}>{frame.filename}</strong>
      <fieldset disabled={disabled}>
        <PhotoControls frame={frame} flag={body=>decision.save(frame,body)}/>
        <div className="review-colors" aria-label="Color label" role="group">
          {Object.keys(LABEL_COLOR).map((label,i)=>
            <button key={label} title={label+(i<4?" ("+(6+i)+")":"")} aria-label={label+" label"} aria-pressed={frame.label===label}
              onClick={()=>decision.save(frame,{label:frame.label===label ? "" : label})}><i style={{background:LABEL_COLOR[label]}}/></button>)}
        </div>
      </fieldset>
      {decision.last?.token && decision.last.frame.id===frame.id && <button className="restore-decision"
        disabled={!!decision.pending || disabled} onClick={decision.undo}>
        <Undo2/> Undo · {decision.last.message}
      </button>}
    </div>}
  </div>
}
