import {useEffect, useRef, useState} from "react"
import {CheckCircle2, HardDrive} from "lucide-react"
import {Modal} from "../components/ui/dialog.tsx"
import {Button} from "../components/ui/button.tsx"
import {api, type Frame} from "../lib/api.ts"

type Photo = Pick<Frame, "id" | "filename">
type Result = {state:"cached" | "built"; bytes:number} | {state:"offline" | "unsupported" | "low_space" | "failed"}
type Progress = {done:number; ready:number; reused:number; added:number}
type Problem = {name:string; reason:string; retryable:boolean}

function storage(bytes:number) {
  return bytes < 1024 * 1024 ? Math.ceil(bytes/1024)+" KB" : (bytes/1024/1024).toFixed(1)+" MB"
}

export function PreparePreviews({shoot, name, photos, scope, close, review}:{
  shoot:string; name:string; photos:Photo[]; scope:string; close:()=>void; review:()=>void
}) {
  const [progress, update] = useState<Progress>({done:0, ready:0, reused:0, added:0})
  const [phase, setPhase] = useState<"confirm"|"working"|"stopping"|"finished">("confirm")
  const [notice, setNotice] = useState("")
  const [problems, setProblems] = useState<Problem[]>([])
  const working = phase==="working" || phase==="stopping"
  const busy = useRef(false)
  const stop = useRef(false)
  const mounted = useRef(true)
  useEffect(()=>{
    mounted.current=true
    return ()=>{ mounted.current=false; stop.current=true }
  },[])

  function dismiss() {
    if (!busy.current) return close()
    // Let the in-flight file finish so a retry never races a partial write.
    stop.current=true
    setPhase("stopping")
  }

  async function prepare() {
    if (busy.current) return
    busy.current=true
    stop.current=false
    setPhase("working")
    setNotice("")
    setProblems([])
    const counts={done:0, ready:0, reused:0, added:0}
    const issues:Problem[]=[]
    update({...counts})
    try {
      for(const photo of photos) {
        if(stop.current) break
        const result = await api<Result>("/shoots/"+shoot+"/frames/"+photo.id+"/prepare-detail",{method:"POST"})
        if (!mounted.current) return
        if (result.state==="low_space") {
          setNotice("Free up space on this Mac and try again. Preview preparation leaves 8 GB available.")
          break
        }
        if (result.state==="cached" || result.state==="built") {
          counts.ready++
          if (result.state==="cached") counts.reused++
          else counts.added+=result.bytes
        } else {
          const reason=result.state==="offline" ? "Reconnect original" : result.state==="unsupported" ? "Repair or preview only" : "Couldn’t render"
          issues.push({name:photo.filename,reason,retryable:result.state!=="unsupported"})
        }
        counts.done++
        update({...counts})
      }
    } catch {
      if(mounted.current) setNotice("Couldn’t finish preparing previews. Check the shoot and try again.")
    } finally {
      busy.current=false
      if (mounted.current) {
        setProblems(issues)
        setPhase("finished")
      }
    }
  }

  const total=photos.length
  const complete=progress.ready===total
  const start=phase==="confirm"
  const retry=phase==="finished" && !complete && (progress.done<total || problems.some(p=>p.retryable))
  const summary=working ? (phase==="stopping" ? "Stopping after this photo…" : "Preparing "+(Math.min(total, progress.done+1))+" of "+total)
    : start ? total+" "+(total===1?"photo":"photos")+" · "+scope
    : complete ? total+" "+(total===1?"preview":"previews")+" ready" : progress.ready+" of "+total+" ready"

  return <Modal open focusTitle title="Prepare previews" testId="prepare-previews" onOpenChange={open=>{if(!open) dismiss()}}
    footer={<div className="flex justify-end gap-2">
      <Button size="sm" variant="outline"
        disabled={phase==="stopping"} onClick={dismiss}>{working?"Stop":start?"Cancel":"Done"}</Button>
      {complete && <Button size="sm" variant="primary" onClick={review}>Open Loupe</Button>}
      {(start || retry) && <Button size="sm" variant="primary" onClick={()=>void prepare()}>{start?"Prepare":"Try again"}</Button>}
    </div>}>
    <div className="space-y-3">
      <div className="flex min-w-0 items-center gap-3 border-b border-[var(--line)] pb-4 pt-1">
        {complete ? <CheckCircle2 size={22} aria-hidden className="shrink-0 text-[var(--accent-tint)]"/> :
          <HardDrive size={22} aria-hidden className="shrink-0 text-[var(--ink)]"/>}
        <div className="min-w-0 flex-1">
          {start && <p className="truncate text-sm font-semibold text-[var(--ink)]" title={name}>{name}</p>}
          <div className={start?"text-xs":"font-medium text-[var(--ink)]"} role="status">{summary}</div>
          {!start && <p className="truncate text-xs">{working
            ? photos[progress.done]?.filename : storage(progress.added)+" added · "+progress.reused+" reused"}</p>}
        </div>
      </div>
      {working && <div role="progressbar" aria-label="Photos checked" aria-valuenow={progress.done} aria-valuemax={total}
        className="h-1.5 overflow-hidden rounded-full bg-[var(--hover)]">
        <div className="h-full rounded-full bg-[var(--accent-tint)]" style={{width:(100*progress.done/total)+"%"}}/>
      </div>}
      {start && <>
        <p>Save detailed previews on this Mac for faster review in Loupe and Compare, even without your drive.</p>
        <p className="text-xs">Reuses existing previews and may download cloud originals. Keep originals for export. Edits and cache cleanup can remove previews.</p>
      </>}
      {notice && <p role="alert">{notice}</p>}
      {phase==="finished" && !notice && progress.done<total && <p>Stopped. Finished previews stay on this Mac.</p>}
      {complete && <p>You can review these photos offline. Reconnect the originals for export.</p>}
      {problems.length>0 && <details>
        <summary className="cursor-pointer text-[var(--ink)]">{problems.length} unavailable</summary>
        {problems.slice(0,50).map((p,i)=><div key={i} className="flex justify-between gap-2 py-1 text-xs">
          <span className="truncate" title={p.name}>{p.name}</span><span className="shrink-0">{p.reason}</span>
        </div>)}
        {problems.length>50 && <p>Showing the first 50 photos.</p>}
      </details>}
    </div>
  </Modal>
}
