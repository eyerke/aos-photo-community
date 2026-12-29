import {useState} from "react"
import {X} from "lucide-react"
import {FitPhoto} from "../components/FitPhoto.tsx"
import {previewUrl,type Frame} from "../lib/api.ts"
import type {useExpressions} from "./useExpressions.ts"
import {linkedBox,reviewFaces,sameBox} from "./geometry.ts"

type Box=[number,number,number,number]

function Expression({source,anchor,frame,view}:{
  source:Frame;anchor:Box;frame:Frame;view:ReturnType<typeof useExpressions>
}){
  const candidates=reviewFaces(frame)
  const current=source.id===frame.id
  const found=current ? anchor : linkedBox(source,anchor,frame)
  const correction=view.correction(frame.id)
  const box=correction===undefined ? found : correction
  const index=candidates.findIndex(f=>box && sameBox(f.box,box))
  const [failed,setFailed]=useState(false)
  const label=current?"Current":correction?"Chosen":box?"Suggested":"Choose face"
  return <figure data-current={current}>
    {box && !failed ? <FitPhoto key={index} focus={{face:box,portrait:false}} src={previewUrl(frame.id,frame.blink_patch?"original":"screen")}
      alt={frame.filename} onError={()=>setFailed(true)}/> : <div className="unmatched">{failed?"Unavailable":candidates.length?"No match":"No face"}</div>}
    <figcaption title={frame.filename}>
      {!candidates.length || failed ? <span>{frame.filename}</span> :
        <select aria-label={(current?"Subject in ":"Correct match in ")+frame.filename} value={index}
          onChange={e=>{
            const next=candidates[Number(e.target.value)]?.box
            if(current && next)view.select(next)
            if(!current)view.correct(frame.id,next ?? null)
          }}>
          {!current && <option value={-1}>{index<0?"Choose face":"No match"}</option>}
          {candidates.map((f,i)=><option key={i} value={i}>
            {i===index?label+" · ":""}Face {i+1}{f.priority===0?" · blink?":""}
          </option>)}
        </select>}
    </figcaption>
  </figure>
}

export function ExpressionStrip({frame,view}:{frame:Frame;view:ReturnType<typeof useExpressions>}) {
  const {box,nearby,close}=view
  if(!box || !view.visible)return null
  return <section className="expression-strip" aria-label="Expressions in this burst" data-testid="expressions">
    <div><strong>Expressions</strong><small>Check each match</small></div>
    <div className="expression-track">
      {nearby.map(photo=><Expression key={[photo.id,frame.id,...box].join(":")}
        source={frame} frame={photo} anchor={box} view={view}/>)}
    </div>
    <button aria-label="Close expressions" title="Close expressions (Esc)" onClick={close}><X size={16}/></button>
  </section>
}
