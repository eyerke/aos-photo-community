import { invoke } from "@tauri-apps/api/core"
import { useEffect, useState } from "react"
import { Images } from "lucide-react"
import { Button } from "./ui/button.tsx"

const messages = {
  done: "Photos transfer complete.",
  cancelled: "Stopped. Your exported files are still available.",
  denied: "Photos access is off. Allow Studio—Y Photo in System Settings → Privacy & Security → Photos to try again.",
  timeout: "Photos permission timed out. No images were added. Respond to the macOS prompt, then try again.",
  unavailable: "Photos needs the packaged Mac app. Your export is still available in Finder.",
  changed: "A JPEG changed, couldn’t be read or exceeds 128 MiB. Check the export in Finder.",
  storage: "Can’t save import records. Check free space and try again.",
  uncertain: "A previous import is unconfirmed. Check Photos before adding the remaining files manually.",
  failed: "Photos couldn’t add the next JPEG. Check the library and try again.",
}
type Report = { status: keyof typeof messages; added: number; skipped: number }

export function AddToPhotos({job,count,busy,onBusy}:{
  job:string; count:number; busy:boolean; onBusy:(value:boolean)=>void
}) {
  const [running,setRunning]=useState(false)
  const [stopping,setStopping]=useState(false)
  const [report,setReport]=useState<Report>()
  const [problem,setProblem]=useState("")
  const [current,setCurrent]=useState(0)
  useEffect(()=>{
    if(!running) return
    let active=true
    const timer=setInterval(()=>{
      void invoke<number>("photos_progress",{job}).then(value=>{
        if(active && value>0) setCurrent(value)
      }).catch(()=>{})
    },600)
    return ()=>{active=false;clearInterval(timer)}
  },[running,job])
  async function start(){
    if(busy || running) return
    setCurrent(0)
    setRunning(true)
    onBusy(true)
    setProblem("")
    setReport(undefined)
    try {
      const result=await invoke<Report>("add_to_photos",{job,count})
      if(!result || !Object.hasOwn(messages,result.status)) throw new Error()
      setReport(result)
    } catch {
      setProblem("Couldn’t verify this transfer. Check Photos and the exported JPEGs before trying again.")
    } finally {
      setRunning(false)
      setStopping(false)
      onBusy(false)
    }
  }
  async function stop(){
    setStopping(true)
    try { await invoke("stop_photos",{job}) }
    catch { setStopping(false);setProblem("Couldn’t stop the transfer. Keep this window open.") }
  }
  const warning=report && !["cancelled","done"].includes(report.status)
  return <section aria-label="Apple Photos" className="my-2 flex flex-wrap items-center gap-3 rounded-lg border border-[var(--line)] p-3 text-xs">
    <div className="min-w-0 flex-1 basis-44">
      <strong className="font-medium">Apple Photos · {count} JPEG{count===1?"":"s"}</strong>
      <p className="mt-1 text-[var(--muted)]" role={warning || problem?"alert":"status"}>
        {problem || (running ? stopping?(current?"Stopping after the current JPEG…":"Cancelling the Photos request…"):current?"Checking JPEG "+current+" of "+count+"…":"Waiting for confirmation. Check for a macOS Photos permission prompt behind this window."
          : report ? report.added+" added · "+report.skipped+" previously added. "+messages[report.status]
          : "Only finished JPEGs. iCloud Photos may sync them.")}
      </p>
    </div>
    {running ? <Button size="sm" disabled={stopping} onClick={()=>void stop()}>Stop</Button>
      : report?.status!=="done" && report?.status!=="uncertain" &&
        <Button size="sm" variant="outline" disabled={busy} onClick={()=>void start()} data-testid="export-photos">
          <Images size={14} aria-hidden/>Add to Photos…
        </Button>}
  </section>
}
