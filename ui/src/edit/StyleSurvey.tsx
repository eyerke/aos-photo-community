import {useEffect, useMemo, useState} from "react"
import {RotateCcw} from "lucide-react"
import {api, previewUrl, type Frame} from "../lib/api.ts"
import {Modal} from "../components/ui/dialog.tsx"
import {PhotoThumb} from "../components/PhotoThumb.tsx"
import {Button} from "../components/ui/button.tsx"

type Look={id:string;version:string;display_name:string}

// Pick for coverage, not quality scoring. Camera white balance and sensitivity
// are clues to variety, not evidence of a particular light source.
function styleExamples(frames:Frame[],focus:string) {
  const first=frames.find(f=>f.id===focus) ?? frames[0]
  if(!first)return []
  const picks=[first]
  const candidates=frames.filter(f=>f.id!==first.id && !f.duplicate_of && f.pick!==-1 && !f.misfire && !f.blur)
  while(picks.length<6 && candidates.length){
    const variety=(f:Frame)=>{
      const newScene=f.scene_id && picks.every(p=>p.scene_id!==f.scene_id)
      const newCamera=f.camera && picks.every(p=>p.camera!==f.camera)
      const newLight=f.exposure_badge && picks.every(p=>p.exposure_badge!==f.exposure_badge)
      const distance=Math.min(...picks.map(p=>
        Math.min(2,Math.abs((f.as_shot_temp || 5200)-(p.as_shot_temp || 5200))/1200)+
        Math.min(2,Math.abs(Math.log2((f.iso||200)/(p.iso||200)))/2)))
      return (newScene?4:0)+(newLight?2:0)+(newCamera?1:0)+distance
    }
    let best=-1,score=-1
    for (const [i,f] of candidates.entries()){
      if(f.group_id && picks.some(p=>p.group_id===f.group_id))continue
      const rank=variety(f)
      if(rank>score){best=i;score=rank}
    }
    if(best<0)break
    picks.push(candidates.splice(best,1)[0])
  }
  return picks.map(f=>f.id)
}

export function StyleSurvey({shoot,cover,looks,close,initial,select}:{
  shoot:string;cover:string;looks:Look[];close:()=>void;initial?:string;select?:(id:string)=>void
}) {
  const [frames,setFrames]=useState<Frame[]>()
  const [retry,refresh]=useState(0)
  const [error,fail]=useState(false)
  const [slots,setSlots]=useState<string[]>([])
  const [style,choose]=useState(initial ?? looks[0].id)
  const [before,showOriginal]=useState(false)
  const [previous,setPrevious]=useState<string>()
  const [swap,setSwap]=useState<number>()
  const [search,find]=useState("")
  const preset=looks.find(p=>p.id===style) ?? looks[0]
  useEffect(()=>{
    const request=new AbortController()
    api<{frames:Frame[]}>("/shoots/"+encodeURIComponent(shoot)+"/frames?review=true",{signal:request.signal})
      .then(({frames})=>{
        if(request.signal.aborted)return
        const ready=frames.filter(f=>!f.preview_only)
        setFrames(ready)
        setSlots(styleExamples(ready,cover))
      }).catch(()=>{if(!request.signal.aborted)fail(true)})
    return ()=>request.abort()
  },[shoot,cover,retry])
  const options=useMemo(()=>{
    if(swap==null || !frames)return []
    const needle=search.trim().toLocaleLowerCase()
    return frames.filter(f=>!slots.includes(f.id) && f.filename.toLocaleLowerCase().includes(needle)).slice(0,30)
  },[swap,frames,search,slots])
  const byId=useMemo(()=>new Map(frames?.map(f=>[f.id,f])),[frames])
  function pick(id:string){
    setPrevious(preset.id);choose(id);showOriginal(false)
  }
  return <Modal open xl title="Preview across shoot" onOpenChange={open=>{if(!open)close()}}
    footer={select && swap==null && <div className="look-actions">
      <p>Run AI edit in the editor to apply this look.</p>
      <Button onClick={close}>Back</Button>
      <Button variant="primary" disabled={!slots.length || before} onClick={()=>select(preset.id)}>Choose look</Button>
    </div>}
    testId="style-survey" focusTitle onEscapeKeyDown={event=>{if(swap!=null){event.preventDefault();setSwap(undefined)}}}>
    {error ? <div role="alert">Couldn’t load this shoot. <Button onClick={()=>{fail(false);refresh(n=>n+1)}}>Retry</Button></div> :
      !frames ? <p role="status">Finding photos…</p> : !frames.length ? <p>No editable originals in this shoot.</p> : <>
      <div className="sample-controls">
        <select className="studio-input" aria-label="Preview style" value={preset.id} onChange={event=>pick(event.target.value)}>
          {looks.map(l=><option key={l.id} value={l.id}>{l.display_name}</option>)}
        </select>
        {previous && <Button onClick={()=>pick(previous)}><RotateCcw size={14}/>Previous style</Button>}
        <Button aria-pressed={before} onClick={()=>showOriginal(value=>!value)}>{before?"Show style":"Show originals"}</Button>
      </div>
      <p className="sample-hint">Base look before AI adjustments. Previews leave your edits untouched.</p>
      {swap==null ? <div className="style-survey" data-count={slots.length}>
        {slots.map((id,i)=>{
          const f=byId.get(id)!
          return <figure key={id}>
            <PhotoThumb eager alt={f.filename} src={before?previewUrl(id):"/engine/frames/"+encodeURIComponent(id)+"/looks/"+encodeURIComponent(preset.id)+"?v="+encodeURIComponent(preset.version)}/>
            <figcaption>
              <span><strong>{f.filename}</strong>
                <small>{[f.iso && "ISO "+f.iso,f.as_shot_temp && Math.round(f.as_shot_temp)+" K"].filter(Boolean).join(" · ")}</small>
              </span>
              {frames.length>slots.length && <button onClick={()=>{find("");setSwap(i)}} aria-label={"Replace "+f.filename}>Swap</button>}
            </figcaption>
          </figure>
        })}
      </div> : <>
        <div className="sample-controls">
          <input className="studio-input" autoFocus type="search" aria-label="Search replacement photos" placeholder="Find by filename" value={search} onChange={e=>find(e.target.value)}/>
          <Button onClick={()=>setSwap(undefined)}>Cancel</Button>
        </div>
        <div className="style-survey sample-picker">{options.map(f=><button key={f.id} onClick={()=>{
          setSlots(old=>old.map((id,i)=>i===swap?f.id:id));setSwap(undefined)
        }}><PhotoThumb src={previewUrl(f.id)}/><span>{f.filename}</span></button>)}</div>
        {!options.length && <p role="status">No other photos found.</p>}
      </>}
    </>}
  </Modal>
}
