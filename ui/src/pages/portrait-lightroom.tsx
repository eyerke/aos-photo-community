import { useEffect, useState } from "react"
import { CheckCircle2, FolderOpen, RotateCcw, Share, ShieldCheck } from "lucide-react"
import { api, waitJob } from "../lib/api.ts"
import type { LightroomReceipt, Review } from "../lib/portraits.ts"

type Conflict = {state:"confirm"; token:string; conflicts:number; total:number}
type Outcome = LightroomReceipt | Conflict | {state:"restored"}
type Props = {
  path:string; review: Review; disabled:boolean; setExporting:(active:boolean) => void; syncReceipt:(v:Review["lightroom"])=>void
}

export function FinishInLightroom({path, review, disabled, setExporting, syncReceipt}:Props) {
  const receipt = review.lightroom
  const [job,setJob] = useState(review.lightroom_job)
  const [progress,setProgress] = useState({message:"Checking originals", value:0})
  const [conflict,setConflict] = useState<Conflict>()
  const [restoring,setRestoring] = useState(false)
  const [starting,setStarting] = useState(false)
  const [error,setError] = useState("")
  const [note,setNote] = useState("")
  const amount = review.records.length.toLocaleString()
  const active = !!job || starting

  useEffect(() => {
    if (!job) return
    const control = new AbortController()
    const {signal} = control
    async function watch(id:string) {
      try {
        const done = await waitJob(id, tick => {
          setProgress({message:tick.message || "Checking originals", value:tick.progress})
        }, signal)
        if (signal.aborted) return
        const result = done.result as Outcome
        if (result.state === "confirm") setConflict(result)
        else if (result.state === "restored") {
          syncReceipt(null)
          setNote("Previous sidecars restored. Your RAWs are unchanged.")
        } else syncReceipt(result)
      } catch (e) {
        if (signal.aborted) return
        setError((e as Error).message.replace(/^HandoffError: /, ""))
        // Reconnect to the on-disk receipt. Never retry a mutating request.
        try {
          const current = await api<Review>(path, {signal})
          if (!signal.aborted) syncReceipt(current.lightroom)
        } catch { /* Keep the original error. */ }
      } finally {
        if (!signal.aborted) {setJob(null); setExporting(false)}
      }
    }
    void watch(job)
    return () => control.abort()
  }, [job, path, setExporting, syncReceipt])

  async function start(options: {confirm?:string; restore?:string} = {}) {
    if (active || disabled || !review.linked) return
    setStarting(true)
    setExporting(true)
    setRestoring(false)
    setConflict(undefined)
    setError("")
    setNote("")
    setProgress({message:"Checking originals",value:0})
    try {
      const result = await api<{job_id:string}>(path + "/lightroom", {
        method:"POST",body:JSON.stringify({revision:review.revision, ...options}),
      })
      setJob(result.job_id)
    } catch (e) {
      setError((e as Error).message)
      setExporting(false)
    } finally {setStarting(false)}
  }

  async function show(backup=false) {
    setError("")
    try {
      const data = await api<{opened:boolean;folder?:string}>(path+"/lightroom/show?backup="+backup,{method:"POST"})
      setNote(data.opened ? "" : data.folder ?? "")
    } catch(e) {setError((e as Error).message)}
  }

  return <section className="pr-lightroom" aria-label="Lightroom handoff" aria-busy={active}>
    {active ? <div className="pr-progress" role="status">
      <strong>Finish in Lightroom</strong>
      <p>{progress.message}</p>
      <progress value={progress.value} max={1} aria-label="Lightroom export progress"/>
    </div> : conflict ? <>
      <strong>{conflict.conflicts.toLocaleString()} {conflict.conflicts === 1 ? "photo has" : "photos have"} existing edits</strong>
      <p>Back up their XMPs and replace the develop settings? All {amount} photos will be included.</p>
      <button className="pr-btn pr-primary" disabled={disabled} onClick={() => start({confirm:conflict.token})}>Back up and replace</button>
      <button className="pr-restore" onClick={() => setConflict(undefined)}>Cancel</button>
    </> : receipt ? <>
      {restoring ? <>
        <strong>Undo this export?</strong>
        <p>Restore previous XMPs and remove sidecars created by this export. Later changes will block the restore.</p>
        <button className="pr-btn" onClick={() => start({restore:receipt.id})} disabled={disabled || !review.linked}>Restore previous XMPs</button>
        <button className="pr-restore" onClick={() => setRestoring(false)}>Cancel</button>
      </> : <>
        {receipt.state === "ready" ? <>
          <strong><CheckCircle2 size={16}/> {amount} ready for Lightroom</strong>
          <dl className="lr-outcome" aria-label="Sidecar results">
            <div><dt>Written</dt><dd>{receipt.total-receipt.unchanged}</dd></div>
            <div><dt>Backed up</dt><dd>{receipt.backed}</dd></div>
            <div><dt>Unchanged</dt><dd>{receipt.unchanged}</dd></div>
          </dl>
          <p>Import the RAWs into Lightroom Classic.</p>
          <details><summary>Already imported?</summary>
            <p>Back up your catalog first. Select the photos, then choose Metadata → Read Metadata from File. This can replace catalog edits.</p>
          </details>
          <button className="pr-btn" onClick={() => show()}><FolderOpen size={15}/>Show RAWs in Finder</button>
        </> : <>
          <strong><ShieldCheck size={16}/>Export interrupted</strong>
          <p>Reconnect the drive and restore your sidecars before trying again.</p>
        </>}
        <div className="pr-lr-links">
          {receipt.backed > 0 && <button className="pr-restore" onClick={() => show(true)}>View backup</button>}
          {receipt.total > receipt.unchanged && <button className="pr-restore" disabled={disabled || !review.linked}
            onClick={() => setRestoring(true)}><RotateCcw size={12}/>Restore…</button>}
        </div>
      </>}
    </> : <>
      <button className="pr-btn pr-primary" disabled={disabled || !review.linked} onClick={() => start()}>
        <Share size={15}/>Finish in Lightroom
      </button>
      <p>{review.linked ? `All ${amount} photos · XMPs beside RAWs` : "Connect the RAW folder to export."}</p>
      {review.linked && <p>Close Lightroom. XMPs are backed up first. Catalog-only edits can’t be checked here.</p>}
    </>}
    {error && <p role="alert">{error}</p>}
    {note && <p role="status">{note}</p>}
  </section>
}
