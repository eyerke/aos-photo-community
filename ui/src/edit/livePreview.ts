// Scoped to one frame. Pointer events should never rerender the filmstrip or
// enqueue engine writes. Coalesce high-frequency trackpad events before paint.
export function createLivePreview(frame?:string) {
  const listeners = new Set<()=>void>()
  const next = new Map<string,number>()
  let current = new Map<string,number>()
  let raf = 0
  return {
    frame,
    subscribe(listener:()=>void) {
      listeners.add(listener)
      return ()=>{listeners.delete(listener)}
    },
    snapshot:()=>current,
    change(name:string,value?:number) {
      if(next.get(name)===value) return
      if(value===undefined) next.delete(name)
      else next.set(name,value)
      if(!raf) raf=requestAnimationFrame(()=>{
        raf=0
        current=new Map(next)
        listeners.forEach(fn=>fn())
      })
    },
  }
}
export type LivePreview = ReturnType<typeof createLivePreview>
