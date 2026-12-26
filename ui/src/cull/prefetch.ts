/** Limit speculative downloads during fast scrubbing. Only retain the latest
 * window of pending requests. A visible image always loads independently. */
export function previewQueue(create:()=>HTMLImageElement, limit=3, capacity=48) {
  const active = new Set<string>()
  const warmed = new Set<string>()
  let pending:string[]=[]
  function pump() {
    while (pending.length && active.size<limit) {
      const url=pending.shift()!
      if(active.has(url) || warmed.has(url)) continue
      active.add(url)
      const image=create()
      function finish(ok:boolean) {
        image.onload=image.onerror=null
        active.delete(url)
        if(ok) {
          warmed.add(url)
          if(warmed.size>capacity) warmed.delete(warmed.values().next().value!)
        }
        pump()
      }
      image.onload=()=>finish(true)
      image.onerror=()=>finish(false)
      image.decoding="async"
      image.src=url
    }
  }
  return (urls:string[])=>{
    pending=[...new Set(urls)].filter(url=>url && !active.has(url) && !warmed.has(url))
    pump()
  }
}

export const prefetchUrls=previewQueue(()=>new Image())
