import {useEffect, useMemo, useState} from "react"
import {type Frame} from "../lib/api.ts"
import {typingTarget} from "../shortcuts.tsx"
import {reviewFaces,sameBox} from "./geometry.ts"

type Box=[number,number,number,number]

export function useExpressions(frame:Frame|undefined,frames:Frame[],enabled:boolean,focused:number[]|null,focus:(box:Box)=>void) {
  const [held,hold]=useState(false)
  // The photographer can briefly release V to inspect the full frame. Keep a
  // correction only for this source photo, subject box and burst.
  const [corrections,update]=useState<Map<string,Box|null>>(()=>new Map())
  const [anchor,choose]=useState<{id:string;box:Box}>()
  const [locked,pin]=useState<string>()
  const nearby=useMemo(()=>{
    if(!frame?.group_id || !enabled)return []
    const burst=frames.filter(f=>f.group_id===frame.group_id)
    const start=Math.max(0,Math.min(burst.length-6,burst.findIndex(f=>f.id===frame.id)-2))
    return burst.slice(start,start+6)
  },[enabled,frame,frames])
  const faces=useMemo(()=>frame ? reviewFaces(frame) : [],[frame])
  const selected=anchor?.id===frame?.id ? anchor?.box : undefined
  const box=faces.find(f=>focused && sameBox(f.box,focused))?.box ?? selected ?? faces[0]?.box
  const available=!!box && nearby.length>1
  const visible=available && (held || locked===frame?.id)
  useEffect(()=>{
    const release=()=>hold(false)
    const down=(e:KeyboardEvent)=>{
      if(e.defaultPrevented || e.isComposing || e.repeat || e.metaKey || e.ctrlKey || e.altKey ||
        typingTarget(e.target) || document.querySelector('[role="dialog"]'))return
      if(e.key==="Escape" && visible){e.preventDefault();release();pin(undefined)}
      if(available && e.key.toLowerCase()==="v"){e.preventDefault();hold(true)}
    }
    const up=(e:KeyboardEvent)=>{if(e.key.toLowerCase()==="v")release()}
    window.addEventListener("keydown",down)
    window.addEventListener("keyup",up)
    window.addEventListener("blur",release)
    document.addEventListener("visibilitychange",release)
    return ()=>{
      window.removeEventListener("keydown",down)
      window.removeEventListener("keyup",up)
      window.removeEventListener("blur",release)
      document.removeEventListener("visibilitychange",release)
    }
  },[available,visible])
  const activeId=enabled ? frame?.id : undefined
  const [lastId,remember]=useState(activeId)
  if(lastId!==activeId){
    remember(activeId)
    update(new Map())
    pin(undefined)
    choose(undefined)
    hold(false)
  }
  function select(next:Box) {
    if(!frame)return
    if(focused)focus(next)
    choose({id:frame.id,box:next})
    pin(frame.id)
  }
  const matchKey=(id:string)=>[frame?.group_id,box?.join(","),id].join("/")
  return {nearby,available,visible,box,faces,select,
    correction:(id:string)=>corrections.get(matchKey(id)),
    correct:(id:string,next:Box|null)=>update(old=>new Map(old).set(matchKey(id),next)),
    close:()=>{pin(undefined);hold(false)},toggle:()=>pin(visible ? undefined : frame?.id)}
}
