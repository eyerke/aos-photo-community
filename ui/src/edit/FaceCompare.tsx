import { ChevronLeft, ChevronRight, X } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { renderUrl } from "../lib/api.ts"

export type FaceBox = [number, number, number, number]

export function Detail({ box, label, src, loaded }: { loaded?:()=>void; box: FaceBox; label: string; src: string }) {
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
    <img onLoad={loaded} ref={image} src={src} alt={label+" face detail"} draggable={false} onError={()=>setFailed(true)}/>
    {failed && <span>Preview unavailable</span>}
    {label && <figcaption>{label}</figcaption>}
  </figure>
}

export function FaceCompare({ id, boxes, rev, close, index, move }: {
  id: string; boxes: FaceBox[]; rev: number; close: () => void
  index:number; move:(amount:number)=>void
}) {
  const current = index % boxes.length
  const start = Math.max(0, Math.min(current-2, boxes.length-5))
  return <div className="face-compare" data-testid="face-compare" onPointerDown={e=>e.stopPropagation()}>
    <div className="face-pair">
      <Detail box={boxes[current]} label="Before" src={renderUrl(id,"before",0)} />
      <Detail key={rev} box={boxes[current]} label="After" src={renderUrl(id,"after",rev)} />
    </div>
    <div className="face-nav">
      {boxes.length > 1 && <button aria-label="Previous face" onClick={()=>move(-1)}><ChevronLeft size={16}/></button>}
      {boxes.length > 1 && <div className="face-strip" role="group" aria-label="Choose a face">
        {boxes.slice(start,start+5).map((box,i)=>
          <button key={start+i} aria-label={"Inspect face "+(start+i+1)}
            aria-pressed={start+i===current} onClick={()=>move(start+i-current)}>
            <Detail box={box} label="" src={renderUrl(id,"before",0)} />
          </button>)}
      </div>}
      <span aria-live="polite">Face {current+1} of {boxes.length}</span>
      {boxes.length > 1 && <button aria-label="Next face" onClick={()=>move(1)}><ChevronRight size={16}/></button>}
      <button onClick={close} aria-label="Close face comparison"><X size={16}/></button>
    </div>
  </div>
}
