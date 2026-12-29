import { useLayoutEffect, useRef, useState } from "react"
import { readPreference, storePreference } from "../lib/library.ts"

const sizes = {
  film: { id:"photo-filmstrip", label:"Filmstrip", min:66, normal:88, max:164, direction:-1 },
  library: { id:"library-sidebar", label:"Library", min:224, normal:264, max:366, direction:1 },
  review: { id:"review-details", label:"Photo details", min:304, normal:312, max:440, direction:-1 },
  editor: { id:"develop-inspector", label:"Editing", min:304, normal:312, max:440, direction:-1 },
}

// Update only the divider and the adjacent panel while resizing. Never rerender the photo.
export function PanelDivider({side}:{side:keyof typeof sizes}) {
  const {id,label,min,normal,max,direction}=sizes[side]
  const film=side==="film"
  const property=film ? "--rail-height" : "--panel-width"
  const preference=film ? "photo-filmstrip-height" : side==="library" ? id+"-width" : "photo-panel-width"
  const [size,setSize]=useState(()=>{
    const saved=Number(readPreference(preference) ?? (preference==="photo-panel-width" ? readPreference("develop-inspector-width") ?? readPreference("review-details-width") : null))
    return saved>=min && saved<=max ? saved : normal
  })
  const [viewport,setViewport]=useState(film ? window.innerHeight : window.innerWidth)
  const limit=Math.max(min,Math.min(max,film ? Math.floor(viewport*.22) : viewport-(side==="library"?758:702)))
  const extent=Math.min(size,limit)
  function coordinate(event:{clientX:number;clientY:number}){return film ? event.clientY : event.clientX}
  const drag=useRef<{pointer:number;origin:number;extent:number;original:number} | undefined>(undefined)
  useLayoutEffect(()=>{
    const update=()=>setViewport(film ? window.innerHeight : window.innerWidth)
    window.addEventListener("resize",update)
    return ()=>window.removeEventListener("resize",update)
  },[film])
  useLayoutEffect(()=>{
    const panel=document.getElementById(id)
    panel?.style.setProperty(property,extent+"px")
    return ()=>{panel?.style.removeProperty(property)}
  },[id,property,extent])
  function constrain(n:number){return Math.max(min,Math.min(limit,Math.round(n)))}
  function commit(n:number){
    setSize(n)
    storePreference(preference,String(n))
  }
  return <div role="separator" aria-orientation={film?"horizontal":"vertical"} aria-label={label+(film?" height":" panel width")}
    aria-controls={id} aria-valuemin={min} aria-valuemax={limit} aria-valuenow={extent}
    aria-valuetext={extent+" pixels"} tabIndex={0} className={"panel-divider cinema-hide "+side}
    title="Drag or use the arrow keys to resize · Double-click to reset"
    onPointerDown={e=>{
      if(!e.isPrimary || e.button!==0 || drag.current)return
      // Prevent WebKit from extending a selection across the photo during a drag.
      e.preventDefault()
      e.currentTarget.setPointerCapture(e.pointerId)
      drag.current={pointer:e.pointerId,origin:coordinate(e),extent,original:size}
    }}
    onPointerMove={e=>{
      const start=drag.current
      if(start?.pointer===e.pointerId)setSize(constrain(start.extent+(coordinate(e)-start.origin)*direction))
    }}
    onPointerUp={e=>{
      const start=drag.current
      if(start?.pointer!==e.pointerId)return
      drag.current=undefined
      commit(start.origin===coordinate(e)?start.original:constrain(start.extent+(coordinate(e)-start.origin)*direction))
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
      const keys:Record<string,number>={[film?"ArrowUp":"ArrowLeft"]:constrain(extent-step),
        [film?"ArrowDown":"ArrowRight"]:constrain(extent+step),
        Home:min,End:limit,Enter:normal}
      if(!Object.hasOwn(keys,e.key))return
      e.preventDefault()
      e.stopPropagation()
      commit(keys[e.key])
    }}/>
}
