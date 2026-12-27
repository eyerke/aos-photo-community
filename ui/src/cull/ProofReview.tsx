import {useLayoutEffect, useRef} from "react"
import {Scan} from "lucide-react"
import type {ProofReview} from "./useProofReview.ts"

export function ProofSwitch({review}:{review:ProofReview}) {
  const {original,select,outlined,outline,regions} = review
  return <>
    <div className="proof-switch" role="group" aria-label="Eye repair preview">
      <button type="button" aria-pressed={original} onClick={()=>select(true)}
        title="View the original photo and its eye checks. Hold Space for a quick look.">Original</button>
      <button type="button" aria-pressed={!original} onClick={()=>select(false)}>Repaired</button>
    </div>
    {review.src && review.image===null && <button type="button" className="underline" onClick={review.tryAgain}>Retry preview</button>}
    {!!regions.length && <button type="button" className="proof-outline" aria-label="Outline repairs"
      aria-pressed={outlined} title="Outline repairs (M)" onClick={()=>outline(!outlined)}><Scan size={16}/></button>}
  </>
}

// Sample the decoded Loupe image. Never fetch another full-size photo per face.
// The measured windows include edge padding and use display-oriented coordinates.
export function ProofCrop({image,area,alt}:{image:HTMLImageElement;area?:number[];alt:string}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [x,y,w,h] = area ?? []
  const width = w*image.naturalWidth, height = h*image.naturalHeight
  const aligned = width>0 && height>0 && Math.abs(width/height-1)<.03
  useLayoutEffect(()=>{
    const ctx = canvas.current?.getContext("2d")
    if (!ctx || !aligned) return
    ctx.clearRect(0,0,256,256)
    ctx.imageSmoothingQuality = "high"
    ctx.drawImage(image,x*image.naturalWidth,y*image.naturalHeight,width,height,0,0,256,256)
  },[image,aligned,x,y,width,height])
  if (!aligned) return <span className="proof-unavailable">Check in Loupe</span>
  return <canvas ref={canvas} width={256} height={256} role="img" aria-label={alt} className="absolute inset-0 h-full w-full"/>
}
