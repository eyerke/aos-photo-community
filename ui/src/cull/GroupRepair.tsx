import { useEffect, useState } from "react"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { Detail, type FaceBox } from "../edit/FaceCompare.tsx"
import { api, previewUrl, type Frame } from "../lib/api.ts"

type Person = { key:string; box:FaceBox; choices:{id:string; filename:string; box:FaceBox}[] }

export function GroupRepair({frame,shootId,enabled,busy,close,apply}:{
  frame:Frame; shootId:string; enabled:boolean; busy:boolean; close:()=>void
  apply:(choices:Record<string,string>)=>void
}) {
  const [people,setPeople] = useState<Person[]>()
  const [picked,setPicked] = useState<Record<string,string>>({})
  const [error,setError] = useState("")
  const [loaded,setLoaded] = useState<Set<string>>(new Set())
  useEffect(()=>{
    const controller=new AbortController()
    void api<{people:Person[]}>(`/shoots/${shootId}/frames/${frame.id}/blinkfix`,{signal:controller.signal})
      .then(result=>setPeople(result.people))
      .catch(()=>{if(!controller.signal.aborted) setError("Couldn’t load the group. Close and try again.")})
    return ()=>controller.abort()
  },[frame.id,shootId])
  const available=!!people?.length && people.every(p=>p.choices.length)
  const sources=people?.map(p=>p.choices.find(c=>c.id===picked[p.key]) ?? p.choices[0]) ?? []
  const ready=available && loaded.has(frame.id) && sources.every(c=>loaded.has(c.id))
  function opened(id:string) {
    setLoaded(current=>new Set(current).add(id))
  }
  return <Modal open onOpenChange={open=>{if(!open) close()}} title="Repair closed eyes" wide focusTitle
    footer={<div className="flex items-center justify-end gap-3">
      <Button onClick={close}>Cancel</Button>
      <Button variant="primary" disabled={busy || !ready} onClick={()=>{
        if(people && ready) apply(Object.fromEntries(people.map((p,i)=>[p.key,sources[i].id])))
      }}>{enabled?"Repair eyes":"Enable Fix Blink and repair"}</Button>
    </div>}>
    {error ? <p role="alert">{error}</p> : !people ? <p role="status">Checking this burst…</p> :
      !available ? <p role="status">No compatible open eyes for everyone in this burst. Try another group photo.</p> :
      <>
        <p>Check that each pair shows the same person. Keep the original pose, expression and background.</p>
        {people.map((person,i)=>{
          const source=sources[i]
          return <section key={person.key} className="group-repair" aria-label={`Person ${i+1}`}>
            <div className="face-pair">
              <Detail label="Keep" box={person.box} src={previewUrl(frame.id)} loaded={()=>opened(frame.id)}/>
              <Detail key={source.id} label="Use eyes" box={source.box} src={previewUrl(source.id)} loaded={()=>opened(source.id)}/>
            </div>
            <div className="grid grid-cols-2 gap-3 py-2">
              <span className="truncate">{frame.filename}</span>
              {person.choices.length===1 ? <span className="truncate">{source.filename}</span> :
                <select aria-label={`Source for person ${i+1}`} className="min-w-0 text-[var(--ink)]"
                  value={source.id} onChange={e=>setPicked({...picked,[person.key]:e.target.value})}>
                  {person.choices.map(c=><option key={c.id} value={c.id}>{c.filename}</option>)}
                </select>}
            </div>
          </section>
        })}
        <p>Creates a separate repair on this Mac. You can undo it in Cull.</p>
      </>}
  </Modal>
}
