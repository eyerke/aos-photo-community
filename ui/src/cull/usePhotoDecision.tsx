import { Undo2 } from "lucide-react"
import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { api, ApiError, type Frame } from "../lib/api.ts"
import { cullCommand } from "./keys.ts"

export type Decision = { pick?:number; rating?:number; label?:string; undo?:string }
export type DecisionResult = {frame:Frame;token:string|null;next_undo?:{id:string;token:string}|null}

export function useDecisionSession() {
  const [session]=useState(()=>Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-"))
  return session
}

type Receipt = { frame: Frame; token:string|null; message:string }

export function reviewKey(event:KeyboardEvent, frame:Frame): Decision | undefined {
  if (event.shiftKey || event.altKey || event.metaKey || event.ctrlKey || event.isComposing) return
  const action = cullCommand({key:event.key}, "loupe")
  switch (action?.type) {
    case "pick": return {pick:1}
    case "reject": return {pick:-1}
    case "unflag": return {pick:0}
    case "rate": return {rating:action.stars}
    case "label": return {label:frame.label === action.color ? "" : action.color}
  }
}

function describe(body:Decision) {
  if (body.undo) return "Restored"
  if (body.pick !== undefined) return body.pick === 1 ? "Flagged" : body.pick === -1 ? "Rejected" : "Unflagged"
  if (body.rating !== undefined) return body.rating ? body.rating + " ★" : "Rating cleared"
  return body.label || "Label cleared"
}

// Schedule navigation only for the newest successful decision. Leaving the
// photo (even if we come back), changing modes or disabling advance cancels it.
export function useAutoAdvance(activeId:string|null|undefined, enabled:boolean, context:unknown) {
  const version=useRef(0)
  useLayoutEffect(()=>()=>{version.current++},[activeId,enabled,context])
  return (advance:()=>void)=>{
    const ticket=++version.current
    return ()=>{
      if(enabled && version.current===ticket && !document.querySelector('[role="dialog"]')) advance()
    }
  }
}

// The engine issues a single undo token per shoot. Preserve write order even
// when the photographer navigates before a reply arrives.
export function usePhotoDecision(shootId:string, update:(frame:Frame)=>void) {
  const session = useDecisionSession()
  const history = useRef<Receipt[]>([])
  const writes = useRef(Promise.resolve())
  const [pending,setPending] = useState(0)
  const [last,setLast] = useState<Receipt>()
  const [visible,setVisible] = useState(false)
  const [issue,setIssue] = useState("")
  useEffect(()=>{
    if (!last || pending) return
    const timer = window.setTimeout(()=>setVisible(false), 4800)
    return ()=>window.clearTimeout(timer)
  },[last,pending])

  function save(frame:Frame, body:Decision, after?:()=>void) {
    setPending(n=>n+1)
    const task = writes.current.then(async()=>{
      try {
        const result = await api<DecisionResult>(`/shoots/${shootId}/review-decision`, {
          method:"POST", body:JSON.stringify({frame_id:frame.id,review_session:session,...body})
        })
        update(result.frame)
        const receipt={...result,message:describe(body)}
        if (body.undo) {
          history.current.pop()
          const prior=history.current.at(-1)
          if (prior && result.next_undo?.id===prior.frame.id) {
            setLast({...prior,token:result.next_undo.token})
            setVisible(false)
          } else {
            history.current=[]
            setLast(receipt)
            setVisible(true)
          }
        } else {
          history.current=[...history.current.slice(-49),receipt]
          setLast(receipt)
          setVisible(true)
        }
        after?.()
      } catch (error) {
        setIssue(frame.filename + " · " + (error instanceof Error ? error.message : "Couldn’t save. Try again."))
        if (body.undo && error instanceof ApiError && error.status === 409) {
          setLast(undefined)
          try {
            update(await api<Frame>("/frames/"+frame.id))
          } catch { setIssue("Couldn’t refresh " + frame.filename + ". Reopen the shoot.") }
        }
      } finally {
        setPending(n=>n-1)
      }
    })
    writes.current = task
  }

  function undo() {
    if (!pending && last?.token) save(last.frame,{undo:last.token})
  }

  const feedback = issue ? <div className="decision-receipt" role="alert">
    <span>{issue}</span><button onClick={()=>setIssue("")}>Dismiss</button>
  </div> : visible && last ? <div className="decision-receipt" role="status">
    <span>{last.message} · {last.frame.filename}</span>
    {last.token && <button aria-label="Undo last decision" disabled={!!pending} onClick={undo}><Undo2 size={14}/>Undo</button>}
  </div> : null
  return {save,undo,pending,feedback,last}
}
