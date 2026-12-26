import { useEffect, useState } from "react"
import { Redo2, Undo2 } from "lucide-react"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { api, previewUrl, type Frame } from "../lib/api.ts"

export type TransferResult = {
  applied:string[]
  history?:{action:"undo"|"redo"} | null
  refresh_failed?:string[]
  skipped?:string[]
}
type Plan = {source:string; action:"undo"|"redo"; eligible:string[]; skipped:string[]; token:string}

export function TransferHistory({shootId,frames,busy,close,restore}:{
  shootId:string; frames:Frame[]; busy:boolean; close:()=>void
  restore:(plan:Plan)=>Promise<void>
}) {
  const [plan,setPlan]=useState<Plan|null>()
  const [error,setError]=useState("")
  const [attempt,setAttempt]=useState(0)
  const [limit,setLimit]=useState(12)
  useEffect(()=>{
    const request=new AbortController()
    api<{history:Plan|null}>(`/shoots/${shootId}/transfer-history`,{signal:request.signal})
      .then(result=>{if(!request.signal.aborted) setPlan(result.history)})
      .catch(err=>{if(!request.signal.aborted) setError(err.message)})
    return ()=>request.abort()
  },[shootId,attempt])
  const undo=plan?.action==="undo"
  const action=undo?"Undo":"Redo"
  const count=plan?.eligible.length ?? 0
  const protectedCount=plan?.skipped.length ?? 0
  const names=new Map(frames.map(frame=>[frame.id,frame.filename]))
  const photos=plan?[...plan.skipped,...plan.eligible]:[]
  return <Modal open title="Last paste or sync" testId="transfer-history"
    onOpenChange={open=>{if(!open && !busy) close()}}
    footer={<div className="transfer-footer">
      <Button disabled={busy} onClick={close}>{count?"Cancel":"Close"}</Button>
      {error ? <Button onClick={()=>{setError("");setPlan(undefined);setAttempt(n=>n+1)}}>Review again</Button> :
        plan && count>0 && <Button variant="primary" data-testid="restore-batch" disabled={busy}
          onClick={()=>void restore(plan).catch(err=>setError(err.message))}>
          {undo?<Undo2 size={15}/>:<Redo2 size={15}/>}
          {busy?"Updating…":action+" for "+count+(count===1?" photo":" photos")}
        </Button>}
    </div>}>
    {error && <p role="alert" className="transfer-caution">{error}</p>}
    {!error && plan===undefined && <p role="status">Checking for newer edits…</p>}
    {plan===null && <p>No saved batch yet. Paste or sync settings to enable undo here.</p>}
    {plan && <>
      <div className="transfer-source">
        <div><small>Source</small><strong title={plan.source}>{plan.source}</strong>
          <p>{undo?"Restore the settings from before this batch.":"Reapply the original batch settings."} Ratings and selections stay the same.</p>
        </div>
      </div>
      {protectedCount>0 && <p className="transfer-caution" role="status">
        {protectedCount} {protectedCount===1?"photo has":"photos have"} newer settings or missing data. These photos stay unchanged.
      </p>}
      <div className="restore-photos">
        {photos.slice(0,limit).map((id,i)=><div className="transfer-row" key={id}>
          {names.has(id) && <PhotoThumb src={previewUrl(id)}/>}
          <span title={names.get(id)}>{names.get(id) || "Unavailable photo"}</span>
          <small>{i<protectedCount?"Protected":action}</small>
        </div>)}
      </div>
      {limit<photos.length && <button className="transfer-hidden" onClick={()=>setLimit(n=>n+24)}>Show more · {photos.length-limit} remaining</button>}
    </>}
  </Modal>
}
