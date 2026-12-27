import { Check, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react"
import { useEffect, useRef, useState, type KeyboardEvent } from "react"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { Detail, type FaceBox } from "../edit/FaceCompare.tsx"
import { api, previewUrl, type Frame } from "../lib/api.ts"

type Person = { key:string; box:FaceBox; choices:{id:string; filename:string; box:FaceBox}[] }
type ProofState = "loading" | "ready" | "failed"

export function GroupRepair({frame, shootId, enabled, busy, close, apply}:{
  frame:Frame; shootId:string; enabled:boolean; busy:boolean; close:()=>void
  apply:(choices:Record<string,string>)=>void
}) {
  const [people, setPeople] = useState<Person[]>()
  const [picked, setPicked] = useState<Record<string,number>>({})
  const [current, setCurrent] = useState(0)
  const [error, setError] = useState(false)
  const [request, setRequest] = useState(0)
  const [revision, setRevision] = useState(0)
  const [left, setLeft] = useState<ProofState>("loading")
  const [right, setRight] = useState<ProofState>("loading")
  const strip = useRef<HTMLDivElement>(null)
  const panel = useRef<HTMLElement>(null)
  useEffect(()=>{
    const controller = new AbortController()
    void api<{people:Person[]}>(`/shoots/${shootId}/frames/${frame.id}/blinkfix`,{signal:controller.signal})
      .then(result=>{ if (!controller.signal.aborted) setPeople(result.people) })
      .catch(()=>{ if (!controller.signal.aborted) setError(true) })
    return ()=>controller.abort()
  },[frame.id, shootId, request])

  useEffect(()=>{
    if (people && request) panel.current?.focus({preventScroll:true})
  },[people, request])

  const count = people?.length ?? 0
  const available = !!count && people?.every(p=>p.choices.length)
  const person = available ? people?.[current] : undefined
  const choices = person?.choices ?? []
  const index = person ? picked[person.key] ?? 0 : 0
  const source = choices[index]
  const start = Math.max(0, Math.min(index-2, choices.length-5))
  const failed = left==="failed" || right==="failed"
  const ready = left==="ready" && right==="ready"
  const last = current===count-1

  function select(i:number, focus=false) {
    if (!person || i<0 || i>=choices.length || busy) return
    if (index!==i) {
      setRight("loading")
      setPicked(old=>({...old,[person.key]:i}))
    }
    if (focus) requestAnimationFrame(()=>strip.current?.querySelector<HTMLButtonElement>('[aria-checked="true"]')?.focus())
  }
  function navigate(event:KeyboardEvent) {
    if (choices.length<2 || event.metaKey || event.ctrlKey || event.altKey) return
    const next = {ArrowLeft:index-1, ArrowRight:index+1, Home:0, End:choices.length-1}[event.key]
    if (next==null) return
    event.preventDefault()
    select(next, true)
  }
  function visit(i:number) {
    setLeft("loading")
    setRight("loading")
    setCurrent(i)
    requestAnimationFrame(()=>{
      panel.current?.focus({preventScroll:true})
      panel.current?.scrollIntoView({block:"nearest"})
    })
  }
  function confirm() {
    if (!people || !person || !ready || busy) return
    if (!last) return visit(current+1)
    apply(Object.fromEntries(people.map(p=>[p.key,p.choices[picked[p.key] ?? 0].id])))
  }
  function retry() {
    setLeft("loading")
    setRight("loading")
    setRevision(value=>value+1)
  }

  return <Modal open onOpenChange={open=>{if(!open) close()}} title="Repair eyes" wide focusTitle
    testId="repair-sheet" onKeyDown={navigate}
    footer={<div className="repair-actions">
      {current>0 && <Button variant="ghost" onClick={()=>visit(current-1)} disabled={busy}>Back</Button>}
      <Button onClick={close}>{person ? "Cancel" : "Close"}</Button>
      {person && <Button variant="primary" disabled={busy || !ready} onClick={confirm}>
        {!last ? "Next person" : enabled ? "Repair eyes" : "Enable Fix Blink and repair"}
      </Button>}
    </div>}>
    {error ? <div className="repair-retry" role="alert">Couldn’t load this burst.
      <Button size="sm" onClick={()=>{setError(false); setRequest(r=>r+1)}}>Try again</Button>
    </div> : !people ? <p role="status">Checking this burst…</p> :
      !person ? <p role="status">No matching photo with open eyes for {count>1 ? "everyone" : "this person"}. Try another photo in the burst.</p> :
      <section className="group-repair" aria-label={`Person ${current+1} of ${count}`} ref={panel} tabIndex={-1}>
        <div className="repair-intro">
          {count>1 && <strong aria-live="polite">Person {current+1} of {count}</strong>}
          <span>Check that both photos show the same person.</span>
        </div>
        <div className="face-pair">
          <Detail key={`base-${current}-${revision}`} label="Original" box={person.box} src={previewUrl(frame.id,"screen",revision)}
            loaded={()=>setLeft("ready")} unavailable={()=>setLeft("failed")}/>
          <Detail key={`source-${current}-${source.id}-${revision}`} label="Use eyes" box={source.box} src={previewUrl(source.id,"screen",revision)}
            loaded={()=>setRight("ready")} unavailable={()=>setRight("failed")}/>
        </div>
        <div className="repair-captions">
          <span title={frame.filename}>{frame.filename}</span>
          <span title={source.filename} aria-live="polite">{source.filename}</span>
        </div>
        {failed && <div className="repair-retry" role="alert">
          <span>Check both previews before repairing.</span>
          <Button size="sm" onClick={retry}><RefreshCw size={13} aria-hidden/>Retry</Button>
        </div>}
        {choices.length>1 && <div className="repair-burst">
          <div className="repair-sources">
            <strong>Source photo</strong>
            <span aria-live="polite">{index+1} of {choices.length}</span>
          </div>
          <div className="repair-pager">
            <button aria-label="Previous source" disabled={!index} onClick={()=>select(index-1)}><ChevronLeft size={17}/></button>
            <div className="repair-strip" role="radiogroup" aria-label="Source photo" ref={strip}>
              {choices.slice(start,start+5).map((option,i)=>
                <button key={option.id} role="radio" aria-checked={option.id===source.id} title={option.filename}
                  aria-label={option.filename} aria-posinset={start+i+1} aria-setsize={choices.length}
                  tabIndex={option.id===source.id ? 0 : -1} onClick={()=>select(start+i)}>
                  <Detail key={revision} label="" box={option.box} src={previewUrl(option.id,"screen",revision)}/>
                  {option.id===source.id && <Check aria-hidden size={13} strokeWidth={3}/>}
                </button>)}
            </div>
            <button aria-label="Next source" disabled={index===choices.length-1} onClick={()=>select(index+1)}><ChevronRight size={17}/></button>
          </div>
        </div>}
        <p className="repair-footnote">Saves a separate copy on this Mac. Undo anytime in Cull.</p>
      </section>}
  </Modal>
}
