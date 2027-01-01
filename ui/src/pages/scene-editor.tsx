import {type CSSProperties, useEffect, useEffectEvent, useRef, useState} from "react"
import {useNavigate} from "react-router-dom"
import {ArrowLeft, Check, Columns2, LockKeyhole, Maximize2, Minimize2, RotateCcw, ScanFace} from "lucide-react"
import {api} from "../lib/api.ts"
import {picture, type Photo} from "../lib/portraits.ts"
import {clock, describe, pool, proof, protectedPhoto, send, signed, tile, title, tools,
  type Lesson, type Measure, type Moves, type Plan} from "../lib/scenes.ts"
import {manualMoves, tryMove, type Trials} from "../lib/sceneTrials.ts"
import {SceneTrials} from "./scene-trials.tsx"
import {typingTarget} from "../shortcuts.tsx"

type Props = {path:string;id:string;revision:string;group:Photo[];raw:string;lessons:Lesson[]
  lock:(b:boolean)=>void;mark:(b:boolean)=>void;move:(r:string)=>void}

// Fast display approximation only while the verified sidecar is rendering.
function draft(m:Moves) {
  const light=2**((m.Exposure2012||0)*.5) + (m.Shadows2012||0)*.0018 + (m.Highlights2012||0)*.0012
  const contrast=1+((m.Contrast2012||0)+(m.Clarity2012||0)*.46+(m.Texture||0)*.25)*.004
  const warm=(m.Temperature||0)/2400, tint=(m.Tint||0)/35
  return [light,contrast,warm,tint]
}
function Face({src,tileSrc,box}:{src:string;tileSrc:string;box:number[]}){
  const target=useRef<HTMLCanvasElement>(null)
  useEffect(()=>{
    const full=new Image(), quick=new Image()
    let complete=false
    function draw(img:HTMLImageElement){
      if(complete)return
      const canvas=target.current
      const ctx=canvas?.getContext("2d")
      if(!ctx||!canvas)return
      const [x,y,w,h]=box
      const side=Math.min(img.width,img.height,Math.max(w*img.width,h*img.height)*1.8)
      const left=Math.max(0,Math.min(img.width-side,(x+w/2)*img.width-side/2))
      const top=Math.max(0,Math.min(img.height-side,(y+h/2)*img.height-side/2))
      ctx.drawImage(img,left,top,side,side,0,0,240,240)
      complete=img===full
      canvas.dataset.ready=complete?"full":"tile"
    }
    quick.onload=()=>draw(quick)
    full.onload=()=>draw(full)
    quick.src=tileSrc
    full.src=src
    return ()=>{full.onload=null;quick.onload=null}
  },[src,tileSrc,box])
  return <canvas width={240} height={240} ref={target}/>
}

export function SceneEditor({path,id,revision,group,raw,lessons,lock,mark,move}:Props){
  const nav=useNavigate()
  const photo=group.find(r=>r.raw===raw)!
  const [{moves,trials:history},edit]=useState<{moves:Moves;trials:Trials}>({moves:{},trials:{}})
  const [stats,measure]=useState<Record<string,Measure>>({})
  const [error,fail]=useState("")
  const [preview,setPreview]=useState<{moves:Moves;src:string}>()
  const [plan,propose]=useState<Plan>()
  const [proofs,draw]=useState<Record<string,string>>({})
  const [selected,pick]=useState<string[]>([])
  const [view,show]=useState("Photo")
  const [focus,zen]=useState(false)
  const [peek,hold]=useState(false)
  const [busy,wait]=useState("")
  const [loaded,ready]=useState(false)
  const [retry,again]=useState(0)
  const strip=useRef<HTMLDivElement>(null)
  const changed=Object.values(moves).some(Boolean)
  const invalid=protectedPhoto(photo)
  const verified=changed&&preview?.moves===moves?preview.src:""
  const before=picture(id,raw)
  const [light,contrast,warm,tint]=draft(moves)
  const trials=lessons.filter(l=>l.scene===photo.scene&&l.camera===photo.camera)
  const faces=group.flatMap(r=>(stats[r.raw]?.boxes??[]).filter(b=>b[2]>=.022&&b[3]>=.022).slice(0,4).map((box,i)=>({r,box,i})))
  function change(next:Moves, field?:keyof Moves, trial?:Lesson){
    const state=trial?tryMove(history,moves,trial):manualMoves(history,next,field)
    mark(Object.values(state.moves).some(Boolean))
    edit(state)
    fail("")
  }
  useEffect(()=>{
    strip.current?.querySelector('[aria-current=true]')?.scrollIntoView({block:"nearest",inline:"nearest"})
    const c=new AbortController()
    void pool(group,c.signal,async r=>{
      const data=await api<Measure>(path+"/"+r.raw+"/measure",{signal:c.signal})
      if(!c.signal.aborted)measure(s=>({...s,[r.raw]:data}))
    }).catch(e=>{if(!c.signal.aborted)fail(e.message)})
    return ()=>c.abort()
  },[path,group,retry])
  useEffect(()=>{
    if(!changed||verified)return
    const c=new AbortController()
    const timer=setTimeout(()=>{
      proof(path,revision,raw,moves,c.signal).then(src=>{
        if(!c.signal.aborted)setPreview({moves,src})
      }).catch(e=>{if(!c.signal.aborted)fail(e.message)})
    },380)
    return ()=>{clearTimeout(timer);c.abort()}
  },[path,revision,raw,moves,changed,verified,retry])
  useEffect(()=>{
    if(!plan)return
    const c=new AbortController()
    void pool(Object.keys(plan.edits).filter(k=>k!==raw),c.signal,async k=>{
      const src=await proof(path,revision,k,plan.edits[k],c.signal)
      if(!c.signal.aborted)draw(p=>({...p,[k]:src}))
    }).catch(e=>{if(!c.signal.aborted)fail(e.message)})
    return ()=>c.abort()
  },[plan,path,revision,raw,retry])

  async function request(commit:boolean) {
    if(busy)return
    lock(true);wait(commit?"Saving…":"Matching light…");fail("")
    try{
      if(commit&&plan){
        const out=await send<{key:string}>(path+"/save",{revision,token:plan.token,selected})
        nav("/review/"+out.key)
      }else{
        const result=await send<Plan>(path+"/match",{raw,revision,moves})
        draw({[raw]:verified})
        propose(result);pick(Object.keys(result.edits));show("Photo");zen(false)
      }
    }catch(e){fail((e as Error).message)}
    finally{lock(false);wait("")}
  }

  const key=useEffectEvent((e:KeyboardEvent)=>{
    if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||busy)return
    const slider=e.target instanceof HTMLInputElement&&e.target.type==="range"
    if(typingTarget(e.target)&&(!slider||e.key.startsWith("Arrow")))return
    if(e.code==="Backslash"){hold(true);e.preventDefault();return}
    if(e.repeat)return
    if(e.key==="Escape"){
      if(focus)zen(false)
      else if(view!=="Photo")show("Photo")
      else if(plan)propose(undefined)
      else return
    }else if(e.code==="KeyF"&&!plan)zen(!focus)
    else if(e.code==="KeyC"&&!plan)show(view==="Compare"?"Photo":"Compare")
    else if(!plan&&(e.key==="ArrowLeft"||e.key==="ArrowRight")){
      const next=group[group.indexOf(photo)+(e.key==="ArrowLeft"?-1:1)]
      if(next)move(next.raw)
    }else return
    e.preventDefault()
  })
  useEffect(()=>{
    function down(e:KeyboardEvent){key(e)}
    function up(e:KeyboardEvent){if(e.code==="Backslash")hold(false)}
    function blur(){hold(false)}
    window.addEventListener("keydown",down);window.addEventListener("keyup",up);window.addEventListener("blur",blur)
    return ()=>{window.removeEventListener("keydown",down);window.removeEventListener("keyup",up);window.removeEventListener("blur",blur)}
  },[])

  if(plan)return <div className="sc-check">
    <div className="sc-title">
      <button className="pr-btn" disabled={!!busy} onClick={()=>{propose(undefined);fail("")}}><ArrowLeft size={15}/>Adjust</button>
      <div><h1>Perfect the scene</h1><p>{selected.length} of {group.length} selected · Hold \ to compare with the saved edits</p></div>
      <button className="pr-btn" disabled={!!busy} onClick={()=>pick(selected.length>1?[raw]:Object.keys(plan.edits))}>
        {selected.length>1?"Only this photo":"Select matches"}</button>
    </div>
    <div className="sc-choices">{group.map(r=>{
      const values=plan.edits[r.raw], on=selected.includes(r.raw)
      return <button key={r.raw} aria-pressed={on} disabled={!values||!!busy}
        title={values?describe(values):protectedPhoto(r)?"Approved or skipped":"Different lighting or face visibility"}
        onClick={()=>pick(on?selected.filter(k=>k!==r.raw):[...selected,r.raw])}>
        <div><img src={peek||!values||!proofs[r.raw]?tile(path,r.raw):proofs[r.raw]} alt={r.name}/>
          {values&&<span>{on&&<Check size={15} strokeWidth={3}/>}</span>}</div>
        <strong>{r.name}{r.raw===raw?" · Reference":""}</strong>
        <small>{!values?protectedPhoto(r)?"Protected":"Different light or faces":!proofs[r.raw]?"Rendering…":
          describe(values)}</small>
      </button>
    })}</div>
    <footer><div><strong>Save a separate review</strong><p>Unchanged photos keep their decisions. Your RAWs and existing XMPs stay in place.</p></div>
      {error&&<button role="alert" onClick={()=>{fail("");again(x=>x+1)}}>{error} Retry</button>}
      <button className="pr-btn pr-primary" disabled={!!busy||!selected.length||selected.some(k=>!proofs[k])}
        onClick={()=>request(true)}>{busy||"Save "+selected.length+(selected.length===1?" change":" changes")}</button></footer>
  </div>

  return <div className={"sc-edit"+(focus?" sc-focus":"")}>
    <div className="sc-stage">
      <div className="sc-tools">
        <strong>{photo.name}</strong>
        <div className="pr-mode">
          <button aria-pressed={view==="Compare"} title="Compare (C)" onClick={()=>show(view==="Compare"?"Photo":"Compare")}><Columns2 size={15}/>Compare</button>
          <button aria-pressed={view==="Faces"} onClick={()=>show(view==="Faces"?"Photo":"Faces")}><ScanFace size={16}/>Faces</button>
        </div>
        <button aria-label="Focus mode" aria-pressed={focus} title="Focus mode (F)" onClick={()=>zen(!focus)}>{focus?<Minimize2 size={17}/>:<Maximize2 size={17}/>}</button>
      </div>
      {view==="Faces"?<div className="sc-faces" aria-label="Face details, grouped by photo">
        {faces.map(({r,box,i})=><button key={r.raw+i} aria-current={r===photo} title={"Open "+r.name} onClick={()=>{if(r!==photo)move(r.raw);else show("Photo")}}>
          <Face tileSrc={tile(path,r.raw)} src={r===photo&&verified&&!peek?verified:picture(id,r.raw)} box={box}/><small>{r.name}</small>
        </button>)}
        {Object.keys(stats).length<group.length?<p>Finding faces…</p>:!faces.length&&<p>No clear faces in this scene.</p>}
      </div>:<div className="sc-proof">
        <svg width="0" height="0" aria-hidden="true"><defs><filter id="sc-live" colorInterpolationFilters="sRGB">
          <feColorMatrix values={[light*contrast*(1+warm*.16),0,0,0,(1-contrast)/2,0,light*contrast*(1-tint*.14),0,0,(1-contrast)/2,
            0,0,light*contrast*(1-warm*.2),0,(1-contrast)/2,0,0,0,1,0].join(" ")}/>
        </filter></defs></svg>
        {view==="Compare"&&<figure><img src={before} alt="Saved edit"/><figcaption>Saved edit</figcaption></figure>}
        <figure>
          <img key={retry} src={before} alt={photo.name} style={{filter:changed&&!peek&&!verified?"url(#sc-live)":undefined}}
            onLoad={()=>ready(true)} onError={()=>fail("Check the original and its XMP.")}/>
          {verified&&!peek&&<img className="sc-after" src={verified} alt="Rendered adjustment"/>}
          <figcaption role="status">{!loaded?"Loading…":peek||!changed?"Saved edit":verified?"Adjusted":"Preview · rendering…"}</figcaption>
        </figure>
      </div>}
      {!focus&&<div className="scene-filmstrip" ref={strip}>{group.map(r=>
        <button key={r.raw} aria-current={r===photo} title={r.name} onClick={()=>{if(r!==photo)move(r.raw)}}>
          <img src={tile(path,r.raw)} alt={r.name}/>{protectedPhoto(r)&&<LockKeyhole size={11}/>}
        </button>)}</div>}
    </div>
    {!focus&&<aside className="sc-panel">
      <div><div className="sc-row"><h2>{title(photo)}</h2><button title="Reset adjustments" aria-label="Reset adjustments"
        disabled={!changed||!!busy} onClick={()=>change({})}><RotateCcw size={15}/></button></div>
        <p>{clock(photo)} · {group.length} {group.length===1?"photo":"photos"}</p></div>
      <div className="scene-sliders">
        {trials.length>0&&<SceneTrials trials={trials} moves={moves} disabled={invalid||!!busy} history={history} toggle={t=>change(moves,t.field,t)}/>}
        {tools.map(([field,label,max,step],i)=>{
          const n=moves[field]||0
          return <div key={field}>
            {[0,4,6].includes(i)&&<h3>{i===0?"Light":i===4?"Color":"Detail"}</h3>}
            <label><span>{label}<output>{signed(field,n)}</output></span>
              <input type="range" aria-label={label} aria-valuetext={signed(field,n)} min={-max} max={max} step={step} value={n}
                style={{"--sc-start":(50+Math.min(n/max*50,0))+"%","--sc-end":(50+Math.max(n/max*50,0))+"%"} as CSSProperties}
                disabled={invalid||!!busy} onDoubleClick={()=>change({...moves,[field]:0},field)}
                onChange={e=>change({...moves,[field]:Number(e.target.value)},field)}/>
            </label>
          </div>
        })}
      </div>
      <div className="scene-actions">
        {error?<button role="alert" onClick={()=>{fail("");again(x=>x+1)}}>{error} Retry</button>:
          <p>{invalid?"Approved and skipped photos are protected.":group.length<2?"Save this photo in a new review.":"Preview each match before saving."}</p>}
        <button className="pr-btn pr-primary" disabled={!loaded||!verified||invalid||!!busy} onClick={()=>request(false)}>
          {busy||(group.length===1?"Preview change":"Preview matches")}</button>
      </div>
    </aside>}
  </div>
}
