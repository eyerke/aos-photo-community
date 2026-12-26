import {useEffect, useRef, useState} from "react"
import {Link, useNavigate} from "react-router-dom"
import {Bookmark, BookmarkCheck, ChevronLeft, ChevronRight, Flag, Search, X} from "lucide-react"
import {api, previewUrl} from "../lib/api.ts"
import {formatInt} from "../lib/format.ts"
import {readPreference} from "../lib/library.ts"
import {PhotoThumb} from "./PhotoThumb.tsx"
import {Button} from "./ui/button.tsx"
import "../styles/finder.css"

type Filters = {text:string; stars:number; flag:string; label:string}
type Photo = {
  id:string; shoot_id:string; filename:string; shoot:string; camera:string|null; lens:string|null
  personal_keywords?:string[]; rating:number|null; pick:number|null; label:string|null; captured_at:string|null
}
type Results = {total:number;offset:number;items:Photo[]}
const blank:Filters = {text:"",stars:0,flag:"all",label:""}
const flags = {all:"All flags",picked:"Picked",rejected:"Rejected",unflagged:"Unflagged"}
const labels = ["Red","Yellow","Green","Blue","Purple"]
const storageKey = "aos-photo-searches-v1"
const pageSize = 48
// Unsaved terms and the last visited photo stay in this session only.
let last = {filters:blank,offset:0,photo:""}

function savedSearches():Filters[] {
  try {
    const rows = JSON.parse(readPreference(storageKey) || "[]")
    if(Array.isArray(rows)) return rows.filter(row=>row && typeof row.text==="string" && row.text.length<=160 &&
      Number.isInteger(row.stars) && row.stars>=0 && row.stars<=5 && Object.keys(flags).includes(row.flag) &&
      (row.label==="" || labels.includes(row.label)))
  } catch { /* Ignore unreadable preferences. */ }
  return []
}
function describe(f:Filters) {
  return [f.text.trim(), f.flag!=="all" && flags[f.flag as keyof typeof flags],
    f.stars>0 && (f.stars===5?"5 ★":f.stars+" ★+"),f.label].filter(Boolean).join(" · ")
}
function same(a:Filters,b:Filters){
  return a.text.trim()===b.text.trim() && a.stars===b.stars && a.label===b.label && a.flag===b.flag
}
const pathFor = (photo:Photo)=>"/shoots/"+encodeURIComponent(photo.shoot_id)+"/loupe/"+encodeURIComponent(photo.id)

export function PhotoFinder(){
  const navigate=useNavigate()
  const search=useRef<HTMLInputElement>(null)
  const top=useRef<HTMLDivElement>(null)
  const [state,setState]=useState(last)
  const [saved,setSaved]=useState(savedSearches)
  const [problem,setProblem]=useState(false)
  const previousInput=useRef(-Infinity)
  const typing=useRef(false)
  const [pending,setPending]=useState(true)
  const [matches,setResult]=useState<Results>()
  const result=pending ? undefined : matches
  const [failed,setFailed]=useState(false)
  const [retry,setRetry]=useState(0)
  const {filters,offset}=state
  const stored=saved.some(f=>same(f,filters))
  const active=!same(filters,blank)
  function change(patch:Partial<Filters>,page=0) {
    const now=performance.now()
    typing.current=!!patch.text && now-previousInput.current<180
    previousInput.current=patch.text ? now : -Infinity
    setPending(true)
    setFailed(false)
    setProblem(false)
    last={filters:{...filters,...patch},offset:page,photo:""}
    setState(last)
  }
  function turn(page:number){
    change({},page)
    top.current?.scrollIntoView({block:"start"})
    search.current?.focus({preventScroll:true})
  }
  function save(){
    const next=stored?saved.filter(f=>!same(f,filters)):[{...filters,text:filters.text.trim()},...saved]
    try {
      localStorage.setItem(storageKey,JSON.stringify(next))
      setSaved(next)
      setProblem(false)
    } catch {setProblem(true)}
  }
  useEffect(()=>{
    const controller=new AbortController()
    // A complete filename is commonly pasted from Finder or a client list.
    const filename=/\.[a-z0-9]{3,5}$/i.test(filters.text.trim())
    const timer=window.setTimeout(()=>{
      api<Results>("/library/photos",{method:"POST",signal:controller.signal,body:JSON.stringify({...filters,offset})})
        .then(rows=>{if(!controller.signal.aborted){setResult(rows);setPending(false)}})
        .catch(()=>{if(!controller.signal.aborted){setResult(undefined);setFailed(true)}})
    },filename ? 0 : typing.current ? 150 : filters.text.length >= 3 ? 65 : filters.text ? 150 : 0)
    return ()=>{controller.abort();window.clearTimeout(timer)}
  },[filters,offset,retry])
  useEffect(()=>{
    if(!result || !state.photo)return
    const link=top.current?.querySelector<HTMLAnchorElement>('[aria-current="true"]')
    link?.focus({preventScroll:true})
    link?.scrollIntoView({block:"nearest"})
  },[result,state.photo])
  useEffect(()=>{
    if(!last.photo)search.current?.focus({preventScroll:true})
    function find(e:KeyboardEvent){
      if(e.key!=="/" || e.metaKey || e.ctrlKey || e.altKey || e.target instanceof HTMLInputElement ||
          document.querySelector('[role="dialog"]'))return
      e.preventDefault()
      search.current?.focus()
    }
    window.addEventListener("keydown",find)
    return ()=>window.removeEventListener("keydown",find)
  },[])
  const pager=result && result.total>pageSize && <div className="finder-pages">
    <Button size="sm" aria-label="Previous photos" disabled={!result.offset} onClick={()=>turn(Math.max(0,result.offset-pageSize))}><ChevronLeft size={16}/></Button>
    <span>{formatInt(result.offset+1)}–{formatInt(result.offset+result.items.length)}</span>
    <Button size="sm" aria-label="Next photos" disabled={result.offset+result.items.length>=result.total} onClick={()=>turn(result.offset+pageSize)}><ChevronRight size={16}/></Button>
  </div>
  return <div className="finder" ref={top} data-testid="photo-finder">
    <div className="finder-bar">
      <div className="finder-input">
        <Search size={16}/>
        <input type="search" ref={search} maxLength={160} aria-label="Search photos" value={filters.text}
          placeholder="Filename, shoot, camera, lens, date or keyword"
          onChange={e=>change({text:e.target.value})}
          onKeyDown={e=>{
            if(e.nativeEvent.isComposing)return
            if(e.key==="Escape"){e.preventDefault();change(blank)}
            if(e.key==="Enter" && result?.total===1){
              last={...state,photo:result.items[0].id}
              navigate(pathFor(result.items[0]),{state:{fromFinder:true}})
            }
          }}/>
        {filters.text && <button aria-label="Clear photo search" onClick={()=>{change({text:""});search.current?.focus()}}><X size={15}/></button>}
      </div>
      <select aria-label="Flag" value={filters.flag} onChange={e=>change({flag:e.target.value})}>
        {Object.entries(flags).map(([key,title])=><option key={key} value={key}>{title}</option>)}
      </select>
      <select aria-label="Minimum stars" value={filters.stars} onChange={e=>change({stars:Number(e.target.value)})}>
        <option value={0}>All ratings</option>
        {[5,4,3,2,1].map(n=><option key={n} value={n}>{n} ★{n<5?" & up":""}</option>)}
      </select>
      <select aria-label="Color label" value={filters.label} onChange={e=>change({label:e.target.value})}>
        <option value="">All colors</option>
        {labels.map(l=><option key={l}>{l}</option>)}
      </select>
    </div>
    {!!saved.length && <div className="finder-saved" role="group" aria-label="Saved searches">
      {saved.map((f,i)=><button key={i} aria-pressed={same(f,filters)} title={describe(f)} onClick={()=>change(f)}>
        <Bookmark size={12}/><span>{describe(f)}</span>
      </button>)}
    </div>}
    {problem && <p role="alert">Couldn’t update saved searches on this device.</p>}
    <div className="finder-info">
      <span role="status">{failed?"Search unavailable":result?formatInt(result.total)+(result.total===1?" photo":" photos"):"Searching…"}</span>
      {active && <>
        <Button variant="ghost" size="sm" onClick={()=>change(blank)}>Reset</Button>
        <Button size="sm" onClick={save} title={stored?"Remove this saved search":"Save filters on this device"} aria-pressed={stored}>
          {stored?<BookmarkCheck size={14}/>:<Bookmark size={14}/>}{stored?"Unsave":"Save search"}
        </Button>
      </>}
      {pager}
    </div>
    {failed && <Button onClick={()=>{setFailed(false);setRetry(n=>n+1)}}>Retry search</Button>}
    {result?.total===0 && <div className="studio-empty library-no-results"><Search size={22}/><strong>No matching photos</strong>
      <p>Try a filename, camera, shoot, lens, keyword or date like 2026-05.</p></div>}
    <div className="finder-grid" inert={pending} aria-busy={pending&&!failed}>
      {matches?.items.map((photo,i)=><Link key={photo.id} to={pathFor(photo)} state={{fromFinder:true}} aria-current={state.photo===photo.id || undefined}
        onClick={()=>{last={filters,offset:matches.offset,photo:photo.id}}}
        title={[photo.shoot,photo.filename,photo.camera,photo.lens,photo.captured_at,...(photo.personal_keywords||[])].filter(Boolean).join(" · ")}>
        <PhotoThumb src={previewUrl(photo.id)} eager={i<8}/>
        <div className="finder-caption">
          <strong>{photo.filename}</strong>
          <span>{photo.shoot}</span>
          {!!photo.personal_keywords?.length && <span className="finder-keywords">{photo.personal_keywords.join(" · ")}</span>}
          <div>
            {!!photo.pick && <Flag size={12} fill="currentColor" aria-label={photo.pick===1?"Picked":"Rejected"} className={photo.pick===1?"picked":"rejected"}/>}
            {!!photo.rating && <span aria-label={photo.rating+" stars"}>{"★".repeat(Math.max(0,Math.min(5,photo.rating)))}</span>}
            {photo.label && <span>{photo.label}</span>}
            <time>{photo.captured_at?.slice(0,10)}</time>
          </div>
        </div>
      </Link>)}
    </div>
  </div>
}
