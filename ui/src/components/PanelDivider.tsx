import { useLayoutEffect, useRef, useState } from "react"
import { readPreference, storePreference } from "../lib/library.ts"

const sizes = {
  library: { id:"library-sidebar", label:"Library", min:224, normal:264, max:366, direction:1 },
  review: { id:"review-details", label:"Photo details", min:264, normal:312, max:440, direction:-1 },
  editor: { id:"develop-inspector", label:"Editing", min:314, normal:352, max:476, direction:-1 },
}

// Update only the divider and the adjacent panel while resizing. Never rerender the photo.
export function PanelDivider({side}:{side:keyof typeof sizes}) {
  const {id,label,min,normal,max,direction}=sizes[side]
  const preference=id+"-width"
  const [size,setSize]=useState(()=>{
    const saved=Number(readPreference(preference))
    return saved>=min && saved<=max ? saved : normal
  })
  const [viewport,setViewport]=useState(window.innerWidth)
  const limit=Math.max(min,Math.min(max,viewport-(side==="library"?758:side==="review"?610:702)))
  const width=Math.min(size,limit)
  const drag=useRef<{pointer:number;x:number;width:number;original:number} | undefined>(undefined)
  useLayoutEffect(()=>{
    const update=()=>setViewport(window.innerWidth)
    window.addEventListener("resize",update)
    return ()=>window.removeEventListener("resize",update)
  },[])
  useLayoutEffect(()=>{
    const panel=document.getElementById(id)
    panel?.style.setProperty("--panel-width",width+"px")
    return ()=>{panel?.style.removeProperty("--panel-width")}
  },[id,width])
  function constrain(n:number){return Math.max(min,Math.min(limit,Math.round(n)))}
  function commit(n:number){
    setSize(n)
    storePreference(preference,String(n))
  }
  return <div role="separator" aria-orientation="vertical" aria-label={label+" panel width"}
    aria-controls={id} aria-valuemin={min} aria-valuemax={limit} aria-valuenow={width}
    aria-valuetext={width+" pixels"} tabIndex={0} className={"panel-divider cinema-hide "+side}
    title="Drag or use the arrow keys to resize · Double-click to reset"
    onPointerDown={e=>{
      if(!e.isPrimary || e.button!==0 || drag.current)return
      // Prevent WebKit from extending a selection across the photo during a drag.
      e.preventDefault()
      e.currentTarget.setPointerCapture(e.pointerId)
      drag.current={pointer:e.pointerId,x:e.clientX,width,original:size}
    }}
    onPointerMove={e=>{
      const start=drag.current
      if(start?.pointer===e.pointerId)setSize(constrain(start.width+(e.clientX-start.x)*direction))
    }}
    onPointerUp={e=>{
      const start=drag.current
      if(start?.pointer!==e.pointerId)return
      drag.current=undefined
      commit(start.x===e.clientX?start.original:constrain(start.width+(e.clientX-start.x)*direction))
    }}
    onLostPointerCapture={e=>{
      if(drag.current?.pointer!==e.pointerId)return
      setSize(drag.current.original)
      drag.current=undefined
    }}
    onDoubleClick={()=>commit(normal)}
    onKeyDown={e=>{
      if(e.altKey||e.metaKey||e.ctrlKey)return
      const step=direction*(e.shiftKey?32:8)
      const keys:Record<string,number>={ArrowLeft:constrain(width-step),ArrowRight:constrain(width+step),Home:min,End:limit,Enter:normal}
      if(!Object.hasOwn(keys,e.key))return
      e.preventDefault()
      e.stopPropagation()
      commit(keys[e.key])
    }}/>
}
