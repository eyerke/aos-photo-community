import {VisionKeywords} from "./AppleTools.tsx"
import {useEffect, useRef, useState} from "react"
import {Check, Plus, Redo2, Tags, Undo2, X} from "lucide-react"
import {api, previewUrl} from "../lib/api.ts"
import {formatInt} from "../lib/format.ts"
import {PhotoThumb} from "./PhotoThumb.tsx"
import {Button} from "./ui/button.tsx"
import {Modal} from "./ui/dialog.tsx"
import "../styles/keywords.css"

type Scope={shoot:string; ids:string[]; hidden?:number; filename?:string}
type Review={
  revision:string; keywords:{word:string;count:number}[]; suggestions:string[]
  action:"Undo"|"Redo"|null; affected:number; changed?:number
}
const key=(s:string)=>s.normalize("NFC").toLowerCase()
const parse=(s:string)=>s.split(/[,\n]/).map(w=>w.trim().replace(/\s+/g," ")).filter(Boolean)
const count=(n:number)=>formatInt(n)+(n===1?" photo":" photos")

export function Keywords({disabled,...props}:Scope & {disabled?:boolean}){
  const [scope,setScope]=useState<Scope>()
  const trigger=useRef<HTMLButtonElement>(null)
  return <>
    <button ref={trigger} className="tag-launch" aria-label="Keywords" title="Organize with keywords"
      disabled={disabled || !props.ids.length} onClick={()=>setScope(props)}>
      <Tags size={16}/><span>Keywords</span>
    </button>
    {scope && <Editor {...scope} close={()=>{setScope(undefined);trigger.current?.focus()}}/>}
  </>
}

function Editor({shoot,ids,hidden,filename,close}:Scope & {close:()=>void}){
  const endpoint="/shoots/"+encodeURIComponent(shoot)+"/keywords"
  const [review,setReview]=useState<Review>()
  const [busy,setBusy]=useState(false)
  const [problem,setProblem]=useState("")
  const [notice,setNotice]=useState("")
  const [input,setInput]=useState("")
  const [remove,setRemove]=useState<string[]>([])
  const [retry,setRetry]=useState(0)
  const field=useRef<HTMLInputElement>(null)
  useEffect(()=>{
    const controller=new AbortController()
    api<Review>(endpoint+"/review",{method:"POST",signal:controller.signal,body:JSON.stringify({frame_ids:ids})})
      .then(row=>{if(!controller.signal.aborted)setReview(row)})
      .catch(e=>{if(!controller.signal.aborted)setProblem(e instanceof Error?e.message:"Unable to load keywords.")})
    return ()=>controller.abort()
  },[ids,endpoint,retry])
  const words=Array.from(new Map(parse(input).map(w=>[key(w),w])).values())
  const full=new Set(review?.keywords.filter(k=>k.count===ids.length).map(k=>key(k.word)))
  const add=words.filter(w=>!full.has(key(w)))
  const conflict=words.some(w=>remove.some(item=>key(item)===key(w)))
  const invalid=conflict?"A keyword cannot be added and removed together.":words.some(w=>Array.from(w).length>80)?
    "Use up to 80 characters per keyword.":add.length>64?"Add up to 64 keywords at a time.":""
  const dirty=add.length+remove.length>0
  function propose(word:string){
    setInput([...words.filter(w=>key(w)!==key(word)),word].join(", ")+", ")
    setRemove(remove.filter(item=>item!==word))
    setNotice("")
    field.current?.focus()
  }
  function reset(){
    setInput("");setRemove([]);setNotice("");setProblem("")
  }
  async function apply(reverse=false){
    if(!review || busy || problem || invalid || (!reverse && !dirty))return
    setBusy(true)
    try{
      const next=await api<Review>(endpoint,{method:"POST",body:JSON.stringify({
        frame_ids:ids,revision:review.revision,add:reverse?[]:add,remove:reverse?[]:remove,reverse,
      })})
      setReview(next)
      reset()
      setNotice(next.changed? (reverse && review.action==="Undo"?"Restored ":"Updated ")+count(next.changed):"Keywords already match.")
    }catch(e){setProblem(e instanceof Error?e.message:"Couldn’t save. Reload to check the current keywords.")}
    finally{setBusy(false)}
  }
  return <Modal open title="Keywords" testId="keyword-dialog" onOpenChange={open=>{if(!open&&!busy)close()}}
    footer={<div className="tag-footer">
      {problem?<Button size="sm" onClick={()=>{setProblem("");setRemove([]);setReview(undefined);setRetry(n=>n+1)}}>Reload</Button>:
        review?.action && !dirty && !input.trim() && <Button variant="ghost" disabled={busy} onClick={()=>void apply(true)}>
          {review.action==="Undo"?<Undo2 size={14}/>:<Redo2 size={14}/>}{review.action} · {formatInt(review.affected)}
        </Button>}
      <Button disabled={busy} onClick={close}>{dirty || input.trim()?"Cancel":"Done"}</Button>
      <Button variant="primary" disabled={busy||!!problem||!!invalid||!dirty||!review} onClick={()=>void apply()}>
        {busy?"Saving…":"Apply"}
      </Button>
    </div>}>
    <div className="tag-body">
      <div className="tag-scope">
        <div>{ids.slice(0,3).map(id=><PhotoThumb key={id} src={previewUrl(id)}/>)}</div>
        <div><strong>{filename||count(ids.length)}</strong>
          <p>Local catalog only{hidden?" · "+formatInt(hidden)+" hidden excluded":""}</p>
        </div>
      </div>
      <label htmlFor="personal-keywords">Add to {ids.length===1?"this photo":"all "+count(ids.length)}</label>
      <input ref={field} id="personal-keywords" value={input} disabled={busy}
        placeholder="Family formals, ceremony, first dance" autoComplete="off"
        onChange={e=>{setInput(e.target.value);setNotice("")}}
        onKeyDown={e=>{if(e.key==="Enter"&&!e.nativeEvent.isComposing){e.preventDefault();void apply()}}}/>
      <p className="tag-hint">Separate keywords with commas. Press Enter to apply.</p>
      {(problem || invalid) && <p role="alert">{problem||invalid}</p>}
      <div role="status">{notice || (!review&&!problem?"Loading keywords…":!dirty && words.length?"Already on every selected photo.":"")}</div>
      {review && <fieldset disabled={busy}>
        {review.keywords.length>0 && <div className="tag-existing">
          {review.keywords.map(({word,count:n})=>{
            const removing=remove.includes(word)
            const adding=add.some(w=>key(w)===key(word))
            return <div key={word} className={removing?"removing":""}>
              <span>{word}</span>
              <small>{removing?"Remove from "+formatInt(n):adding?"Add to "+formatInt(ids.length-n):n===ids.length?"All":formatInt(n)+" of "+formatInt(ids.length)}</small>
              {n<ids.length && !removing && <button aria-label={"Add "+word+" to all"} title="Add to all" disabled={adding} onClick={()=>propose(word)}>{adding?<Check/>:<Plus/>}</button>}
              <button aria-label={(removing?"Keep ":"Remove ")+word} title={removing?"Keep keyword":"Remove keyword"}
                onClick={()=>{
                  setNotice("")
                  if(adding)setInput(words.filter(v=>key(v)!==key(word)).join(", "))
                  setRemove(removing?remove.filter(w=>w!==word):[...remove,word])
                }}>{removing?<Undo2/>:<X/>}</button>
            </div>
          })}
        </div>}
        {ids.length===1 && <VisionKeywords id={ids[0]} propose={propose}
          selected={word=>full.has(key(word)) || words.some(w=>key(w)===key(word))}/>}
        {review.suggestions.length>0 && <div className="tag-suggestions">
          <p>From this shoot</p>
          {review.suggestions.map(word=><button key={word} disabled={add.some(w=>key(w)===key(word))} onClick={()=>propose(word)}><Plus/>{word}</button>)}
        </div>}
      </fieldset>}
    </div>
  </Modal>
}
