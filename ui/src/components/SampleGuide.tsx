import { useState } from "react"
import { X } from "lucide-react"
import { Feedback } from "./Feedback.tsx"

export function SampleGuide({ ready, compare, close }: {
  ready:boolean; compare:(mode:"after"|"side")=>void; close:()=>void
}) {
  const [step,setStep] = useState(0)
  const prompts = ["Your first edit is ready. See it beside the original.",
    "Original on the left. Check the light and color on the right.",
    "Drag Exposure to adjust the light. Press ⌘Z to undo.",
    "Use the filmstrip to switch photos. Choose Cull to review picks or Export to save copies."]
  function advance() {
    if (step===3) return close()
    if (step<2) compare(step===0 ? "side":"after")
    setStep(step+1)
  }
  return <aside aria-label="Sample walkthrough" className="sample-guide cinema-hide">
    <strong>Sample · {step+1} of 4</strong>
    <span aria-live="polite">{ready ? prompts[step] : "Opening the sample…"}</span>
    {step===3 && <Feedback/>}
    <button disabled={!ready} onClick={advance}>{["Compare","Adjust light","Next","Finish"][step]}</button>
    <button aria-label="Close walkthrough" onClick={close}><X size={16}/></button>
  </aside>
}
