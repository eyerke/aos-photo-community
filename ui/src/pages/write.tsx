import { CatalogPicker } from "../components/CatalogPicker.tsx"
import { LightroomColorReview, type ColorHint } from "../components/LightroomColorReview.tsx"
import type { LightingReceipt } from "../components/StudioLightSet.tsx"
import { asCount, post } from "../lib/studioTools.ts"
import "../styles/sidecars.css"
import { Check, Copy, FileCheck2, Folder, Images, LayoutGrid, List, Search, TriangleAlert, Undo2 } from "lucide-react"
import { useEffect, useRef, useState, type CSSProperties } from "react"
import { Link, useLocation, useParams } from "react-router-dom"
import { Button } from "../components/ui/button.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { api, previewUrl } from "../lib/api.ts"
import { copy } from "../copy.ts"

type Item = {
  edit_revision:string
  color_review?: ColorHint
  id:string; filename:string; staged:string; beside:string
  width?:number | null; height?:number | null
  staged_revision?:string; staged_existing?:boolean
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

type Comparison = Record<string,[number|null,number|null]>
type CatalogReview = {revision:string; issues:Record<string,string[]>; comparisons?:Record<string,Comparison>}

function CatalogValues({values}:{values:Comparison}) {
  const [expanded,setExpanded] = useState(false)
  const rows = Object.entries(values)
  const compact = rows.length > 7
  function format(name:string,value:number|null) {
    if(value===null) return "Unknown"
    if(name.startsWith("Crop ")) return Number((value*100).toFixed(6))+"%"
    if(name.endsWith(" split")) return value+"%"
    if(name==="Angle" || /^(Shadow|Midtone|Highlight|Global) hue$/.test(name)) return Number(value.toFixed(6))+"°"
    if(name==="Pick") return value===1?"Flagged":value===-1?"Rejected":value===0?"Unflagged":String(value)
    if(name==="Rating" && value===0) return "Unrated"
    return String(value)
  }
  return <div className="catalog-details">
    {compact && <button type="button" aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}>
      {expanded?"Show fewer fields":`Show all ${rows.length} fields`}
    </button>}
    <span className="catalog-values" role="table" aria-label="Differences before writing">
    <span role="row"><span role="columnheader">Field</span><span role="columnheader">Lightroom</span><span role="columnheader">XMP</span></span>
    {(compact && !expanded ? rows.slice(0,4) : rows).map(([field,[catalog,xmp]])=><span role="row" key={field}>
      <span role="rowheader">{field==="Pick"?"Flag":field}</span><span role="cell">{format(field,catalog)}</span><span role="cell">{format(field,xmp)}</span>
    </span>)}
  </span>
  </div>
}

type Review = {
  items:{id:string;path:string;token:string;changed:boolean;existing:boolean;fields:number;keywords:number;kept:string[]}[]
  failures:Result["failures"]
}

const fields = [
  ["creator","Creator",256],["rights","Copyright",512],["title","Title",256],
  ["city","City",128],["caption","Caption",4000],["keywords","Keywords",2048],
] as const

export default function WritePage() {
  const {shootId} = useParams()
  const {state,key} = useLocation()
  return <WriteShoot key={key} base={"/shoots/"+shootId} fromWorkflow={state?.fromWorkflow===true} adjacent={state?.beside===true} initial={state?.selection} active={state?.activeId}/>
}

function WriteShoot({base,initial,active,adjacent,fromWorkflow}:{base:string;fromWorkflow:boolean;adjacent:boolean;initial?:string[];active?:string}) {
  const {shootId} = useParams()
  const [plan,setPlan] = useState<Plan>()
  const [colorChoice,setColorChoice] = useState<LightingReceipt>()
  const [syncing,setSyncing] = useState(false)
  const [needsRefresh,setNeedsRefresh] = useState(false)
  const [attempt,setAttempt] = useState(0)
  const [selected,setSelected] = useState(new Set<string>())
  const [previous,setPrevious] = useState<Set<string>>()
  const [grid,setGrid] = useState(true)
  const refreshScope = useRef<Set<string> | undefined>(undefined)
  const anchor = useRef<string | null>(null)
  const [beside,setBeside] = useState(adjacent)
  const [confirmed,confirm] = useState(false)
  const [working,setBusy] = useState(false)
  const [browsing,setBrowsing] = useState(false)
  const busy = working || browsing || syncing
  const [error,setError] = useState("")
  const [result,setResult] = useState<Result>()
  const [query,setQuery] = useState("")
  const [limit,setLimit] = useState(60)
  const [copied,setCopied] = useState("")
  const [selectedOnly,setSelectedOnly] = useState(false)
  const [catalogOnly,setCatalogOnly] = useState(false)
  const [failedOnly,setFailedOnly] = useState(false)
  const [template,setTemplate] = useState<Record<string,string>>({})
  const [only,setOnly] = useState(false)
  const [review,setReview] = useState<Review>()
  const [catalog,setCatalog] = useState("")
  const [catalogReview,setCatalogReview] = useState<CatalogReview>()
  const [checking,setChecking] = useState(false)
  const guarding = beside && !only && !!catalog.trim()
  const [changedIds,setChangedIds] = useState(new Set<string>())
  useEffect(()=>{
    anchor.current=null
  },[query,selectedOnly,catalogOnly,failedOnly,only,beside,plan,review,result])
  function invalidate() {
    setChangedIds(new Set())
    setReview(undefined)
    confirm(false)
    setError("")
    setFailedOnly(false)
  }
  const metadata = Object.fromEntries(Object.entries(template).filter(([,value])=>value.trim()))
  const count = Object.keys(metadata).length
  const lock = useRef(false)
  const editor = useLocation().state?.editor
  const back = fromWorkflow ? "/shoots" : base+"/edit"+(active?"/"+active:"")
  useEffect(()=>{
    const request = new AbortController()
    api<Plan>(base+"/write-plan",{method:"POST",signal:request.signal}).then(data=>{
      if(request.signal.aborted) return
      if(!Array.isArray(data.items)) throw new Error("Restart Studio—Y Photo to load the updated engine.")
      const wanted = refreshScope.current ?? (initial ? new Set(initial) : null)
      setSelected(new Set(data.items.filter(item=>!wanted || wanted.has(item.id)).map(item=>item.id)))
      setPlan(data)
    }).catch(err=>{if(!request.signal.aborted) setError(err.message || copy["E-WRT-01"])})
    return ()=>request.abort()
  },[attempt,base,initial])

  function reload() {
    // A retry after a conflict must never re-add deselected files.
    if(plan) refreshScope.current = result ? undefined : selected
    setPrevious(undefined)
    setColorChoice(undefined)
    setNeedsRefresh(false)
    invalidate()
    setCatalogReview(undefined)
    setTemplate({})
    setFailedOnly(false)
    setResult(undefined)
    setSelectedOnly(false)
    setPlan(undefined)
    setBeside(false)
    confirm(false)
    setError("")
    setQuery("")
    setCopied("")
    setAttempt(n=>n+1)
  }

  async function syncColor(change?:LightingReceipt, undo=false) {
    if(lock.current || !shootId) return
    lock.current=true
    setSyncing(true)
    invalidate()
    setCatalogReview(undefined)
    setCatalogOnly(false)
    setPrevious(undefined)
    try {
      if(undo && change) {
        await post(shootId+"/adjust",{action:"undo",token:change.token,confirm:true})
        setColorChoice(undefined)
      } else if(change) setColorChoice(change)
      const fresh=await api<Plan>(base+"/write-plan",{method:"POST"})
      setPlan(fresh)
      const retained=new Set(fresh.items.filter(i=>selected.has(i.id)).map(i=>i.id))
      setSelected(retained)
      if(retained.size!==selected.size) setError("Some edits are no longer available. Check the refreshed selection.")
      setNeedsRefresh(false)
    } catch(err) {
      setNeedsRefresh(true)
      setError(err instanceof Error ? err.message : "Refresh the selection before writing.")
    } finally {
      setSyncing(false)
      lock.current=false
    }
  }

  async function checkCatalog(){
    if(lock.current || !guarding) return
    setPrevious(undefined)
    lock.current=true
    setBusy(true)
    setChecking(true)
    setCatalogReview(undefined)
    setCatalogOnly(false)
    invalidate()
    try{
      // Lightroom may have just saved a new sidecar. Check those bytes while
      // retaining the user's selection, draft and destination.
      const latest=await api<Plan>(base+"/write-plan",{method:"POST"})
      const scope=latest.items.filter(i=>selected.has(i.id))
      setPlan(latest)
      setSelected(new Set(scope.map(i=>i.id)))
      if(scope.length!==chosen.length || scope.some(i=>!i.revision || i.conflict || i.offline))
        throw new Error("Some originals are unavailable. Review the refreshed selection.")
      const revisions=Object.fromEntries(scope.map(i=>[i.id,i.revision]))
      const response=await api<CatalogReview>(base+"/check-catalog",{
        method:"POST",body:JSON.stringify({path:catalog.trim(),revisions}),
      })
      if(!response.revision || !response.issues || chosen.some(i=>!Array.isArray(response.issues[i.id])))
        throw new Error("Incomplete catalog check. Check the selection again.")
      setCatalogReview(response)
    }catch(err){
      setError(err instanceof Error?err.message:"Couldn’t check the catalog.")
    }finally{
      setBusy(false)
      setChecking(false)
      lock.current=false
    }
  }

  async function write(ids:string[], recheck=false) {
    if(!ids.length || lock.current || needsRefresh) return
    setPrevious(undefined)
    lock.current=true
    setBusy(true)
    setError("")
    try {
      if(only) {
        const applying = !recheck && review
        const tokens = applying ? Object.fromEntries(applying.items.map(item=>[item.id,item.token])) : undefined
        const response = await api<Review>(base+"/write-iptc",{
          method:"POST",body:JSON.stringify({action:applying?"apply":"preview",frame_ids:ids,metadata,beside,tokens}),
        })
        const remaining = new Set(ids)
        const reported = [...response.items.map(i=>i.id),...response.failures.map(i=>i.frame_id)]
        if(reported.some(id=>!remaining.delete(id)) || remaining.size)
          throw new Error("Incomplete metadata report. Check the destination before continuing.")
        setQuery("")
        setLimit(60)
        setReview(response)
        setFailedOnly(!!response.failures.length)
        if(recheck) {
          setSelected(new Set(ids))
          setResult(undefined)
          confirm(false)
        }
        if(applying) setResult({
          files:response.items.filter(i=>i.changed).map(i=>i.path),
          fields_added:response.items.reduce((sum,i)=>sum+i.fields,0),
          keywords_added:response.items.reduce((sum,i)=>sum+i.keywords,0),
          failures:response.failures,
        })
        return
      }
      const latest = await api<Plan>(base+"/write-plan",{method:"POST"})
      const byId = new Map(latest.items.map(item=>[item.id,item]))
      const previous = new Map(plan?.items.map(item=>[item.id,item]))
      const revisions:Record<string,string> = {}
      const edit_revisions:Record<string,string> = {}
      const stale = new Set<string>()
      let changedEdits = 0
      for(const id of ids){
        const item = byId.get(id)
        const old = previous.get(id)
        const token = beside ? item?.revision : item?.staged_revision
        if(item && old && item.edit_revision!==old.edit_revision){
          changedEdits++
          stale.add(id)
        }else if(!item || !old || !token || item.color_review?.token!==old.color_review?.token || (beside
          ? item.offline || item.conflict || item.beside!==old.beside || token!==old.revision
          : item.staged!==old.staged || token!==old.staged_revision)){
          stale.add(id)
        }else{
          if(!old.edit_revision) throw new Error("Refresh the plan to verify these edits.")
          revisions[id]=token
          edit_revisions[id]=old.edit_revision
        }
      }
      if(stale.size){
        // Preserve the draft and scope. Never retry successful files after a partial batch.
        setCatalogReview(undefined)
        setPlan(latest)
        setSelected(new Set(ids.filter(id=>byId.has(id))))
        setResult(undefined)
        setFailedOnly(false)
        setChangedIds(stale)
        confirm(false)
        setQuery("")
        setLimit(60)
        setError(changedEdits && changedEdits===stale.size
          ? (changedEdits===1?"One edit changed":changedEdits+" edits changed")+" since review. Nothing was written. Check the updated selection."
          : "The destination changed or an edit needs review. Nothing was written. Check the updated selection.")
        return
      }
      setChangedIds(new Set())
      const catalog_check=guarding ? {path:catalog.trim(),revision:catalogReview?.revision} : undefined
      if(guarding && (!catalogReview || ids.some(id=>catalogReview.issues[id]?.length!==0)))
        throw new Error("Check the Lightroom catalog again.")
      const response = await api<Result>(base+"/write-xmp",{
        method:"POST",body:JSON.stringify({beside,frame_ids:ids,revisions,edit_revisions,catalog_check,metadata:count?metadata:undefined}),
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
      if(only) invalidate()
      if(guarding){
        setCatalogReview(undefined)
        confirm(false)
        if(result){
          setResult(undefined)
          setSelected(new Set(ids))
          setFailedOnly(false)
        }
      }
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
    <Link to={back} state={editor}>{fromWorkflow ? "Back to Library" : editor?.editorSelection?.proof ? "Back to proof sheet" : "Return to editor"}</Link>
  </div>
  const items = plan.items
  const chosen = items.filter(item=>selected.has(item.id))
  const term = query.trim().toLowerCase()
  const stage = plan.staging_location+(only?"/metadata-only":"")
  const details = new Map(review?.items.map(i=>[i.id,i]))
  const changed = review?.items.filter(i=>i.changed) ?? []
  const unchanged = details.size-changed.length
  const failures = new Map((result??review)?.failures.map(f=>[f.frame_id,f.error]))
  const catalogIssues=guarding?catalogReview?.issues:undefined
  const unchecked=guarding && chosen.some(item=>!catalogIssues?.[item.id])
  const flagged=chosen.filter(item=>catalogIssues?.[item.id]?.length)
  const issues = catalogIssues && !result ? items.filter(item=>catalogIssues[item.id]?.length) : []
  const showingIssues = catalogOnly && issues.length>0
  const subset = !result && (showingIssues || failedOnly || selectedOnly || !!term)
  const visible = (result?chosen:showingIssues?issues:selectedOnly && !failedOnly?chosen:items).filter(item=>
    (!failedOnly || failures.has(item.id)) && item.filename.toLowerCase().includes(term))
  if(changedIds.size) visible.sort((a,b)=>Number(changedIds.has(b.id))-Number(changedIds.has(a.id)))
  const shownSelection = visible.filter(item=>selected.has(item.id))
  const inView = shownSelection.length
  const outside = chosen.length - inView
  function toggleMatches() {
    const next = new Set(selected)
    const clear = inView===visible.length
    for (const item of visible) {
      if (clear) next.delete(item.id)
      else next.add(item.id)
    }
    if (!next.size) setSelectedOnly(false)
    update(next)
  }
  function problemFor(item:Item) {
    if(!beside && !only) return item.staged_revision ? "" : "Check staging folder or update the engine"
    return item.conflict?"Shared destination":item.offline?"Original offline":""
  }
  const blocked = chosen.some(problemFor) || flagged.length>0
  const replacing = (item:Item)=>beside?item.existing:item.staged_existing
  const existing = review ? changed.filter(i=>i.existing).length : chosen.filter(replacing).length
  const frozen = !!result || busy
  const label = beside?"Beside originals":"Staging folder"
  const warning = only ? !!review && !!existing && !failures.size : !!existing || (beside && plan.catalog_newer_warning)
  const canBrowse = !only && !result && !issues.length && !failures.size && !changedIds.size
  function update(ids:Set<string>, undo=false) {
    if(frozen || lock.current) return
    anchor.current=null
    setPrevious(undo ? undefined : selected)
    setSelected(ids)
    invalidate()
  }
  function selectThrough(index:number, include:boolean, extend:boolean) {
    const start = extend && anchor.current ? visible.findIndex(i=>i.id===anchor.current) : -1
    const first = start<0 ? index : start
    const next = new Set(selected)
    for (const item of visible.slice(Math.min(first,index),Math.max(first,index)+1)) {
      if(include) next.add(item.id)
      else next.delete(item.id)
    }
    update(next)
    anchor.current=visible[first].id
  }

  return <div className="xmp-page" data-testid="write-page">
    <h1>Write to Lightroom</h1>
    <p>Save XMP sidecars for Lightroom. Original photos stay unchanged.</p>
    <div className="xmp-grid">
      <section>
        <div className="xmp-head"><h2>{result?"Delivery receipt":"Edited photos"}</h2>
          <span>{chosen.length} of {items.length} selected</span>
          {issues.length>0 && <button type="button" aria-pressed={showingIssues}
            onClick={()=>{setCatalogOnly(!showingIssues);setQuery("");setLimit(60)}}>
            {showingIssues?"Show all photos":"Review differences ("+issues.length+")"}</button>}
          {failures.size>0 && <button onClick={()=>setFailedOnly(!failedOnly)}>{failedOnly?"Show all":"Failures only"}</button>}
          {!showingIssues && !frozen && !only && existing>0 && existing<chosen.length && <button type="button"
            onClick={()=>update(new Set(chosen.filter(item=>!replacing(item)).map(item=>item.id)))}>
            Skip existing ({existing})</button>}
          {!showingIssues && !frozen && !!visible.length && <button onClick={toggleMatches}>
            {subset ? inView===visible.length?"Deselect matches":"Select matches" : inView===items.length?"Clear all":"Select all"}</button>}
        </div>
        {!!plan.skipped_unedited && <p>{plan.skipped_unedited} unedited photos excluded</p>}
        {items.length>0 ? <div className="xmp-browse"><label className="xmp-search"><Search size={14}/><input type="search" aria-label="Find photo" placeholder="Find a filename" value={query}
          onChange={e=>{setQuery(e.target.value);setLimit(60)}}/>
          {query && <button type="button" onClick={()=>setQuery("")}>Clear</button>}</label>
          {canBrowse && <div className="xmp-view" role="group" aria-label="Photo layout">
            <button aria-label="Thumbnail grid" title="Thumbnail grid" aria-pressed={grid} onClick={()=>setGrid(true)}><LayoutGrid size={16}/></button>
            <button aria-label="File list" title="File list" aria-pressed={!grid} onClick={()=>setGrid(false)}><List size={17}/></button>
          </div>}
        </div> :
          <p data-testid="write-empty">Edit a photo first to create a sidecar.</p>}
        {!result && !!items.length && <div className="xmp-context">
          {!showingIssues && !failedOnly && <button type="button" aria-pressed={selectedOnly} disabled={!chosen.length && !selectedOnly}
            onClick={()=>{setSelectedOnly(!selectedOnly);setLimit(60)}}>Selected only</button>}
          {previous && !frozen && <button className="xmp-undo" title="Undo selection" aria-label="Undo selection" onClick={()=>update(previous,true)}><Undo2 size={15}/></button>}
          <span role="status">{subset && outside>0 ?
            <button className="xmp-reveal" title="Show all selected photos" onClick={()=>{
              setCatalogOnly(false)
              setFailedOnly(false)
              setSelectedOnly(true)
              setQuery("")
              setLimit(60)
            }}>{outside} selected outside this view</button> : subset ? visible.length+" shown" : canBrowse && grid ? "Original previews" : null}</span>
          {outside>0 && inView>0 && !frozen && <button title="Keep only selected photos matching the filter"
            onClick={()=>update(new Set(shownSelection.map(item=>item.id)))}>Exclude hidden</button>}
        </div>}
        <div className="xmp-list" data-testid="xmp-files" data-grid={canBrowse && grid}>
          {visible.slice(0,limit).map((item,index)=>{
            const info = details.get(item.id)
            const dest = info?.path ?? (beside?item.beside:stage+item.staged.slice(plan.staging_location.length))
            const display = !beside ? dest.slice(stage.length+1) : dest.split("/").slice(-2).join("/")
            const differences=catalogIssues?.[item.id]
            const values=differences?.length ? catalogReview?.comparisons?.[item.id] : undefined
            const other=differences?.filter(field=>!values?.[field]) ?? []
            const summary=differences?.length
              ? [differences.length+" catalog difference"+(differences.length===1?"":"s"), ...other.map(field=>field==="Pick"?"Flag":field)].join(" · ")
              : ""
            const problem = failures.get(item.id) || problemFor(item) || summary || (changedIds.has(item.id) ? "Changed since review" : "")
            const ratio = item.width && item.height ? Math.max(.58, Math.min(2,item.width/item.height)) : 1
            return <div className="xmp-entry" key={item.id} style={{"--frame-ratio":ratio} as CSSProperties}>
              <label data-selected={selected.has(item.id)} title={result ? undefined : "Shift-click to select a range of visible photos"}>
              {!result && <input type="checkbox" className="photo-choice" aria-label={item.filename} checked={selected.has(item.id)} disabled={busy}
                onChange={e=>selectThrough(index,e.target.checked,(e.nativeEvent as MouseEvent).shiftKey)}/>}
              <PhotoThumb src={previewUrl(item.id,"screen",item.edit_revision)}/>
              <span><strong title={item.filename}>{item.filename}</strong><small title={dest}>{display}</small>
                {info && <div className="xmp-delta">
                  {info.changed?[info.fields && info.fields+" field"+(info.fields===1?"":"s"),info.keywords && info.keywords+" keyword"+(info.keywords===1?"":"s")].filter(Boolean).join(" · "):"Unchanged"}
                  {!!info.kept.length && " · Kept "+info.kept.join(", ")}
                </div>}
                {problem && <em>{problem}</em>}
              </span>
              {problem?<TriangleAlert size={15}/>:result?<Check size={16}/>:(info?info.existing&&info.changed:!only&&replacing(item))?<b>Update</b>:null}
              </label>
              {values && <CatalogValues values={values}/>}
            </div>
          })}
          {visible.length>limit && <Button onClick={()=>setLimit(n=>n+60)}>Show more</Button>}
          {!visible.length && !!term && <Button onClick={()=>setQuery("")}>No results · Clear search</Button>}
          {!visible.length && !term && selectedOnly && !result && <Button onClick={()=>setSelectedOnly(false)}>No photos selected · Show all</Button>}
        </div>
      </section>
      <aside>
        {result ? <div className="xmp-receipt" role="status" data-testid="write-result">
          {failures.size?<TriangleAlert size={24}/>:<FileCheck2 size={24}/>}
          <h2>{result.files.length} of {chosen.length} written</h2>
          <p>{label}{only && " · IPTC only · "+unchanged+" unchanged"}</p>
          {count>0 && result.files.length>0 && <p>IPTC · {result.fields_added} fields filled · {result.keywords_added} keywords added</p>}
          {failures.size>0 && <em>{failures.size} failed. Review the marked photos before retrying.</em>}
          {!!result.clamped?.length && <p>{copy["E-WRT-03"]} {copy["E-WRT-03b"]}</p>}
          {result.files.length>0 && <p>{beside?copy.readMetadata:"Move each XMP beside its original before reading metadata in Lightroom."}</p>}
        </div> : <>
          <div className="xmp-mode" role="group" aria-label="Sidecar contents">
            {["Edits + ratings","IPTC only"].map((name,i)=><button key={name} disabled={busy}
              aria-pressed={only===!!i} onClick={()=>{if(only!==!!i){setOnly(!!i);invalidate()}}}>{name}</button>)}
          </div>
          <h2>Destination</h2>
          <div className="xmp-options">{[false,true].map(adjacent=><label key={String(adjacent)}>
            {adjacent?<Images size={18}/>:<Folder size={18}/>}
            <span><strong>{adjacent?"Beside originals":"Staging folder"}</strong>
              {adjacent?"Update XMP files in the source folders.":"Keep sidecars separate for review."}</span>
            <input type="radio" name="destination" disabled={busy} checked={beside===adjacent}
              onChange={()=>{setBeside(adjacent);invalidate()}}/>
          </label>)}</div>
          {!only && shootId && <LightroomColorReview sid={shootId} chosen={chosen}
            disabled={busy || needsRefresh} refresh={change=>void syncColor(change)}/>}
          {!only && colorChoice && <div className="xmp-choice" role="status">
            <span><strong>Color saved for {asCount(colorChoice.count)}</strong><br/>Lightroom only. No files written yet.</span>
            <button type="button" disabled={busy || needsRefresh} aria-label="Undo color changes"
              onClick={()=>void syncColor(colorChoice,true)}>Undo</button>
          </div>}
          {beside && !only && <div className="xmp-safety" aria-live="polite">
            <strong>{chosen.length-existing} new · {existing} existing {existing===1?"sidecar":"sidecars"}</strong>
            <p>{guarding && !unchecked ? "Check masks and retouching in Lightroom." : "Catalog-only edits are unchecked. Close Lightroom and select a catalog below."}</p>
          </div>}
          {beside && !only && <details className="xmp-iptc">
            <summary>Lightroom catalog <span>{!guarding?"Optional":!chosen.length?"Select photos":unchecked?"Check needed":flagged.length?flagged.length+" to review":"Checked"}</span></summary>
            <p>Close Lightroom first. Compare ratings, flags, crop, curves, color grading, calibration, grain and vignette with adjacent XMP. Review masks and retouching manually.</p>
            <fieldset disabled={busy}>
              <label>Catalog path<input autoComplete="off" placeholder="Path to a .lrcat file" value={catalog}
                onChange={e=>{setCatalog(e.target.value);setCatalogReview(undefined);invalidate()}}/></label>
              <CatalogPicker busy={busy} setBrowsing={setBrowsing} onError={setError}
                onPick={path=>{setCatalog(path);setCatalogReview(undefined);invalidate()}}/>
              <button type="button" disabled={!guarding || !chosen.length}
                onClick={()=>void checkCatalog()}>{checking?"Checking…":catalogReview?"Check again":"Check selected photos"}</button>
            </fieldset>
            {catalogReview && <p role="status">{flagged.length
              ? flagged.some(item=>catalogIssues?.[item.id]?.includes("Local edits need review"))
                ? "Masks or retouching detected. Use staging to preserve the original sidecars, or exclude photos with differences."
                : "Review differences in Lightroom. Save the chosen edits to XMP, close Lightroom and check again, or use staging."
              : unchecked?"Check the added photos before writing.":"No differences found in the fields checked."}</p>}
            {flagged.length>0 && flagged.length<chosen.length && <button type="button" disabled={busy}
              onClick={()=>{setCatalogOnly(false);setQuery("");update(new Set(chosen.filter(item=>catalogIssues?.[item.id]?.length===0).map(item=>item.id)))}}>
              Keep checked matches only</button>}
          </details>}
          <details className="xmp-iptc" key={String(only)} open={only}>
            <summary>IPTC metadata <span>{count?count+" selected":only?"Required":"Optional"}</span></summary>
            <p>{only?"Fill gaps after checking the original and its adjacent XMP. Keep existing edits and ratings.":"Fill missing fields in the selected sidecars. Existing text stays intact."} Separate new keywords with commas.</p>
            <fieldset disabled={busy}>
              {fields.map(([key,name,maxLength])=>{
                const props = {"aria-label":name,value:template[key]??"",maxLength,autoComplete:"off",
                  onChange:(e:React.ChangeEvent<HTMLInputElement|HTMLTextAreaElement>)=>{
                    setTemplate({...template,[key]:e.target.value})
                    invalidate()
                  }}
                return <label key={key}>{name}
                  {key==="caption"?<textarea {...props} rows={3}/>:<input type="text" {...props}/>}
                </label>
              })}
              <button type="button" disabled={!Object.keys(template).length}
                onClick={()=>{setTemplate({});invalidate()}}>Clear fields</button>
            </fieldset>
          </details>
          {review && <div className="xmp-summary" role="status">
            <strong>{changed.length} to update · {unchanged} unchanged</strong>
            {!!failures.size && <p>Couldn’t check {failures.size}. Recheck the selection or deselect the marked photos.</p>}
          </div>}
          {blocked && <em role="alert">Deselect the marked photos{!only && beside && " or use the staging folder"}.</em>}
          {warning && !blocked && !unchecked && <label className="xmp-warning" data-testid="catalog-newer">
            <input disabled={busy} type="checkbox" checked={confirmed} onChange={e=>confirm(e.target.checked)}/>
            <span>{beside?"I’ve saved metadata in Lightroom. Update ":"Replace "}{existing} {beside?"existing":"staged"} sidecar{existing===1?"":"s"} after backup.</span>
          </label>}
        </>}
        {!beside && (result ? pathRow(stage) :
          <details className="xmp-stage"><summary>Staging location</summary>{pathRow(stage)}</details>)}
        <details className="xmp-backup"><summary data-testid="reveal-backups">Backup location</summary>
          <div data-testid="backup-path">{pathRow(plan.backup_location)}</div>
          <p>Changed sidecars are backed up before replacement.</p>
        </details>
        {!only && <p className="xmp-version">Camera Raw process version {plan.process_version}</p>}
        {!only && !!plan.pv_warnings && <em>{copy["W-WRT-02"]}</em>}
        {error && <em data-testid="write-error" role="alert">{error}</em>}
        {needsRefresh ? <Button disabled={busy} onClick={()=>void syncColor()}>Refresh selection</Button> : !result && !(only && failures.size) && <Button variant="primary" data-testid="write-xmp"
          disabled={!chosen.length||busy||blocked||unchecked||(warning&&!confirmed)||(only&&(!count||!!failures.size||!!review&&!changed.length))} onClick={()=>void write(chosen.map(item=>item.id))}>
          {syncing?"Updating selection…":browsing?"Choosing catalog…":checking?"Checking catalog…":only&&!review?(busy?"Checking metadata…":"Preview changes"):busy?"Writing sidecars…":only?"Apply to "+changed.length+(changed.length===1?" photo":" photos"):"Write "+chosen.length+" XMP "+(chosen.length===1?"file":"files")}
        </Button>}
        {only && failures.size>0 && <Button variant="primary" data-testid="recheck-iptc" disabled={busy}
          onClick={()=>void write(result?[...failures.keys()]:chosen.map(item=>item.id),true)}>
          {busy?"Checking metadata…":result?"Preview failed photos ("+failures.size+")":"Recheck selection"}
        </Button>}
        {!only && failures.size>0 && <Button data-testid="retry-failed" variant="primary" disabled={busy}
          onClick={()=>void write([...failures.keys()])}>{busy?"Retrying…":"Retry failed ("+failures.size+")"}</Button>}
        {!needsRefresh && (result || (error && !changedIds.size) || review) && <Button disabled={busy} onClick={reload}>{result?"New write plan":"Refresh plan"}</Button>}
      </aside>
    </div>
  </div>
}
