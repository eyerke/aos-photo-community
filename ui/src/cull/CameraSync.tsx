import {useEffect, useMemo, useState} from "react"
import {api, previewUrl, type Frame} from "../lib/api.ts"
import {Modal} from "../components/ui/dialog.tsx"
import {Button} from "../components/ui/button.tsx"
import {CaptureTimeCheck} from "./CaptureTimeCheck.tsx"

type Camera = {id:string;model:string;identified:boolean;count:number;ids:string[]}
type Report = {revision:string;undo:boolean;cameras:Camera[];reference:string;other:string
  matches?:number;warnings?:{camera:string}[];end?:number|null;proposal:number|null;pairs:{reference:string;other:string}[]}

export function CameraSync({shoot,frames,close,refresh}:{shoot:string;frames:Frame[];close:()=>void;refresh:()=>Promise<void>}) {
  const [report,setReport]=useState<Report>()
  const [checking,check]=useState(false)
  const [pair,setPair]=useState(["",""])
  const [drift,setDrift]=useState(false)
  const [seconds,setSeconds]=useState("")
  const [error,setError]=useState("")
  const [busy,setBusy]=useState(false)
  const [choice,setChoice]=useState<string[]>([])
  const [confirmed,setConfirmed]=useState(false)
  const byId=useMemo(()=>new Map(frames.map(f=>[f.id,f])),[frames])
  const url="/shoots/"+shoot+"/clocks"
  useEffect(()=>{
    const controller=new AbortController()
    const {signal}=controller
    void api<Report>(url,{method:"POST",signal,body:JSON.stringify({reference:choice[0],other:choice[1]})})
      .then(r=>{
        if(signal.aborted)return
        setReport(r)
        setDrift(r.end!=null)
        setSeconds(r.proposal===null?"":String(r.proposal))
        setPair([r.reference,r.other].map((id,i)=> (i?r.pairs[0]?.other:r.pairs[0]?.reference) || r.cameras.find(c=>c.id===id)?.ids[0] || ""))
      }).catch(e=>{if(!signal.aborted)setError(e.message)})
    return ()=>controller.abort()
  },[url,choice])
  const cameras=report?.cameras || []
  const selected=[report?.reference,report?.other].map(id=>cameras.find(c=>c.id===id))
  const valid=seconds.trim()!=="" && Number.isInteger(Number(seconds)) && Math.abs(Number(seconds))<=86400
  const times=pair.map(id=>byId.get(id)?.captured_at || "")
  // A timezone-free camera clock is a wall time, independent of the Mac's DST.
  const ticks=times.map(t=>Date.parse(/[Zz]|[+-]\d\d:\d\d$/.test(t)?t:t+"Z"))
  const difference=Math.round((ticks[0]-ticks[1])/1000)
  async function save(undo:boolean){
    if(!report || busy)return
    setBusy(true)
    setError("")
    try {
      await api(url,{method:"POST",body:JSON.stringify({action:"apply",revision:report.revision,undo,
        reference:report.reference,other:report.other,seconds:Number(seconds),end:drift?report.end:undefined})})
      await refresh()
      close()
    }catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  const ready=report && cameras.length>1
  return <Modal open wide title="Sync camera clocks" testId="camera-sync" onOpenChange={open=>{if(!open&&!busy)close()}}
    footer={<div className="flex flex-wrap items-center gap-2">
      {report?.undo && <Button size="sm" disabled={busy} onClick={()=>void save(true)}>Undo last sync</Button>}
      <Button size="sm" className="ml-auto" disabled={busy} onClick={close}>Cancel</Button>
      {ready && <Button size="sm" variant="primary" disabled={busy||!valid||!confirmed} onClick={()=>void save(false)}>
        {busy?"Saving…":"Sync "+selected[1]?.count+(selected[1]?.count===1?" photo":" photos")}</Button>}
    </div>}>
    {error && <p role="alert" className="text-[var(--warn)]">{error}</p>}
    {!report && !error && <p role="status">Matching moments on this Mac…</p>}
    {report && !ready && <p>Two distinct camera bodies are needed. If serial numbers are unavailable, photos are grouped by model.</p>}
    {!!report?.warnings?.length && <div className="mb-3 space-y-2 text-sm">
      <p role="status">Time jumps within a file sequence may split bursts. A whole-camera shift would leave those gaps in place.</p>
      <Button size="sm" disabled={busy} onClick={()=>check(true)}>Inspect time jumps</Button>
      {checking && <CaptureTimeCheck sid={shoot} close={()=>check(false)}/>}
    </div>}
    {ready && <fieldset disabled={busy} className="clock-panel space-y-3 text-xs text-[var(--muted)]">
      <p role="status">{report.warnings?.length ? "No automatic correction suggested. Verify each camera before adjusting it." :
        report.proposal!==null ? "AI suggestion from "+(report.matches??report.pairs.length)+" matching moments. Review before syncing." :
        report.pairs.length ? "Similar scenes found. Use the pair only if both cameras captured the same instant." :
        "No reliable match. Choose two photos from the same instant or enter a known correction."}</p>
      <div className="grid grid-cols-2 gap-3">
        {selected.map((camera,i)=>camera && <div className="clock-camera min-w-0 space-y-2" key={i}>
          <label>{i?"Adjust":"Reference"}
            <select className="studio-input mt-1 w-full" value={camera.id} onChange={e=>{
              const next=e.target.value
              const opposite=selected[1-i]?.id===next ? camera.id : selected[1-i]!.id
              setError("")
              setConfirmed(false)
              setReport(undefined)
              setChoice(i?[opposite,next]:[next,opposite])
            }}>
              {cameras.map((c,n)=><option key={c.id} value={c.id}>{c.model} · Body {n+1} ({c.count})</option>)}
            </select>
          </label>
          {pair[i] && <img alt={byId.get(pair[i])?.filename} src={previewUrl(pair[i])} className="h-[min(23vh,220px)] w-full rounded-lg bg-black object-contain"/>}
          <select aria-label={i?"Camera photo":"Reference photo"} className="studio-input w-full" value={pair[i]}
            onChange={e=>{setPair(pair.map((v,n)=>n===i?e.target.value:v));setSeconds("");setDrift(false);setConfirmed(false)}}>
            {camera.ids.map(id=><option key={id} value={id}>{byId.get(id)?.filename}</option>)}
          </select>
          <div className="num">{times[i].replace("T"," ") || "No timestamp"}</div>
        </div>)}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {report.pairs.length>1 && report.pairs.map((p,i)=><Button key={p.reference} size="sm" aria-pressed={pair[0]===p.reference&&pair[1]===p.other}
          onClick={()=>{setPair([p.reference,p.other]);setDrift(report.end!=null);setSeconds(report.proposal===null?"":String(report.proposal));setConfirmed(false)}}>Pair {i+1}</Button>)}
        {Math.abs(difference)<=86400 && <Button size="sm" onClick={()=>{setDrift(false);setSeconds(String(difference));setConfirmed(false)}}>Use pair ({difference>0?"+":""}{difference} s)</Button>}
      </div>
      {report.end!=null && <label className="flex items-center gap-2 text-[var(--accent-tint)]">
        <input type="checkbox" checked={drift} onChange={e=>{setDrift(e.target.checked);setSeconds(String(report.proposal));setConfirmed(false)}}/>
        Correct clock drift from {report.proposal} s at the start to {report.end} s at the end
      </label>}
      <label className="flex flex-wrap items-center gap-2">{drift?"Starting correction in seconds":"Correction in seconds"}
        <input aria-label="Correction in seconds" disabled={drift} placeholder="± sec" className="studio-input w-24" type="number" min="-86400" max="86400" value={seconds} onChange={e=>{setDrift(false);setSeconds(e.target.value);setConfirmed(false)}}/>
        {valid && !drift && Number.isFinite(ticks[1]) && <span className="num text-[var(--accent-tint)]">→ {new Date(ticks[1]+Number(seconds)*1000).toISOString().slice(0,19).replace("T"," ")}</span>}
      </label>
      {!valid && seconds && <p role="alert">Enter whole seconds within one day.</p>}
      <label className="flex items-center gap-2 text-[var(--ink)]"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>
        {selected.some(c=>!c?.identified)?"I verified the correction and that each model represents one camera.":"I verified the camera and correction."}</label>
      <p>Changes catalog order and export numbering. Original files and EXIF stay intact.</p>
    </fieldset>}
  </Modal>
}
