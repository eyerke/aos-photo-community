import {useEffectEvent, useLayoutEffect, useState} from "react"
import {createPortal} from "react-dom"
import {Flag, Star} from "lucide-react"
import {PhotoThumb} from "../components/PhotoThumb.tsx"
import {previewUrl, type Frame} from "../lib/api.ts"
import {formatInt} from "../lib/format.ts"

const delay = 185
const blocked = () => document.querySelector('[role="dialog"],[role="alertdialog"],dialog[open]')

// Keep the grid mounted. Its existing arrow navigation, virtualization and
// focused frame remain the single source of truth while the key is held.
export function GridPeek({frame, position, total, open}:{
  frame:Frame; position:number; total:number; open:(id:string)=>void
}) {
  const [visible,show] = useState(false)
  const current = useEffectEvent(()=>frame.id)
  const inspect = useEffectEvent((id:string)=>open(id))
  useLayoutEffect(()=>{
    let held:string|undefined
    let timer:number|undefined
    let enlarged=false
    function cancel(){
      clearTimeout(timer)
      held=undefined
      enlarged=false
      show(false)
    }
    function enlarge(){
      if(blocked()) return cancel()
      clearTimeout(timer)
      enlarged=true
      show(true)
    }
    function down(event:KeyboardEvent){
      if(event.isComposing || event.defaultPrevented || blocked())return cancel()
      if(event.ctrlKey || event.metaKey || event.altKey || event.shiftKey)return cancel()
      if(held && event.code!=="Space"){
        if(["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Home","End"].includes(event.key)){
          enlarge()
          return
        }
        if(event.key==="Escape"){
          event.preventDefault()
          event.stopImmediatePropagation()
          cancel()
        } else if(event.key==="Tab") cancel()
        else {
          // Do not rate or launch a command through a read-only preview.
          event.preventDefault()
          event.stopImmediatePropagation()
        }
        return
      }
      if(event.code!=="Space") return
      if(event.target!==document.body &&
        !(event.target instanceof HTMLElement && event.target.matches('[data-testid="cull-tile"][data-focused=true]')))return
      event.preventDefault()
      event.stopImmediatePropagation()
      if(held || event.repeat)return
      held=current()
      timer=window.setTimeout(enlarge,delay)
    }
    function up(event:KeyboardEvent){
      if(event.code!=="Space" || !held)return
      event.preventDefault()
      event.stopImmediatePropagation()
      const id=held
      const tap=!enlarged && id===current() && !blocked()
      cancel()
      if(tap)inspect(id)
    }
    window.addEventListener("keydown",down,true)
    window.addEventListener("keyup",up,true)
    window.addEventListener("blur",cancel)
    window.addEventListener("pointerdown",cancel,true)
    document.addEventListener("visibilitychange",cancel)
    return ()=>{
      clearTimeout(timer)
      window.removeEventListener("keydown",down,true)
      window.removeEventListener("keyup",up,true)
      window.removeEventListener("blur",cancel)
      window.removeEventListener("pointerdown",cancel,true)
      document.removeEventListener("visibilitychange",cancel)
    }
  },[])
  if(!visible)return null
  return createPortal(<div className="grid-peek" data-testid="grid-peek">
    <PhotoThumb src={previewUrl(frame.id)} eager alt={frame.filename}/>
    <footer>
      <span>{formatInt(position)} / {formatInt(total)}</span>
      <strong role="status">{frame.filename}</strong>
      {frame.pick===1 && <Flag size={14} fill="currentColor" aria-label="Flagged"/>}
      {frame.pick===-1 && <span>Rejected</span>}
      {!!frame.rating && <span><Star size={14} fill="currentColor" aria-hidden/> {frame.rating}</span>}
      <small>← → Browse　 Release to return</small>
    </footer>
  </div>, document.body)
}
