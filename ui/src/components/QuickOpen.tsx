import {Close} from "@radix-ui/react-dialog"
import {CornerDownLeft, Image, Images, Pin, Search, X} from "lucide-react"
import {useEffect, useId, useRef, useState} from "react"
import {useNavigate} from "react-router-dom"
import {api, previewUrl, type Shoot} from "../lib/api.ts"
import {formatInt} from "../lib/format.ts"
import {readPins, readPlace} from "../lib/library.ts"
import {PhotoThumb} from "./PhotoThumb.tsx"

type Photo = {id:string;shoot_id:string;filename:string;shoot:string}
type Result = {label:string;note:string;url:string;cover?:string|null;pinned?:boolean;state?:unknown}

export function QuickOpen({close}:{close:()=>void}) {
  const navigate=useNavigate()
  const [place]=useState(readPlace)
  const [pins]=useState(readPins)
  const [shoots,setShoots]=useState<Shoot[]>()
  const [error,setError]=useState(false)
  const [query,setQuery]=useState("")
  const [response,setResponse]=useState<{text:string;items:Photo[];failed?:boolean}>()
  const [index,setIndex]=useState(0)
  const list=useRef<HTMLDivElement>(null)
  const id=useId()
  const text=query.trim()
  useEffect(()=>{
    const request=new AbortController()
    api<{shoots:Shoot[]}>("/shoots",{signal:request.signal,cache:"no-store"})
      .then(data=>{if(!request.signal.aborted)setShoots(data.shoots)})
      .catch(()=>{if(!request.signal.aborted)setError(true)})
    return ()=>request.abort()
  },[])
  useEffect(()=>{
    if(!text)return
    const request=new AbortController()
    const timer=window.setTimeout(()=>{
      api<{items:Photo[]}>("/library/photos",{method:"POST",signal:request.signal,
        body:JSON.stringify({text,offset:0,stars:0,flag:"all",label:""})})
        .then(({items})=>{if(!request.signal.aborted)setResponse({text,items})})
        .catch(()=>{if(!request.signal.aborted)setResponse({text,items:[],failed:true})})
    },120)
    return ()=>{clearTimeout(timer);request.abort()}
  },[text])
  const recent=place && shoots?.find(s=>s.id===place.shootId && s.frame_count>=place.position)
  const choices:Result[]=[]
  if(!text && recent && place) choices.push({
    label:recent.name,note:`Continue in ${place.mode==="edit"?"Edit":"Loupe"} · Photo ${formatInt(place.position)}`,
    url:`/shoots/${recent.id}/${place.mode}/${encodeURIComponent(place.frameId)}`,cover:place.frameId,
    state:place.review ? {review:place.review} : undefined,
  })
  const albums=(shoots??[]).filter(s=>s.name.toLowerCase().includes(text.toLowerCase()))
    .sort((a,b)=>Number(pins.has(b.id))-Number(pins.has(a.id)))
  for(const s of albums.slice(0,text?4:8)){
    choices.push({label:s.name, note:`Shoot · ${formatInt(s.frame_count)} ${s.frame_count===1?"photo":"photos"}`,
      cover:s.cover_id,pinned:pins.has(s.id),url:`/shoots/${s.id}/cull`})
  }
  const results=text && text===response?.text ? response : undefined
  for(const row of results?.items.slice(0,12)??[]){
    choices.push({label:row.filename,note:row.shoot,cover:row.id,url:`/shoots/${row.shoot_id}/loupe/${row.id}`})
  }
  const active=Math.min(index,choices.length-1)
  const pending=(!error&&!shoots) || (!!text&&!results)
  const status=error||results?.failed ? "Some results are unavailable. Try reopening search."
    : pending ? "Searching…" : choices.length ? "" : text ? "No matches. Try a filename, date or camera." : "Import photos to start your library."
  function open(row:Pick<Result,"url"|"state">){
    close()
    navigate(row.url,{state:row.state})
  }
  function select(next:number){
    setIndex(next)
    list.current?.children[next]?.scrollIntoView({block:"nearest"})
  }
  return <div className="quick-open">
    <div className="quick-query"><Search size={20}/>
      <input role="combobox" aria-label="Search shoots and photos" aria-controls={id} aria-expanded="true"
        aria-autocomplete="list" aria-activedescendant={active>=0?id+"-"+active:undefined}
        placeholder="Search shoots and photos" autoComplete="off" spellCheck={false} maxLength={160}
        value={query} onChange={event=>{setQuery(event.target.value);setIndex(0);setResponse(undefined);list.current?.scrollTo(0,0)}}
        onKeyDown={event=>{
          if(event.nativeEvent.isComposing||!choices.length)return
          if(event.key==="Enter"){event.preventDefault();open(choices[active])}
          if(event.key==="ArrowDown"||event.key==="ArrowUp"){
            event.preventDefault()
            select((active+(event.key==="ArrowDown"?1:-1)+choices.length)%choices.length)
          }
        }}/>
      <Close aria-label="Close search"><X size={16}/></Close>
    </div>
    <div role="listbox" ref={list} id={id} aria-label="Library results">
      {choices.map((r,i)=><div key={r.url} id={id+"-"+i} role="option" aria-selected={active===i}
        onClick={()=>open(r)}>
        {r.cover ? <PhotoThumb eager src={previewUrl(r.cover)}/> : <Images size={20}/>}
        <span><strong>{r.label}</strong><small>{r.note}</small></span>
        {r.pinned && <Pin aria-label="Pinned" size={15}/>}
        {active===i && <CornerDownLeft size={16} aria-hidden="true"/>}
      </div>)}
    </div>
    <div role="status">{status}</div>
    <footer><button onClick={()=>open({url:"/shoots?view=photos"})}><Image size={15}/>Browse all photos</button>
      <span>↑ ↓ Choose &nbsp; ↵ Open</span>
    </footer>
  </div>
}
