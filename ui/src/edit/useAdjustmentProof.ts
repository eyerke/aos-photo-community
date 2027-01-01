import {bracket,correction,type Anchor} from "./gpuPreview.ts"
import {useEffect,useState} from "react"
import type {SliderRow} from "../lib/api.ts"
import type {LiveSettings} from "./LiveAfter.tsx"

// Wait for a deliberate pause. The immediate display transfer continues
// without network traffic during a drag. Only one uncommitted change is
// meaningful against a particular saved image.
function adjustment(rows:SliderRow[],draft:Map<string,number>,settings:LiveSettings) {
  const changes:[string,number][]=[]
  for(const [name,value] of draft) {
    const row=rows.find(r=>r.name===name)
    if(row && !row.locked && row.value!==value) changes.push([name,value])
  }
  if(settings.intensity!==undefined) changes.push(["intensity",settings.intensity])
  for(const key of ["subject","background","skin","face_light"] as const) {
    const value=settings.local[key]??0
    if(value!==(settings.saved?.[key]??0)) changes.push([key,value])
  }
  if(changes.length>1) return null
  if(!changes.length) return
  const [control,value]=changes[0]
  if(Number.isFinite(value)) return new URLSearchParams({control,value:String(value)}).toString()
}

export function useAdjustmentProof(frame:string|undefined,source:string,replacing:boolean,rows:SliderRow[],draft:Map<string,number>,settings:LiveSettings) {
  const [sample,setSample]=useState<{source:string;frame:string;anchor:Anchor}>()
  const query=adjustment(rows,draft,settings)
  const [proof,setProof]=useState<{source:string;query:string;url:string}>()
  const requestQuery=settings.refine && !settings.saving && !replacing ? query : undefined
  // Keep an already decoded result through the write and the following image
  // decode, but only if the saved recipe confirms this exact change.
  const matches=proof && settings.refine && proof.source===source &&
    (proof.query===query || (replacing && query===undefined && committed(proof.query,rows,settings)))
  if(proof && !matches) setProof(undefined)
  useEffect(()=>()=>{if(proof) URL.revokeObjectURL(proof.url)},[proof])
  useEffect(()=>{
    if(!requestQuery || !frame) return
    const request=new AbortController()
    const {signal}=request
    let url:string|undefined
    const timer=window.setTimeout(async()=>{
      try {
        const response=await fetch(`/engine/frames/${encodeURIComponent(frame)}/adjustment-proof?${requestQuery}&display=editor`,{signal,cache:"no-store"})
        if(response.status!==200 || !response.headers.get("content-type")?.startsWith("image/jpeg")) return
        const bytes=await response.blob()
        if(signal.aborted) return
        const image=new Image()
        url=URL.createObjectURL(bytes)
        image.src=url
        await image.decode()
        if(!signal.aborted) {
          const params=new URLSearchParams(requestQuery ?? "")
          const control=params.get("control")!
          setSample({source,frame,anchor:{control,value:Number(params.get("value")),image}})
          setProof({source,query:requestQuery,url})
          url=undefined // ownership passes to the displayed result
        }
      } catch {
        // An unavailable cache or a cancelled request leaves the live estimate.
      }
    },160)
    return ()=>{
      clearTimeout(timer)
      request.abort()
      if(url) URL.revokeObjectURL(url)
    }
  },[frame,source,requestQuery])
  const params=new URLSearchParams(requestQuery ?? "")
  const control=params.get("control")
  const base=rows.find(r=>r.name===control)
  const anchor=sample && sample.source===source && sample.frame===frame ? sample.anchor : undefined
  const weight=base ? bracket(base.name,base.value,Number(params.get("value")),anchor) : 0
  const response=base && !weight && !settings.jpeg && !settings.saved
    ? correction(settings.camera,base.name,base.value,Number(params.get("value"))) : undefined
  return {url:matches ? proof.url : undefined,anchor,weight,control,response}
}

function committed(query:string,rows:SliderRow[],settings:LiveSettings) {
  const params=new URLSearchParams(query)
  const key=params.get("control"), value=Number(params.get("value"))
  if(key==="intensity") return settings.savedIntensity===value
  if(key==="face_light" || key==="subject" || key==="background" || key==="skin")
    return (settings.saved?.[key]??0)===value
  return rows.find(row=>row.name===key)?.value===value
}
