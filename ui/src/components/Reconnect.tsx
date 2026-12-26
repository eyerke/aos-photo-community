import {useEffect, useRef, useState} from "react"
import {CheckCircle2, FolderOpen, FolderSync, TriangleAlert} from "lucide-react"
import {api, type Job, type Shoot} from "../lib/api.ts"
import {choosePhotoFolder} from "../lib/folders.ts"
import {Button} from "./ui/button.tsx"
import {Modal} from "./ui/dialog.tsx"

type Report = {
  folder:string
  matched:number
  total:number
  issues:string[]
  same:boolean
  sidecars:number
}

export function Reconnect({shoot,close,refresh}:{shoot:Shoot;close:()=>void;refresh:()=>void}) {
  const [path,setPath] = useState(shoot.path)
  const [busy,setBusy] = useState<"choosing"|"checking"|"saving"|null>(null)
  const [report,setReport] = useState<Report>()
  const [job,setJob] = useState<Job>()
  const [error,setError] = useState("")
  const [done,setDone] = useState(false)
  const stop = useRef(false)
  useEffect(()=>()=>{stop.current=true},[])
  const base = "/shoots/"+shoot.id+"/relink/"
  const ready = report && report.matched===report.total && !report.issues.length
  function change(value:string) {
    setPath(value)
    setReport(undefined)
    setJob(undefined)
    setError("")
  }
  async function browse() {
    setBusy("choosing")
    try {
      const selected = await choosePhotoFolder("source")
      if (selected.path) change(selected.path)
    } catch (err) {
      setError((err as Error).message)
    } finally { setBusy(null) }
  }
  async function check() {
    change(path)
    stop.current=false
    setBusy("checking")
    try {
      const {job_id} = await api<{job_id:string}>(base+"check",{method:"POST",body:JSON.stringify({path})})
      while (!stop.current) {
        const current = await api<Job>("/job/"+job_id,{signal:AbortSignal.timeout(15000)})
        setJob(current)
        if (current.status==="done") {
          setReport(current.result as Report)
          return
        }
        if (current.status==="error") throw new Error(current.message)
        if (current.status==="cancelled") return
        await new Promise(resolve=>setTimeout(resolve,350))
      }
      await api("/job/"+job_id,{method:"POST",body:JSON.stringify({action:"cancel"})})
    } catch(err) {
      setError((err as Error).message)
    } finally { setBusy(null) }
  }
  async function save() {
    setBusy("saving")
    try {
      await api(base+"apply",{method:"POST",body:JSON.stringify({job_id:job?.id})})
      setDone(true)
      refresh()
    } catch(err) {
      setReport(undefined)
      setError((err as Error).message)
    } finally { setBusy(null) }
  }
  return <Modal open title={done ? report?.same ? "Originals verified" : "Folder reconnected" : "Reconnect originals"}
    testId="reconnect-dialog" onOpenChange={open=>{if(!open && !busy) close()}}
    footer={<div className="flex flex-wrap justify-end gap-2">
      {busy==="checking" ? <Button onClick={()=>{stop.current=true}}>Stop checking</Button> :
        <Button disabled={!!busy} onClick={close}>{done ? "Done" : "Cancel"}</Button>}
      {!done && busy!=="checking" && <Button variant="primary" disabled={!!busy || !path.trim()}
        onClick={()=>void (ready ? save() : check())}>
        {busy==="saving" ? "Saving…" : ready ? report.same ? "Save verification" : "Reconnect folder" : "Check folder"}
      </Button>}
    </div>}>
    <div className="grid min-w-0 gap-3">
      <div className="flex min-w-0 items-center gap-2 text-[var(--ink)]">
        {done ? <CheckCircle2 size={18} className="shrink-0 text-[var(--accent-tint)]"/> : <FolderSync size={18} className="shrink-0"/>}
        <strong className="truncate">{shoot.name}</strong>
      </div>
      {done ? <div role="status"><p>{report?.matched} verified. Your edits, ratings and selections are intact.</p>
        <p className="mt-2 select-all break-all">{report?.folder}</p></div> : <>
        <p>Choose the new location, or verify the current folder before moving it. Keep filenames and subfolders unchanged.</p>
        {path!==shoot.path && <p className="break-all text-xs">Current folder · {shoot.path}</p>}
        <label htmlFor="reconnect-path" className="text-[var(--ink)]">Originals folder</label>
        <div className="flex min-w-0 gap-2">
          <input className="studio-input min-w-0 flex-1" id="reconnect-path" value={path} disabled={!!busy}
            onChange={event=>change(event.target.value)} onKeyDown={event=>{if(event.key==="Enter" && path.trim() && !ready) void check()}}/>
          <Button aria-label="Choose originals folder" title="Choose originals folder" disabled={!!busy} onClick={()=>void browse()}><FolderOpen size={16}/></Button>
        </div>
        {busy==="checking" && <div role="status">{job?.message || "Checking originals…"}
          <progress className="block w-full accent-[var(--accent-tint)]" aria-label="Originals checked" value={job?.progress || 0}/></div>}
        {report && <div role="status" className="rounded-lg bg-[var(--hover)] p-3">
          <div className="flex items-center gap-2 text-[var(--ink)]">
            {ready ? <CheckCircle2 size={16} className="text-[var(--accent-tint)]"/> : <TriangleAlert size={16} className="text-[var(--warn)]"/>}
            {report.matched} of {report.total} originals verified
          </div>
          {report.sidecars>0 && <p className="mt-1">Existing XMP files will stay untouched ({report.sidecars}).</p>}
          {!ready && <><p>Nothing changed. Check these files and try again.</p>
            <ul className="mt-1 break-all text-xs">{report.issues.map(issue=><li key={issue}>{issue}</li>)}</ul></>}
        </div>}
        {error && <p role="alert" className="break-all text-[var(--warn)]">{error}</p>}
        <p className="text-xs">Only the catalog changes. No photos are moved or copied.</p>
      </>}
    </div>
  </Modal>
}
