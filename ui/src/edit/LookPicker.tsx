import {StyleSurvey} from "./StyleSurvey.tsx"
import { useEffect, useState, type KeyboardEvent } from "react"
import { Check, ChevronsLeftRight, LayoutGrid } from "lucide-react"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { Wipe } from "../components/Wipe.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { previewUrl, type PresetInfo } from "../lib/api.ts"

type Props={
  shoot:string
  photo:string
  looks:PresetInfo[]
  chosen:string
  trialId?:string
  compare:boolean
  select:(look:PresetInfo)=>void
  close:()=>void
}

const name=(look:PresetInfo)=>look.display_name || look.name
const lookUrl=(photo:string,look:PresetInfo)=>"/engine/frames/"+encodeURIComponent(photo)+"/looks/"+encodeURIComponent(look.id)+"?v="+encodeURIComponent(look.version)

function browse(event:KeyboardEvent<HTMLButtonElement>,index:number,count:number) {
  if(event.metaKey || event.ctrlKey || event.altKey || event.nativeEvent.isComposing) return
  const moves:Record<string,number>={
    ArrowLeft:index-1, ArrowUp:index-1, ArrowRight:index+1, ArrowDown:index+1, Home:0, End:count-1
  }
  if(!Object.hasOwn(moves,event.key))return
  event.preventDefault()
  event.stopPropagation()
  const next=(moves[event.key]+count)%count
  const buttons=event.currentTarget.parentElement?.children
  if(buttons?.[next] instanceof HTMLButtonElement)buttons[next].focus()
  return next
}

export type LookPreview = {photo:string; src:string; label:string}

// Delay the existing base previews until the photographer pauses on a frame.
export function LookSamples({photo,looks,chosen,open,disabled,preview,portrait}:Pick<Props,"photo"|"looks"|"chosen">&{
  open:(id:string)=>void;disabled:boolean;portrait:boolean
  preview:(sample?:LookPreview)=>void
}){
  const [settled,show]=useState(false)
  const [over,hover]=useState<PresetInfo>()
  const [ready,setReady]=useState<Set<string>>(()=>new Set())
  useEffect(()=>{
    const timer=window.setTimeout(()=>show(true),340)
    const clear=()=>hover(undefined)
    window.addEventListener("blur",clear)
    document.addEventListener("visibilitychange",clear)
    window.addEventListener("resize",clear)
    return ()=>{
      window.clearTimeout(timer)
      window.removeEventListener("blur",clear)
      document.removeEventListener("visibilitychange",clear)
      window.removeEventListener("resize",clear)
    }
  },[])
  const src=over && lookUrl(photo,over)
  const available=!!src && ready.has(src)
  useEffect(()=>{
    if (disabled || !over || !src || !available) return
    const timer=window.setTimeout(()=>preview({photo,src,label:name(over)}),110)
    return ()=>{window.clearTimeout(timer);preview(undefined)}
  },[disabled,photo,over,src,available,preview])
  const samples=[...new Set([chosen,"warm-film","crisp-monochrome","natural","clean-editorial"])]
    .map(id=>looks.find(x=>x.id===id)).filter((x):x is PresetInfo=>!!x).slice(0,3)
  if(samples.length<2)return null
  return <div className="look-samples" role="group" data-portrait={portrait} aria-label="Compare base looks on this photo">
    {samples.map((look,index)=><button type="button" key={lookUrl(photo,look)} title={"Preview "+name(look)+" · Click to compare"}
      aria-label={"Compare "+name(look)} aria-haspopup="dialog" disabled={disabled}
      onKeyDown={e=>browse(e,index,samples.length)}
      onPointerEnter={e=>{if(e.pointerType==="mouse")hover(look)}}
      onPointerLeave={()=>hover(undefined)} onPointerCancel={()=>hover(undefined)}
      onFocus={e=>{if(e.currentTarget.matches(":focus-visible"))hover(look)}}
      onBlur={()=>hover(undefined)}
      aria-current={look.id===chosen} onClick={()=>{hover(undefined);open(look.id)}}>
      <span className="sample-print">{settled && <PhotoThumb src={lookUrl(photo,look)}
        onNatural={()=>setReady(prev=>new Set(prev).add(lookUrl(photo,look)))}/>}</span>
      <span>{look.id==="crisp-monochrome"?"Mono":look.id==="ey"?"Starter":name(look)}</span>
    </button>)}
  </div>
}

// Browsing or comparing never submits an edit, even if the batch scope is large.
export function LookPicker({shoot,photo,looks,chosen,trialId,compare,select,close}:Props){
  const [comparing,setComparing]=useState(compare)
  const [survey,previewShoot]=useState(false)
  const [trial,setTrial]=useState(trialId ?? chosen)
  const active=looks.find(l=>l.id===trial) ?? looks[0]
  const url=(look:PresetInfo)=>lookUrl(photo,look)
  if(survey)return <StyleSurvey shoot={shoot} cover={photo} looks={looks} close={()=>previewShoot(false)}
    initial={active.id} select={id=>{const look=looks.find(l=>l.id===id);if(look)select(look)}}/>
  return <Modal open xl title="Choose a look" testId="look-picker" onOpenChange={open=>{if(!open)close()}}
    footer={<div className="look-actions">
      <p>Base preview only. Run AI edit to apply the look.</p>
      <Button onClick={()=>previewShoot(true)}>Across shoot</Button>
      <Button onClick={close}>Cancel</Button>
      {comparing && <Button variant="primary" onClick={()=>select(active)}>Choose look</Button>}
    </div>}>
    <div className="look-switch" role="group" aria-label="Look preview">
      <button aria-pressed={!comparing} onClick={()=>setComparing(false)}><LayoutGrid size={15}/>Browse</button>
      <button aria-pressed={comparing} onClick={()=>setComparing(true)}><ChevronsLeftRight size={16}/>Compare</button>
    </div>
    <div className="look-workspace" data-compare={comparing}>
      {comparing && <figure>
        <Wipe label="Original"
          left={<PhotoThumb eager src={previewUrl(photo)} alt="Original"/>}
          right={<PhotoThumb key={active.id} eager src={url(active)} alt={name(active)}/>}/>
        <figcaption><span>Original</span><strong aria-live="polite">{name(active)}</strong></figcaption>
      </figure>}
      <div className="look-choices" role="group" aria-label="Available looks">
        {looks.map((look,index)=>{
          const current=look.id===(comparing?active.id:chosen)
          return <button key={look.id} aria-pressed={current} className="look-option" title={name(look)}
            onKeyDown={e=>{
              const next=browse(e,index,looks.length)
              if(comparing && next!==undefined)setTrial(looks[next].id)
            }}
            onClick={()=>comparing?setTrial(look.id):select(look)}>
            <PhotoThumb className="look-cover" src={url(look)}/>
            <span>{name(look)}</span>
            {current && <Check size={15} strokeWidth={2.5} aria-hidden="true"/>}
          </button>
        })}
      </div>
    </div>
  </Modal>
}
