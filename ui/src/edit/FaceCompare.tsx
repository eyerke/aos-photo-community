import { ChevronLeft, ChevronRight, X } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import type { ComponentProps, ReactNode } from "react"
import { FitPhoto } from "../components/FitPhoto.tsx"
import { LiveAfter } from "./LiveAfter.tsx"
import { renderUrl } from "../lib/api.ts"
import type { FaceBox, FaceProjection } from "./faceFraming.ts"
export type { FaceBox } from "./faceFraming.ts"

export function Detail({ box, label, src, loaded, unavailable }: { loaded?:()=>void; unavailable?:()=>void; box: FaceBox; label: string; src: string }) {
  const image = useRef<HTMLImageElement>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const img = image.current
    const pane = img?.parentElement
    if (!img || !pane) return
    const fit = () => {
      if (!img.naturalWidth) return
      const [x, y, w, h] = box
      const scale = Math.min(pane.clientWidth / (img.naturalWidth*w), pane.clientHeight / (img.naturalHeight*h)) / 1.85
      const width = scale * img.naturalWidth
      const height = scale * img.naturalHeight
      Object.assign(img.style, {
        width: width+"px", height: height+"px",
        transform: 'translate3d('+(-width*(x+w/2))+'px,'+(-height*(y+h/2))+'px,0)',
        visibility: 'visible',
      })
    }
    const observer = new ResizeObserver(fit)
    observer.observe(pane)
    img.addEventListener("load", fit)
    fit()
    return () => {
      observer.disconnect()
      img.removeEventListener("load", fit)
    }
  }, [box])
  return <figure aria-hidden={label ? undefined : true}>
    <img onLoad={loaded} ref={image} src={src} alt={label+" face detail"} draggable={false} onError={()=>{setFailed(true); unavailable?.()}}/>
    {failed && <span>Preview unavailable</span>}
    {label && !failed && <figcaption title={label}>{label}</figcaption>}
  </figure>
}

export function FaceCompare({ projection, live, faceLight, repairsOnly, repairLabel, id, boxes, rev, close, index, move }: {
  projection?: FaceProjection
  live?: Pick<ComponentProps<typeof LiveAfter>, "rows" | "src" | "preview" | "settings" | "warnings">
  faceLight?: ReactNode
  repairsOnly?: boolean
  repairLabel?: string
  id: string; boxes: FaceBox[]; rev: number; close: () => void
  index:number; move:(amount:number)=>void
}) {
  const [portrait,setPortrait]=useState(false)
  const current = index % boxes.length
  const focus={face:boxes[current],portrait}
  const afterLabel=repairLabel ? "After · "+repairLabel : "After"
  const start = Math.max(0, Math.min(current-2, boxes.length-5))
  return <div className={live ? "face-compare face-studio" : "face-compare"} data-testid="face-compare" onPointerDown={e=>e.stopPropagation()}>
    <div className="face-pair">
      {live || projection ? <>
        <figure>
          <FitPhoto src={renderUrl(id,"before",0)} alt="Before" testId="before-image" focus={focus} projection={projection}/>
          <figcaption>Before</figcaption>
        </figure>
        <figure>
          {live ? <LiveAfter {...live} focus={focus}/> :
            <FitPhoto src={renderUrl(id,"after",rev)} alt="After" focus={focus}/>}
          <figcaption title={afterLabel}>{afterLabel}</figcaption>
        </figure>
      </> : <>
        <Detail box={boxes[current]} label="Before" src={renderUrl(id,"before",0)} />
        <Detail key={rev} box={boxes[current]} label={afterLabel} src={renderUrl(id,"after",rev)} />
      </>}
    </div>
    {(!repairsOnly || boxes.length>1) && <div className="face-nav">
      {live && <div className="face-framing" role="group" aria-label="Framing">
        <button aria-pressed={!portrait} onClick={()=>setPortrait(false)}>Face</button>
        <button aria-pressed={portrait} onClick={()=>setPortrait(true)}>Portrait</button>
      </div>}
      {boxes.length > 1 && <button aria-label="Previous face" onClick={()=>move(-1)}><ChevronLeft size={16}/></button>}
      {boxes.length > 1 && <div className="face-strip" role="group" aria-label="Choose a face">
        {boxes.slice(start,start+5).map((box,i)=>
          <button key={start+i} aria-label={"Inspect face "+(start+i+1)}
            aria-pressed={start+i===current} onClick={()=>move(start+i-current)}>
            {projection ? <FitPhoto src={renderUrl(id,"before",0)} alt="" focus={{face:box,portrait:false}} projection={projection}/> :
              <Detail box={box} label="" src={renderUrl(id,"before",0)} />}
          </button>)}
      </div>}
      {(!live || boxes.length>1) && <span aria-live="polite">{repairsOnly ? "Repair" : "Face"} {current+1} of {boxes.length}</span>}
      {boxes.length > 1 && <button aria-label="Next face" onClick={()=>move(1)}><ChevronRight size={16}/></button>}
      {faceLight}
      <button onClick={close} title="Close comparison (Esc)" aria-label="Close face comparison"><X size={16}/></button>
    </div>}
  </div>
}
