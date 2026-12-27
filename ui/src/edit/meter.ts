export type Warnings = { shadows:boolean; highlights:boolean }
export const clearWarnings:Warnings={shadows:false,highlights:false}
export function toggleWarnings(current:Warnings):Warnings {
  return current.shadows || current.highlights ? clearWarnings : {shadows:true,highlights:true}
}

// The meter samples the decoded photo before diagnostic colors are painted.
// Slider movement reuses these pixels, with no new image requests or writes.
export type Sample = { pixels:Uint8ClampedArray; width:number; height:number }
export type DisplayTransfer = {
  sat:number; tables:number[][]; clarity:number; detail:number
  local?:{key:"skin"|"subject"|"background"|"face_light";amount:number;faces:number[][]}
}

export function sampleImage(image:HTMLImageElement):Sample|null {
  const w=image.naturalWidth,h=image.naturalHeight
  if(!w || !h) return null
  const scale=Math.min(1,192/Math.max(w,h))
  const canvas=document.createElement("canvas")
  const width=canvas.width=Math.max(1,Math.round(w*scale))
  const height=canvas.height=Math.max(1,Math.round(h*scale))
  const ctx=canvas.getContext("2d",{willReadFrequently:true})
  if(!ctx) return null
  // Sample individual pixels. Averaging the neighborhood hides small peaks.
  ctx.imageSmoothingEnabled=false
  ctx.drawImage(image,0,0,width,height)
  const pixels=ctx.getImageData(0,0,width,height).data
  return pixels.some((alpha,i)=>i%4===3 && alpha>0) ? {pixels,width,height} : null
}

function table(curve?:number[]) {
  return Uint8ClampedArray.from({length:256},(_,i)=>{
    if(!curve) return i
    const point=i*(curve.length-1)/255, a=Math.floor(point), b=Math.ceil(point)
    return 255*(curve[a]+(point-a)*(curve[b]-curve[a]))
  })
}

// At thumbnail scale approximate the detail filters with adjacent samples.
// Color and brightness use the same curves as the on-screen preview.
function detail(data:Uint8ClampedArray,width:number,amount:number,radius:number) {
  const original=data.slice()
  const vertical=radius*width*4, horizontal=radius*4
  for(let i=0;i<data.length;i+=4) {
    const x=i/4%width
    const left=x>=radius ? i-horizontal : i
    const right=x+radius<width ? i+horizontal : i
    const up=i>=vertical ? i-vertical : i
    const down=i+vertical<data.length ? i+vertical : i
    for(let c=0;c<3;c++) {
      const mean=(original[left+c]+original[right+c]+original[up+c]+original[down+c])/4
      data[i+c]+=amount*(original[i+c]-mean)
    }
  }
}

function apply(sample:Sample,transfer:DisplayTransfer) {
  const {pixels,width,height}=sample
  const {sat,tables,local}=transfer
  const data=new Uint8ClampedArray(pixels.length)
  const red=table(tables[0])
  const green=tables.length ? table(tables[1]) : red
  const blue=tables.length ? table(tables[2]) : red
  for(let i=0;i<pixels.length;i+=4) {
    data[i]=red[pixels[i]]
    data[i+1]=green[pixels[i+1]]
    data[i+2]=blue[pixels[i+2]]
    data[i+3]=pixels[i+3]
  }
  if(transfer.detail) detail(data,width,transfer.detail,1)
  if(transfer.clarity) detail(data,width,transfer.clarity,2)
  if(sat!==1) for(let i=0;i<data.length;i+=4) {
    const gray=.213*data[i]+.715*data[i+1]+.072*data[i+2]
    for(let c=0;c<3;c++) data[i+c]=gray+(data[i+c]-gray)*sat
  }
  if(!local) return data
  const {key,amount,faces}=local
  const head=key==="skin" || key==="face_light"
  const background=key==="background"
  const masks=faces.length ? faces.map(([x,y,w,h])=>[x+w*.5,y+h*.55,w*(head ? .69 : .85),h*(head ? .74 : 2.15)]) : [[.5,.5,.28,.38]]
  const gain=background ? 1-.17*amount : key==="skin" ? 1 : 1+.22*amount
  const saturation=background ? 1-.28*amount : key==="skin" ? 1+.12*amount : 1
  const sepia=key==="skin" ? Math.max(0,amount*.17) : 0
  // Visit each ellipse's bounds once. A large group should not require
  // testing every face at every sample on every pointer move.
  const outside=new Float64Array(width*height).fill(1)
  for(const [cx,cy,rx,ry] of masks) {
    if(!(rx>0 && ry>0)) continue
    const xEnd=Math.min(width,Math.ceil((cx+rx)*width))
    const yEnd=Math.min(height,Math.ceil((cy+ry)*height))
    const xStart=Math.max(0,Math.floor((cx-rx)*width))
    for(let y=Math.max(0,Math.floor((cy-ry)*height));y<yEnd;y++) {
      const dy=((y+.5)/height-cy)/ry
      for(let x=xStart;x<xEnd;x++) {
        const dx=((x+.5)/width-cx)/rx
        const distance=dx*dx+dy*dy
        if(distance<1) outside[y*width+x]*=Math.max(0,(Math.sqrt(distance)-.36)/.64)
      }
    }
  }
  for(let i=0;i<data.length;i+=4) {
    const alpha=background ? outside[i/4] : 1-outside[i/4]
    if(!alpha) continue
    const r=pixels[i],g=pixels[i+1],b=pixels[i+2]
    const a=r+sepia*(-.607*r+.769*g+.189*b)
    const mid=g+sepia*(.349*r-.314*g+.168*b)
    const last=b+sepia*(.272*r+.534*g-.869*b)
    const gray=.213*a+.715*mid+.072*last
    for(let c=0;c<3;c++) {
      const value=c===0 ? a : c===1 ? mid : last
      data[i+c]+=alpha*(gain*(gray+(value-gray)*saturation)-data[i+c])
    }
  }
  return data
}

export const BINS=64
export function measure(sample:Sample,transfer:DisplayTransfer|null) {
  const pixels=transfer ? apply(sample,transfer) : sample.pixels
  const bins={r:new Uint32Array(BINS),g:new Uint32Array(BINS),b:new Uint32Array(BINS),l:new Uint32Array(BINS)}
  let count=0,shadows=0,highlights=0
  for(let i=0;i<pixels.length;i+=4) {
    if(!pixels[i+3]) continue
    const r=pixels[i],g=pixels[i+1],b=pixels[i+2]
    count++
    if(!(r|g|b)) shadows++
    if(r===255 || g===255 || b===255) highlights++
    bins.r[r>>2]++
    bins.g[g>>2]++
    bins.b[b>>2]++
    bins.l[Math.floor((2126*r+7152*g+722*b)/40000)]++
  }
  return {bins,count,shadows,highlights}
}
