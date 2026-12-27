import {useLayoutEffect, useRef, type CSSProperties, type PointerEvent} from "react"
import type { FitPlacement } from "./FitPhoto.tsx"
import "../styles/preview-map.css"

export function PreviewMap({box, src, image, move, linked}: {
  box: Pick<FitPlacement, "width" | "height" | "left" | "top" | "viewW" | "viewH">
  move: (center:{x:number;y:number}, independent:boolean)=>void
  linked?: boolean
} & ({src:string; image?:never} | {image:HTMLImageElement; src?:never})) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const visible = box.width > box.viewW || box.height > box.viewH
  // Reuse the decoded review image. A second request for an uncached preview
  // can otherwise cause a second RAW render just as the user zooms in.
  useLayoutEffect(()=>{
    const node=canvas.current
    if (!node || !image || !visible) return
    const ratio=Math.min(1,340/Math.max(image.naturalWidth,image.naturalHeight))
    node.width=Math.max(1,Math.round(image.naturalWidth*ratio))
    node.height=Math.max(1,Math.round(image.naturalHeight*ratio))
    node.getContext("2d")?.drawImage(image,0,0,node.width,node.height)
  },[image, visible])
  if(!visible) return null
  const x=Math.max(0,-box.left/box.width)
  const y=Math.max(0,-box.top/box.height)
  const w=Math.min(1,box.viewW/box.width)
  const h=Math.min(1,box.viewH/box.height)
  const bounded=(n:number)=>Math.min(1,Math.max(0,n))
  function jump(e:PointerEvent<HTMLButtonElement>) {
    const r=e.currentTarget.getBoundingClientRect()
    move({x:bounded((e.clientX-r.left)/r.width),y:bounded((e.clientY-r.top)/r.height)},e.altKey)
  }
  return <button className="preview-map" data-testid="preview-map" aria-label="Navigate zoomed photo"
    title={"Click or drag to move · Arrow keys to pan · Enter to center"+(linked ? " · Option to move only this photo" : "")}
    aria-description={"Arrow keys to pan. Enter to center."+(linked ? " Hold Option to move only this photo." : "")}
    style={{aspectRatio:box.width/box.height,"--map-ratio":box.width/box.height} as CSSProperties}
    onPointerDown={e=>{
      if(e.button!==0 || !e.isPrimary) return
      e.stopPropagation()
      // Keep arrow-key photo navigation after a mouse gesture. Tab still
      // focuses this control for keyboard-only inspection.
      if (image) e.preventDefault()
      e.currentTarget.setPointerCapture(e.pointerId)
      jump(e)
    }}
    onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId)) jump(e)}}
    onDoubleClick={e=>e.stopPropagation()}
    onKeyDown={e=>{
      const step=e.shiftKey ? .4 : .12
      const delta:Record<string,number[]>={ArrowLeft:[-w,0],ArrowRight:[w,0],ArrowUp:[0,-h],ArrowDown:[0,h]}
      const dir=delta[e.key]
      if(!dir) return
      e.stopPropagation()
      e.preventDefault()
      move({x:bounded(x+w/2+dir[0]*step),y:bounded(y+h/2+dir[1]*step)},e.altKey)
    }}
    onClick={e=>{if(!e.detail) move({x:.5,y:.5},false)}}>
    {image ? <canvas ref={canvas} aria-hidden="true"/> : <img src={src} alt="" draggable={false}/>}
    <span style={{left:x*100+"%",top:y*100+"%",width:w*100+"%",height:h*100+"%"}}/>
  </button>
}
