import {useEffect, useRef, useState} from "react"
import {Link} from "react-router-dom"
import {ArrowUpRight, ChevronLeft, ChevronRight, Columns2, Layers, X} from "lucide-react"
import {previewUrl} from "../lib/api.ts"
import {PhotoThumb} from "./PhotoThumb.tsx"
import {Modal} from "./ui/dialog.tsx"

type Item={
  id:string
  shoot_id:string
  filename:string
  shoot?:string
  camera?:string|null
  lens?:string|null
  captured_at?:string|null
}

// Compare only within the current result page. The pinned photo is local to
// this dialog and is never included in an edit or a culling selection.
export function LibraryPreview({items,initial,close,remember}:{
  items:Item[]
  initial:string
  close:()=>void
  remember?:(photo:string)=>void
}){
  const [current,show]=useState(initial)
  const [pin,setPin]=useState<string>()
  const strip=useRef<HTMLDivElement>(null)
  const index=items.findIndex(f=>f.id===current)
  const photo=items[index]
  const reference=items.find(f=>f.id===pin)
  useEffect(()=>{
    strip.current?.querySelector('[aria-pressed=true]')?.scrollIntoView({inline:"nearest",block:"nearest"})
  },[current,reference])
  if(!photo)return null
  function neighbor(delta:number){
    const next=index+delta
    return items[next]?.id===pin ? items[next+delta] : items[next]
  }
  function compare(){
    if(reference)return setPin(undefined)
    const next=neighbor(1) ?? neighbor(-1)
    if(next){setPin(current);show(next.id)}
  }
  function step(delta:number){
    const next=neighbor(delta)
    if(next)show(next.id)
  }
  function frame(f:Item){
    return <figure key={f.id}>
      <PhotoThumb src={previewUrl(f.id)} alt={f.filename} eager/>
      {reference && <figcaption>{f.id===pin?"Reference · ":""}{f.filename}</figcaption>}
    </figure>
  }
  const info=[photo.shoot,photo.camera,photo.lens,photo.captured_at?.slice(0,10)].filter(Boolean).join(" · ")
  return <Modal open title="Photo preview" testId="library-preview" xl onOpenChange={open=>{if(!open)close()}}
    onKeyDown={e=>{
      if(e.nativeEvent.isComposing || e.metaKey || e.altKey || e.ctrlKey)return
      if(e.key==="ArrowLeft" || e.key==="ArrowRight"){
        e.preventDefault()
        step(e.key==="ArrowRight"?1:-1)
      }
    }}>
    <div className="library-preview">
      <header>
        <button className="preview-close" aria-label="Close preview" onClick={close}><X size={17}/></button>
        <div aria-live="polite"><strong>{photo.filename}</strong><small title={info}>{info}</small></div>
        {items.length>1 && <button className="preview-compare" aria-label="Compare photos" aria-pressed={!!reference}
          title={reference?"Return to one photo":"Keep this photo beside the next one"} onClick={event=>{event.currentTarget.focus({preventScroll:true});compare()}}>
          <Columns2 size={16}/><span>Compare</span>
        </button>}
        <Link className="preview-looks-link" aria-label="Preview presets" title="Preview presets on this photo"
          to="/styles" state={{cover:current}} onClick={()=>remember?.(current)}><Layers size={16}/><span>Presets</span></Link>
        <Link to={`/shoots/${encodeURIComponent(photo.shoot_id)}/loupe/${encodeURIComponent(photo.id)}`}
          state={remember?{fromFinder:true}:undefined} onClick={()=>remember?.(current)}>Open <ArrowUpRight size={15}/></Link>
      </header>
      <section aria-label="Original previews" data-pair={!!reference}>
        {reference && frame(reference)}{frame(photo)}
      </section>
      <footer>
        <button aria-label="Previous preview" disabled={!neighbor(-1)} onClick={()=>step(-1)}><ChevronLeft size={18}/></button>
        <div ref={strip} className="preview-strip">
          {items.map((f,i)=><button key={f.id} aria-pressed={i===index} aria-label={f.filename} disabled={f.id===pin}
            title={f.filename} onClick={()=>show(f.id)}><PhotoThumb src={previewUrl(f.id)}/></button>)}
        </div>
        <button aria-label="Next preview" disabled={!neighbor(1)} onClick={()=>step(1)}><ChevronRight size={18}/></button>
        <span>{index+1} / {items.length}</span>
      </footer>
    </div>
  </Modal>
}
