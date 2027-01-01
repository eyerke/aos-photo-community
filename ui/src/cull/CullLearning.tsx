import { useEffect, useState } from "react"
import { api, previewUrl } from "../lib/api.ts"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"

type State = {
  active: string; profiles: string[]; version: number; revision: string
  shoots: number; qualified: number; ready: boolean; undo: boolean
  counts: {kept:number; rejected:number; rated:number}
  examples: {id:string; filename:string}[]
  tags: Record<string,string>
}
type Preview = {
  token:string; decisions:number; replaces:boolean; shoots:number
  qualified:number; pairs:number; ready:boolean
}
const field = "min-w-0 max-w-full text-[var(--ink)] focus-visible:outline-offset-[-2px] rounded-lg border border-[var(--line)] bg-transparent px-2 py-2 text-[13px]"

export function CullLearning({sid,shoot,close}:{sid:string;shoot:string;close:()=>void}) {
  const [data,setData] = useState<State>()
  const [preview,setPreview] = useState<Preview>()
  const [name,setName] = useState("")
  const [creating,setCreating] = useState(false)
  const [tags,setTags] = useState<Record<string,string>>({})
  const [busy,setBusy] = useState(true)
  const [error,setError] = useState("")
  const [message,setMessage] = useState("")
  const [confirm,setConfirm] = useState<"reset"|"undo">()
  const path = `/shoots/${sid}/cull-learning`
  function update(next:State) {
    setData(next)
    setName(next.active)
    setCreating(!next.active)
    setPreview(undefined)
    setTags(next.tags)
    setConfirm(undefined)
  }
  useEffect(()=>{
    const controller = new AbortController()
    api<State>(path,{method:"POST",body:JSON.stringify({action:"inspect"}),signal:controller.signal})
      .then(next=>{if(!controller.signal.aborted) update(next)})
      .catch(e=>{if(!controller.signal.aborted) setError(e.message)})
      .finally(()=>{if(!controller.signal.aborted) setBusy(false)})
    return ()=>controller.abort()
  },[path])
  async function send(action:"preview"|"save"|"switch"|"reset"|"undo", target=name.trim()) {
    if (!data || busy) return
    setBusy(true)
    setError("")
    setMessage("")
    const request = {method:"POST",body:JSON.stringify({
      action,name:target,tags,revision:data.revision,token:preview?.token,confirm:action!=="preview"
    })}
    try {
      if (action==="preview") setPreview(await api<Preview>(path,request))
      else {
        update(await api<State>(path,request))
        setMessage(action==="save"?"Saved on this Mac. In Shortlist, open Options → Timeline → Personal timeline."
          :action==="undo"?"Previous version restored.":action==="reset"?"Profile removed. Your photos and flags are unchanged."
          :target?"Profile selected.":"Using the shared baseline.")
      }
    } catch(e) {
      setError(e instanceof Error?e.message:"Reopen learning to try again.")
    } finally {setBusy(false)}
  }
  const counts=data?.counts
  const reviewed=counts && counts.kept+counts.rejected+counts.rated>0
  return <Modal open title="Learn from this cull" focusTitle onOpenChange={open=>{if(!open&&!busy) close()}}
    onKeyDown={e=>e.stopPropagation()} footer={<div className="flex items-center justify-end gap-2">
      <Button disabled={busy} onClick={()=>{if(confirm)setConfirm(undefined);else if(preview)setPreview(undefined);else close()}}>
        {confirm?"Cancel":preview?"Back":"Done"}
      </Button>
      {confirm?<Button disabled={busy} variant={confirm==="reset"?"danger":"primary"} onClick={()=>void send(confirm)}>
        {confirm==="reset"?"Remove profile":"Restore version"}
      </Button>:preview?<Button disabled={busy} variant="primary" onClick={()=>void send("save")}>Save on this Mac</Button>:
        <Button disabled={busy||!reviewed||!name.trim()} variant="primary" onClick={()=>void send("preview")}>Preview learning</Button>}
    </div>}>
    <div className="space-y-4 px-1 text-[13px] leading-relaxed" aria-busy={busy}>
      {data && counts && <>
        <div>
          <div className="short-note">Culling beta · On this Mac</div>
          <h3 className="truncate text-base font-semibold text-[var(--ink)]">{shoot}</h3>
          <p>{counts.kept} flagged · {counts.rejected} rejected · {counts.rated} rated by you</p>
        </div>
        {confirm?<p>{confirm==="reset"?
          `Remove “${data.active}” and its saved learning history from this catalog? This cannot be undone. Your photos and decisions stay.`:
          `Restore the previous version of “${data.active}”? This replaces the latest learning update.`}</p>:
        preview?<div className="space-y-3" role="status">
          <h3 className="font-semibold">{preview.replaces?"Replace this shoot’s feedback":"Add this shoot"} · {name.trim()}</h3>
          <p>{preview.decisions} reviewed photos · {preview.pairs} informative bursts · {Object.keys(tags).length} tagged exceptions</p>
          <p>{preview.ready?"Personal timeline can compare nearby frames inside the same burst.":`Baseline ranking stays in place. ${preview.qualified} qualifying shoots so far. Learning needs at least two different days with ten informative bursts each and a shared preference.`}</p>
          <p className="short-note">Save local decision summaries, capture preferences and tags. No images leave your Mac. This selects the profile without changing any flags.</p>
        </div>:<>
          <fieldset className="space-y-3" disabled={busy}>
            {data.profiles.length>0 && <label className="flex items-center justify-between gap-3">Photographer
              <select className={field} value={creating?"new":"p"+data.active} onChange={e=>{
                const v=e.target.value
                setMessage("");setError("")
                if(v==="new"){setCreating(true);setName("");setTags({})}
                else void send("switch",v.slice(1))
              }}>
                <option value="p">Shared baseline</option>
                {data.profiles.map(p=><option key={p} value={"p"+p}>{p}</option>)}
                <option value="new">New profile…</option>
              </select>
            </label>}
            {creating?<label className="block">New culling profile
              <input className={field+" mt-1 block w-full"} placeholder="Photographer name" value={name} maxLength={48}
                onChange={e=>{setName(e.target.value);setError("")}}/>
            </label>:<div className="flex flex-wrap items-center gap-3">
              <span className="short-note mr-auto">Version {data.version} · {data.shoots} {data.shoots === 1 ? "shoot" : "shoots"} · {data.ready?"Ready":"Learning"}</span>
              {data.undo&&<button className="underline" onClick={()=>setConfirm("undo")}>Undo learning</button>}
              <button className="underline" onClick={()=>setConfirm("reset")}>Reset</button>
            </div>}
            <p className="short-note">{reviewed?"Only your decisions count. Unreviewed suggestions are ignored.":"Flag, reject or rate photos as you review. Nothing is learned until you choose to save."}</p>
            {data.examples.length>0 && <>
              <h3 className="font-semibold">Why did you keep {data.examples.length === 1 ? "this photo" : "these photos"}? <span className="short-note font-normal">Optional</span></h3>
              {data.examples.map(x=><label key={x.id} className="flex items-center gap-3">
                <img className="h-20 w-24 rounded-lg object-contain" alt="" src={previewUrl(x.id)}/>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs">{x.filename}</span>
                  <select className={field+" mt-1 w-full"} value={tags[x.id]??""} onChange={e=>{
                    const next={...tags}
                    if(e.target.value) next[x.id]=e.target.value
                    else delete next[x.id]
                    setTags(next)
                  }}>
                    <option value="">Use my decision</option>
                    <option value="motion">Intentional blur</option>
                    <option value="moment">Story moment</option>
                    <option value="expression">Expression</option>
                    <option value="ignore">Leave out of learning</option>
                  </select>
                </span>
              </label>)}
              <p className="short-note">Choose a reason to see similar exceptions in review. Tagged photos won’t affect ranking.</p>
            </>}
          </fieldset>
        </>}
      </>}
      {busy && <p role="status">Checking local decisions…</p>}
      {message&&<p role="status">{message}</p>}
      {error&&<p role="alert">{error}</p>}
    </div>
  </Modal>
}
