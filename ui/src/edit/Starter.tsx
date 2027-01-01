import { useCallback, useEffect, useRef, useState } from "react"
import { ArrowLeft, Check, Columns2, RotateCcw } from "lucide-react"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { JobProgress } from "../components/JobProgress.tsx"
import { api, cancelJob, waitJob, type Frame, type Job } from "../lib/api.ts"
import { styleExamples } from "./styleExamples.ts"
import "../styles/starter.css"

export type StarterScope = {frames:Frame[]; focus:string; ids:string[]}
const looks:Record<string,string> = {natural:"Natural","clean-editorial":"Clean Editorial","warm-film":"Warm Film"}
const axes:Record<string,string> = {Contrast2012:"Contrast", Vibrance:"Vibrance",Texture:"Texture"}
type Changes = Record<string,number>
type Version = {id:number; model:string; preset:string; created:string; changes:Changes; evidence:{vote:number}[]}
type Preferences = {revision:number; active:number|null; versions:Version[]}
type Batch = {frames:string[]; token:string; preset:string; changes:Changes; version?:number}
type State = {preferences:Preferences; batch?:Batch; job?:Job}
type Proof = {
  images:Record<string,{original:string;result:string}>
  samples:string[]; frames:string[]; revision:number; scope:string; token:string
  changes:Changes; excluded:Record<string,number>; model:string
}
type Pair = {a:Proof; b:Proof}
type Props = {
  shoot:string; scope?:StarterScope; disabled:boolean; visible:boolean; close:()=>void
  busy:(on:boolean)=>void; changed:(ids:string[],undo:boolean)=>Promise<void>; finish:(ids:string[])=>void
}
function post<T>(path:string, data:object, signal?:AbortSignal) {
  return api<T>(path,{method:"POST",body:JSON.stringify(data),signal})
}
function label(n:number) {return n.toLocaleString()+(n===1?" photo":" photos")}
function detail(changes:Changes) {
  return Object.entries(changes).map(([k,v])=>axes[k]+" "+(v>0?"+":"")+v).join(", ")
}
function message(e:unknown) {return e instanceof Error ? e.message : "Check the local engine and try again."}

export function Starter({shoot,scope,disabled,visible,close,busy,changed,finish}:Props) {
  const path="/shoots/"+shoot+"/first-edit"
  const [state,setState]=useState<State>()
  const [job,setJob]=useState<Job>()
  const [error,fail]=useState("")
  const [undo,confirmUndo]=useState(false)
  const [reset,confirmReset]=useState(false)
  const pending=useRef(false)
  const lifetime=useRef<AbortController|null>(null)
  const onChange=useRef(changed)
  useEffect(()=>{onChange.current=changed})
  const batch=state?.batch
  const preferences=state?.preferences

  const watch=useCallback(async(id:string,signal:AbortSignal)=>{
    const done=await waitJob(id,setJob,signal)
    if(signal.aborted)return
    const next=await api<State>(path,{signal})
    setState(next)
    await onChange.current((done.result as {batch:Batch}).batch.frames,false)
  },[path])
  useEffect(()=>{
    const controller=new AbortController()
    lifetime.current=controller
    const {signal}=controller
    void api<State>(path,{signal}).then(async next=>{
      if(signal.aborted)return
      setState(next)
      if(next.job?.status==="error")fail(next.job.message || "Compare again to retry.")
      if(next.job?.status==="running"){
        busy(true)
        try {await watch(next.job.id,signal)}
        finally {if(!signal.aborted){busy(false);setJob(undefined)}}
      }
    }).catch(e=>{if(!signal.aborted)fail(message(e))})
    return ()=>controller.abort()
  },[busy,path,watch])

  async function change(action:"apply"|"undo"|"reset",proof?:Proof) {
    const signal=lifetime.current?.signal
    if(!signal || signal.aborted || pending.current || disabled)return
    pending.current=true
    busy(true)
    fail("")
    try {
      if(action==="apply" && proof){
        const {job_id}=await post<{job_id:string}>(path+"/apply",{
          approve:true,token:proof.token,frame_ids:proof.frames
        },signal)
        close()
        await watch(job_id,signal)
      }else if(action==="undo" && batch){
        await post(path+"/undo",{token:batch.token},signal)
        confirmUndo(false)
        setState(await api<State>(path,{signal}))
        await onChange.current(batch.frames,true)
      }else if(action==="reset" && preferences){
        const saved=await post<Preferences>(path+"/preferences",{action:"reset",approve:true,revision:preferences.revision},signal)
        setState(s=>s && {...s,preferences:saved})
        confirmReset(false)
      }
    }catch(e){
      if(!signal.aborted){
        close()
        confirmUndo(false)
        confirmReset(false)
        fail(message(e))
        try {setState(await api<State>(path,{signal}))}catch{/* Keep the original failure visible. */}
      }
    }finally{
      pending.current=false
      if(!signal.aborted){busy(false);setJob(undefined)}
    }
  }
  return <>
    {scope && !job && <Compare path={path} scope={scope} saved={preferences} close={close}
      disabled={disabled} apply={proof=>void change("apply",proof)}
      update={preferences=>setState(s=>s && {...s,preferences})}/>}
    {job && <JobProgress job={job} testId="starter-job" onCancel={()=>void cancelJob(job.id).catch(e=>fail(message(e)))}/>}
    {error && <div role="alert" className="starter-issue">{error} <button onClick={()=>fail("")}>Dismiss</button></div>}
    {visible && batch && !job && <section className="starter-receipt" data-testid="starter-batch">
      <strong>Last batch · {looks[batch.preset.split("@")[0]]} · {label(batch.frames.length)}</strong>
      {batch.version && <span>Version {batch.version} · {detail(batch.changes)}</span>}
      <div>
        <button disabled={disabled} onClick={()=>finish(batch.frames)}>Finish in Lightroom…</button>
        <button disabled={disabled} onClick={()=>confirmUndo(true)}>Undo batch…</button>
      </div>
    </section>}
    {visible && preferences?.active && !job && <button className="starter-reset" disabled={disabled}
      onClick={()=>confirmReset(true)}>Saved preference · v{preferences.active} · Reset…</button>}
    {(undo || reset) && <Modal open focusTitle title={undo?"Undo the last batch?":"Reset your preference?"}
      onOpenChange={open=>{if(!open && !disabled){confirmUndo(false);confirmReset(false)}}}
      footer={<div className="starter-actions"><Button disabled={disabled} onClick={()=>{confirmUndo(false);confirmReset(false)}}>Cancel</Button>
        <Button variant="primary" disabled={disabled} onClick={()=>void change(undo?"undo":"reset")}>{undo?"Undo batch":"Reset preference"}</Button></div>}>
      {undo ? "Return "+label(batch?.frames.length??0)+" to their starting state. If any have newer edits the whole batch stays put. Flags and exported XMPs stay unchanged."
        : "Turn off the saved preference on this Mac. Existing edits stay as they are. Earlier versions remain available to preview and restore."}
    </Modal>}
  </>
}

type CompareProps = {path:string;scope:StarterScope;saved?:Preferences;disabled:boolean;close:()=>void;
  apply:(proof:Proof)=>void;update:(saved:Preferences)=>void}
function Compare({path,scope,saved,disabled,close,apply,update}:CompareProps) {
  const [selection]=useState(()=>{
    const wanted=new Set(scope.ids)
    const frames=scope.frames.filter(f=>wanted.has(f.id))
    const candidates=frames.filter(f=>!f.has_edit && !f.preview_only)
    return {frames:new Map(frames.map(f=>[f.id,f])), ids:scope.ids,
      samples:styleExamples(candidates.length?candidates:frames,scope.focus)}
  })
  const [left,setLeft]=useState("natural")
  const [right,setRight]=useState("clean-editorial")
  const [pair,setPair]=useState<Pair>()
  const [partial,setPartial]=useState<Proof>()
  const retained=useRef<Record<string,Proof>>({})
  const [chosen,choose]=useState<{style:string;proof:Proof;version?:Version;proposal?:boolean}>()
  const [axis,setAxis]=useState("")
  const [votes,vote]=useState<Record<string,number>>({})
  const [index,move]=useState(0)
  const [error,fail]=useState("")
  const [loading,setLoading]=useState(true)
  const [saving,setSaving]=useState(false)
  const [retry,reload]=useState(0)
  const request=useRef<AbortController|null>(null)
  const [info,notify]=useState("")
  const photo=(pair?.a ?? partial)?.samples[index]
  const frame=photo ? selection.frames.get(photo) : undefined
  const current=chosen?.proof ?? pair?.a
  const preview=useCallback((style:string, options:object, signal:AbortSignal)=>post<Proof>(path+"/preview",{
    frame_ids:selection.ids,samples:selection.samples,style,...options
  },signal),[path,selection])
  const frozen=disabled || saving
  const comparing=!chosen || !!axis

  function prepare(){
    request.current?.abort()
    setLoading(true)
    setPair(undefined)
    setPartial(undefined)
    retained.current={}
    fail("")
    notify("")
    move(0)
  }
  const style=chosen?.style
  useEffect(()=>{
    if(!comparing)return
    const control=new AbortController()
    request.current=control
    const {signal}=control
    async function load(){
      // Retain just the unchanged side of a look switch. The new render
      // has to agree on scope and revision, and apply rechecks both.
      const keep=retained.current
      const a=keep[left] ?? await preview(style||left,axis?{mode:"less",axis,consent:true}:{scope:keep[right]?.scope},signal)
      if(signal.aborted)return
      setPartial(a)
      const b=keep[right] ?? await preview(style||right,{scope:a.scope,...(axis?{mode:"more",axis,consent:true}:{})},signal)
      if(signal.aborted)return
      if(a.revision!==b.revision || a.samples.join()!==b.samples.join())throw new Error("The selection changed. Compare again.")
      setPair({a,b})
    }
    void load().catch(e=>{if(!signal.aborted)fail(message(e))}).finally(()=>{if(!signal.aborted)setLoading(false)})
    return ()=>control.abort()
  },[axis,left,right,retry,comparing,preview,style])
  useEffect(()=>()=>request.current?.abort(),[])

  function back(){
    prepare()
    choose(undefined)
    setAxis("")
    vote({})
    reload(x=>x+1)
  }
  async function showVersion(version?:Version, preferences=saved){
    if(!pair || !preferences)return
    const style=version?.preset.split("@")[0] || chosen?.style
    if(!style)return
    const control=new AbortController()
    request.current=control
    setLoading(true)
    fail("")
    try {
      const proof=await preview(style,version?{mode:"saved",version:version.id,scope:pair.a.scope}
        :{mode:"proposal",axis,votes,less:pair.a.token,more:pair.b.token,scope:pair.a.scope,consent:true},control.signal)
      if(control.signal.aborted)return
      if(proof.revision!==preferences.revision)throw new Error("Your preferences changed. Reopen this comparison.")
      choose({proof,style,version,proposal:!version})
      setAxis("")
    }catch(e){if(!control.signal.aborted)fail(message(e))}
    finally{if(!control.signal.aborted)setLoading(false)}
  }
  async function save(){
    if(!chosen || saving)return
    setSaving(true)
    fail("")
    try{
      const next=await post<Preferences>(path+"/preferences",{action:chosen.proposal?"save":"restore",
        token:chosen.proof.token,revision:chosen.proof.revision,approve:true})
      update(next)
      notify("Version "+next.active+" saved on this Mac. Review it before applying.")
      await showVersion(next.versions.find(v=>v.id===next.active),next)
    }catch(e){fail(message(e))}
    finally{setSaving(false)}
  }
  function selectLook(value:string, side:number){
    prepare()
    if(pair)retained.current={[left]:pair.a,[right]:pair.b}
    if(side){
      if(left===value)setLeft(right)
      setRight(value)
    }else{
      if(right===value)setRight(left)
      setLeft(value)
    }
  }
  const title=axis?"Compare "+axes[axis].toLowerCase():chosen?"Review your edit":"Compare AI edits"
  const ready=!loading && pair && photo && (!chosen || chosen.proof.revision===saved?.revision)
  const version=chosen?.version
  return <Modal open xl focusTitle testId="starter-compare" title={title} onOpenChange={open=>{if(!open && !frozen)close()}}
    onKeyDown={e=>{if(e.repeat && e.key==="Enter")e.preventDefault()}}
    footer={<div className="starter-actions">
      <Button variant="ghost" disabled={frozen} onClick={close}>{chosen?"Cancel":"Neither"}</Button>
      {chosen && <Button size="sm" variant="ghost" disabled={frozen} onClick={back}><ArrowLeft size={14}/>Looks</Button>}
      {axis ? <span>Preview only</span>
        : chosen ? <Button data-testid="apply-starter" variant="primary" disabled={!ready || frozen}
          onClick={()=>apply(chosen.proof)}>Edit {label(chosen.proof.frames.length)}</Button>
        : <span>{current ? label(current.frames.length)+" eligible" : "Preview only"}</span>}
    </div>}>
    <div className="starter-body">
      <div className="starter-line">
        <span>{frame ? frame.filename+" · "+(index+1)+" of "+(pair?.a ?? partial)?.samples.length : "Choosing examples from this shoot"}</span>
        {!chosen && !!saved?.versions.length && <select aria-label="Preview saved preference" value="" disabled={!ready || frozen}
          onChange={event=>void showVersion(saved.versions.find(v=>v.id===Number(event.target.value)))}>
          <option disabled value="">Saved preferences</option>
          {saved.versions.slice().reverse().map(v=><option key={v.id} value={v.id}>
            {v.id===saved.active?"Current · ":""}v{v.id} · {looks[v.preset.split("@")[0]]} · {detail(v.changes)}
          </option>)}
        </select>}
      </div>
      {axis && <p>Only {axes[axis].toLowerCase()} changes. Compare two or more groups. Neither skips this example.</p>}
      <div className="starter-pair" aria-busy={loading}>
        {[0,1].map(side=>{
          const style=side?right:left
          const proof=side?pair?.b:pair?.a ?? partial
          const src=photo && (comparing ? proof?.images[photo].result :
            side?chosen.proof.images[photo]?.result:chosen.proof.images[photo]?.original)
          const caption=axis ? (side?"More ":"Less ")+axes[axis].toLowerCase() :
            chosen ? (side?looks[chosen.style]:"Original") : looks[style]
          return <div key={side}>
            {!chosen ? <select disabled={frozen} value={style} onChange={e=>selectLook(e.target.value,side)}
              aria-label={side?"Right look":"Left look"}>{Object.entries(looks).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select>
              : <strong>{caption}</strong>}
            <div className="starter-mat">{src ? <img src={src} alt={caption+" · "+frame?.filename}/> :
              loading && <span>Developing {caption}…</span>}</div>
            {!chosen && <Button size="sm" disabled={!ready || frozen} onClick={()=>{if(proof)choose({style,proof})}}>Choose {looks[style]}</Button>}
          </div>
        })}
      </div>
      {loading && <p role="status">Developing examples locally…</p>}
      {error && <p className="starter-issue" role="alert">{error} <button onClick={back}>Start again</button></p>}
      {info && <p role="status">{info}</p>}
      {axis && photo && <div className="starter-votes">
        {[-1,0,1].map((value,i)=><Button size="sm" key={value} disabled={!ready || frozen} aria-pressed={votes[photo]===value}
          onClick={()=>{fail(""); vote(v=>({...v,[photo]:value}))}}>{["Less","Neither","More"][i]}</Button>)}
      </div>}
      {axis && <div className="starter-votes">
        <Button variant="primary" disabled={!ready || frozen} onClick={()=>void showVersion()}>Preview change</Button>
      </div>}
      {pair && <div className="starter-strip" role="group" aria-label="Preview examples">
        {pair.a.samples.map((id,i)=><button key={id} disabled={frozen || loading} aria-pressed={i===index} aria-label={"Example "+(i+1)+" · "+selection.frames.get(id)?.filename}
          onClick={()=>move(i)}><img src={pair.a.images[id].original} alt=""/>{axis && id in votes && <Check size={14}/>}</button>)}
      </div>}
      {chosen && !axis && !chosen.proposal && !version && chosen.proof.samples.length>=2 && <div className="starter-options">
        <span>Optional · Compare one preference locally</span>
        {Object.entries(axes).map(([id,name])=><Button size="sm" key={id} disabled={frozen || !ready}
          onClick={()=>{prepare();vote({});setAxis(id)}}><Columns2 size={13}/>{name}</Button>)}
      </div>}
      {chosen && !axis && (chosen.proposal || version) && <div className="starter-options">
        <span>{version?"v"+version.id+" · "+new Date(version.created).toLocaleDateString():"This shoot only"} · {detail(chosen.proof.changes)}
          {" · "}{version?version.evidence.filter(v=>v.vote).length:Object.values(votes).filter(Boolean).length} choices
          {version?" · "+version.model:" · limited evidence"}</span>
        {(chosen.proposal || saved?.active!==version?.id) && <Button disabled={frozen || !ready} onClick={()=>void save()}>
          <RotateCcw size={14}/>{chosen.proposal?"Approve & save on this Mac":"Restore version "+version?.id}</Button>}
      </div>}
      {current && <details className="starter-scope">
        <summary>{label(current.frames.length)} to edit{Object.entries(current.excluded).map(([reason,n])=>" · "+n+" skipped ("+reason.toLowerCase()+")")}</summary>
        <div>{current.frames.map(id=><p key={id}>{selection.frames.get(id)?.filename}</p>)}</div>
      </details>}
      <p>{axis?"Choices stay in this preview until you approve a version.":chosen?.proposal ?
        "Saving stores these choices locally for future previews. You can restore or reset them. Editing alone saves no preference.":
        "No training. Originals and sidecars stay untouched. Review before sending edits to Lightroom."}</p>
    </div>
  </Modal>
}
