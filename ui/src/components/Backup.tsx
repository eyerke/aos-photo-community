import { choosePhotoFolder } from "../lib/folders.ts"
import {useEffect, useState} from "react"
import {useNavigate} from "react-router-dom"
import {CircleCheck, FolderOpen, HardDrive, LoaderCircle, ShieldCheck, TriangleAlert} from "lucide-react"
import {api} from "../lib/api.ts"
import {formatBytes, formatInt} from "../lib/format.ts"
import {Button} from "./ui/button.tsx"
import {Modal} from "./ui/dialog.tsx"
import "../styles/backup.css"

type Plan = {
  source:string; destinations:string[]; count:number; size:number; ignored:number
  outputs:{path:string;bytes:number;existing:number;free:number}[]
  same_volume:boolean; token:string
}
type Run = {
  id:string; summary:Plan; state:"running"|"paused"|"verified"
  completed:number; message:string|null; finished:string|null
}
type Receipt = {total:number;items:{name:string;destination:number;sha256:string;copied:boolean;size:number}[]}
const labels=["Source folder","Primary destination","Second destination"]
const latest=()=>api<{run:Run|null}>("/backups/latest")

function Receipts({id}:{id:string}) {
  const [search,setSearch]=useState("")
  const [offset,setOffset]=useState(0)
  const [rows,setRows]=useState<Receipt>()
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    const controller=new AbortController()
    const timer=window.setTimeout(()=>{
      api<Receipt>(`/backups/${id}/receipt?offset=${offset}&search=${encodeURIComponent(search)}`,{signal:controller.signal})
        .then(data=>{if(!controller.signal.aborted)setRows(data)})
        .catch(()=>{if(!controller.signal.aborted)setFailed(true)})
    },150)
    return ()=>{window.clearTimeout(timer);controller.abort()}
  },[id,offset,search])
  function reset(page:number) {setFailed(false);setRows(undefined);setOffset(page)}
  return <div className="backup-receipt">
    <input type="search" placeholder="Find a file" aria-label="Find a backed up file" value={search}
      onChange={e=>{setSearch(e.target.value);reset(0)}}/>
    {failed?<p role="alert">Receipt unavailable. Reopen to retry.</p>:!rows?<p role="status">Loading…</p>:<>
      {rows.total>0?<div className="backup-controls">
        <Button size="sm" disabled={!offset} onClick={()=>reset(offset-50)}>Previous</Button>
        <span>{offset+1}–{offset+rows.items.length} of {formatInt(rows.total)}</span>
        <Button size="sm" disabled={offset+rows.items.length>=rows.total} onClick={()=>reset(offset+50)}>Next</Button>
      </div>:<p>No matching files.</p>}
      {rows.items.map(row=><details key={row.destination+"-"+row.name}>
        <summary>{row.name} · {row.destination?"Second":"Primary"}</summary>
        <p>{row.copied?"Copied and verified":"Existing copy matched"} · {formatBytes(row.size)}</p>
        <code>SHA-256 {row.sha256}</code>
      </details>)}
    </>}
  </div>
}

export function Backup({folder="",onUsePrimary}:{folder?:string;onUsePrimary?:(path:string)=>void}) {
  const navigate=useNavigate()
  const [open,setOpen]=useState(false)
  const [run,setRun]=useState<Run|null>(null)
  const [mode,setMode]=useState<"form"|"review"|"status"|"receipt">("form")
  const [fields,setFields]=useState(["","",""])
  const [plan,setPlan]=useState<Plan>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState("")
  const [offline,setOffline]=useState(false)
  const running=run?.state==="running"
  useEffect(()=>{
    let closed=false
    let timer=0
    async function poll(){
      try {
        const data=await latest()
        if(closed)return
        setOffline(false)
        setRun(data.run)
        if(data.run?.state==="running") timer=window.setTimeout(poll,850)
      } catch {
        if(!closed){setOffline(true);timer=window.setTimeout(poll,3000)}
      }
    }
    void poll()
    return ()=>{closed=true;window.clearTimeout(timer)}
  },[running,open])

  function change(index:number,value:string) {
    setFields(values=>values.map((item,i)=>index===i?value:item))
    setError("")
  }
  function configure(source=folder,targets=["",""]){
    setFields([source,...targets]);setMode("form");setError("")
  }
  function show(){
    if(run && (running || !folder || folder===run.summary.source))setMode("status")
    else configure()
    setError("");setOpen(true)
  }
  async function perform(task:()=>Promise<void>){
    if(busy)return
    setError("");setBusy(true)
    try{await task()}catch(e){setError(e instanceof Error?e.message:"Backup unavailable. Check the folders.")}
    finally{setBusy(false)}
  }
  async function review(){
    const [source,...destinations]=fields.map(value=>value.trim())
    const next=await api<Plan>("/backups/plan",{method:"POST",body:JSON.stringify({source,destinations})})
    setPlan(next);setMode("review")
  }
  async function start(){
    if(!plan)return
    const {id}=await api<{id:string}>("/backups",{method:"POST",body:JSON.stringify(plan)})
    setRun({id,summary:plan,state:"running",completed:0,message:"Preparing copies…",finished:null})
    setMode("status")
  }
  const info=mode==="review"?plan:run?.summary
  const verified=mode==="status" && run?.state==="verified"
  const percent=run?Math.floor(run.completed*100/(2*run.summary.count)):0
  const title=mode==="form"?"Back up photos":mode==="review"?"Review backup":mode==="receipt"?"Verification receipt":
    verified?"Backup verified":running?"Backing up photos":"Backup paused"
  const primary=info?.outputs[0]?.path
  return <>
    <Button className="backup-launch" data-testid="open-backup" aria-label="Back up photos" title="Back up photos" onClick={show}>
      {running?<LoaderCircle size={16} className="motion-safe:animate-spin"/>:<ShieldCheck size={16}/>}
      <span>{running?percent+"%":run?.state==="paused"?"Paused":"Backup"}</span>
    </Button>
    {open && <Modal open title={title} testId="backup-dialog" onOpenChange={value=>{if(!busy)setOpen(value)}}
      footer={<div className="backup-footer">
        {error && <p role="alert">{error}</p>}
        {mode==="form" && <>
          {run && <Button variant="ghost" disabled={busy} onClick={()=>{setError("");setMode("status")}}>Latest backup</Button>}
          <Button disabled={busy} onClick={()=>setOpen(false)}>Cancel</Button>
          <Button variant="primary" disabled={busy||running||fields.some(f=>!f.trim())} onClick={()=>void perform(review)}>{busy?"Checking…":"Review backup"}</Button>
        </>}
        {mode==="review" && <>
          <Button disabled={busy} onClick={()=>{setError("");setMode("form")}}>Back</Button>
          <Button variant="primary" disabled={busy||running} onClick={()=>void perform(start)}>Copy and verify</Button>
        </>}
        {mode==="status" && run && (running?<>
          <Button disabled={busy} onClick={()=>void perform(async()=>{
            await api("/backups/"+run.id+"/pause",{method:"POST"})
          })}>Pause</Button>
          <Button variant="primary" onClick={()=>setOpen(false)}>Run in background</Button>
        </>:<>
          <Button variant="ghost" onClick={()=>configure()}>New backup</Button>
          <Button onClick={()=>configure(run.summary.source,run.summary.destinations)}>{verified?"Recheck":"Review and resume"}</Button>
          {verified && primary && <Button variant="primary" onClick={()=>{
            setOpen(false)
            if(onUsePrimary)onUsePrimary(primary)
            else navigate("/import",{state:{backupPath:primary}})
          }}>Use primary copy</Button>}
          {!verified && <Button onClick={()=>setOpen(false)}>Close</Button>}
        </>)}
        {mode==="receipt" && <Button onClick={()=>setMode("status")}>Back to backup</Button>}
      </div>}>
      <div className="backup-content">
        {offline && <p role="alert">Reconnecting to the local engine…</p>}
        {mode==="form"?<>
          <p>Copy RAWs, all JPEGs and XMP sidecars to two folders. Both copies are checked against the originals. Hidden files and other formats are excluded.</p>
          {fields.map((value,index)=><div className="backup-field" key={index}>
            <label htmlFor={"backup-"+index}>{labels[index]}</label>
            <div>
              <input id={"backup-"+index} disabled={busy} placeholder="Paste a folder path" value={value} onChange={e=>change(index,e.target.value)}/>
              <Button disabled={busy} aria-label={"Browse "+labels[index]} onClick={()=>void perform(async()=>{
                const choice=await choosePhotoFolder(index === 0 ? "source" : index === 1 ? "primary" : "secondary")
                if(choice.path) change(index,choice.path)
              })}><FolderOpen size={15}/>Browse</Button>
            </div>
          </div>)}
        </>:mode==="receipt" && run?<Receipts id={run.id}/>:info && <>
          <div className="backup-overview">
            {verified?<CircleCheck size={25}/>:<ShieldCheck size={25}/>}
            <div><strong>{formatInt(info.count)} {info.count===1?"file":"files"} · {formatBytes(info.size)}</strong><p>{info.source}</p></div>
          </div>
          {mode==="status" && running && <div className="backup-live">
            <progress aria-label="Backup progress" max={100} value={percent}/>
            <div>{percent}% · {run.message}</div>
          </div>}
          {mode==="status" && run?.state==="paused" && <p role="alert">{run.message} Existing copies will be rechecked.</p>}
          {info.outputs.map((dest,index)=><div className="backup-dest" key={dest.path}>
            <HardDrive size={17}/><div><strong>{index?"Second copy":"Primary copy"}</strong><p>{dest.path}</p>
              {mode==="review" && <small>{formatBytes(dest.bytes)} to copy · {formatBytes(dest.free)} free{dest.existing>0?" · "+formatInt(dest.existing)+" to recheck":""}</small>}
            </div>
          </div>)}
          {info.same_volume && <div className="backup-warning"><TriangleAlert size={16}/><span>Two or more folders share a volume. Use separate physical drives to protect against drive failure.</span></div>}
          {mode==="review" && <p>{info.ignored>0 && <>{formatInt(info.ignored)} {info.ignored===1?"unsupported file":"unsupported files"} excluded. </>}Existing files must match exactly. Nothing will be overwritten.</p>}
          {verified && run?.finished && <div className="backup-controls">
            <small>{new Date(run.finished).toLocaleString()}</small>
            <Button size="sm" onClick={()=>setMode("receipt")}>View receipt</Button>
          </div>}
        </>}
      </div>
    </Modal>}
  </>
}
