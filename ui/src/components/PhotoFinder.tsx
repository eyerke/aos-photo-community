import { createPortal } from "react-dom"
import {useEffect, useRef, useState, type CSSProperties} from "react"
import {Link, useNavigate} from "react-router-dom"
import {LibraryPreview} from "./LibraryPreview.tsx"
import {Expand,GalleryHorizontal, Bookmark, BookmarkCheck, ChevronLeft, ChevronRight, Flag, Search, X} from "lucide-react"
import {api, previewUrl} from "../lib/api.ts"
import {formatInt} from "../lib/format.ts"
import {readPreference,storePreference,previewKey} from "../lib/library.ts"
import {PhotoThumb} from "./PhotoThumb.tsx"
import {Button} from "./ui/button.tsx"
import "../styles/finder.css"

import { blank, last, rememberSearch, type Filters, type PhotoSet } from "../lib/photoSearch.ts"

type Photo = {
  id:string; shoot_id:string; filename:string; shoot:string; camera:string|null; lens:string|null
  personal_keywords?:string[]; rating:number|null; pick:number|null; label:string|null; captured_at:string|null
}
type Results = {total:number;offset:number;items:Photo[]}
const flags = {all:"All flags",picked:"Flagged",rejected:"Rejected",unflagged:"Unflagged"}
const labels = ["Red","Yellow","Green","Blue","Purple"]
const storageKey = "aos-photo-searches-v1"
const pageSize = 48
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

export function PhotoFinder({onSet,searchSlot}:{onSet:(set:PhotoSet)=>void;searchSlot:HTMLDivElement|null}){
  const navigate=useNavigate()
  const search=useRef<HTMLInputElement>(null)
  const top=useRef<HTMLDivElement>(null)
  const [preview,setPreview]=useState<string>()
  const [pictures,setPictures]=useState(()=>readPreference("studio-photo-only")==="true")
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
  useEffect(()=>{
    onSet(same(filters,{...blank,stars:5})?"five":same(filters,{...blank,flag:"picked"})?"picked":"all")
  },[filters,onSet])
  const stored=saved.some(f=>same(f,filters))
  const active=!same(filters,blank)
  function change(patch:Partial<Filters>,page=0) {
    const now=performance.now()
    typing.current=!!patch.text && now-previousInput.current<180
    previousInput.current=patch.text ? now : -Infinity
    setPreview(undefined)
    setPending(true)
    setFailed(false)
    setProblem(false)
    rememberSearch({filters:{...filters,...patch},offset:page,photo:""})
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
  const searchBox = <div className="finder-input">
    <Search size={16}/>
    <input type="search" ref={search} data-library-query="" maxLength={160} aria-label="Search photos" value={filters.text}
      placeholder={searchSlot ? "Search photos" : "Filename, shoot, camera, lens, date or keyword"}
      title="Filename, shoot, camera, lens, date or keyword"
      onChange={e=>change({text:e.target.value})}
      onKeyDown={e=>{
        if(e.nativeEvent.isComposing)return
        if(e.key==="Escape"){e.preventDefault();change(blank)}
        if(e.key==="Enter" && result?.total===1){
          rememberSearch({...state,photo:result.items[0].id})
          navigate(pathFor(result.items[0]),{state:{fromFinder:true}})
        }
      }}/>
    {filters.text && <button aria-label="Clear photo search" onClick={()=>{change({text:""});search.current?.focus()}}><X size={15}/></button>}
  </div>
  return <div className="finder" ref={top} data-testid="photo-finder">
    <div className="finder-bar">
      {searchSlot ? createPortal(searchBox,searchSlot) : searchBox}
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
      {!!result?.items.length && <button className="open-preview" onClick={event=>{
        event.currentTarget.focus()
        setPreview(result.items.find(f=>f.id===state.photo)?.id ?? result.items[0].id)
      }}><Expand size={15}/>Preview</button>}
      <button className="photos-only" aria-pressed={pictures} aria-label="Photos only"
        title={pictures?"Show photo details":"Hide photo details"}
        onClick={()=>{setPictures(!pictures);storePreference("studio-photo-only",String(!pictures))}}>
        <GalleryHorizontal size={16}/><span>Photos only</span>
      </button>
    </div>
    {failed && <Button onClick={()=>{setFailed(false);setRetry(n=>n+1)}}>Retry search</Button>}
    {result?.total===0 && <div className="studio-empty library-no-results"><Search size={22}/><strong>No matching photos</strong>
      <p>Try a filename, camera, shoot, lens, keyword or date like 2026-05.</p></div>}
    <div className="finder-grid" data-pictures={pictures} inert={pending} aria-busy={pending&&!failed}>
      {matches?.items.map((photo,i)=><PhotoResult key={photo.id} photo={photo} preview={()=>setPreview(photo.id)} eager={i<8} current={state.photo===photo.id}
        remember={()=>{rememberSearch({filters,offset:matches.offset,photo:photo.id})}}/>)}
    </div>
    {preview && result && <LibraryPreview items={result.items} initial={preview} close={()=>setPreview(undefined)}
      remember={photo=>rememberSearch({filters,offset:result.offset,photo})}/>}
  </div>
}

function PhotoResult({photo,eager,current,remember,preview}:{photo:Photo;preview:()=>void;eager:boolean;current:boolean;remember:()=>void}) {
  const [aspect,setAspect]=useState(1)
  return <div className="result-tile" style={{"--ratio":aspect} as CSSProperties}>
    <Link to={pathFor(photo)} state={{fromFinder:true}} aria-current={current || undefined}
        aria-keyshortcuts="Space" onKeyDown={e=>previewKey(e,preview)} onClick={remember}
        title={[photo.shoot,photo.filename,photo.camera,photo.lens,photo.captured_at,...(photo.personal_keywords||[])].filter(Boolean).join(" · ")}>
        <PhotoThumb src={previewUrl(photo.id)} eager={eager} onNatural={({w,h})=>{if(w>0 && h>0)setAspect(Math.max(.48,Math.min(2.2,w/h)))}}/>
        <div className="finder-caption">
          <strong>{photo.filename}</strong>
          <span>{photo.shoot}</span>
          {!!photo.personal_keywords?.length && <span className="finder-keywords">{photo.personal_keywords.join(" · ")}</span>}
          <div>
            {!!photo.pick && <Flag size={12} fill="currentColor" aria-label={photo.pick===1?"Flagged":"Rejected"} className={photo.pick===1?"picked":"rejected"}/>}
            {!!photo.rating && <span aria-label={photo.rating+" stars"}>{"★".repeat(Math.max(0,Math.min(5,photo.rating)))}</span>}
            {photo.label && <span>{photo.label}</span>}
            <time>{photo.captured_at?.slice(0,10)}</time>
          </div>
        </div>
      </Link>
      <button className="photo-expand" title="Preview (Space)" aria-label={"Preview "+photo.filename}
        onClick={e=>{e.currentTarget.focus();preview()}}><Expand size={15}/></button>
    </div>
}
