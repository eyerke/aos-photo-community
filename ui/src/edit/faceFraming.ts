import { cropAspect, type CropRecipe } from "./recipe.ts"

export type FaceBox = [number,number,number,number]
export type FaceProjection = {
  sourceWidth:number; sourceHeight:number; width:number; height:number
  matrix:[number,number,number,number,number,number]
}

// Match the renderer's pixel edges, including round-to-even and the extra
// pixel on the far edge of an odd centered crop.
function round(value:number) {
  const lo=Math.floor(value)
  return value-lo===.5 ? lo+lo%2 : Math.round(value)
}

export function faceProjection(sourceWidth:number,sourceHeight:number,recipe:CropRecipe):FaceProjection {
  const turns=recipe.rotation/90
  const w=turns%2 ? sourceHeight : sourceWidth, h=turns%2 ? sourceWidth : sourceHeight
  const angle=Math.abs(recipe.angle)<.05 ? 0 : recipe.angle*Math.PI/180
  const cos=Math.cos(angle), sin=Math.sin(angle)
  const fx=recipe.flip_h ? -1 : 1, fy=recipe.flip_v ? -1 : 1
  // Counterclockwise quarter turns, flips in the oriented frame, then
  // clockwise straightening around the optical center.
  const u=[1,0,-1,0][turns], v=[0,-1,0,1][turns]
  const a=cos*fx*u-sin*fy*v, b=sin*fx*u+cos*fy*v
  const c=-cos*fx*v-sin*fy*u, d=-sin*fx*v+cos*fy*u
  const scale=1/(cos+Math.abs(sin)*Math.max(w/h,h/w))
  function extent(n:number,other:number) {
    if(!angle) return n
    if(recipe.constrain) return Math.max(1,n-2*Math.ceil(n*(1-scale)/2))
    return n+2*Math.ceil((n*cos+other*Math.abs(sin)-n)/2)
  }
  const fullW=extent(w,h), fullH=extent(h,w)
  const target=cropAspect(recipe)
  const free=recipe.aspect==="free" ? recipe.crop : null
  const identity=free && !angle && !turns && fx===1 && fy===1 && !recipe.portrait && !recipe.spots.length &&
    free.left<=.001 && free.top<=.001 && free.right>=.999 && free.bottom>=.999
  function edges(n:number,start:number|undefined,end:number|undefined,span:number) {
    if(!identity && start!==undefined && end!==undefined) {
      const left=Math.min(n-1,round(start*n))
      return [left, Math.max(1,round(end*n)-left)]
    }
    const size=Math.min(n,Math.max(1,round(span)))
    return [Math.floor((n-size)/2),size]
  }
  const [left,width]=edges(fullW,free?.left,free?.right,target ? fullH*target : fullW)
  const [top,height]=edges(fullH,free?.top,free?.bottom,target ? fullW/target : fullH)
  const e=(fullW-a*sourceWidth-c*sourceHeight)/2-left
  const f=(fullH-b*sourceWidth-d*sourceHeight)/2-top
  return {sourceWidth,sourceHeight,width,height,matrix:[a,b,c,d,e,f]}
}

export function projectedFaces(originals:FaceBox[], projection?:FaceProjection) {
  const boxes:FaceBox[]=[], indices:number[]=[], masks:FaceBox[]=[]
  for(const [i,original] of originals.entries()){
    if(!projection){
      boxes.push(original)
      masks.push(original)
      indices.push(i)
      continue
    }
    const {sourceWidth,sourceHeight,width,height,matrix:[a,b,c,d,e,f]}=projection
    const [x,y,w,h]=original
    const cx=(x+w/2)*sourceWidth, cy=(y+h/2)*sourceHeight
    const px=(a*cx+c*cy+e)/width, py=(b*cx+d*cy+f)/height
    const fw=(Math.abs(a)*w*sourceWidth+Math.abs(c)*h*sourceHeight)/width
    const fh=(Math.abs(b)*w*sourceWidth+Math.abs(d)*h*sourceHeight)/height
    const face:FaceBox=[px-fw/2,py-fh/2,fw,fh]
    // Include partial masks for live lighting at crop edges. Only offer
    // inspection if the person's center is still in the final image.
    masks.push(face)
    if(px<0 || px>=1 || py<0 || py>=1) continue
    indices.push(i)
    boxes.push(face)
  }
  return {boxes,indices,masks,projection}
}
