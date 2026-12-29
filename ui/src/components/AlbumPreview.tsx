import {previewKey} from "../lib/library.ts"
import {LibraryPreview} from "./LibraryPreview.tsx"
import {useEffect, useLayoutEffect, useRef, useState} from "react"
import {Link} from "react-router-dom"
import {Expand, ArrowRight, ChevronLeft, ChevronRight} from "lucide-react"
import {api, previewUrl} from "../lib/api.ts"
import {PhotoThumb} from "./PhotoThumb.tsx"

// Set narrow portraits side by side. For wider covers, stack the supporting
// photographs in a second column. Never trim a frame to fill the mosaic.
export function AlbumCover({ids,eager}:{ids:string[];eager:boolean}) {
  const [ratios,setRatios]=useState<Record<string,number>>({})
  const widths=ids.map(id=>ratios[id] ?? 1.5)
  const [lead,...others]=widths
  const row=ids.length===2 || widths.every(width=>width<.94)
  const height=others.reduce((sum,r)=>sum+1/r,0)
  const right=1/height
  const aspect=Math.min(3.5,Math.max(1.15,row ? widths.reduce((sum,r)=>sum+r,0) : lead+right))
  const artwork=useRef<HTMLSpanElement>(null)
  // Distribute space by the natural width of each album on single-row shelves.
  useLayoutEffect(()=>{
    const card=artwork.current?.closest("article")
    card?.style.setProperty("--cover-weight",String(aspect))
    return ()=>{card?.style.removeProperty("--cover-weight")}
  },[aspect])
  return <span ref={artwork} className="album-cover" data-row={row} style={row ? {
    gridTemplateColumns:widths.map(r=>`minmax(0,${r}fr)`).join(" "),
    gridTemplateRows:"minmax(0,1fr)",
    aspectRatio:String(aspect),
  } : {
    gridTemplateColumns:`minmax(0,${lead}fr) minmax(0,${right}fr)`,
    gridTemplateRows:others.map(r=>`minmax(0,${2/(r*height)}fr)`).join(" "),
    aspectRatio:String(aspect),
  }}>
    {ids.map(id=><PhotoThumb key={id} eager={eager} src={previewUrl(id)} onNatural={({w,h})=>{
      if (w>0 && h>0)setRatios(old=>({...old,[id]:w/h}))
    }}/>)}
  </span>
}

type Preview = {id:string;filename:string;shoot_id:string;pick:number|null}

export function AlbumStrip({shoot, covers}:{shoot:string;covers:string[]}) {
  const [preview,setPreview]=useState<string>()
  const [items,setItems] = useState<Preview[]>([])
  useEffect(()=>{
    const request = new AbortController()
    // Use the bounded, metadata-only finder. Never fetch an entire shoot to
    // populate the landing page, even when a card contains thousands of files.
    api<{items:Preview[]}>("/library/photos", {method:"POST",body:"{}",signal:request.signal})
      .then(result=>{
        if(!request.signal.aborted) setItems(result.items.filter(f=>f.shoot_id===shoot && f.pick!==-1))
      }).catch(()=>{ /* The main library is usable even without this preview. */ })
    return ()=>request.abort()
  },[shoot])
  const photos=items.filter(f=>!covers.includes(f.id)).slice(0,12)
  const rail=useRef<HTMLDivElement>(null)
  const [edges,setEdges]=useState({start:true,end:true})
  useLayoutEffect(()=>{
    const node=rail.current
    if(!node)return
    const refresh=()=>{
      const start=node.scrollLeft<2
      const end=node.scrollWidth-node.clientWidth-node.scrollLeft<2
      setEdges(old=>old.start===start && old.end===end ? old : {start,end})
    }
    const observer=new ResizeObserver(refresh)
    observer.observe(node)
    for(const card of node.children)observer.observe(card)
    node.addEventListener("scroll",refresh,{passive:true})
    refresh()
    return ()=>{observer.disconnect();node.removeEventListener("scroll",refresh)}
  },[items,photos.length])
  function scroll(direction:number){
    const node=rail.current
    if(!node)return
    node.scrollBy({left:direction*node.clientWidth*.82,behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"})
  }
  if(!photos.length)return null
  return <><section className="album-strip" aria-label="More from this shoot">
    <div><h2>More from this shoot</h2>
      <button className="open-preview" onClick={event=>{event.currentTarget.focus();setPreview(photos[0].id)}}><Expand size={15}/>Preview</button>
      <Link to={`/shoots/${shoot}/cull`}>View all <ArrowRight size={15}/></Link>
      {!(edges.start && edges.end) && <div className="strip-controls">
        <button aria-label="Previous previews" disabled={edges.start} onClick={()=>scroll(-1)}><ChevronLeft size={16}/></button>
        <button aria-label="Next previews" disabled={edges.end} onClick={()=>scroll(1)}><ChevronRight size={16}/></button>
      </div>}
    </div>
    <div ref={rail}>{photos.map(f=><Link key={f.id} title={f.filename} aria-keyshortcuts="Space" onKeyDown={e=>previewKey(e,()=>setPreview(f.id))} aria-label={`Inspect ${f.filename}`} to={`/shoots/${shoot}/loupe/${f.id}`}>
      <PhotoThumb src={previewUrl(f.id)}/>
    </Link>)}</div>
  </section>
    {preview && <LibraryPreview items={photos} initial={preview} close={()=>setPreview(undefined)}/>}
  </>
}
