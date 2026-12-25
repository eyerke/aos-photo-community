import { useEffect, useMemo, useState } from "react"
import { ScanFace, Check, ChevronLeft, ChevronRight, Star, Undo2, X } from "lucide-react"
import { Button } from "../components/ui/button.tsx"
import { typingTarget } from "../shortcuts.tsx"
import { SurveyPhoto } from "./SurveyPhoto.tsx"
import { fit, faceBoxes, type SurveyFocus } from "./geometry.ts"
import { api, type Frame } from "../lib/api.ts"
import "../styles/survey.css"

type Survey = {
  frames: {id:string; blink:boolean; sharpness:number; sharp:boolean; eyes:string|null}[]
  best_id: string
  undo_token?: string
}

// Always include the active photo. Never expand a filtered queue to the full shoot.
export function BurstSurvey({shootId, frames, activeId, selectedIds, layout, onLayout, onFrames, onFocus}: {
  shootId:string
  frames:Frame[]
  activeId:string
  selectedIds:string[]
  layout:"2up"|"4up"
  onLayout:(layout:"2up"|"4up")=>void
  onFrames:(updates:Frame[])=>void
  onFocus:(id:string)=>void
}) {
  const [payload,setPayload] = useState<{key:string;data:Survey}>()
  const [choice,setChoice] = useState<{key:string;id:string}>()
  const [busy,setBusy] = useState(false)
  const [message,setMessage] = useState<{key:string;text:string}>()
  const [problem,setProblem] = useState("")
  const [version,reload] = useState(0)
  const size = layout==="4up"?4:2
  const pool = useMemo(()=>{
    const selected = new Set(selectedIds)
    const chosen = frames.filter(f=>selected.has(f.id))
    if(chosen.length>=2 && selected.has(activeId)) return chosen
    const group = frames.find(f=>f.id===activeId)?.group_id
    const mates = group ? frames.filter(f=>f.group_id===group) : []
    return mates.length>1 ? mates : frames
  },[frames,activeId,selectedIds])
  const start = Math.max(0,Math.floor(pool.findIndex(f=>f.id===activeId)/size)*size)
  const tiles = pool.slice(start,start+size)
  const key = tiles.map(f=>f.id).join(",")
  const note=message?.key===key ? message.text : ""
  function setNote(text:string) { setMessage({key,text}) }
  const [focus,setFocus] = useState<SurveyFocus>(fit)
  // The list's blink_faces only describes blink repairs. Normal detections
  // live on frame detail. Fetch at most the two or four visible frames.
  const [detections,setDetections] = useState<Record<string,number[][]>>({})
  useEffect(()=>{
    const request = new AbortController()
    for(const id of key.split(",").filter(Boolean)) {
      void api<{faces?:{bbox?:number[]}[]}>("/frames/"+id,{signal:request.signal}).then(detail=>{
        if(request.signal.aborted) return
        const boxes=faceBoxes(detail.faces)
        if(boxes.length) setDetections(current=>({...current,[id]:boxes}))
      }).catch(()=>{ /* Optional detail. Keep blink boxes and manual inspection available. */ })
    }
    return ()=>request.abort()
  },[key,version])
  const faces=tiles.map(frame=>detections[frame.id] ?? faceBoxes(frame.blink_faces))
  const hasFaces=faces.some(boxes=>boxes.length>0)
  useEffect(()=>{
    function inspect(e:KeyboardEvent) {
      if(e.defaultPrevented || e.altKey || e.isComposing || typingTarget(e.target) || document.querySelector('[role="dialog"]')) return
      const key=e.key.toLowerCase()
      const mod=e.ctrlKey || e.metaKey
      if(mod ? !["=","+","-","_"].includes(key) : key!=="z" && key!=="f" && !(key==="escape" && (focus.scale || focus.faces))) return
      e.preventDefault()
      if(e.repeat) return
      if(mod) {
        const delta=key==="+" || key==="=" ? 1 : -1
        const scale=Math.min(2,Math.max(0,focus.scale+delta)) as SurveyFocus["scale"]
        setFocus(scale ? {scale,x:focus.x,y:focus.y} : fit)
      } else if(key==="f") {
        if(hasFaces) setFocus(focus.faces ? fit : {...fit,faces:true})
      } else setFocus(key==="z" && !focus.scale ? {...fit,scale:1} : fit)
    }
    document.addEventListener("keydown",inspect)
    return ()=>document.removeEventListener("keydown",inspect)
  },[focus,hasFaces])
  const [previews,setPreviews] = useState<Record<string,boolean>>({})
  const [previewKey,setPreviewKey] = useState(key)
  if(key!==previewKey) {
    setPreviewKey(key)
    setDetections({})
    setFocus(fit)
    setPreviews({})
    setPayload(undefined)
    setChoice(undefined)
    setNote("")
    setProblem("")
  }
  const [attempt,retry] = useState(0)
  const ready = tiles.every(f=>previews[f.id])
  const missing = tiles.some(f=>previews[f.id]===false)
  const base = "/shoots/"+shootId+"/burst-survey"
  const data = payload?.key===key ? payload.data : undefined
  const winner = choice?.key===key ? choice.id : data?.best_id

  useEffect(()=>{
    const controller = new AbortController()
    const query = new URLSearchParams()
    for (const id of key.split(",")) query.append("frame_ids",id)
    void api<Survey>(base+"?"+query,{signal:controller.signal,cache:"no-store"}).then(value=>{
      if(controller.signal.aborted) return
      if(value.frames.map(f=>f.id).join(",")!==key || !value.frames.some(f=>f.id===value.best_id))
        throw new Error("Selection changed. Reload survey.")
      setProblem("")
      setMessage(undefined)
      setPayload({key,data:value})
    }).catch(err=>{if(!controller.signal.aborted) setProblem(err.message)})
    return ()=>controller.abort()
  },[base,key,version])

  async function save(action:"pick-best"|"undo"|"flag", id?:string, flag?:object) {
    if(busy || !data || (action==="pick-best" && !ready)) return
    setBusy(true)
    setProblem("")
    setNote("")
    try {
      if(action==="flag" && id) {
        onFocus(id)
        const updated = await api<Frame>("/frames/"+id+"/flag",{method:"POST",body:JSON.stringify(flag)})
        onFrames([updated])
      } else {
        const body = action==="undo" ? {token:data.undo_token} : {frame_ids:tiles.map(f=>f.id),best_id:winner}
        const result = await api<{frames:Frame[];undo_token?:string}>(base+"/"+action,{method:"POST",body:JSON.stringify(body)})
        onFrames(result.frames)
        setPayload(prev=>prev?.key===key ? {...prev,data:{...prev.data,undo_token:result.undo_token}} : prev)
        setNote(action==="undo"?"Restored previous flags and ratings.":"Kept "+tiles.find(f=>f.id===winner)?.filename+" · "+(tiles.length-1)+" rejected")
      }
    } catch(err) {setProblem(err instanceof Error ? err.message : "Unable to save.")}
    finally {setBusy(false)}
  }
  return <section className="burst-review" data-testid="burst-survey" aria-busy={busy}>
    <div className="burst-tools">
      <div className="burst-layout">{(["2up","4up"] as const).map((value,i)=>
        <button key={value} data-testid={"survey-"+value} aria-pressed={layout===value} disabled={busy}
          onClick={()=>onLayout(value)}>{i?4:2} up</button>)}</div>
      <div className="burst-layout survey-zoom" role="group" aria-label="Linked zoom">
        {([0,1,2] as const).map(scale=><button key={scale} aria-pressed={!focus.faces && focus.scale===scale}
          title={scale ? "Zoom all previews to "+scale*100+"% · Drag to pan" : "Fit all photos (Esc)"}
          onClick={()=>setFocus(scale ? {scale,x:focus.x,y:focus.y} : fit)}>{scale ? scale*100+"%" : "Fit"}</button>)}
        {hasFaces && <button aria-label="Inspect faces" title="Inspect faces in each photo (F)" aria-pressed={!!focus.faces}
          onClick={()=>setFocus(focus.faces ? fit : {...fit,faces:true})}><ScanFace/></button>}
      </div>
      {pool.length>size && <div className="burst-pages">
        <button aria-label="Previous set" disabled={!start || busy} onClick={()=>onFocus(pool[start-size].id)}><ChevronLeft/></button>
        <span>{start+1}–{start+tiles.length} of {pool.length}</span>
        <button aria-label="Next set" disabled={start+size>=pool.length || busy} onClick={()=>onFocus(pool[start+size].id)}><ChevronRight/></button>
      </div>}
      <div className="burst-buttons">
        <Button size="sm" disabled={busy||!data?.undo_token} aria-label="Undo survey pick" data-testid="pick-best-undo" title="Undo the last survey pick in this shoot" onClick={()=>void save("undo")}><Undo2 size={14}/>Undo</Button>
        <Button size="sm" variant="primary" data-testid="pick-best-reject" disabled={busy||!data||!ready||tiles.length<2}
          title="Pick the marked photo with at least four stars and reject the others shown"
          onClick={()=>void save("pick-best")}>{tiles.length<2?"One photo":"Keep 1 · Reject "+(tiles.length-1)}</Button>
      </div>
    </div>
    {missing && <p role="alert">A preview failed. <button onClick={()=>{setPreviews({});retry(n=>n+1)}}>Retry previews</button></p>}
    {problem ? <p role="alert">{problem} <button onClick={()=>{setProblem("");reload(n=>n+1)}}>Refresh</button></p> :
      note && <p role="status" data-testid="burst-survey-note">{note}</p>}
    <div key={key} className="burst-grid" data-count={tiles.length} data-testid="burst-survey-grid">
      {tiles.map((frame,i)=>{
        const row = data?.frames[i]
        const keep = frame.id===winner
        const eye = row?.blink?"Blink":row?.eyes==="open"?"Eyes open":row?.eyes==="partial"?"Partial blink":row?.eyes==="no_faces"?"No face":"Eyes uncertain"
        return <article key={frame.id} data-active={frame.id===activeId} data-testid="burst-survey-tile">
          <SurveyPhoto faces={faces[i]} key={attempt} frame={frame} active={frame.id===activeId} busy={busy}
            focus={focus} setFocus={setFocus} onFocus={()=>onFocus(frame.id)}
            onReady={loaded=>setPreviews(prev=>({...prev,[frame.id]:loaded}))}/>
          <div className="burst-caption">
            <button className="burst-winner" data-testid="survey-winner" aria-pressed={keep} disabled={!row||busy}
              aria-label={"Keep "+frame.filename} onClick={()=>{setChoice({key,id:frame.id});onFocus(frame.id);setNote("")}}>
              {keep && <Check size={14}/>} {keep?"Keeper":"Choose"}
            </button>
            <span title={frame.filename}>{frame.filename}</span>
            {data?.best_id===frame.id && <small>Suggested</small>}
          </div>
          <div className="burst-evidence">{row ? <>
            <span>Sharpness {row.sharpness.toFixed(1)}</span><span data-testid="survey-blink" data-warning={row.blink}>{focus.faces && faces[i].length>1 ? "Group · " : ""}{eye}</span>
          </>:"Checking photo…"}</div>
          <div className="burst-ratings">
            <div>{[1,2,3,4,5].map(star=><button key={star} disabled={busy||!row} data-testid={"survey-star-"+star}
              aria-label={"Rate "+frame.filename+" "+star+" stars"} data-lit={(frame.rating??0)>=star}
              onClick={()=>void save("flag",frame.id,{rating:frame.rating===star?0:star})}><Star/></button>)}</div>
            <div>{[1,-1].map(pick=><button key={pick} disabled={busy||!row} data-testid={pick===1?"survey-pick":"survey-reject"}
              aria-label={(pick===1?"Pick ":"Reject ")+frame.filename} aria-pressed={frame.pick===pick}
              onClick={()=>void save("flag",frame.id,{pick:frame.pick===pick?0:pick})}>{pick===1?<Check/>:<X/>}</button>)}</div>
          </div>
        </article>
      })}
    </div>
  </section>
}
