import {StyleSurvey} from "./StyleSurvey.tsx"
import { useState } from "react"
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
  compare:boolean
  select:(look:PresetInfo)=>void
  close:()=>void
}

// Browsing or comparing never submits an edit, even if the batch scope is large.
export function LookPicker({shoot,photo,looks,chosen,compare,select,close}:Props){
  const [comparing,setComparing]=useState(compare)
  const [survey,previewShoot]=useState(false)
  const [trial,setTrial]=useState(chosen)
  const active=looks.find(l=>l.id===trial) ?? looks[0]
  const name=(look:PresetInfo)=>look.display_name || look.name
  const url=(look:PresetInfo)=>"/engine/frames/"+encodeURIComponent(photo)+"/looks/"+encodeURIComponent(look.id)+"?v="+encodeURIComponent(look.version)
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
        {looks.map(look=>{
          const current=look.id===(comparing?active.id:chosen)
          return <button key={look.id} aria-pressed={current} className="look-option" title={name(look)}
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
