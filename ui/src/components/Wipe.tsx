import { ChevronsLeftRight } from "lucide-react"
import { useState, type ReactNode } from "react"

export function Wipe({left,right,label}:{left:ReactNode;right:ReactNode;label:string}) {
  const [split,setSplit] = useState(50)
  return <div className="look-wipe" onDoubleClick={()=>setSplit(50)}>
    {right}
    <div style={{clipPath:`inset(0 ${100-split}% 0 0)`}}>{left}</div>
    <span style={{left:split+"%"}}><ChevronsLeftRight size={19}/></span>
    <input aria-label="Preset comparison divider" aria-valuetext={split+"% "+label} type="range"
      value={split} min={0} max={100} onChange={event=>setSplit(+event.target.value)}/>
  </div>
}
