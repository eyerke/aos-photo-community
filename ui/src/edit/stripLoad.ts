// A visible lazy image can still start a full RAW conversion. Keep one
// speculative request alongside the focused photo, with the exact same URL.
export function orderForReview(indices:number[],focus:number,direction:number) {
  // If the next image finishes before the keypress, prepare one more in
  // that direction before reaching back to the previous photo.
  const cost=(i:number)=>Math.abs(i-focus)+((i-focus)*direction<0 ? 1 : 0)
  return indices.sort((a,b)=>cost(a)-cost(b) || (b-a)*direction)
}

export function loadStrip(node:HTMLElement,focus:number,direction:number) {
  const images=Array.from(node.querySelectorAll<HTMLImageElement>("img[data-strip-src]"))
  const visible=new Map<number,HTMLImageElement>()
  let closed=false
  function start(img:HTMLImageElement) {
    if(!img.hasAttribute("src")) img.src=img.dataset.stripSrc!
  }
  function advance() {
    if(closed) return
    const waiting:number[]=[]
    for(const [i,img] of visible) {
      if(i===focus) continue
      if(!img.hasAttribute("src")) waiting.push(i)
      else if(!img.complete) return
    }
    if(waiting.length) start(visible.get(orderForReview(waiting,focus,direction)[0])!)
  }
  const observer=new IntersectionObserver(entries=>{
    for(const entry of entries) {
      const img=entry.target as HTMLImageElement
      const i=Number(img.dataset.stripIndex)
      if(entry.isIntersecting && entry.intersectionRect.width>0) visible.set(i,img)
      else visible.delete(i)
    }
    advance()
  },{root:node,rootMargin:"0px 160px"})
  images.forEach(img=>{
    img.addEventListener("load",advance)
    img.addEventListener("error",advance)
    if(Number(img.dataset.stripIndex)===focus) start(img)
    else observer.observe(img)
  })
  return ()=>{
    closed=true
    observer.disconnect()
    for(const img of images) {
      img.removeEventListener("load",advance)
      img.removeEventListener("error",advance)
    }
  }
}
