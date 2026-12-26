import {useEffect,useState} from "react"
import {api} from "../lib/api.ts"
import {Modal} from "../components/ui/dialog.tsx"
import {Button} from "../components/ui/button.tsx"
import {Input} from "../components/ui/input.tsx"
import {ArrowRight} from "lucide-react"

type Plan = {state?:"ready"|"pending"|"done";token?:string;names?:[string,string][];sidecars?:number}

export function RenameOriginals({shoot,ids,close,refresh}:{shoot:string;ids:string[];close:()=>void;refresh:()=>Promise<void>}) {
  const [prefix,setPrefix]=useState("")
  const [start,setStart]=useState("1")
  const [plan,setPlan]=useState<Plan>()
  const [busy,setBusy]=useState(false)
  const [confirmed,setConfirmed]=useState(false)
  const [error,setError]=useState("")
  const url="/shoots/"+shoot+"/rename"
  useEffect(()=>{
    const controller=new AbortController()
    void api<Plan>(url,{method:"POST",signal:controller.signal,body:JSON.stringify({action:"status"})})
      .then(setPlan).catch(e=>{if(!controller.signal.aborted)setError(e.message)})
    return ()=>controller.abort()
  },[url])
  const undo=plan?.state==="done"
  const recover=plan?.state==="pending"
  const action=undo?"undo":recover?"recover":plan?.token?"apply":"preview"
  async function run(command:string){
    if(busy || (command!=="preview" && !confirmed))return
    setBusy(true)
    setError("")
    try{
      const next=await api<Plan>(url,{method:"POST",body:JSON.stringify({
        action:command,confirm:confirmed,token:plan?.token,ids,prefix,start:Number(start)
      })})
      if(command==="preview")setPlan(next)
      else {await refresh();close()}
    }catch(e){
      setError((e as Error).message)
      setConfirmed(false)
      try{setPlan(await api<Plan>(url,{method:"POST",body:JSON.stringify({action:"status"})}))}catch{setPlan(undefined)}
    }finally{setBusy(false)}
  }
  const labels={undo:"Undo rename",recover:"Restore names",apply:"Rename originals",preview:"Preview names"}
  return <Modal open title={recover?"Interrupted rename":undo?"Last rename":"Rename originals"}
    onOpenChange={open=>{if(!open&&!busy)close()}} testId="rename-originals"
    footer={<div className="flex flex-wrap gap-2">
      {undo && <Button size="sm" disabled={!confirmed||busy} onClick={()=>void run("keep")}>Keep names and clear undo</Button>}
      <Button size="sm" className="ml-auto" disabled={busy} onClick={close}>Cancel</Button>
      <Button size="sm" variant="primary" onClick={()=>void run(action)}
        disabled={busy||!plan||(action==="preview"? !prefix.trim()||!ids.length||!Number.isInteger(Number(start))||Number(start)<1:!confirmed)}>
        {busy?"Working…":labels[action]}</Button>
    </div>}>
    <div className="space-y-3 text-xs text-[var(--muted)]">
      {error && <p role="alert" className="text-[var(--warn)]">{error}</p>}
      {!plan && !error && <p>Checking previous names…</p>}
      {plan && !undo && !recover && <>
        <p>{ids.length} visible photos in catalog order. Use Export to name copies instead.</p>
        <div className="grid grid-cols-[2fr_1fr] gap-3">
          <label>Name<Input maxLength={48} disabled={busy} value={prefix} placeholder="Wedding" onChange={e=>{setPrefix(e.target.value);setPlan({});setConfirmed(false)}}/></label>
          <label>Start number<Input type="number" min={1} disabled={busy} value={start} onChange={e=>{setStart(e.target.value);setPlan({});setConfirmed(false)}}/></label>
        </div>
      </>}
      {plan?.names && <>
        <p>{plan.names.length} originals · {plan.sidecars} matching XMP files</p>
        <div className="max-h-[32vh] overflow-auto" tabIndex={0}>
          {plan.names.map(([a,b],i)=><div key={i} className="grid grid-cols-[1fr_auto_1fr] items-center gap-2 border-b border-[var(--line)] py-2 break-all">
            <span>{undo||recover?b:a}</span><ArrowRight size={13}/><span className="text-[var(--accent-tint)]">{undo||recover?a:b}</span>
          </div>)}
        </div>
        <p>Renaming files on disk can break links in Lightroom and other catalogs. Close those apps first. Studio—Y Photo updates its own links.</p>
        <label className="flex items-center gap-2 text-[var(--ink)]"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>
          I reviewed these names and have a backup.</label>
      </>}
    </div>
  </Modal>
}
