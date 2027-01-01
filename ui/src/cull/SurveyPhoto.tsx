import { ChevronLeft, ChevronRight } from "lucide-react"
import { useLayoutEffect, useRef, useState } from "react"
import { previewUrl, type Frame } from "../lib/api.ts"
import { boundedOffset, faceZoom, inspectionBox, fit, type SurveyFocus } from "./geometry.ts"

const unit = (n:number)=>Math.max(0,Math.min(1,n))

export function SurveyPhoto({faces,faceLabel,frame,active,busy,focus,setFocus,onFocus,onReady,originalRevision}:{
  faces:number[][]; frame:Pick<Frame,"id"|"filename">; active:boolean; busy:boolean; focus:SurveyFocus
  originalRevision?:string; faceLabel?:string
  setFocus:(value:SurveyFocus)=>void; onFocus:()=>void; onReady:(loaded:boolean)=>void
}) {
  const stage = useRef<HTMLButtonElement>(null)
  const drag = useRef<{id:number;x:number;y:number;left:number;top:number; moved:boolean}|null>(null)
  const [view,setView] = useState({w:0,h:0})
  const [image,setImage] = useState({w:0,h:0})
  const [index,setIndex] = useState(0)
  useLayoutEffect(()=>{
    const node=stage.current!
    const measure=()=>setView({w:node.clientWidth,h:node.clientHeight})
    const observer=new ResizeObserver(measure)
    observer.observe(node)
    measure()
    return ()=>observer.disconnect()
  },[])
  const {w,h}=view
  const current=index<faces.length ? index : 0
  const face=focus.faces && faces[current]
  const box=inspectionBox(w,h,image.w,image.h,focus)
  if(face && image.w && image.h) {
    const {scale,panX,panY}=faceZoom(w,h,image.w,image.h,face)
    box.width=image.w*scale
    box.height=image.h*scale
    box.left=boundedOffset(w,box.width,panX)
    box.top=boundedOffset(h,box.height,panY)
  }
  return <div className="survey-stage">
    <button ref={stage} className="burst-photo" data-photo-stage="" disabled={busy}
      aria-label={(originalRevision?"Zoom ":"Focus ")+frame.filename} aria-pressed={originalRevision?!!(focus.scale||focus.faces):active} data-zoom={focus.scale}
      title={originalRevision ? (focus.scale || focus.faces ? "Click to fit both photos" : "Click a detail to zoom both photos") : focus.scale ? "Drag to pan all photos · Double-click to fit" : "Double-click a detail to zoom all photos"}
      onPointerDown={e=>{
        if(!e.isPrimary || e.button!==0) return
        drag.current=null
        if(!focus.scale) return
        e.currentTarget.setPointerCapture(e.pointerId)
        drag.current={id:e.pointerId,x:e.clientX,y:e.clientY,left:box.left,top:box.top,moved:false}
      }}
      onPointerMove={e=>{
        const d=drag.current
        if(!d || d.id!==e.pointerId || !e.currentTarget.hasPointerCapture(e.pointerId) || !focus.scale || !box.width) return
        const dx=e.clientX-d.x, dy=e.clientY-d.y
        if(!d.moved && Math.hypot(dx,dy)<4) return
        d.moved=true
        setFocus({scale:focus.scale,
          x:box.width>w ? (w/2-boundedOffset(w,box.width,d.left+dx))/box.width : focus.x,
          y:box.height>h ? (h/2-boundedOffset(h,box.height,d.top+dy))/box.height : focus.y})
      }}
      onClick={e=>{
        if(!e.detail) return onFocus()
        if(drag.current?.moved)return
        if(!originalRevision)return onFocus()
        if(e.detail>1 || !box.width)return
        const r=e.currentTarget.getBoundingClientRect()
        setFocus(focus.scale || focus.faces ? fit : {scale:1,x:unit((e.clientX-r.left-box.left)/box.width),y:unit((e.clientY-r.top-box.top)/box.height)})
      }}
      onDoubleClick={e=>{
        if(originalRevision)return
        if(drag.current?.moved || !box.width) return
        const r=e.currentTarget.getBoundingClientRect()
        setFocus(focus.scale ? fit : {scale:1,x:unit((e.clientX-r.left-box.left)/box.width),y:unit((e.clientY-r.top-box.top)/box.height)})
      }}>
      <img draggable={false} data-photo-img="" alt={frame.filename}
        src={originalRevision ? previewUrl(frame.id,"original",originalRevision) : previewUrl(frame.id,"full")}
        onLoad={e=>{setImage({w:e.currentTarget.naturalWidth,h:e.currentTarget.naturalHeight});onReady(true)}}
        onError={()=>onReady(false)}
        style={{left:box.left,top:box.top,width:box.width,height:box.height}}/>
    </button>
    {focus.faces && (faceLabel ? <span className="survey-face">{faceLabel}</span> : faces.length>1 ?
      <div className="survey-face" role="group" aria-label={"Faces in "+frame.filename}>
        <button aria-label={"Previous face in "+frame.filename} onClick={()=>setIndex((current+faces.length-1)%faces.length)}><ChevronLeft/></button>
        <span aria-live="polite">Face {current+1} / {faces.length}</span>
        <button aria-label={"Next face in "+frame.filename} onClick={()=>setIndex((current+1)%faces.length)}><ChevronRight/></button>
      </div>
      : <span className="survey-face">{face?"Face 1 / 1":"No face box · Fit"}</span>)}
  </div>
}
