import {Close} from "@radix-ui/react-dialog"
import {Sparkles, CornerDownLeft, Image, Images, Pin, Search, X, Command, Maximize, Minimize, Keyboard, FolderPlus, HardDrive, Layers, Settings2, ShieldCheck, KeyRound, SlidersHorizontal, Info, type LucideIcon} from "lucide-react"
import {useEffect, useId, useRef, useState} from "react"
import {useLocation, useNavigate} from "react-router-dom"
import {api, previewUrl, type Shoot} from "../lib/api.ts"
import {destination} from "../lib/shootFlow.ts"
import {formatInt} from "../lib/format.ts"
import {readPins, readPlace} from "../lib/library.ts"
import {topics} from "../lib/settingsTopics.ts"
import {PhotoThumb} from "./PhotoThumb.tsx"

type Photo = {id:string;shoot_id:string;filename:string;shoot:string}
type Result = {action?:()=>void;icon?:LucideIcon;label:string;note:string;url:string;cover?:string|null;pinned?:boolean;state?:unknown}

const settingIcons = {General:SlidersHorizontal, Privacy:ShieldCheck, Storage:HardDrive, Providers:KeyRound, About:Info}

type Props={
  close:()=>void
  settingsState:unknown
  shortcuts:()=>void
  cinema?:{enabled:boolean;toggle:()=>void}
}

export function QuickOpen({close,settingsState,shortcuts:showKeys,cinema}:Props) {
  const navigate=useNavigate()
  const location=useLocation()
  const [place]=useState(readPlace)
  const [pins]=useState(readPins)
  const [shoots,setShoots]=useState<Shoot[]>()
  const [error,setError]=useState(false)
  const [query,setQuery]=useState("")
  const [response,setResponse]=useState<{text:string;items:Photo[];failed?:boolean}>()
  const [index,setIndex]=useState(0)
  const list=useRef<HTMLDivElement>(null)
  const id=useId()
  const field=useRef<HTMLInputElement>(null)
  const [toolsOnly,filterTools]=useState(false)
  const text=query.trim()
  const words=text.toLowerCase().split(/\s+/)
  const shortcuts:(Result & {terms:string})[]=[
    ...(cinema?[{
      label:cinema.enabled?"Exit cinema":"Cinema mode", note:cinema.enabled?"Bring back the tools":"View just the photo",
      url:"#cinema", icon:cinema.enabled?Minimize:Maximize, terms:"full screen fullscreen lights out hide tools panels",
      action:cinema.toggle,
    }]:[]),
    {label:"Studio assistant",note:"Build a story, match a look or create a workflow",url:"/assistant",icon:Sparkles,terms:"intelligence ai mcp agent automation",state:{from:location.pathname+location.search}},
    {label:"Import photos",note:"Open a folder or memory card",url:"/import",icon:FolderPlus,terms:"add new shoot raw"},
    {label:"Presets & personal style",note:"Browse looks and manage your style",url:"/styles",icon:Layers,terms:"profiles train looks"},
    {label:"Sources",note:"Storage locations and connected drives",url:"/sources",icon:HardDrive,terms:"folder disk originals"},
    {label:"Settings",note:"Appearance, storage and privacy",url:"/settings",icon:Settings2,terms:"preferences",state:settingsState},
    {label:"Keyboard shortcuts",note:"Find a command or key",url:"#keys",icon:Keyboard,terms:"help hotkeys commands",action:showKeys},
    ...topics.map(([section,label,terms])=>({
      label,note:"Settings · "+section,terms:section+" "+terms,icon:settingIcons[section],url:"/settings?section="+section,state:settingsState
    })),
  ]
  const routes=shortcuts.filter(item=>words.every(word=>(item.label+" "+item.terms).toLowerCase().includes(word)))
  function search(input:string, tools=toolsOnly){
    const prefix=input.trimStart().startsWith(">")
    const value=prefix ? input.trimStart().slice(1).trimStart() : input
    filterTools(prefix || tools)
    setQuery(value)
    setIndex(0)
    // Whitespace changes must not discard the result of an unchanged request.
    if (value.trim()!==query.trim()) setResponse(undefined)
    list.current?.scrollTo(0,0)
  }
  useEffect(()=>{
    const request=new AbortController()
    api<{shoots:Shoot[]}>("/shoots",{signal:request.signal,cache:"no-store"})
      .then(data=>{if(!request.signal.aborted)setShoots(data.shoots)})
      .catch(()=>{if(!request.signal.aborted)setError(true)})
    return ()=>request.abort()
  },[])
  useEffect(()=>{
    if(!text || toolsOnly)return
    const request=new AbortController()
    const timer=window.setTimeout(()=>{
      api<{items:Photo[]}>("/library/photos",{method:"POST",signal:request.signal,
        body:JSON.stringify({text,offset:0,stars:0,flag:"all",label:""})})
        .then(({items})=>{if(!request.signal.aborted)setResponse({text,items})})
        .catch(()=>{if(!request.signal.aborted)setResponse({text,items:[],failed:true})})
    },120)
    return ()=>{clearTimeout(timer);request.abort()}
  },[text,toolsOnly])
  const recent=place && shoots?.find(s=>s.id===place.shootId && s.frame_count>=place.position)
  const choices:Result[]=[]
  if(!toolsOnly && !text && recent && place) choices.push({
    label:recent.name,note:`Continue in ${place.mode==="edit"?"Edit":"Loupe"} · Photo ${formatInt(place.position)}`,
    url:`/shoots/${recent.id}/${place.mode}/${encodeURIComponent(place.frameId)}`,cover:place.frameId,
    state:place.review ? {review:place.review} : undefined,
  })
  const albums=(toolsOnly ? [] : shoots??[]).filter(s=>s.name.toLowerCase().includes(text.toLowerCase()))
    .sort((a,b)=>Number(pins.has(b.id))-Number(pins.has(a.id)))
  for(const s of albums.slice(0,text?4:8)){
    choices.push({label:s.name, note:`Shoot · ${formatInt(s.frame_count)} ${s.frame_count===1?"photo":"photos"}`,
      cover:s.cover_id,pinned:pins.has(s.id),url:destination(s)})
  }
  if(toolsOnly || text.length>=2) choices.push(...routes)
  const results=!toolsOnly && text && text===response?.text ? response : undefined
  for(const row of results?.items.slice(0,12)??[]){
    choices.push({label:row.filename,note:row.shoot,cover:row.id,url:`/shoots/${row.shoot_id}/loupe/${row.id}`})
  }
  if(!toolsOnly && text.length>=3 && !routes.some(r=>r.url==="/assistant")){
    const parts=location.pathname.split("/")
    choices.push({label:"Ask Studio",note:text,url:"/assistant",icon:Sparkles,state:{ask:text,from:location.pathname+location.search,
      shoot:parts[1]==="shoots"?parts[2]:undefined,frame:parts[4]}})
  }
  const active=Math.min(index,choices.length-1)
  const pending=(!error&&!shoots) || (!!text&&!results)
  const status=toolsOnly ? choices.length ? "" : "No tools found. Try appearance, storage or import." : error||results?.failed ? "Some results are unavailable. Try reopening search."
    : pending ? "Searching…" : choices.length ? "" : text ? "No matches. Try a filename, date or camera." : "Import photos to start your library."
  function open(row:Pick<Result,"url"|"state"|"action">){
    close()
    if(row.action) return row.action()
    navigate(row.url,{state:row.state, replace:location.pathname==="/settings" && row.url.startsWith("/settings")})
  }
  function select(next:number){
    setIndex(next)
    list.current?.children[next]?.scrollIntoView({block:"nearest"})
  }
  return <div className="quick-open">
    <div className="quick-query">{toolsOnly?<Command aria-hidden size={20}/>:<Search aria-hidden size={20}/>}
      <input ref={field} role="combobox" aria-label="Search shoots and photos" aria-controls={id} aria-expanded="true"
        aria-autocomplete="list" aria-activedescendant={active>=0?id+"-"+active:undefined}
        placeholder={toolsOnly?"Find a tool or setting":"Search shoots, photos and tools"} autoComplete="off" spellCheck={false} maxLength={160}
        value={query} onChange={event=>search(event.target.value)}
        onKeyDown={event=>{
          if(event.nativeEvent.isComposing)return
          if(event.key==="Backspace" && toolsOnly && !query){event.preventDefault();search("",false);return}
          if(!choices.length)return
          if(event.key==="Enter"){event.preventDefault();open(choices[active])}
          if(event.key==="ArrowDown"||event.key==="ArrowUp"){
            event.preventDefault()
            select((active+(event.key==="ArrowDown"?1:-1)+choices.length)%choices.length)
          }
        }}/>
      <Close aria-label="Close search"><X size={16}/></Close>
    </div>
    <div role="listbox" ref={list} id={id} aria-label={toolsOnly?"Tools and settings":"Library results"}>
      {choices.map((r,i)=><div key={r.url+"-"+r.label} data-tool={!!r.icon} id={id+"-"+i} role="option" aria-selected={active===i}
        onClick={()=>open(r)}>
        {r.icon ? <i className="quick-glyph"><r.icon size={18} aria-hidden/></i> : r.cover ? <PhotoThumb eager src={previewUrl(r.cover)}/> : <Images size={20}/>}
        <span><strong>{r.label}</strong><small>{r.note}</small></span>
        {r.pinned && <Pin aria-label="Pinned" size={15}/>}
        {active===i && <CornerDownLeft size={16} aria-hidden="true"/>}
      </div>)}
    </div>
    <div role="status">{status}</div>
    <footer><button className="tool-launcher" aria-pressed={toolsOnly} onClick={()=>{
      search(query,!toolsOnly)
      field.current?.focus()
    }}><Command size={14}/>Tools</button>
      <button onClick={()=>open({url:"/shoots?view=photos"})}><Image size={15}/>Browse all photos</button>
      <span>↑ ↓ Choose &nbsp; ↵ Open</span>
    </footer>
  </div>
}
