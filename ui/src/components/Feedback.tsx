import { useState } from "react"
import { ArrowUpRight, MessageCircle } from "lucide-react"
import { api } from "../lib/api.ts"
import { Button } from "./ui/button.tsx"
import { Modal } from "./ui/dialog.tsx"
import { ResourceLink } from "./ResourceLink.tsx"

function version(value: string) {
  return /^\d+\.\d+\.\d+$/.test(value) ? value : "unknown"
}
export function Feedback() {
  const [open,setOpen] = useState(false)
  const [report,setReport] = useState("")
  const [include,setInclude] = useState(false)
  const [note,setNote] = useState("")
  const [status,setStatus] = useState("")
  async function show() {
    setOpen(true)
    setStatus("")
    setReport("")
    try {
      const health = await api<{app:string;engine:string}>("/health")
      setReport("Studio—Y Photo " + version(health.app) + " · Engine " + version(health.engine))
    } catch { setReport("Engine unavailable") }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText([note.trim(), include ? report : ""].filter(Boolean).join("\n\n"))
      setStatus("Copied. Paste into a new issue and review before posting.")
    } catch { setStatus("Select your notes and copy them with ⌘C.") }
  }
  return <>
    <button className="feedback-link" onClick={()=>void show()}><MessageCircle size={15}/>Give feedback</button>
    <Modal title="Give feedback" open={open} onOpenChange={setOpen}>
      <div className="space-y-3">
        <label className="block">What happened? What did you expect?
          <textarea value={note} maxLength={3000} onChange={e=>{setNote(e.target.value);setStatus("")}}
            placeholder="I was trying to…" className="studio-input mt-2 w-full" style={{height:120,padding:12}}/>
        </label>
        <label className="flex gap-2 items-center"><input type="checkbox" checked={include}
          onChange={e=>{setInclude(e.target.checked);setStatus("")}}/>Include diagnostics</label>
        {include && <p className="select-text">{report || "Checking versions…"}</p>}
        <p>GitHub issues are public. Leave out names, photo paths and keys. Nothing is posted automatically.</p>
        <div className="flex gap-4 items-center">
          <Button disabled={!note.trim() || (include && !report)} onClick={()=>void copy()}>Copy feedback</Button>
          <ResourceLink resource="feedback">Open GitHub <ArrowUpRight size={13}/></ResourceLink>
          <Button variant="ghost" className="ml-auto" onClick={()=>setOpen(false)}>Done</Button>
        </div>
        {status && <p role="status">{status}</p>}
      </div>
    </Modal>
  </>
}
