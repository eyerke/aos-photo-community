import {useAdjustmentProof} from "./useAdjustmentProof.ts"
import a7iii from "../../../engine/aos_engine/basecurves/basecurve_ILCE-7M3.json"
import a7rii from "../../../engine/aos_engine/basecurves/basecurve_ILCE-7RM2.json"
import {exposureTable} from "./exposure.ts"
import {ClippingFilter} from "./Clipping.tsx"
import type {Warnings} from "./meter.ts"
import {useLayoutEffect,useEffect, useId, useState, useSyncExternalStore} from "react"
import {FitPhoto, type FitPlacement} from "../components/FitPhoto.tsx"
import type {PhotoFocus} from "../cull/geometry.ts"
import type {CSSProperties} from "react"
import type {LocalAdjust, SliderRow} from "../lib/api.ts"

import type {LivePreview} from "./livePreview.ts"

// Approximate deltas on the current display render. The engine still applies
// the original linear-light math and masks once on commit.
function adjustment(base:SliderRow[], rows:SliderRow[], draft:Map<string,number>,settings:LiveSettings) {
  const target = new Map(rows.map(s=>[s.name,draft.get(s.name)??s.value]))
  const d:Record<string,number>={}
  for(const s of base) {
    const to=target.get(s.name)??s.value
    if(to!==s.value) d[s.name]=s.name==="Temperature" ? Math.log(Math.max(1,to)/Math.max(1,s.value)) : to-s.value
  }
  const ev=d.Exposure2012||0
  const sat=target.get("Saturation")===-100 && d.Saturation ? 0 :
    Math.max(0,1+(d.Saturation||0)*.0085+(d.Vibrance||0)*.0055)
  const curve=settings.jpeg ? null : /^(ilce-7rm2|a7r ?ii)$/i.test(settings.camera?.trim()??"") ? a7rii : a7iii
  const sony=/^(ilce-7rm2|ilce-7m3|a7r ?ii|a7 ?iii)$/i.test(settings.camera?.trim()??"")
  const response=ev ? exposureTable(ev,new Map(base.map(row=>[row.name,row.value])),curve,sony) : null
  const temp=Math.max(-1,Math.min(1,d.Temperature||0))
  const tint=(d.Tint||0)/150
  const detail=(d.Texture||0)*.005
  const clarity=(d.Clarity2012||0)*.0045
  const tone=!!(response||temp||tint||d.Contrast2012||d.Blacks2012||d.Whites2012||d.Highlights2012||d.Shadows2012)
  function table(gain:number) {
    const segments=response ? response.length-1 : 64
    return Array.from({length:segments+1},(_,i)=>{
      const x=response?.[i]??i/segments, mid=x-.45
      const y=x+mid*(1-Math.min(1,(mid/.58)**2))*(d.Contrast2012||0)*.0095
        +Math.max(0,1-2*x)**1.45*(d.Blacks2012||0)*.0036
        +Math.max(0,x-.72)*(d.Whites2012||0)*.014
        +x*Math.max(0,1-(x/.6)**2)*(d.Shadows2012||0)*.005
        +x*Math.max(0,(x-.45)/.55)*(d.Highlights2012||0)*.0036
      return Math.min(1,Math.max(0,y*gain))
    })
  }
  return {sat,detail,clarity,tone,
    tables:tone?[table(1+temp*.26+tint*.045),table(1-tint*.075),table(1-temp*.4+tint*.045)]:[]}
}

export type LiveSettings={
  refine:boolean; saving:boolean; savedIntensity:number; jpeg:boolean; camera?:string|null
  intensity?:number; temp?:number|null; local:LocalAdjust; saved?:LocalAdjust|null
  faces:[number,number,number,number][]
}

// Use the same ellipse centers and radii as the engine for the interactive
// overlay. The final render refines edges and skin selection on the source.
function localProof(settings:LiveSettings, saved?:LocalAdjust|null) {
  const {local,faces}=settings
  for(const key of ["face_light","subject","background","skin"] as const){
    const amount=(local[key]??0)-(saved?.[key]??0)
    if(!amount) continue
    const face=key==="face_light"||key==="skin"
    const invert=key==="background"
    const stops=invert?"transparent 36%, #000 100%":"#000 36%, transparent 100%"
    const masks=faces.map(([x,y,w,h])=>
      `radial-gradient(ellipse ${w*(face?69:85)}% ${h*(face?74:215)}% at ${(x+w*.5)*100}% ${(y+h*.55)*100}%, ${stops})`)
    const maskImage=masks.length ? masks.join(",") : `radial-gradient(ellipse 28% 38% at center, ${stops})`
    const filter=key==="skin" ? `sepia(${Math.max(0,amount*.17)}) saturate(${1+amount*.12}) blur(${Math.max(0,amount*.6)}px)` :
      invert ? `brightness(${1-.17*amount}) saturate(${1-.28*amount})` : `brightness(${1+.22*amount})`
    return {style:{filter,maskImage,maskComposite:invert?"intersect":"add"} as CSSProperties, key, amount, faces}
  }
}

function styleRows(rows:SliderRow[],settings:LiveSettings) {
  const amount=settings.intensity
  if(amount===undefined) return rows
  return rows.map(row=>{
    if(row.locked||row.override!=null||row.source.startsWith("manual")||["xmp","raw","sync","match-look"].includes(row.source)) return row
    const kelvin=settings.temp||5500
    const value=row.name==="Temperature" ?
      1/Math.max(1/50000,(1-amount)/kelvin+amount/Math.max(2000,row.predicted)) : row.predicted*amount
    return {...row,value}
  })
}

type Props={
  warnings?:Warnings
  settings:LiveSettings
  src:string; rows:SliderRow[]; preview:LivePreview; focus?:PhotoFocus
  onPlacement?:(box:FitPlacement|null)=>void; onError?:()=>void
}

export function LiveAfter({warnings,src,rows,preview,settings,focus,onPlacement,onError}:Props) {
  const id="develop-"+useId().replace(/[^a-z0-9]/gi,"")
  const draft=useSyncExternalStore(preview.subscribe,preview.snapshot)
  const [shown,setShown]=useState({src,rows,saved:settings.saved})
  // Keep the filtered preview visible while the replacement is decoding.
  // Ignore older requests when a second adjustment finishes first.
  useEffect(()=>{
    if(shown.src===src) return
    let active=true
    const image=new Image()
    image.src=src
    const finish=()=>{if(active) setShown({src,rows,saved:settings.saved})}
    image.decode().then(finish,finish)
    return ()=>{active=false}
  },[src,rows,shown.src,settings.saved])
  const base=shown.src===src||!shown.rows.length?rows:shown.rows
  const transfer=adjustment(base,styleRows(rows,settings),draft,settings)
  const {sat,detail,clarity,tone,tables}=transfer
  const local=localProof(settings,shown.src===src?settings.saved:shown.saved)
  const {url:proof,anchor,weight,control,response}=useAdjustmentProof(preview.frame,shown.src,shown.src!==src,rows,draft,settings)
  const clipped=warnings && (warnings.shadows || warnings.highlights)
  // Report the decoded base, including the interval after committing an edit
  // when its replacement is still loading. Never apply deltas twice.
  useLayoutEffect(()=>{
    const active=sat!==1 || tone || detail || clarity || local
    if(proof) preview.display(proof,null)
    else preview.display(shown.src,active ? {...transfer,local} : null)
  })
  useLayoutEffect(()=>()=>preview.display("",null),[preview])
  const filters=[]
  if(tone||detail||clarity) filters.push(`url(#${id})`)
  if(sat!==1) filters.push(`saturate(${sat})`)
  const sharpen=(amount:number,radius:number)=>amount!==0 && <>
    <feGaussianBlur stdDeviation={radius} edgeMode="duplicate" result="soft"/>
    <feComposite in="input" in2="soft" operator="arithmetic" k2={1+amount} k3={-amount} result="input"/>
  </>
  return <>
    {!!(tone||detail||clarity) && <svg width="0" height="0" style={{position:"absolute"}} aria-hidden="true">
      <defs><filter id={id} x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
        <feComponentTransfer result="input">
          {tone && <><feFuncR type="table" tableValues={tables[0].join(" ")}/><feFuncG type="table" tableValues={tables[1].join(" ")}/><feFuncB type="table" tableValues={tables[2].join(" ")}/></>}
        </feComponentTransfer>
        {sharpen(detail,1.1)}
        {sharpen(clarity,4)}
      </filter></defs>
    </svg>}
    {clipped && <ClippingFilter id={id+"-clip"} {...warnings}/>}
    <FitPhoto style={clipped ? {filter:"url(#"+id+"-clip)"} : undefined} src={shown.src} alt="After" testId="after-image" focus={focus}
      gpu={{draft:!proof && tone && !local && !clarity && !detail && sat===1 && control &&
        ["Temperature","Tint","Exposure2012","Highlights2012","Shadows2012"].includes(control)
        ? {tables,anchor,weight,correction:response} : undefined}}
      proofSrc={proof} overlay={local?.style} imgFilter={filters.join(" ")} onPlacement={onPlacement} onError={onError}/>
  </>
}
