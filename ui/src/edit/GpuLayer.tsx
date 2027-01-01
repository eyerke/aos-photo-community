import {useLayoutEffect,useRef,type RefObject,type CSSProperties} from "react"
import {createRenderer,type GpuDraft} from "./gpuPreview.ts"

export function GpuLayer({photo,draft,placement,source}:{
  photo:RefObject<HTMLImageElement|null>;draft?:GpuDraft;placement:CSSProperties;source:string
}) {
  const surface=useRef<HTMLCanvasElement>(null)
  const renderer=useRef<ReturnType<typeof createRenderer>>(undefined)
  const unavailable=useRef(false)
  useLayoutEffect(()=>{
    const canvas=surface.current!
    const lost=(event:Event)=>{
      event.preventDefault()
      canvas.hidden=true
      renderer.current=undefined
      unavailable.current=true
    }
    const restored=()=>{unavailable.current=false}
    canvas.addEventListener("webglcontextlost",lost)
    canvas.addEventListener("webglcontextrestored",restored)
    return ()=>{
      canvas.removeEventListener("webglcontextlost",lost)
      canvas.removeEventListener("webglcontextrestored",restored)
      renderer.current?.release()
      renderer.current=undefined
    }
  },[source])
  useLayoutEffect(()=>{
    const canvas=surface.current!
    canvas.hidden=true
    if(!draft || unavailable.current || !photo.current?.complete) return
    try {
      renderer.current??=createRenderer(canvas)
      if(!renderer.current) unavailable.current=true
      else canvas.hidden=!renderer.current.draw(photo.current,draft)
    } catch {
      // Keep the original filtered photograph visible on GPU or upload failure.
      unavailable.current=true
    }
  },[photo,source,draft])
  return <canvas ref={surface} hidden aria-hidden="true" className="fit-photo-img"
    style={{pointerEvents:"none",...placement}}/>
}
