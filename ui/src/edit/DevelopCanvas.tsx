import { type PhotoPosition } from "../lib/photoWorkspace.ts"
import { PreviewMap } from "../components/PreviewMap.tsx"
import type {Warnings} from "./meter.ts"
import type {LivePreview} from "./livePreview.ts"
import {LiveAfter,type LiveSettings} from "./LiveAfter.tsx"
import type {SliderRow} from "../lib/api.ts"
import { ChevronsLeftRight } from "lucide-react"
import { useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react"
import { FitPhoto, type FitPlacement } from "../components/FitPhoto.tsx"
import type { Inspection } from "../cull/geometry.ts"
import "../styles/inspection.css"

export type ViewMode = "after" | "before" | "split" | "side"

type Props = {
  entry?:PhotoPosition
  rememberPosition?:(id:string,position:PhotoPosition)=>void
  warnings?: Warnings
  repaired?: boolean
  settings?: LiveSettings
  preview?: LivePreview
  rows?: SliderRow[]
  onRetry?: () => void
  hidden: boolean
  subject?: [number,number,number,number]
  reference?:{src:string;name:string;target:string}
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

// Both panes share a normalized center, never a translation of the toolbar or divider.
export function DevelopCanvas({entry,rememberPosition,warnings,repaired,settings,preview,rows,onRetry,hidden,subject,reference,before,after,frame,mode,scale,onScale,geometry,peek}:Props) {
  const [attempt,retry]=useState(0)
  const [box,setBox]=useState<FitPlacement|null>(null)
  const [editedBox,setEditedBox]=useState<FitPlacement|null>(null)
  const [failure,setFailure]=useState("")
  const [referenceError,setReferenceError]=useState("")
  const [referenceAttempt,retryReference]=useState(0)
  const [referenceAspect,setReferenceAspect]=useState(1)
  // Width-limited photos occupy width² / aspect. Share the space by area
  // without cropping either image or changing the pan coordinates.
  const share=editedBox && reference
    ? Math.min(.65,Math.max(.35,1/(1+Math.sqrt(editedBox.naturalW/editedBox.naturalH/referenceAspect))))
    : .5
  const drag=useRef<{id:number;x:number;y:number;cx:number;cy:number;w:number;h:number}|null>(null)
  const [split,setSplit] = useState(50)
  const [anchor,setCenter] = useState<{x:number;y:number}|undefined>(()=>entry?.width ? {x:entry.x,y:entry.y} : undefined)
  const center=useMemo(()=>anchor ?? (subject
    ? {x:subject[0]+subject[2]/2,y:subject[1]+subject[3]/2}
    : {x:.5,y:.5}),[anchor,subject])
  const zoom=useMemo(()=>geometry ? undefined : {...center,scale,width:entry?.width || undefined},[center,scale,geometry,entry?.width])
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
  const showRepair = repaired && !failedAfter && !peek && !geometry && !!editedBox
  const mapBefore = mode==="before" || failedAfter
  const mapBox = mapBefore ? box : editedBox
  useLayoutEffect(()=>{
    if (hidden || geometry || !mapBox?.width || !mapBox.height) return
    rememberPosition?.(frame,{
      width:scale ? mapBox.width : 0,
      x:(mapBox.viewW/2-mapBox.left)/mapBox.width,
      y:(mapBox.viewH/2-mapBox.top)/mapBox.height,
    })
  },[frame,mapBox,hidden,geometry,rememberPosition,scale])
  // Preserve pan, zoom and divider state, but let the visible face panes
  // exclusively own the live transform, proof request and histogram feed.
  if(hidden) return null
  const original=<FitPhoto key={"before"+attempt} src={before} alt="Before" testId="before-image" focus={zoom}
    onPlacement={setBox} onError={()=>setFailure(before)}/>
  const edited=geometry || (preview && settings && rows && preview.frame===frame ? <LiveAfter warnings={warnings} key={"after"+attempt} src={after} settings={settings} rows={rows} preview={preview} focus={zoom}
    onPlacement={setEditedBox} onError={()=>setFailure(after)}/> :
    <FitPhoto key={"after"+attempt} src={after} alt="After" testId="after-image" focus={zoom}
      onPlacement={setEditedBox} onError={()=>setFailure(after)}/>)
  return <div className="inspection" data-testid="view-mode" data-view={mode} data-scale={zoom?.scale ?? 0} data-geometry={!!geometry}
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
    {reference ? <div className="inspection-pair match-pair" data-testid="reference-pair"
      style={{"--reference-width":share+"fr","--editing-width":(1-share)+"fr"} as CSSProperties}>
      <figure className="inspection-pane" data-photo-stage="">
        <FitPhoto key={reference.src+":"+referenceAttempt} src={reference.src} alt={reference.name} testId="reference-image"
          focus={zoom} onPlacement={box=>{if(box)setReferenceAspect(box.naturalW/box.naturalH)}} onError={()=>setReferenceError(reference.src)}/>
        <figcaption>Reference · {reference.name}</figcaption>
        {referenceError===reference.src && <button className="retry-reference" onClick={()=>{setReferenceError("");retryReference(n=>n+1)}}>Retry reference</button>}
      </figure>
      <figure className="inspection-pane" data-photo-stage="">{edited}<figcaption>Editing · {reference.target}</figcaption></figure>
    </div> : side ? <div className="inspection-pair" data-testid="side-by-side">
      <figure className="inspection-pane" data-photo-stage="">{original}<figcaption>Before</figcaption></figure>
      <figure className="inspection-pane" data-photo-stage="">{edited}<figcaption>{showRepair ? "After · Eyes repaired" : "After"}</figcaption></figure>
    </div> : <div className="inspection-pane" data-photo-stage="">
      {original}
      <div hidden={mode==="before"} className="inspection-layer" data-testid={wipe?"split-after":undefined}
        style={wipe && !failedBefore ? {clipPath:`inset(0 calc(100% - ${cut}px) 0 0)`} : undefined}>{edited}</div>
      {wipe && !failedBefore && !failedAfter && box && <Divider box={box} value={split} change={n=>setSplit(Math.max(0,Math.min(100,n)))}/>}
      {peek && <span className="inspection-peek">Before</span>}
      {showRepair && mode==="after" && <span className="inspection-peek">Eyes repaired</span>}
    </div>}
    {!!zoom?.scale && mapBox && <PreviewMap box={mapBox} src={mapBefore?before:after} move={setCenter}/>}
    {(failedBefore || failedAfter) && <button className="retry-preview" onClick={()=>{setFailure("");retry(n=>n+1);onRetry?.()}}>
      Retry {failedBefore?"original":"edited"} preview
    </button>}
  </div>
}
