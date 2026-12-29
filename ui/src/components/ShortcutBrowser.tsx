import {Close} from "@radix-ui/react-dialog"
import {Search, X} from "lucide-react"
import {useState} from "react"
import {SHORTCUTS} from "../shortcuts.tsx"

const groups = ["All","Cull","Edit","View","Review"] as const
export function ShortcutBrowser() {
  const [query,setQuery]=useState("")
  const [group,setGroup]=useState<typeof groups[number]>("All")
  const needle=query.trim().toLowerCase()
  const chord=needle.replace(/command|cmd/g,"⌘").replace(/option|alt/g,"⌥")
    .replaceAll("shift","⇧").replace(/([⌘⇧⌥])\s*\+?\s*(?=.)/g,"$1")
  const rows=SHORTCUTS.filter(row=>(group==="All" || row.group===group) &&
    (row.keys.toLowerCase().includes(chord) ||
      [row.action,row.keys,row.group,row.bound].some(value=>value.toLowerCase().includes(needle))))
  return <div className="shortcut-browser">
    <div className="shortcut-top">
      <label><Search size={16}/><input aria-label="Find a shortcut" type="search" placeholder="Search actions or keys" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <div role="group" aria-label="Shortcut category">{groups.map(g=>
        <button key={g} aria-pressed={g===group} onClick={()=>setGroup(g)}>{g}</button>)}</div>
    </div>
    <div className="shortcut-results">
      {!rows.length && <div role="status">No matching shortcuts. <button onClick={()=>{setGroup("All");setQuery("")}}>Clear search</button></div>}
      {groups.slice(1).map(g=>{
        const matches=rows.filter(r=>r.group===g)
        if (!matches.length) return null
        return <section key={g}>
          <h2>{g}</h2>
          <ul>{matches.map(r=><li key={r.keys+r.action}>
            <div>{r.action}<small>{r.bound}</small></div><kbd>{r.keys}</kbd>
          </li>)}</ul>
        </section>
      })}
    </div>
    <Close aria-label="Close shortcuts" className="shortcut-close"><X size={17}/></Close>
    <p>Shortcuts pause while you type in a field.</p>
  </div>
}
