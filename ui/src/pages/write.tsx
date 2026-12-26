import "../styles/sidecars.css"
import { ArrowLeft, Check, Copy, FileCheck2, Folder, Images, Search, TriangleAlert } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { Link, useLocation, useParams } from "react-router-dom"
import { Button } from "../components/ui/button.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { api, previewUrl } from "../lib/api.ts"
import { copy } from "../copy.ts"

type Item = {
  id:string; filename:string; staged:string; beside:string
  revision?:string; existing:boolean; conflict:boolean; offline:boolean
}
type Plan = {
  items:Item[]; backup_location:string; staging_location:string; process_version:string
  catalog_newer_warning?:boolean; skipped_unedited:number; pv_warnings:number
}
type Result = {
  files:string[]; failures:{frame_id:string; error:string}[]
  fields_added?:number; keywords_added?:number
  clamped?:{frame_id:string}[]
}

const fields = [
  ["creator","Creator",256],["rights","Copyright",512],["title","Title",256],
  ["city","City",128],["caption","Caption",4000],["keywords","Keywords",2048],
] as const

export default function WritePage() {
  const {shootId} = useParams()
  const {state} = useLocation()
  return <WriteShoot key={shootId} base={"/shoots/"+shootId} initial={state?.selection} active={state?.activeId}/>
}

function WriteShoot({base,initial,active}:{base:string;initial?:string[];active?:string}) {
  const [plan,setPlan] = useState<Plan>()
  const [attempt,setAttempt] = useState(0)
  const [selected,setSelected] = useState(new Set<string>())
  const [beside,setBeside] = useState(false)
  const [confirmed,confirm] = useState(false)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  const [result,setResult] = useState<Result>()
  const [query,setQuery] = useState("")
  const [limit,setLimit] = useState(60)
  const [copied,setCopied] = useState("")
  const [failedOnly,setFailedOnly] = useState(false)
  const [template,setTemplate] = useState<Record<string,string>>({})
  const metadata = Object.fromEntries(Object.entries(template).filter(([,value])=>value.trim()))
  const count = Object.keys(metadata).length
  const lock = useRef(false)
  const back = base+"/edit"+(active?"/"+active:"")
  useEffect(()=>{
    const request = new AbortController()
    api<Plan>(base+"/write-plan",{method:"POST",signal:request.signal}).then(data=>{
      if(request.signal.aborted) return
      if(!Array.isArray(data.items)) throw new Error("Restart AOS Photo to load the updated engine.")
      const wanted = initial?.length ? new Set(initial) : null
      setSelected(new Set(data.items.filter(item=>!wanted || wanted.has(item.id)).map(item=>item.id)))
      setPlan(data)
    }).catch(err=>{if(!request.signal.aborted) setError(err.message || copy["E-WRT-01"])})
    return ()=>request.abort()
  },[attempt,base,initial])

  function reload() {
    setTemplate({})
    setFailedOnly(false)
    setResult(undefined)
    setPlan(undefined)
    setBeside(false)
    confirm(false)
    setError("")
    setQuery("")
    setCopied("")
    setAttempt(n=>n+1)
  }

  async function write(ids:string[]) {
    if(!ids.length || lock.current) return
    lock.current=true
    setBusy(true)
    setError("")
    try {
      let revisions: Record<string,string> | undefined
      if(beside) {
        const latest = await api<Plan>(base+"/write-plan",{method:"POST"})
        const byId = new Map(latest.items.map(item=>[item.id,item]))
        const previous = new Map(plan?.items.map(item=>[item.id,item]))
        if(ids.some(id=>{
          const item = byId.get(id)
          const old = previous.get(id)
          return !item || !old || item.offline || item.conflict || item.existing!==old.existing || item.beside!==old.beside || item.revision!==old.revision
        })) throw new Error("The destination changed. Refresh the plan before writing.")
        if (ids.every(id=>previous.get(id)?.revision)) {
          revisions = Object.fromEntries(ids.map(id=>[id,previous.get(id)!.revision!]))
        }
      }
      const response = await api<Result>(base+"/write-xmp",{
        method:"POST",body:JSON.stringify({beside,frame_ids:ids,revisions,metadata:count?metadata:undefined}),
      })
      if(response.files.length+response.failures.length!==ids.length) throw new Error("The engine couldn’t confirm every file. Check the destination before retrying.")
      setFailedOnly(!!response.failures.length)
      setQuery("")
      setLimit(60)
      setResult(prev=>({
        files:[...(prev?.files??[]),...response.files],
        clamped:[...(prev?.clamped??[]),...(response.clamped??[])],
        fields_added:(prev?.fields_added??0)+(response.fields_added??0),
        keywords_added:(prev?.keywords_added??0)+(response.keywords_added??0),
        failures:response.failures,
      }))
    } catch(err) {
      setError(err instanceof Error?err.message:copy["E-WRT-01"])
    } finally {setBusy(false);lock.current=false}
  }

  function pathRow(path:string) {
    return <div className="xmp-path"><span>{path}</span>
      <button type="button" aria-label={"Copy "+path} onClick={async()=>{
        try {await navigator.clipboard.writeText(path);setCopied(path)}
        catch {setError("Select the path to copy it manually.")}
      }}>{copied===path?<Check size={15}/>:<Copy size={15}/>}</button>
    </div>
  }

  if (!plan) return <div className="light-state" data-testid="write-loading">
    {error ? <><p data-testid="write-error" role="alert">{error}</p><Button onClick={reload}>Retry</Button></> :
      <p role="status">Checking photos and existing sidecars…</p>}
    <Link to={back}>Return to editor</Link>
  </div>
  const items = plan.items
  const chosen = items.filter(item=>selected.has(item.id))
  const term = query.trim().toLowerCase()
  const failures = new Map(result?.failures.map(f=>[f.frame_id,f.error]))
  const visible = (result?chosen:items).filter(item=>(!failedOnly || failures.has(item.id)) && item.filename.toLowerCase().includes(term))
  const blocked = beside && chosen.some(item=>item.conflict || item.offline)
  const existing = chosen.filter(item=>item.existing).length
  const frozen = !!result || busy
  const label = beside?"Beside originals":"Staging folder"
  const warning = beside && (!!existing || plan.catalog_newer_warning)
  function update(ids:Set<string>) {
    setSelected(ids)
    confirm(false)
    setError("")
  }

  return <div className="xmp-page" data-testid="write-page">
    <Link className="xmp-back" to={back}><ArrowLeft size={14}/>Editor</Link>
    <h1>Write to Lightroom</h1>
    <p>Save edits as XMP sidecars. Original photos stay unchanged.</p>
    <div className="xmp-grid">
      <section>
        <div className="xmp-head"><h2>{result?"Delivery receipt":"Edited photos"}</h2>
          <span>{chosen.length} of {items.length} selected</span>
          {failures.size>0 && <button onClick={()=>setFailedOnly(!failedOnly)}>{failedOnly?"Show all":"Failures only"}</button>}
          {!frozen && !!items.length && <button onClick={()=>update(new Set(selected.size===items.length?[]:items.map(item=>item.id)))}>
            {selected.size===items.length?"Clear all":"Select all"}</button>}
        </div>
        {!!plan.skipped_unedited && <p>{plan.skipped_unedited} unedited photos excluded</p>}
        {items.length>0 ? <label className="xmp-search"><Search size={14}/><input type="search" aria-label="Find photo" placeholder="Find a filename" value={query}
          onChange={e=>{setQuery(e.target.value);setLimit(60)}}/></label> :
          <p data-testid="write-empty">Edit a photo first to create a sidecar.</p>}
        <div className="xmp-list" data-testid="xmp-files">
          {visible.slice(0,limit).map(item=>{
            const dest = beside?item.beside:item.staged
            const display = !beside ? dest.slice(plan.staging_location.length+1) : dest.split("/").slice(-2).join("/")
            const problem = failures.get(item.id) || (beside && (item.conflict?"Shared destination":item.offline?"Original offline":""))
            return <label key={item.id} data-selected={selected.has(item.id)}>
              {!result && <input type="checkbox" aria-label={item.filename} checked={selected.has(item.id)} disabled={busy} onChange={e=>{
                const next = new Set(selected)
                if(e.target.checked) next.add(item.id)
                else next.delete(item.id)
                update(next)
              }}/>}
              <PhotoThumb src={previewUrl(item.id)}/>
              <span><strong>{item.filename}</strong><small title={dest}>{display}</small>
                {problem && <em>{problem}</em>}</span>
              {problem?<TriangleAlert size={15}/>:result?<Check size={16}/>:beside&&item.existing?<b>Update</b>:null}
            </label>
          })}
          {visible.length>limit && <Button onClick={()=>setLimit(n=>n+60)}>Show more</Button>}
          {!visible.length && !!term && <Button onClick={()=>setQuery("")}>No results · Clear search</Button>}
        </div>
      </section>
      <aside>
        {result ? <div className="xmp-receipt" role="status" data-testid="write-result">
          {failures.size?<TriangleAlert size={24}/>:<FileCheck2 size={24}/>}
          <h2>{result.files.length} of {chosen.length} written</h2>
          <p>{label}</p>
          {count>0 && result.files.length>0 && <p>IPTC · {result.fields_added} fields filled · {result.keywords_added} keywords added</p>}
          {failures.size>0 && <em>{failures.size} failed. Review the marked photos before retrying.</em>}
          {!!result.clamped?.length && <p>{copy["E-WRT-03"]} {copy["E-WRT-03b"]}</p>}
          {result.files.length>0 && <p>{beside?copy.readMetadata:"Move each XMP beside its original before reading metadata in Lightroom."}</p>}
        </div> : <>
          <h2>Destination</h2>
          <div className="xmp-options">{[false,true].map(adjacent=><label key={String(adjacent)}>
            {adjacent?<Images size={18}/>:<Folder size={18}/>}
            <span><strong>{adjacent?"Beside originals":"Staging folder"}</strong>
              {adjacent?"Update XMP files in the source folders.":"Keep sidecars separate for review."}</span>
            <input type="radio" name="destination" disabled={busy} checked={beside===adjacent}
              onChange={()=>{setBeside(adjacent);confirm(false);setError("")}}/>
          </label>)}</div>
          <details className="xmp-iptc">
            <summary>IPTC metadata <span>{count?count+" selected":"Optional"}</span></summary>
            <p>Fill missing fields in the selected sidecars. Existing text stays intact. Separate new keywords with commas.</p>
            <fieldset disabled={busy}>
              {fields.map(([key,name,maxLength])=>{
                const props = {value:template[key]??"",maxLength,autoComplete:"off",
                  onChange:(e:React.ChangeEvent<HTMLInputElement|HTMLTextAreaElement>)=>{
                    setTemplate({...template,[key]:e.target.value})
                    confirm(false)
                  }}
                return <label key={key}>{name}
                  {key==="caption"?<textarea {...props} rows={3}/>:<input type="text" {...props}/>}
                </label>
              })}
              <button type="button" disabled={!Object.keys(template).length}
                onClick={()=>{setTemplate({});confirm(false)}}>Clear fields</button>
            </fieldset>
          </details>
          {blocked && <em role="alert">Deselect the marked photos or use the staging folder.</em>}
          {warning && <label className="xmp-warning" data-testid="catalog-newer">
            <input disabled={busy} type="checkbox" checked={confirmed} onChange={e=>confirm(e.target.checked)}/>
            <span>I’ve saved metadata in Lightroom. Update {existing} existing sidecar{existing===1?"":"s"} after backup.</span>
          </label>}
        </>}
        {!beside && pathRow(plan.staging_location)}
        <details className="xmp-backup"><summary data-testid="reveal-backups">Backup location</summary>
          <div data-testid="backup-path">{pathRow(plan.backup_location)}</div>
          <p>Changed sidecars are backed up before replacement.</p>
        </details>
        <p className="xmp-version">Camera Raw process version {plan.process_version}</p>
        {!!plan.pv_warnings && <em>{copy["W-WRT-02"]}</em>}
        {error && <em data-testid="write-error" role="alert">{error}</em>}
        {!result && <Button variant="primary" data-testid="write-xmp"
          disabled={!chosen.length||busy||blocked||(warning&&!confirmed)} onClick={()=>void write(chosen.map(item=>item.id))}>
          {busy?"Writing sidecars…":"Write "+chosen.length+" XMP "+(chosen.length===1?"file":"files")}
        </Button>}
        {failures.size>0 && <Button data-testid="retry-failed" variant="primary" disabled={busy}
          onClick={()=>void write([...failures.keys()])}>{busy?"Retrying…":"Retry failed ("+failures.size+")"}</Button>}
        {(result || error) && <Button disabled={busy} onClick={reload}>{result?"New write plan":"Refresh plan"}</Button>}
      </aside>
    </div>
  </div>
}
