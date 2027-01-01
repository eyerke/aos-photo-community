import { ArrowRight, CircleAlert, CircleCheck, X } from "lucide-react"
import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { api, type Job, type Shoot } from "../lib/api.ts"
import { formatInt } from "../lib/format.ts"
import { importMessage, importTarget, type ImportResult, type ImportTask } from "../lib/importFlow.ts"
import { destination } from "../lib/shootFlow.ts"
import { Button } from "./ui/button.tsx"
import { Modal } from "./ui/dialog.tsx"

export function SkippedFiles({files, reasons={}}:{files:string[]; reasons?:Record<string,string>}) {
  const [filter,setFilter] = useState("")
  const [page,setPage] = useState(0)
  const term = filter.trim().toLowerCase()
  const matches = term ? files.filter(file=>file.toLowerCase().includes(term) || reasons[file]?.toLowerCase().includes(term)) : files
  return <div className="import-skipped">
    <p>Originals stay in place. Sidecars can provide settings without adding photos.</p>
    <input type="search" aria-label="Find skipped files" placeholder="Filter by name or reason" value={filter}
      onChange={e=>{setFilter(e.target.value);setPage(0)}}/>
    <ul key={page}>{matches.slice(page*100,page*100+100).map(file => <li key={file}>{file} <span>{reasons[file]}</span></li>)}</ul>
    {matches.length>100 && <div className="flex items-center justify-between mt-2">
      <Button size="sm" disabled={!page} onClick={()=>setPage(page-1)}>Previous</Button>
      <span aria-live="polite">{formatInt(page*100+1)}–{formatInt(Math.min(matches.length,page*100+100))} of {formatInt(matches.length)}</span>
      <Button size="sm" disabled={(page+1)*100>=matches.length} onClick={()=>setPage(page+1)}>Next</Button>
    </div>}
    {!matches.length && <p role="status">No matching files.</p>}
  </div>
}

function FileReport({item,close}:{item:ImportTask; close:()=>void}) {
  const [report,setReport]=useState<ImportResult>()
  const [attempt,setAttempt]=useState(0)
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    const request = new AbortController()
    api<Job>("/jobs/"+encodeURIComponent(item.id),{signal:request.signal})
      .then(job=>{
        if (request.signal.aborted) return
        const result=job.result as ImportResult | undefined
        if (!result?.skipped?.length || result.shoot_id!==item.shoot_id) setFailed(true)
        else setReport(result)
      })
      .catch(()=>{if(!request.signal.aborted)setFailed(true)})
    return ()=>request.abort()
  },[item.id,item.shoot_id,attempt])
  return <Modal open focusTitle title="Skipped files" onOpenChange={open=>{if(!open)close()}}
    footer={<Button onClick={close}>Done</Button>}>
    <strong className="receipt-title">{item.name}</strong>
    {report ? <SkippedFiles files={report.skipped ?? []} reasons={report.skip_reasons}/> :
      failed ? <p role="alert">Couldn’t load the file list. <Button onClick={()=>{setFailed(false);setAttempt(n=>n+1)}}>Retry</Button></p> :
      <p role="status">Loading files…</p>}
  </Modal>
}

export function ImportNotice({item,shoot,dismiss}:{item:ImportTask; shoot?:Shoot; dismiss:()=>void}) {
  const [report,setReport]=useState(false)
  const running=item.status==="running"
  const percent=Math.min(99,Math.max(0,Math.floor(item.progress*100)))
  return <div className="library-job" data-testid="import-task" data-running={running}>
    {running ? <progress max={100} value={percent} aria-label={item.name}/> : <CircleAlert size={19}/>}
    <div className="job-info">
      <strong>{item.name}</strong>
      <span role="status">{running ? importMessage(item) : item.skipped ?
        formatInt(item.skipped)+(item.skipped===1?" file skipped":" files skipped") : item.message || "Import stopped"}</span>
    </div>
    {running ? <span className="job-number">{percent}%</span> : <>
      <div className="job-tools">
        {!!item.skipped && <button aria-haspopup="dialog" onClick={()=>setReport(true)}>View files</button>}
        {shoot && shoot.frame_count>0 && <Link to={destination(shoot)}>Open shoot <ArrowRight size={14}/></Link>}
        <button aria-label="Dismiss notice" onClick={dismiss}><X size={15}/></button>
      </div>
      {report && <FileReport item={item} close={()=>setReport(false)}/>}
    </>}
  </div>
}

export function ImportReady({shoot,workflow,clear}:{shoot:Shoot;workflow:string;clear:()=>void}) {
  return <div className="library-job" data-testid="background-ready">
    <CircleCheck size={19}/>
    <div className="job-info" role="status">
      <strong>{shoot.name}</strong>
      <span>{formatInt(shoot.frame_count)} {shoot.frame_count===1?"photo":"photos"} ready</span>
    </div>
    <div className="job-tools">
      <Link to={"/shoots/"+shoot.id+"/"+importTarget(workflow)} onClick={clear}>
        {workflow==="preview"?"Compare edits":workflow==="edit" || workflow==="edit_only"?"Review edits":workflow==="cull"?"Review flags":"Open shoot"}
        <ArrowRight size={14}/>
      </Link>
      <button aria-label={"Dismiss "+shoot.name} onClick={clear}><X size={15}/></button>
    </div>
  </div>
}
