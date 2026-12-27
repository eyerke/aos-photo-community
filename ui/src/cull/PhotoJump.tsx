import * as Dialog from "@radix-ui/react-dialog"
import { CornerDownLeft, Pin, Search, Star, X } from "lucide-react"
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { previewUrl, type Frame } from "../lib/api.ts"
import { typingTarget } from "../shortcuts.tsx"
import { checkEyes } from "./review.ts"
import { virtualRange } from "./geometry.ts"
import "../styles/photo-jump.css"

type Props = {
  frames:Frame[]
  position:number
  visit:(id:string)=>void
  reference?:boolean
  disabled?:boolean
  srcFor?:(frame:Frame)=>string
}

export function PhotoJump(props:Props) {
  const [open,setOpen]=useState(false)
  const {frames,position,reference=false,disabled}=props
  useEffect(()=>{
    function jump(e:KeyboardEvent) {
      if(e.defaultPrevented || e.repeat || e.isComposing || e.ctrlKey || e.altKey || e.metaKey ||
        e.shiftKey!==reference || e.key.toLowerCase()!=="j" || typingTarget(e.target) || document.querySelector('[role="dialog"]')) return
      e.preventDefault()
      setOpen(true)
    }
    if(!disabled && (reference ? frames.length>0 : frames.length>1)) window.addEventListener("keydown",jump)
    return ()=>window.removeEventListener("keydown",jump)
  },[frames.length,reference,disabled])
  const count=<span className="num" aria-live="polite">{position<0?"–":position+1} / {frames.length}</span>
  if(!reference && frames.length<2) return count
  return <Dialog.Root open={open} onOpenChange={setOpen}>
    {reference ? <Dialog.Trigger className="reference-trigger" data-testid="reference-trigger"
      aria-keyshortcuts="Shift+J" aria-label="Choose reference photo" aria-pressed={position>=0}
      disabled={disabled || !frames.length} title="Choose a reference photo (Shift+J)">
      <Pin size={15} fill={position>=0?"currentColor":"none"}/><span>Reference</span>
    </Dialog.Trigger> : <Dialog.Trigger className="jump-trigger" data-testid="jump-trigger" title="Jump to photo (J)"
      aria-keyshortcuts="J" aria-label={"Jump to photo · "+(position<0?"–":position+1)+" of "+frames.length}><Search size={12}/>{count}</Dialog.Trigger>}
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-40 bg-black/70"/>
      <Dialog.Content className="photo-jump" data-testid={reference?"reference-picker":"photo-jump"} aria-describedby={undefined}>
        <Picker {...props} visit={id=>{setOpen(false);props.visit(id)}}/>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}

const tabs=["All","Picks","4★ & up","Check eyes"] as const
const rowHeight=60

function Picker({frames,position,visit,srcFor,reference}:Props) {
  const [query,setQuery]=useState("")
  const [tab,setTab]=useState<typeof tabs[number]>("All")
  const [cursor,setCursor]=useState(Math.max(0,position))
  const [top,setTop]=useState(0)
  const lastPointer=useRef<{x:number;y:number} | null>(null)
  const input=useRef<HTMLInputElement>(null)
  const list=useRef<HTMLDivElement>(null)
  const id=useId()
  const rows=useMemo(()=>{
    const term=query.trim().toLowerCase()
    const number=/^#?\d+$/.test(term) ? Number(term.replace("#",""))-1 : -1
    const result:number[]=[]
    frames.forEach((frame,index)=>{
      if(tab==="Picks" && frame.pick!==1 || tab==="4★ & up" && (frame.rating??0)<4 || tab==="Check eyes" && !checkEyes(frame)) return
      if(index===number) result.unshift(index)
      else if(!term || (!term.startsWith("#") && frame.filename.toLowerCase().includes(term))) result.push(index)
    })
    return result
  },[frames,query,tab])
  const index=Math.min(cursor,rows.length-1)
  const current=frames[rows[index]]
  const {start,end}=virtualRange(top,620,rowHeight,rows.length,3)
  useLayoutEffect(()=>{
    const el=list.current
    if(!el) return
    const reveal=()=>{
      const y=Math.max(0,index)*rowHeight
      if(y<el.scrollTop || y+rowHeight>el.scrollTop+el.clientHeight)
        el.scrollTop=Math.max(0,y-(el.clientHeight-rowHeight)/2)
      setTop(el.scrollTop)
    }
    reveal()
    const observer=new ResizeObserver(reveal)
    observer.observe(el)
    return ()=>observer.disconnect()
  },[index,rows])
  function reset(value:string,next=tab) {
    setCursor(0)
    setQuery(value)
    setTab(next)
    input.current?.focus()
  }
  return <>
    {reference && <Dialog.Title className="reference-title">Choose a reference</Dialog.Title>}
    <div className="jump-search">
      <Search size={18}/>
      {!reference && <Dialog.Title className="sr-only">Jump to photo</Dialog.Title>}
      <input ref={input} value={query} role="combobox" aria-autocomplete="list" aria-expanded="true"
        aria-controls={id} aria-label="Filename or photo number"
        aria-activedescendant={index>=start && index<end ? id+"-"+index : undefined}
        placeholder={reference?"Search edited photos":"Filename or #number"} onChange={e=>reset(e.target.value)}
        onKeyDown={e=>{
          if(e.nativeEvent.isComposing) return
          if(e.key==="Enter") {
            e.preventDefault()
            if(current) visit(current.id)
            return
          }
          const step=e.key==="ArrowDown"?1:e.key==="ArrowUp"?-1:e.key==="PageDown"?6:e.key==="PageUp"?-6:0
          if(!step || !rows.length) return
          e.preventDefault()
          setCursor(Math.max(0,Math.min(rows.length-1,index+step)))
        }}/>
      {query && <button aria-label="Clear photo search" onClick={()=>reset("")}>Clear</button>}
      <Dialog.Close aria-label="Close photo search"><X size={17}/></Dialog.Close>
    </div>
    <div className="jump-filters" role="group" aria-label="Narrow results">
      {tabs.map(value=><button key={value} aria-pressed={tab===value} onClick={()=>reset(query,value)}>{value}</button>)}
    </div>
    <div className="jump-main">
      <div className="jump-results" ref={list} role="listbox" aria-label="Matching photos" id={id}
        onScroll={e=>setTop(e.currentTarget.scrollTop)}>
        <div style={{height:rows.length*rowHeight,position:"relative"}}>
          {rows.slice(start,end).map((number,i)=>{
            const frame=frames[number]
            const row=start+i
            return <div key={frame.id} role="option" id={id+"-"+row} aria-selected={row===index}
              aria-setsize={rows.length} aria-posinset={row+1} style={{top:row*rowHeight,height:rowHeight}}
              onPointerMove={e=>{
                if(e.pointerType!=="mouse") return
                const last=lastPointer.current
                if(last?.x===e.clientX && last.y===e.clientY)return
                lastPointer.current={x:e.clientX,y:e.clientY}
                setCursor(row)
              }}
              onMouseDown={e=>e.preventDefault()} onClick={()=>visit(frame.id)}>
              <PhotoThumb src={previewUrl(frame.id)}/>
              <div><strong>{frame.filename}</strong>
                <small>{reference?(number===position?"Pinned":"Edited"):"#"+(number+1)+(number===position?" · Current":"")}{frame.pick===1?" · Pick":frame.pick===-1?" · Reject":""}{checkEyes(frame) && " · Check eyes"}</small>
              </div>
              {!!frame.rating && <span>{frame.rating}<Star size={12} fill="currentColor"/></span>}
            </div>
          })}
        </div>
      </div>
      {current ? <div className="jump-preview">
        <PhotoThumb eager src={srcFor?.(current) ?? previewUrl(current.id)} fallbackSrc={reference?undefined:previewUrl(current.id)}/>
        <button onClick={()=>visit(current.id)}>{reference?"Use as reference":"Open #"+(rows[index]+1)}<CornerDownLeft size={14}/></button>
      </div> : <div className="jump-empty">No matches in this view<button onClick={()=>reset("","All")}>Show all {frames.length}</button></div>}
    </div>
    <div className="jump-footer"><span role="status">{rows.length} of {frames.length} photos</span><span>↑ ↓ Browse　 ↵ {reference?"Pin":"Open"}</span></div>
  </>
}
