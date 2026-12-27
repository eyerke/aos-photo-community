import {Check,ChevronRight,ScanEye,X} from "lucide-react"
import {currentCheck,type SpotCheck} from "./spotCheck.ts"

export function SpotCheckBar({plan,activeId,busy,advance,stop,changed}:{
  plan:SpotCheck;activeId?:string;busy:boolean;advance:()=>void;stop:()=>void;changed:boolean
}){
  const target=currentCheck(plan)
  const remaining=plan.order.length-plan.checked.size
  const resume=target && target!==activeId
  const expands=target && changed && plan.neighbors.get(target)?.some(id=>!plan.checked.has(id))
  const status=!remaining?"Review complete":!target?"Sample complete":resume?"Review paused":
    plan.nearby.length?"Nearby photo":plan.full?"Remaining photos":"Exposure check"
  return <div className="reference-bar cinema-hide exposure-check" role="group" aria-label="Exposure check">
    <span role="status" aria-live="polite" aria-atomic="true">
      <ScanEye size={15}/><strong>{status}</strong>
      <small className="num">{plan.checked.size} of {plan.order.length} checked</small>
    </span>
    {target && !resume && <small className="check-hint">{expands?"Nearby photos next":plan.nearby.length?"Within one minute":plan.full?"Review every photo":"Every 10th photo per camera"}</small>}
    {remaining>0 && <button disabled={busy} aria-keyshortcuts="n" title="Continue exposure check (N)" onClick={advance}>
      {resume?"Resume":!target?"Check remaining":<><Check size={14}/>Checked</>}<ChevronRight size={14}/>
    </button>}
    <button aria-label="End exposure check" title="End exposure check" onClick={stop}><X size={15}/></button>
  </div>
}
