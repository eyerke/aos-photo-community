import { useEffect, useRef, useState, type PointerEvent } from "react"
import { Modal } from "../components/ui/dialog.tsx"
import { Button } from "../components/ui/button.tsx"
import { api } from "../lib/api.ts"

type Point = [number,number]
type Mode = "erase"|"restore"|"hide"
type Stroke = {mode:Mode;points:Point[];radius:number}
type Preview = {preview:string;revision:string;width:number;height:number;vision:boolean}
type Saved = {filename:string;folder:string}

export function FinishCopy({id,close}:{id:string;close:()=>void}) {
  const [base,setBase]=useState<Preview>()
  const [proof,setProof]=useState<Preview>()
  const [saved,setSaved]=useState<Saved>()
  const [busy,setBusy]=useState("Preparing photo…")
  const [error,setError]=useState("")
  const [cutout,setCutout]=useState(false)
  const [double,setDouble]=useState(false)
  const [mode,setMode]=useState<Mode|null>(null)
  const [zoom,setZoom]=useState(1)
  const [cursor,setCursor]=useState<Point>()
  const [lastProof,setLastProof]=useState<Preview>()
  const [size,setSize]=useState(3)
  const [strokes,setStrokes]=useState<Stroke[]>([])
  const [drawing,setDrawing]=useState<Stroke>()
  const drag=useRef<number|null>(null)
  const [before,setBefore]=useState(false)
  const path=`/frames/${id}/finish`
  useEffect(()=>{
    const controller=new AbortController()
    const timer=setTimeout(()=>{
      void api<Preview>(path,{method:"POST",body:"{}",signal:controller.signal})
        .then(setBase).catch(err=>setError(err.message)).finally(()=>setBusy(""))
    },0)
    return ()=>{clearTimeout(timer);controller.abort()}
  },[path])

  function resetProof(){
    if(proof) setLastProof(proof)
    setProof(undefined)
    setBefore(false)
    setError("")
  }
  async function render(save:boolean) {
    if(!base || busy || drawing || (save && !proof)) return
    setBusy(save?"Saving PNG…":"Rendering preview…")
    setError("")
    try {
      const active=strokes.filter(s=>s.mode==="erase" || cutout)
      const request={method:"POST",body:JSON.stringify({cutout,double,strokes:active,save,revision:base.revision})}
      if(save) setSaved(await api<Saved>(path,request))
      else {
        setProof(await api<Preview>(path,request))
        setBefore(false)
      }
    } catch(err){setError(err instanceof Error ? err.message : "Couldn’t render this copy.")}
    finally {setBusy("")}
  }
  function point(e:PointerEvent<SVGSVGElement>):Point {
    const box=e.currentTarget.getBoundingClientRect()
    const clamp=(x:number)=>Math.max(0,Math.min(x,1))
    return [clamp((e.clientX-box.left)/box.width),clamp((e.clientY-box.top)/box.height)]
  }
  const changed=strokes.some(s=>s.mode==="erase") || cutout || double
  const scale=double?2:1
  const canPaint=!!mode && !busy && !saved && !before
  const underlay=before ? base : proof ?? (cutout && mode==="hide" ? lastProof : undefined) ?? base
  const colors={erase:"#ff855d",restore:"#64e6c3",hide:"#ff6289"}
  return <Modal open xl focusTitle title="Finish a copy" onOpenChange={open=>{if(!open && busy!=="Saving PNG…") close()}}
    footer={<div className="flex flex-wrap items-center justify-end gap-3">
      <span className="mr-auto text-xs text-[var(--muted)]" role="status">{busy || (saved ? saved.filename : base && `${base.width*scale} × ${base.height*scale} · sRGB PNG`)}</span>
      {proof && <Button size="sm" disabled={!!busy} aria-pressed={before} onClick={()=>setBefore(!before)}>{before?"Show result":"Compare original"}</Button>}
      <Button disabled={busy==="Saving PNG…"} onClick={close}>{saved?"Done":"Cancel"}</Button>
      {saved ? <Button variant="primary" onClick={()=>void api("/finish/reveal",{method:"POST"}).catch(e=>setError(e.message))}>Show in Finder</Button> :
        <Button variant="primary" disabled={!base || !!busy || !changed || !!drawing || before} onClick={()=>void render(!!proof)}>{proof?"Save PNG":"Preview changes"}</Button>}
    </div>}>
    {base && <div className="finish-copy">
      <div className="finish-stage">
        <div className="finish-scroll">
        <div style={{width:zoom*100+"%",display:"grid",placeItems:"center"}}>
        <div style={{width:`min(100%, ${base.width/base.height*47*zoom}vh)`,aspectRatio:`${base.width}/${base.height}`}}>
          <img draggable={false} alt={proof && !before?"Finished preview":"Current edit"} src={"data:image/png;base64,"+underlay?.preview}/>
          <svg data-testid="erase-canvas" viewBox={`0 0 ${base.width} ${base.height}`} style={{pointerEvents:canPaint?"auto":"none"}}
            onPointerDown={e=>{
              if(!canPaint || !mode || e.button!==0 || drag.current!==null) return
              if(strokes.length>=64) return setError("Preview up to 64 strokes at a time.")
              e.currentTarget.setPointerCapture(e.pointerId)
              drag.current=e.pointerId
              resetProof()
              setDrawing({mode,points:[point(e)],radius:size/200})
            }}
            onPointerLeave={()=>setCursor(undefined)}
            onPointerCancel={()=>{drag.current=null;setDrawing(undefined)}}
            onPointerMove={e=>{
              setCursor(point(e))
              if(drag.current!==e.pointerId || !drawing) return
              const next=point(e)
              if(drawing.points.length<2048) setDrawing({...drawing,points:[...drawing.points,next]})
            }}
            onPointerUp={e=>{
              if(drag.current!==e.pointerId || !drawing) return
              setStrokes([...strokes,drawing]);setDrawing(undefined);drag.current=null
            }}
            onLostPointerCapture={e=>{if(drag.current===e.pointerId){drag.current=null;setDrawing(undefined)}}}>
            {!proof && !before && <g opacity=".58" stroke="#ff745c" fill="none" strokeLinecap="round" strokeLinejoin="round">
              {(drawing?[...strokes,drawing]:strokes).map((stroke,i)=>
                <polyline key={i} display={!cutout && stroke.mode!=="erase"?"none":undefined} stroke={colors[stroke.mode]} strokeWidth={stroke.radius*2*Math.min(base.width,base.height)}
                  points={[stroke.points[0],...stroke.points].map(([x,y])=>x*base.width+","+y*base.height).join(" ")}/>)}
            </g>}
            {canPaint && cursor && <circle cx={cursor[0]*base.width} cy={cursor[1]*base.height}
              r={size/200*Math.min(base.width,base.height)} stroke="white" fill="#2223" vectorEffect="non-scaling-stroke"/>}
          </svg>
        </div>
        </div>
        </div>
        <div className="finish-zoom" role="group" aria-label="Preview zoom">
          {[1,2,4].map(n=><button key={n} aria-pressed={zoom===n} onClick={()=>setZoom(n)}>{n===1?"Fit":n+"×"}</button>)}
        </div>
      </div>
      {saved ? <div className="break-words"><strong>Copy saved</strong><p>{saved.folder}</p></div> :
        <fieldset disabled={!!busy || !!drawing}>
          <label><input type="checkbox" checked={cutout} disabled={!base.vision} onChange={e=>{setCutout(e.target.checked);if(mode!=="erase") setMode(null);resetProof();setLastProof(undefined)}}/> Remove background</label>
          <p>{base.vision?"Keep the foreground on transparency.":"Needs Apple Vision on Mac."}</p>
          <div className="finish-brush" role="group" aria-label="Brush tools">
            {(["erase","hide","restore"] as const).map(key=>
              <button key={key} disabled={key!=="erase" && !cutout} aria-pressed={mode===key}
                onClick={()=>{setMode(mode===key?null:key);setBefore(false);setCursor(undefined)}}>
                {{erase:"Eraser brush",hide:"Hide",restore:"Restore"}[key]}
              </button>)}
          </div>
          <p>{mode==="hide"?"Paint away leftover background.":mode==="restore"?"Paint back edges from the photo.":
            "Fill small distractions from nearby pixels."}</p>
          {mode && <label>Brush size <input type="range" min={.5} step={.5} max={18} value={size} onChange={e=>setSize(+e.target.value)}/></label>}
          {strokes.length>0 && <div className="flex gap-2">
            <Button size="sm" onClick={()=>{setStrokes(strokes.slice(0,-1));resetProof();setLastProof(undefined)}}>Undo stroke</Button>
            <Button size="sm" onClick={()=>{setStrokes([]);resetProof();setLastProof(undefined)}}>Clear</Button>
          </div>}
          <label><input type="checkbox" checked={double} disabled={base.width*base.height>26000000} onChange={e=>{setDouble(e.target.checked);resetProof()}}/> Enlarge 2×</label>
          <p>{base.width*base.height>26000000?"Crop to 26 MP or less to enlarge.":"Lanczos resampling · double each side."}</p>
        </fieldset>}
    </div>}
    {error && <p className="mt-3 text-[var(--warn)]" role="alert">{error}</p>}
  </Modal>
}
