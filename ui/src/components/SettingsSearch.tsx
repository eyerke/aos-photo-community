import {useRef, useState} from "react"
import {Search} from "lucide-react"

const topics=[
  ["General","Appearance","light dark system macos theme"],
  ["General","Fix blinks","face eyes burst"],
  ["General","Welcome tour","replay sample setup feedback"],
  ["Storage","Preview cache","clear disk space files storage location"],
  ["Privacy","Photo privacy","local offline data sharing"],
  ["Providers","OpenAI API key","optional photo critique provider connection"],
  ["About","App version","build source license"],
] as const

export function SettingsSearch({select}:{select:(name:typeof topics[number][0])=>void}) {
  const [query,search]=useState("")
  const [index,activate]=useState(0)
  const input=useRef<HTMLInputElement>(null)
  const words=query.trim().toLowerCase().split(/\s+/)
  const matches=topics.filter(topic=>words.every(word=>topic.join(" ").toLowerCase().includes(word)))
  const open=!!query.trim()
  function clear(){search("");activate(0)}
  function choose(i:number){
    if(!matches[i])return
    select(matches[i][0])
    clear()
    input.current?.focus()
  }
  return <div className="prefs-search" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))clear()}}>
    <label><Search size={15} aria-hidden="true"/>
      <input ref={input} type="search" role="combobox" placeholder="Search settings" aria-label="Search settings"
        autoComplete="off" aria-expanded={open} aria-controls={open?"prefs-results":undefined} aria-autocomplete="list"
        aria-activedescendant={open && matches.length ? "prefs-result-"+index : undefined}
        value={query} onChange={e=>{search(e.target.value);activate(0)}}
        onKeyDown={e=>{
          if(e.nativeEvent.isComposing || !open)return
          if(e.key==="Escape"){e.preventDefault();e.stopPropagation();clear()}
          if(e.key==="Enter"){e.preventDefault();choose(index)}
          if(matches.length && (e.key==="ArrowDown" || e.key==="ArrowUp")){
            e.preventDefault()
            activate((index+(e.key==="ArrowDown"?1:-1)+matches.length)%matches.length)
          }
        }}/>
    </label>
    {open && <div role="listbox" aria-label="Matching settings" id="prefs-results">
      {matches.map(([tab,label],i)=><button key={label} role="option" id={"prefs-result-"+i}
        aria-selected={i===index} tabIndex={-1} onMouseDown={e=>e.preventDefault()} onClick={()=>choose(i)}>
        {label}<small>{tab}</small></button>)}
      {!matches.length && <span role="option" aria-disabled="true" aria-selected="false">No settings found</span>}
    </div>}
  </div>
}
