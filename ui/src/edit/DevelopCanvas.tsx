import type {LivePreview} from "./livePreview.ts"
import {LiveAfter,type LiveSettings} from "./LiveAfter.tsx"
import type {SliderRow} from "../lib/api.ts"
import { ChevronsLeftRight } from "lucide-react"
import { useMemo, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react"
import { FitPhoto, type FitPlacement } from "../components/FitPhoto.tsx"
import type { Inspection } from "../cull/geometry.ts"
import "../styles/inspection.css"

export type ViewMode = "after" | "before" | "split" | "side"

type Props = {
  settings?: LiveSettings
  preview?: LivePreview
  rows?: SliderRow[]
  onRetry?: () => void
  hidden: boolean
  subject?: [number,number,number,number]
  before: string
  after: string
  frame: string
  mode: ViewMode
  scale: Inspection["scale"]
  onScale: (next:Inspection["scale"])=>void
  geometry?: ReactNode
  peek: boolean
}

function Divider({box,value,change}:{box:FitPlacement;value:number;change:(n:number)=>void}) {
  const left = Math.max(0,box.left)
  const top = Math.max(0,box.top)
  const width = Math.min(box.viewW,box.left+box.width)-left
  const height = Math.min(box.viewH,box.top+box.height)-top
  const move = (event:PointerEvent<HTMLDivElement>)=>{
    const rect = event.currentTarget.parentElement!.getBoundingClientRect()
    change(Math.round(100*(event.clientX-rect.left)/rect.width))
  }
  return <div className="wipe-area" data-testid="compare" style={{left,top,width,height}}>
    {width*value/100>85 && <span>After</span>}
    {width*(100-value)/100>85 && <span className="wipe-before">Before</span>}
    <div role="slider" tabIndex={0} aria-label="Before and after divider" aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={value} aria-valuetext={value+"% edited"} data-testid="split-divider"
      className="wipe-line" style={{left:value+"%"}} title="Drag to compare · Double-click to center"
      onKeyDown={e=>{
        const step=e.shiftKey?10:1
        const targets:Record<string,number>={ArrowLeft:value-step,ArrowDown:value-step,ArrowRight:value+step,
          ArrowUp:value+step,Home:0,End:100,Enter:50}
        if(Object.hasOwn(targets,e.key)){e.preventDefault();e.stopPropagation();change(targets[e.key])}
      }}
      onDoubleClick={e=>{e.stopPropagation();change(50)}}
      onPointerDown={e=>{
        e.stopPropagation()
        if(e.button===0 && e.isPrimary) e.currentTarget.setPointerCapture(e.pointerId)
      }}
      onPointerMove={e=>{
        if(e.currentTarget.hasPointerCapture(e.pointerId)) {e.stopPropagation();move(e)}
      }}>
      <ChevronsLeftRight aria-hidden="true"/>
    </div>
  </div>
}

function PreviewMap({box,src,move}:{box:FitPlacement;src:string;move:(center:{x:number;y:number})=>void}) {
  if(box.width<=box.viewW && box.height<=box.viewH) return null
  const x=Math.max(0,-box.left/box.width)
  const y=Math.max(0,-box.top/box.height)
  const w=Math.min(1,box.viewW/box.width)
  const h=Math.min(1,box.viewH/box.height)
  const bounded=(n:number)=>Math.min(1,Math.max(0,n))
  function jump(e:PointerEvent<HTMLButtonElement>) {
    const r=e.currentTarget.getBoundingClientRect()
    move({x:bounded((e.clientX-r.left)/r.width),y:bounded((e.clientY-r.top)/r.height)})
  }
  return <button className="preview-map" data-testid="preview-map" aria-label="Navigate zoomed photo"
    title="Click or drag to move · Arrow keys to pan · Enter to center"
    style={{aspectRatio:box.width/box.height,"--map-ratio":box.width/box.height} as CSSProperties}
    onPointerDown={e=>{
      if(e.button!==0 || !e.isPrimary) return
      e.stopPropagation()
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
      move({x:bounded(x+w/2+dir[0]*step),y:bounded(y+h/2+dir[1]*step)})
    }}
    onClick={e=>{if(!e.detail) move({x:.5,y:.5})}}>
    <img src={src} alt="" draggable={false}/>
    <span style={{left:x*100+"%",top:y*100+"%",width:w*100+"%",height:h*100+"%"}}/>
  </button>
}

// Both panes share a normalized center, never a translation of the toolbar or divider.
export function DevelopCanvas({settings,preview,rows,onRetry,hidden,subject,before,after,frame,mode,scale,onScale,geometry,peek}:Props) {
  const [attempt,retry]=useState(0)
  const [box,setBox]=useState<FitPlacement|null>(null)
  const [editedBox,setEditedBox]=useState<FitPlacement|null>(null)
  const [failure,setFailure]=useState("")
  const drag=useRef<{id:number;x:number;y:number;cx:number;cy:number;w:number;h:number}|null>(null)
  const [split,setSplit] = useState(50)
  const [anchor,setCenter] = useState<{x:number;y:number}>()
  const center=useMemo(()=>anchor ?? (subject
    ? {x:subject[0]+subject[2]/2,y:subject[1]+subject[3]/2}
    : {x:.5,y:.5}),[anchor,subject])
  const zoom=useMemo(()=>geometry ? undefined : {...center,scale},[center,scale,geometry])
  const [lastScale,setLastScale]=useState(scale)
  if(scale!==lastScale) {
    setLastScale(scale)
    if(!scale) setCenter(undefined)
  }
  const side=mode==="side"
  const wipe=mode==="split"
  const cut=box ? Math.max(0,box.left)+Math.min(box.width,box.viewW)*split/100 : 0
  const clamp=(n:number)=>Math.min(1,Math.max(0,n))
  const release=()=>{drag.current=null}
  const failedBefore = failure===before && mode!=="after"
  const failedAfter = failure===after && mode!=="before" && !geometry
  const mapBefore = mode==="before" || failedAfter
  const mapBox = mapBefore ? box : editedBox
  const original=<FitPhoto key={"before"+attempt} src={before} alt="Before" testId="before-image" focus={zoom}
    onPlacement={setBox} onError={()=>setFailure(before)}/>
  const edited=geometry || (preview && settings && rows && preview.frame===frame ? <LiveAfter key={"after"+attempt} src={after} settings={settings} rows={rows} preview={preview} focus={zoom}
    onPlacement={setEditedBox} onError={()=>setFailure(after)}/> :
    <FitPhoto key={"after"+attempt} src={after} alt="After" testId="after-image" focus={zoom}
      onPlacement={setEditedBox} onError={()=>setFailure(after)}/>)
  return <div hidden={hidden} className="inspection" data-testid="view-mode" data-view={mode} data-scale={zoom?.scale ?? 0} data-geometry={!!geometry}
    data-frame-id={frame}
    onDoubleClick={e=>{
      if(!zoom) return
      const image=(e.target as HTMLElement).closest("img")
      if(!image) return
      const rect=image.getBoundingClientRect()
      if(!scale) setCenter({x:clamp((e.clientX-rect.left)/rect.width),y:clamp((e.clientY-rect.top)/rect.height)})
      onScale(scale ? 0 : 1)
    }}
    onPointerDown={e=>{
      if(!zoom?.scale || !e.isPrimary || e.button!==0) return
      const target=e.target as HTMLElement
      const image=target.closest("img")
      const pane=target.closest(".inspection-pane")
      if(!image || !pane) return
      const rect=image.getBoundingClientRect()
      const area=pane.getBoundingClientRect()
      drag.current={id:e.pointerId,x:e.clientX,y:e.clientY,w:rect.width,h:rect.height,
        cx:area.left+area.width/2-rect.left,cy:area.top+area.height/2-rect.top}
      image.setPointerCapture(e.pointerId)
    }}
    onPointerMove={e=>{
      const d=drag.current
      if(!zoom || !d || d.id!==e.pointerId) return
      setCenter({x:clamp((d.cx+d.x-e.clientX)/d.w),y:clamp((d.cy+d.y-e.clientY)/d.h)})
    }}
    onPointerCancel={release} onPointerUp={release} onLostPointerCapture={release}>
    {side ? <div className="inspection-pair" data-testid="side-by-side">
      <figure className="inspection-pane" data-photo-stage="">{original}<figcaption>Before</figcaption></figure>
      <figure className="inspection-pane" data-photo-stage="">{edited}<figcaption>After</figcaption></figure>
    </div> : <div className="inspection-pane" data-photo-stage="">
      {original}
      <div hidden={mode==="before"} className="inspection-layer" data-testid={wipe?"split-after":undefined}
        style={wipe && !failedBefore ? {clipPath:`inset(0 calc(100% - ${cut}px) 0 0)`} : undefined}>{edited}</div>
      {wipe && !failedBefore && !failedAfter && box && <Divider box={box} value={split} change={n=>setSplit(Math.max(0,Math.min(100,n)))}/>}
      {peek && <span className="inspection-peek">Before</span>}
    </div>}
    {!!zoom?.scale && mapBox && <PreviewMap box={mapBox} src={mapBefore?before:after} move={setCenter}/>}
    {(failedBefore || failedAfter) && <button className="retry-preview" onClick={()=>{setFailure("");retry(n=>n+1);onRetry?.()}}>
      Retry {failedBefore?"original":"edited"} preview
    </button>}
  </div>
}
