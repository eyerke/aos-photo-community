import "../styles/review-dock.css"
import { LABEL_COLOR } from "./review.ts"
import { ChevronLeft, ChevronRight, Check, ChevronDown, FlagOff, Palette, Pin, PinOff, Star, Undo2, X } from "lucide-react"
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

export function EditReview({frame,count,decision,disabled,pinned,togglePin}:{pinned:boolean;togglePin:()=>void;frame:Frame;count:number;decision:ReturnType<typeof usePhotoDecision>;disabled:boolean}) {
  const [open,setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  useEffect(()=>{
    if (!open) return
    function outside(e:PointerEvent) {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    function escape(e:KeyboardEvent) {
      if(e.shiftKey && e.key.toLowerCase()==="r" && !e.metaKey && !e.ctrlKey && !e.altKey) setOpen(false)
      if(e.key==="Escape") {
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
    <button className="review-trigger" ref={trigger} aria-expanded={pinned || open} onClick={()=>pinned ? togglePin() : setOpen(!open)}
      title={pinned ? "Unpin review bar (Shift+R)" : frame.filename+" · Rate or flag this photo"} data-testid="edit-review"
      aria-keyshortcuts="Shift+R" aria-label={pinned ? "Unpin review bar for "+frame.filename : `Rate or flag ${frame.filename}, ${status}, ${frame.rating || 0} stars`}>
      <span data-testid="selection-count">{count>1 ? count+" selected" : frame.filename}</span>
      {frame.pick===1 ? <Check className="is-pick"/> : frame.pick===-1 ? <X className="is-reject"/> : null}
      <Star className={frame.rating ? "is-rated" : ""}/>{frame.rating || ""}
      {pinned ? <Pin className="is-pick"/> : <ChevronDown className="review-hint"/>}
      {frame.label && <i style={{backgroundColor:LABEL_COLOR[frame.label]}} title={frame.label}/>}
    </button>
    {!pinned && open && <div className="decision-bar edit-decisions" role="group" aria-label="Review current photo" aria-busy={!!decision.pending}>
      <div className="review-menu-title">
        <strong title={frame.filename}>{frame.filename}</strong>
        <button className="pin-review" aria-label="Pin review bar" title="Pin review bar (Shift+R)"
          onClick={()=>{setOpen(false);togglePin();trigger.current?.focus()}}><Pin/>Pin</button>
      </div>
      <fieldset disabled={disabled}>
        <PhotoControls frame={frame} flag={body=>decision.save(frame,body)}/>
        <ColorChoices frame={frame} flag={body=>decision.save(frame,body)}/>
      </fieldset>
      {decision.last?.token && decision.last.frame.id===frame.id && <button className="restore-decision"
        disabled={!!decision.pending || disabled} onClick={decision.undo}>
        <Undo2/> Undo · {decision.last.message}
      </button>}
    </div>}
  </div>
}

type Flag = (body:Decision)=>void

function ColorChoices({frame,flag}:{frame:Frame;flag:Flag}) {
  return <div className="review-colors" aria-label="Color label" role="group">
          {Object.keys(LABEL_COLOR).map((label,i)=>
            <button key={label} title={label+(i<4?" ("+(6+i)+")":"")} aria-label={label+" label"} aria-pressed={frame.label===label}
              onClick={()=>flag({label:frame.label===label ? "" : label})}><i style={{background:LABEL_COLOR[label]}}/></button>)}
        </div>
}

type DockProps = {
  frame:Frame
  decision:{pending:number;undo:()=>void;last?:{token:string|null;message:string;frame?:Frame}|null}
  navigation?:{index:number;count:number;move:(delta:number)=>void}
  flag:Flag
  auto:boolean
  toggleAuto:()=>void
  unpin?:()=>void
  disabled?:boolean
}

export function ReviewDock({frame,decision,flag,auto,toggleAuto,unpin,disabled,navigation}:DockProps) {
  const [colors,setColors]=useState(false)
  const palette=useRef<HTMLDivElement>(null)
  const trigger=useRef<HTMLButtonElement>(null)
  useEffect(()=>{
    if(!colors) return
    function dismiss(e:PointerEvent) {
      if(!palette.current?.contains(e.target as Node)) setColors(false)
    }
    function escape(e:KeyboardEvent) {
      if(e.key!=="Escape") return
      e.stopPropagation()
      setColors(false)
      trigger.current?.focus()
    }
    document.addEventListener("pointerdown",dismiss)
    document.addEventListener("keydown",escape,true)
    return ()=>{
      document.removeEventListener("pointerdown",dismiss)
      document.removeEventListener("keydown",escape,true)
    }
  },[colors])
  const last=decision.last
  return <div className="decision-bar review-dock cinema-hide" data-testid={navigation?"grid-review":"review-dock"} role="group"
    aria-label={"Review "+frame.filename} aria-busy={decision.pending>0}>
    {navigation ? <div className="grid-step">
      <button aria-label="Previous grid photo" disabled={navigation.index<=0} onClick={()=>navigation.move(-1)}><ChevronLeft/></button>
      <span title={frame.filename} aria-live="polite">{navigation.index+1} / {navigation.count}</span>
      <button aria-label="Next grid photo" disabled={navigation.index+1>=navigation.count} onClick={()=>navigation.move(1)}><ChevronRight/></button>
      <span className="truncate">{frame.filename}</span>
    </div> : <span data-testid={unpin ? "review-filename" : "loupe-filename"} title={frame.filename}>{frame.filename}</span>}
    <fieldset disabled={disabled}>
      <PhotoControls frame={frame} flag={flag}/>
      <div className="dock-palette" ref={palette} data-open={colors}
        onBlur={e=>{if(e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setColors(false)}}>
        <button ref={trigger} className="palette-toggle" aria-label="Choose color label" aria-expanded={colors}
          style={{color:frame.label ? LABEL_COLOR[frame.label] : undefined}} onClick={()=>setColors(!colors)}><Palette/></button>
        <ColorChoices frame={frame} flag={body=>{flag(body);if(colors){setColors(false);trigger.current?.focus()}}}/>
      </div>
    </fieldset>
    <div className="dock-actions">
      <button className="dock-undo" aria-label="Undo review change"
        title={last?.token ? "Undo "+last.message+(last.frame?" · "+last.frame.filename:"") : "No review change to undo"}
        disabled={!last?.token || !!decision.pending || disabled} onClick={decision.undo}><Undo2/></button>
      <button className="review-advance" aria-pressed={auto} aria-label="Auto-advance"
        title="Move to the next photo after a review decision" onClick={toggleAuto}><span/>Auto-advance</button>
      {unpin && <button aria-label="Unpin review bar" title="Unpin review bar (Shift+R)" onClick={unpin}><PinOff/></button>}
    </div>
  </div>
}
