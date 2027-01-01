import {nextBurst} from "./compare.ts"
import {startTransition, useState, type Dispatch, type SetStateAction} from "react"
import type {Frame} from "../lib/api.ts"

// A pin belongs to one comparison. Only replace the other visible selection,
// leaving any selections outside this review (including filtered photos) alone.
export function useComparePair(
  enabled:boolean, pool:Frame[], selected:ReadonlySet<string>,
  setSelected:Dispatch<SetStateAction<string[]>>, focus:(id:string)=>void
) {
  const [layout,setLayout]=useState<{left:string;reference?:string;swapped?:boolean}>()
  const frames=enabled ? pool.filter(item=>selected.has(item.id)).slice(0,4) : []
  const pair=frames.length===2
  const canPin=pair && pool.length>2
  if(layout && (!pair || !frames.some(f=>f.id===layout.left) ||
    (layout.reference && (!canPin || !frames.some(f=>f.id===layout.reference))))) setLayout(undefined)
  if(pair && layout && frames[1].id===layout.left) frames.reverse()
  const reference=pair ? frames.find(f=>f.id===layout?.reference) : undefined
  const candidate=reference ? frames.find(f=>f.id!==reference.id) : undefined
  const index=candidate ? pool.findIndex(f=>f.id===candidate.id) : -1

  function toggle(id:string) {
    if(!canPin || !frames.some(f=>f.id===id)) return
    setLayout({...layout,left:frames[0].id,reference:id===reference?.id ? undefined : id})
  }

  // Change the order only. The same zoom stages follow their photos across
  // the divider and the active decision target stays on the same frame.
  function swap() {
    if(pair) setLayout({...layout,left:frames[1].id,swapped:!layout?.swapped})
  }

  function visit(id:string) {
    if(!reference || !candidate || !pool.some(f=>f.id===id)) return
    // Loupe changes focus via the router. Commit its route and the visible
    // pair together so the decision bar never targets a displaced frame.
    startTransition(()=>{
      if(id!==reference.id && id!==candidate.id) {
        setSelected(ids=>ids.map(item=>item===candidate.id ? id : item))
        setLayout({...layout,left:frames[0].id===reference.id ? reference.id : id,reference:reference.id})
      }
      focus(id)
    })
  }

  function neighbor(direction:number) {
    if(!reference || index<0) return
    const next=pool[index+direction]
    return next?.id===reference.id ? pool[index+2*direction] : next
  }
  const previous=neighbor(-1), next=neighbor(1)
  function move(delta:number) {
    const item=delta<0 ? previous : next
    if(item) visit(item.id)
  }
  function jumpBurst(delta:1|-1) {
    const item=nextBurst(pool,index,delta,reference?.id)
    if(item) visit(item.id)
  }
  return {frames,jumpBurst,canPin,referenceId:reference?.id,visit,move,toggle,previous,next,index,swap,swapped:layout?.swapped}
}

export type ComparePair = ReturnType<typeof useComparePair>
