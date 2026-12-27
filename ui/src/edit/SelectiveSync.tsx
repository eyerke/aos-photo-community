import { useMemo, useState } from "react"
import { ArrowRight, ChevronLeft, ChevronRight, ClipboardCopy, X } from "lucide-react"
import { lookGroups, standardGroups, allGroups, SYNC_GROUPS, type SyncGroupId } from "./groups.ts"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { previewUrl, type Frame } from "../lib/api.ts"
import "../styles/transfer.css"

export type Groups = Record<SyncGroupId,boolean>
export type Transfer = {
  mode:"copy"|"sync"|"paste"|"update"
  source:Frame
  targets:Frame[]
  groups:Groups
  reference?:boolean
}

const titles = {copy:"Copy settings",sync:"Sync settings",paste:"Paste settings",update:"Copied settings"}
const pageSize=4

export function SelectiveSyncModal({plan,busy,error,close,confirm,srcFor}:{
  plan:Transfer
  busy:boolean
  error:string
  close:()=>void
  confirm:(groups:Groups,ids:string[])=>void
  srcFor:(frame:Frame)=>string
}) {
  const {source,mode,targets}=plan
  const single=plan.reference && mode==="paste" && targets.length===1
  const [groups,setGroups]=useState(plan.groups)
  const [excluded,setExcluded]=useState(new Set<string>())
  const [query,setQuery]=useState("")
  const [page,setPage]=useState(0)
  const results=useMemo(()=>{
    const term=query.trim().toLowerCase()
    return term ? targets.filter(f=>f.filename.toLowerCase().includes(term)) : targets
  },[targets,query])
  const copying=mode==="copy" || mode==="update"
  const look=lookGroups()
  const count=SYNC_GROUPS.filter(g=>groups[g.id]).length
  const chosen=targets.length-excluded.size
  const inScene=useMemo(()=>source.scene_id
    ? targets.filter(f=>f.scene_id===source.scene_id) : [],[targets,source.scene_id])
  function narrowTo(items:Frame[]) {
    const keep=new Set(items.map(f=>f.id))
    setExcluded(previous=>new Set(targets.filter(f=>previous.has(f.id) || !keep.has(f.id)).map(f=>f.id)))
    setQuery("")
    setPage(0)
  }
  const start=page*pageSize
  const checked=results.length>0 && results.every(f=>!excluded.has(f.id))
  const hidden=chosen-results.filter(f=>!excluded.has(f.id)).length
  function toggle(items:Frame[],include:boolean) {
    setExcluded(previous=>{
      const next=new Set(previous)
      for(const item of items) {
        if(include) next.delete(item.id)
        else next.add(item.id)
      }
      return next
    })
  }
  const action=mode==="update"?"Update settings":copying?"Copy settings":
    (mode==="sync"?"Sync to ":"Paste to ")+chosen+(chosen===1?" photo":" photos")
  return <Modal open title={single?"Copy from reference":titles[mode]} testId="selective-sync-sheet" wide={!copying}
    onOpenChange={open=>{if(!open && !busy) close()}}
    footer={<div className="transfer-footer">
      {error && <p role="alert">{error}</p>}
      <Button disabled={busy} onClick={close}>Cancel</Button>
      <Button variant="primary" data-testid="selective-confirm" disabled={busy || !count || (!copying && !chosen)}
        onClick={()=>confirm(groups,targets.filter(f=>!excluded.has(f.id)).map(f=>f.id))}>
        {busy ? "Working…" : action}
      </Button>
    </div>}>
    {single ? <div className="match-transfer">
      <figure>
        <PhotoThumb eager src={srcFor(source)}/>
        <figcaption>Reference<strong title={source.filename}>{source.filename}</strong></figcaption>
      </figure>
      <ArrowRight size={18} aria-hidden="true"/>
      <figure>
        <PhotoThumb eager src={srcFor(targets[0])}/>
        <figcaption>Apply to<strong title={targets[0].filename}>{targets[0].filename}</strong></figcaption>
      </figure>
    </div> : <div className="transfer-source">
      <PhotoThumb eager src={srcFor(source)} fallbackSrc={previewUrl(source.id)}/>
      <div><small>Source</small><strong title={source.filename}>{source.filename}</strong>
        <p>{copying ? "Paste uses this photo’s latest edits while Develop stays open." : "Only checked photos receive these settings. The source stays unchanged."}</p>
      </div>
    </div>}
    <div className="transfer-body" data-targets={!copying && !single}>
      <section>
        <div className="sync-choices">
          <span>{count} of {SYNC_GROUPS.length} groups</span>
          <button disabled={busy} onClick={()=>setGroups(standardGroups())}>Default</button>
          <button disabled={busy} onClick={()=>setGroups(lookGroups())}
            title="Copy presence, tone curve and HSL. Keep each photo’s exposure and white balance.">Look only</button>
          <button disabled={busy} data-testid="selective-check-all" onClick={()=>setGroups(allGroups(true))}>All</button>
          <button disabled={busy} data-testid="selective-check-none" onClick={()=>setGroups(allGroups(false))}>None</button>
        </div>
        <div className="sync-options">
          {SYNC_GROUPS.map(group=><label key={group.id}>
            <input data-testid={"selective-"+group.id} type="checkbox" disabled={busy} checked={groups[group.id]}
              onChange={event=>setGroups({...groups,[group.id]:event.target.checked})}/>
            {group.label}
          </label>)}
        </div>
        {SYNC_GROUPS.every(g=>groups[g.id]===look[g.id]) &&
          <p className="transfer-note" role="status">Each photo keeps its exposure, basic tone and white balance.</p>}
        {(groups.heal || groups.crop_straighten || groups.local_masks) &&
          <p className="transfer-caution">Check framing before applying crops, masks or healing to other photos.</p>}
        {!copying && <p className="transfer-note">This replaces slider history on affected photos. Undo the latest paste or sync from Photo actions, even after reopening.</p>}
      </section>
      {!copying && !single && <section className="transfer-targets">
        <div className="sync-choices">
          <span>{chosen} of {targets.length} photos</span>
          <button disabled={busy || !results.length} onClick={()=>toggle(results,!checked)}>
            {checked?"Clear":"Select"} {query.trim()?"matches":"all"}
          </button>
        </div>
        {inScene.length>0 && inScene.length<targets.length && !query.trim() &&
          <button className="transfer-hidden" disabled={busy || !inScene.some(f=>!excluded.has(f.id)) || inScene.filter(f=>!excluded.has(f.id)).length===chosen}
            onClick={()=>narrowTo(inScene)}>Limit to source scene</button>}
        {targets.length>pageSize && <input className="transfer-search" type="search" aria-label="Find destination" placeholder="Find a destination" value={query}
          onChange={e=>{setQuery(e.target.value);setPage(0)}}/>}
        {hidden>0 && <button className="transfer-hidden" onClick={()=>{setQuery("");setPage(0)}}>{hidden} selected outside search · Show all</button>}
        {hidden>0 && chosen>hidden && <button disabled={busy} className="transfer-hidden"
          onClick={()=>narrowTo(results)}>Keep only checked matches</button>}
        {!results.length && <p role="status">No matching filenames.</p>}
        {results.slice(start,start+pageSize).map(frame=><label className="transfer-row" key={frame.id}>
          <input type="checkbox" checked={!excluded.has(frame.id)} disabled={busy}
            aria-label={"Include "+frame.filename} onChange={e=>toggle([frame],e.target.checked)}/>
          <PhotoThumb src={previewUrl(frame.id)}/>
          <span title={frame.filename}>{frame.filename}</span>
        </label>)}
        {results.length>pageSize && <div className="transfer-pages">
          <button aria-label="Previous destinations" disabled={!page} onClick={()=>setPage(page-1)}><ChevronLeft size={16}/></button>
          <span>{start+1}–{Math.min(start+pageSize,results.length)} of {results.length}</span>
          <button aria-label="Next destinations" disabled={start+pageSize>=results.length} onClick={()=>setPage(page+1)}><ChevronRight size={16}/></button>
        </div>}
      </section>}
    </div>
  </Modal>
}

export function PasteBar({source,groups,target,total,busy,review,paste,clear}:{
  source:Frame;groups:Groups;target?:Frame;total:number;busy:boolean
  review:()=>void;paste:()=>void;clear:()=>void
}) {
  const count=SYNC_GROUPS.filter(g=>groups[g.id]).length
  return <div className="paste-bar">
    <button className="paste-source" aria-label={"Review copied settings from "+source.filename} onClick={review} disabled={busy}
      title={source.filename+" · "+count+" groups · Review copied settings"}>
      <PhotoThumb src={previewUrl(source.id)}/>
      <span><strong>{source.filename}</strong><small>{count} {count===1?"group":"groups"}</small></span>
    </button>
    <button disabled={busy || !total} onClick={paste} data-testid="quick-paste"
      title={target ? "Paste to "+target.filename : total ? "Review destination photos" : "Select another photo"}>
      <ClipboardCopy size={14}/>{total>1?"Review "+total+"…":total?"Paste to 1":"Paste"}
    </button>
    <button aria-label="Clear copied settings" title="Clear copied settings" disabled={busy} onClick={clear}><X size={15}/></button>
  </div>
}
