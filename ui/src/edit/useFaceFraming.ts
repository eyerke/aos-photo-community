import { useEffect, useMemo, useState } from "react"
import { renderUrl } from "../lib/api.ts"
import { preservesFacePositions, type CropRecipe } from "./recipe.ts"
import { faceProjection, projectedFaces, type FaceBox } from "./faceFraming.ts"

export function useFaceFraming(id:string|undefined,originals:FaceBox[],recipe?:CropRecipe) {
  // Resolve geometry against the actual working render. RAW sensor and
  // thumbnail dimensions can have different orientations or aspect ratios.
  const src=id && originals.length && recipe && !preservesFacePositions(recipe) ? renderUrl(id,"before",0) : ""
  const [size,setSize]=useState<{src:string;w:number;h:number}>()
  useEffect(()=>{
    if(!src) return
    const img=new Image()
    img.onload=()=>{
      if(img.naturalWidth && img.naturalHeight) setSize({src,w:img.naturalWidth,h:img.naturalHeight})
    }
    img.src=src
    return ()=>{img.onload=null}
  },[src])
  return useMemo(()=>{
    if(!src || !recipe) return projectedFaces(originals)
    if(size?.src!==src) return projectedFaces([])
    return projectedFaces(originals,faceProjection(size.w,size.h,recipe))
  },[src,size,recipe,originals])
}
