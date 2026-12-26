import { useEffect, useRef, useState } from "react"
import { Check, FolderOpen, LoaderCircle, Plus, ScanText } from "lucide-react"
import { api } from "../lib/api.ts"
import { Button } from "./ui/button.tsx"
import "../styles/apple-tools.css"

type Features = {finder:boolean; vision:boolean}
type Findings = {labels:string[]; text:string[]}
let available:Promise<Features> | undefined

function useFeature(feature:keyof Features){
  const [enabled,setEnabled]=useState(false)
  useEffect(()=>{
    let live=true
    available ??= api<Features>("/native/features").catch(error=>{available=undefined;throw error})
    void available.then(flags=>{if(live)setEnabled(flags[feature])}).catch(()=>{})
    return ()=>{live=false}
  },[feature])
  return enabled
}

export function RevealOriginal({id}:{id:string}){
  const enabled=useFeature("finder")
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState("")
  async function reveal(){
    if(busy)return
    setError("")
    setBusy(true)
    try{
      await api("/frames/"+encodeURIComponent(id)+"/reveal",{method:"POST"})
    }catch(e){setError(e instanceof Error?e.message:"Couldn’t open Finder.")}
    finally{setBusy(false)}
  }
  if(!enabled)return null
  return <div className="original-finder">
    <Button size="sm" disabled={busy} onClick={()=>void reveal()}><FolderOpen size={15}/>Reveal in Finder</Button>
    {error && <p role="alert">{error}</p>}
  </div>
}

type Props = {id:string; propose:(word:string)=>void; selected:(word:string)=>boolean}
export function VisionKeywords({id,propose,selected}:Props){
  const enabled=useFeature("vision")
  const [found,setFound]=useState<Findings>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState("")
  const request=useRef<AbortController|null>(null)
  useEffect(()=>()=>request.current?.abort(),[])
  async function scan(){
    if(busy)return
    const controller=new AbortController()
    request.current=controller
    setBusy(true)
    setError("")
    try{
      const result=await api<Findings>("/frames/"+encodeURIComponent(id)+"/apple-vision",{
        method:"POST",signal:controller.signal,
      })
      if(!controller.signal.aborted)setFound(result)
    }catch(e){
      if(!controller.signal.aborted)setError(e instanceof Error?e.message:"Couldn’t read the preview.")
    }finally{if(!controller.signal.aborted)setBusy(false)}
  }
  if(!enabled)return null
  function group(title:string,items:string[]){
    if(!items.length)return null
    return <div className="tag-suggestions" role="group" aria-label={title}>
      <p>{title}</p>
      {items.map(word=><button type="button" key={word} disabled={selected(word)}
        onClick={()=>propose(word)}>{selected(word)?<Check/>:<Plus/>}{word}</button>)}
    </div>
  }
  return <section className="vision-tools" aria-label="Apple Vision">
    <div className="vision-heading">
      {busy?<LoaderCircle className="motion-safe:animate-spin"/>:<ScanText/>}
      <strong>Apple Vision</strong>
      {found?<button type="button" onClick={()=>setFound(undefined)}>Dismiss</button>:
        <button type="button" disabled={busy} onClick={()=>void scan()}>{busy?"Reading…":error?"Retry":"Suggest keywords"}</button>}
    </div>
    {error?<p role="alert">{error}</p>:!found?
      <p role="status">Find subjects and read text in this preview on your Mac.</p>:
      found.labels.length+found.text.length===0?<p role="status">No clear subjects or text found.</p>:<>
        <p role="status">Choose suggestions to add, then review before applying.</p>
        {group("Subjects",found.labels)}
        {group("Text in photo",found.text)}
      </>}
  </section>
}
