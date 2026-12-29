import { choosePhotoFolder } from "../lib/folders.ts"
import {useEffect, useLayoutEffect, useRef, useState} from "react"
import {useNavigate} from "react-router-dom"
import {ChevronRight, CircleCheck, FolderOpen, HardDrive, Info, LoaderCircle, ShieldCheck, TriangleAlert} from "lucide-react"
import {api} from "../lib/api.ts"
import {formatBytes, formatInt} from "../lib/format.ts"
import {Button} from "./ui/button.tsx"
import {Modal} from "./ui/dialog.tsx"
import "../styles/backup.css"

type Plan = {
  rebuild_of?:string; audit_of?:string; source:string; destinations:string[]; count:number; size:number; ignored:number
  outputs:{path:string;bytes:number;existing:number;free:number}[]
  same_volume:boolean; token:string
  drive_check?:{copies:"volume"|"shared"|"separate"|"unknown";volumes:(string|null)[];source_shares:number[]}
}
type Run = {
  id:string; summary:Plan; state:"running"|"paused"|"verified"
  completed:number; message:string|null; finished:string|null
}
type Receipt = {total:number;items:{name:string;destination:number;sha256:string;copied:boolean;size:number}[]}
const labels=["Source folder","Primary destination","Second destination"]
const latest=()=>api<{run:Run|null}>("/backups/latest")

type SavedReceipt = Pick<Plan,"source"|"destinations"|"count"> & {id:string;finished:string;checked:boolean;rebuilt:boolean}
type HistoryPage = {items:SavedReceipt[];next:number|null}

function BackupHistory({select}:{select:(row:SavedReceipt)=>void}) {
  const [page,setPage]=useState<HistoryPage>()
  const [stack,setStack]=useState<number[]>([])
  const [failed,setFailed]=useState(false)
  const cursor=stack.at(-1)
  useEffect(()=>{
    const controller=new AbortController()
    api<HistoryPage>("/backups/history"+(cursor?"?before="+cursor:""),{signal:controller.signal})
      .then(data=>{if(!controller.signal.aborted)setPage(data)})
      .catch(()=>{if(!controller.signal.aborted)setFailed(true)})
    return ()=>controller.abort()
  },[cursor])
  if(failed)return <p role="alert">Couldn’t load saved receipts. Reopen history to retry.</p>
  if(!page)return <p role="status">Loading receipts…</p>
  if(!page.items.length)return <p>No verified backups yet.</p>
  const next=page.next
  return <div className="backup-receipt">
    {page.items.map(row=><button key={row.id} className="backup-history-row" onClick={()=>select(row)}>
      <strong>{row.source.split("/").pop()} · {formatInt(row.count)} {row.count===1?"file":"files"}</strong>
      <small>{row.rebuilt?"Rebuilt":row.checked?"Checked":"Backed up"} · {new Date(row.finished).toLocaleString()}</small>
      <small title={row.destinations.join("\n")}>{row.destinations.map(path=>path.split("/").pop()).join(" · ")}</small>
      <ChevronRight size={16} aria-hidden="true"/>
    </button>)}
    {(cursor || next) && <div className="backup-controls">
      <Button size="sm" disabled={!cursor} onClick={()=>{setPage(undefined);setStack(stack.slice(0,-1))}}>Newer</Button>
      <Button size="sm" disabled={!next} onClick={()=>{if(next){setPage(undefined);setStack([...stack,next])}}}>Older</Button>
    </div>}
  </div>
}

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

function FolderPath({index,value,busy,change}:{index:number;value:string;busy:boolean;change:(index:number,path:string)=>void}){
  const ref=useRef<HTMLInputElement>(null)
  useLayoutEffect(()=>{
    const input=ref.current
    if(!input)return
    // Shared path prefixes often fill the entire field on small windows.
    function revealFolder(){
      if(input && document.activeElement!==input)input.scrollLeft=input.scrollWidth
    }
    const observer=new ResizeObserver(revealFolder)
    observer.observe(input)
    revealFolder()
    return ()=>observer.disconnect()
  },[value])
  return <input ref={ref} id={"backup-"+index} disabled={busy} title={value || undefined}
    placeholder="Paste a folder path" value={value} onChange={e=>change(index,e.target.value)}
    onBlur={()=>requestAnimationFrame(()=>{
      const input=ref.current
      if(input && document.activeElement!==input)input.scrollLeft=input.scrollWidth
    })}/>
}

function DriveNotice({plan,review}:{plan:Plan;review:boolean}){
  const check=plan.drive_check
  const overlap=check?.source_shares[0]
  const rebuilding=!!plan.rebuild_of
  let kind="caution",title="",detail=""
  if(check?.copies==="volume" || check?.copies==="shared"){
    title=check.copies==="volume"?"Both copies share a volume":"Both copies share a drive"
    detail=review?(rebuilding?"Choose a replacement on a different physical drive.":"Choose a different drive for the second copy."):
      "A drive failure could affect both copies. Keep another copy on a separate drive."
  }else if(check?.copies==="separate"){
    title="Two separate drives"
    if(overlap!==undefined)detail="The "+(overlap?"second":"primary")+" copy shares a drive with the original folder."
    kind="distinct"
  }else if(!check && plan.same_volume){
    title="Some folders share a volume"
    detail="Confirm that the two copies are on separate physical drives."
  }else{
    kind="unknown"
    title="Drive separation unconfirmed"
    detail=overlap!==undefined?"The "+(overlap?"second":"primary")+" copy shares a drive with the originals. Check the other drive.":
      "Check that these folders are on different physical drives."
  }
  const Icon=kind==="distinct"?CircleCheck:kind==="unknown"?Info:TriangleAlert
  return <div className="backup-drive-check" data-state={kind} role="status">
    <Icon size={17} aria-hidden="true"/>
    <div><strong>{title}</strong>{detail && <p>{detail}</p>}</div>
  </div>
}

export function Backup({folder="",onUsePrimary}:{folder?:string;onUsePrimary?:(path:string)=>void}) {
  const navigate=useNavigate()
  const [open,setOpen]=useState(false)
  const [run,setRun]=useState<Run|null>(null)
  const [saved,setSaved]=useState<SavedReceipt>()
  const [mode,setMode]=useState<"rebuild"|"history"|"audit"|"form"|"review"|"status"|"receipt">("form")
  const [receiptId,setReceiptId]=useState("")
  const [fields,setFields]=useState(["","",""])
  const [plan,setPlan]=useState<Plan>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState("")
  const [loadingLatest,setLoadingLatest]=useState(true)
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
        setLoadingLatest(false)
        if(data.run?.state==="running") timer=window.setTimeout(poll,850)
      } catch {
        if(!closed){setLoadingLatest(false);setOffline(true);timer=window.setTimeout(poll,3000)}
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
    setSaved(undefined)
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
  function setupRebuild(){
    if(!run)return
    const chosen=saved || run.summary
    const resume=!saved && run.state==="paused" && run.summary.rebuild_of
    setReceiptId(saved?.id || resume || run.summary.audit_of || run.id)
    setFields([chosen.source,chosen.destinations[0],resume?chosen.destinations[1]:""])
    setMode("rebuild")
    setError("")
  }
  async function review(values=fields,rebuild=mode==="rebuild"){
    const [source,...destinations]=values.map(value=>value.trim())
    const path=rebuild?`/backups/${receiptId}/rebuild/plan`:"/backups/plan"
    const next=await api<Plan>(path,{method:"POST",body:JSON.stringify(rebuild?{destinations}:{source,destinations})})
    setPlan(next);setMode("review")
  }
  async function changeDestination(index:number){
    if(!plan)return
    const rebuild=!!plan.rebuild_of
    const choice=await choosePhotoFolder(index===1?"secondary":rebuild?"source":"primary")
    if(!choice.path)return
    const next=[...fields]
    next[index+1]=choice.path
    setFields(next)
    try{
      await review(next,rebuild)
    }catch(error){
      // A changed folder invalidates the old confirmation, even on error.
      setPlan(undefined)
      setMode(rebuild?"rebuild":"form")
      throw error
    }
  }
  async function start(){
    if(!plan)return
    const path=plan.rebuild_of?`/backups/${plan.rebuild_of}/rebuild`:"/backups"
    const {id}=await api<{id:string}>(path,{method:"POST",body:JSON.stringify(plan)})
    setSaved(undefined)
    setRun({id,summary:plan,state:"running",completed:0,message:"Preparing copies…",finished:null})
    setMode("status")
  }
  function setupCheck(){
    if(!run)return
    const chosen=saved || run.summary
    setFields([chosen.source,...chosen.destinations])
    setMode("audit")
    setError("")
  }
  async function checkCopies(){
    if(!run)return
    const receipt=saved?.id || run.summary.audit_of || run.id
    const destinations=fields.slice(1).map(value=>value.trim())
    const {id}=await api<{id:string}>(`/backups/${receipt}/audit`,{method:"POST",body:JSON.stringify({destinations})})
    const {run:started}=await latest()
    if(!started || started.id!==id)throw new Error("Reopen Backup to check the latest progress.")
    setRun(started)
    setSaved(undefined)
    setMode("status")
  }
  const checking=!!run?.summary.audit_of
  const info=mode==="review"?plan:run?.summary
  const verified=mode==="status" && run?.state==="verified"
  const percent=run?Math.floor(run.completed*100/(2*run.summary.count)):0
  const rebuilding=!!info?.rebuild_of
  const fieldLabels=mode==="rebuild"?["","Surviving backup folder","Replacement destination"]:labels
  const locations=saved?.destinations || run?.summary.destinations
  const title=mode==="rebuild"?"Rebuild a copy":mode==="history"?"Backup history":mode==="audit"?"Check saved copies":mode==="form"?"Back up photos":mode==="review"?(rebuilding?"Review rebuild":"Review backup"):mode==="receipt"?"Verification receipt":
    verified && error?"Check primary copy":rebuilding?(verified?"Copy rebuilt":running?"Rebuilding copy":"Rebuild paused"):
    checking?(verified?"Both copies match":running?"Checking copies":"Check paused"):
    verified?"Backup verified":running?"Backing up photos":"Backup paused"
  async function usePrimary(){
    if(!verified || !run)return
    const {path}=await api<{path:string}>(`/backups/${run.id}/primary`,{method:"POST"})
    setOpen(false)
    if(onUsePrimary)onUsePrimary(path)
    else navigate("/import",{state:{backupPath:path}})
  }
  const receiptForFolder=folder && run?.state==="verified" &&
    [run.summary.source,...run.summary.destinations].some(path=>path.replace(/\/+$/,"")===folder.replace(/\/+$/,""))
  return <>
    <Button className="backup-launch" disabled={loadingLatest} aria-busy={loadingLatest} data-testid="open-backup" aria-label="Back up photos" title="Back up photos" onClick={show}>
      {running?<LoaderCircle size={16} className="motion-safe:animate-spin"/>:<ShieldCheck size={16}/>}
      <span>{running?percent+"%":run?.state==="paused"?"Paused":receiptForFolder?"Backup receipt":"Backup"}</span>
    </Button>
    {open && <Modal open title={title} testId="backup-dialog" onOpenChange={value=>{if(!busy)setOpen(value)}}
      footer={<div className="backup-footer">
        {error && <p role="alert">{error}</p>}
        {mode==="history" && <Button onClick={()=>setMode("status")}>Back to backup</Button>}
        {mode==="rebuild" && <>
          <Button disabled={busy} onClick={()=>{setError("");setMode(saved?"receipt":"status")}}>Back</Button>
          <Button variant="primary" disabled={busy||running||fields.slice(1).some(f=>!f.trim())}
            onClick={()=>void perform(()=>review())}>{busy?"Checking…":"Review rebuild"}</Button>
        </>}
        {mode==="audit" && <>
          <Button disabled={busy} onClick={()=>{setError("");setMode(saved?"receipt":"status")}}>Back</Button>
          <Button variant="primary" disabled={busy||running||fields.slice(1).some(f=>!f.trim())}
            onClick={()=>void perform(checkCopies)}>Verify both copies</Button>
        </>}
        {mode==="form" && <>
          {run && <Button variant="ghost" disabled={busy} onClick={()=>{setError("");setMode("status")}}>Latest backup</Button>}
          <Button disabled={busy} onClick={()=>setOpen(false)}>Cancel</Button>
          <Button variant="primary" disabled={busy||running||fields.some(f=>!f.trim())} onClick={()=>void perform(()=>review())}>{busy?"Checking…":"Review backup"}</Button>
        </>}
        {mode==="review" && <>
          <Button disabled={busy} onClick={()=>{setError("");setMode(rebuilding?"rebuild":"form")}}>Back</Button>
          <Button variant="primary" disabled={busy||running} onClick={()=>void perform(start)}>{rebuilding?"Rebuild and verify":"Copy and verify"}</Button>
        </>}
        {mode==="status" && run && (running?<>
          <Button disabled={busy} onClick={()=>void perform(async()=>{
            await api("/backups/"+run.id+"/pause",{method:"POST"})
          })}>Pause</Button>
          <Button variant="primary" onClick={()=>setOpen(false)}>Run in background</Button>
        </>:<>
          <Button disabled={busy} variant="ghost" onClick={()=>{setError("");setMode("history")}}>History</Button>
          <Button disabled={busy} variant="ghost" onClick={()=>configure()}>New backup</Button>
          {!verified && checking && <Button disabled={busy} onClick={setupRebuild}>Rebuild a copy</Button>}
          {rebuilding?(verified?null:<Button disabled={busy} onClick={setupRebuild}>Review and resume</Button>):checking?<Button disabled={busy} onClick={setupCheck}>Check again</Button>:
            <Button disabled={busy} onClick={()=>configure(run.summary.source,run.summary.destinations)}>{verified?"Check with card":"Review and resume"}</Button>}
          {verified && <Button variant="primary" disabled={busy||offline} onClick={()=>void perform(usePrimary)}>
            {busy?"Checking primary…":"Use primary copy"}
          </Button>}
          {!verified && <Button onClick={()=>setOpen(false)}>Close</Button>}
        </>)}
        {mode==="receipt" && (saved?<><Button onClick={()=>{setSaved(undefined);setMode("history")}}>Back to history</Button>
          <Button disabled={running} onClick={setupRebuild}>Rebuild a copy</Button>
          <Button variant="primary" disabled={running} onClick={setupCheck}>Check without card</Button></>:
          <Button onClick={()=>setMode("status")}>Back to backup</Button>)}
      </div>}>
      <div className="backup-content" data-mode={mode}>
        {offline && <p role="alert">Reconnecting to the local engine…</p>}
        {mode==="history"?<BackupHistory select={row=>{setSaved(row);setMode("receipt")}}/>:
          mode==="form" || mode==="audit" || mode==="rebuild"?<>
          {mode==="rebuild"?<>
            <p>Choose the folder containing <strong>{fields[0].split("/").pop()}</strong>. We’ll check it against the receipt, then copy only missing files to the replacement. The surviving copy stays read-only.</p>
            {locations && <div className="backup-controls">
              <span>Use saved location</span>
              {locations.map((path,i)=><Button key={path} title={path} size="sm" disabled={busy}
                aria-pressed={fields[1]===path} variant={fields[1]===path?"primary":"outline"}
                onClick={()=>change(1,path)}>{i?"Second":"Primary"}</Button>)}
            </div>}
          </>:
          mode==="audit"?<p>Choose the two folders containing <strong>{fields[0].split("/").pop()}</strong>. Each saved file will be checked against its receipt. No card is needed and nothing will be written to either folder.</p>:<p>Copy RAWs, all JPEGs and XMP sidecars to two folders. Both copies are checked against the originals. Hidden files and other formats are excluded.</p>}
          {fields.map((value,index)=>mode!=="form" && index===0 ? null : <div className="backup-field" key={index}>
            <label htmlFor={"backup-"+index}>{fieldLabels[index]}</label>
            <div>
              <FolderPath index={index} value={value} busy={busy} change={change}/>
              <Button disabled={busy} aria-label={"Browse "+fieldLabels[index]} onClick={()=>void perform(async()=>{
                const choice=await choosePhotoFolder(index === 0 || (mode==="rebuild" && index===1) ? "source" : index === 1 ? "primary" : "secondary")
                if(choice.path) change(index,choice.path)
              })}><FolderOpen size={15}/>Browse</Button>
            </div>
          </div>)}
        </>:mode==="receipt" && run?<>
          {saved && <div className="backup-overview"><div><strong>{saved.source.split("/").pop()}</strong>
            <p>{new Date(saved.finished).toLocaleString()}</p>
            {saved.destinations.map(path=><p key={path}>{path}</p>)}</div></div>}
          <Receipts id={saved?.id || run.id}/></>:info && <>
          <div className="backup-overview backup-summary">
            {verified && error?<TriangleAlert size={25}/>:verified?<CircleCheck size={25}/>:<ShieldCheck size={25}/>}
            <div><strong>{formatInt(info.count)} {info.count===1?"file":"files"} · {formatBytes(info.size)}</strong><p>{rebuilding?info.source.split("/").pop():info.source}</p></div>
          </div>
          {mode==="status" && running && <div className="backup-live">
            <progress aria-label="Backup progress" max={100} value={percent}/>
            <div>{percent}% · {run.message}</div>
          </div>}
          {mode==="status" && run?.state==="paused" && <p role="alert">{run.message} {checking?"Check both locations and try again.":"Existing copies will be rechecked."}</p>}
          <div className="backup-locations">
            {info.outputs.map((dest,index)=>{
              const label=rebuilding?(index?"Replacement":"Surviving copy"):index?"Second copy":"Primary copy"
              const volume=info.drive_check?.volumes[index]
              return <div className="backup-dest" key={index}>
                <span className="backup-icon"><HardDrive size={18} aria-hidden="true"/></span>
                <div className="backup-dest-details">
                  <div className="backup-dest-title">
                    <strong>{label}</strong>
                    {volume && <span title={volume}>{volume}</span>}
                  </div>
                  <p>{dest.path}</p>
                  {mode==="review" && <small>{rebuilding&&!index?"Read only":formatBytes(dest.bytes)+" to copy · "+formatBytes(dest.free)+" free"}{dest.existing>0?" · "+formatInt(dest.existing)+" to recheck":""}</small>}
                </div>
                {mode==="review" && <button type="button" className="backup-change" aria-label={"Change "+label.toLowerCase()}
                  disabled={busy} onClick={()=>void perform(()=>changeDestination(index))}>Change</button>}
              </div>
            })}
          </div>
          <DriveNotice plan={info} review={mode==="review"}/>
          {mode==="review" && <p>{info.ignored>0 && <>{formatInt(info.ignored)} {info.ignored===1?"unsupported file":"unsupported files"} excluded. </>}Existing files are checked and kept in place.</p>}
          {verified && run?.finished && <div className="backup-controls backup-verified">
            <small>{new Date(run.finished).toLocaleString()}</small>
            <Button disabled={busy} size="sm" onClick={setupRebuild}>Rebuild a copy</Button>
            {!checking && <Button disabled={busy} size="sm" onClick={setupCheck}>Check without card</Button>}
            <Button disabled={busy} size="sm" onClick={()=>{setError("");setMode("receipt")}}>View receipt</Button>
          </div>}
        </>}
      </div>
    </Modal>}
  </>
}
