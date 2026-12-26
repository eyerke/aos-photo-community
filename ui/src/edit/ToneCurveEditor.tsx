import { useEffect, useRef, useState } from "react"
import { Camera, RotateCcw, Undo2 } from "lucide-react"
import { Button } from "../components/ui/button.tsx"
import { api, ApiError } from "../lib/api.ts"

type Point = [number, number]
type Curves = Record<string, Point[]>
type Suggestion = { points: Point[]; current: string; suggested: string }
type Review = { suggestion: Suggestion | null; revision: string; curves: Curves }
const master = "ToneCurvePV2012"
const channels = [
  [master, "Luma", "#7de0cb", "luma"],
  [master + "Red", "R", "#ff938a", "red"],
  [master + "Green", "G", "#84dc99", "green"],
  [master + "Blue", "B", "#93bbff", "blue"],
]
const presets = [["linear", "Linear"], ["medium-contrast", "Medium"], ["strong-contrast", "Strong"], ["matte-film", "Matte"]]
const clamp = (n: number, low = 0, high = 255) => Math.max(low, Math.min(high, n))

// The renderer uses a slope-limited cubic Hermite spline. Its equivalent
// Bézier handles let the graph follow the same curve between control points.
function spline(points: Point[]) {
  const slopes = points.slice(1).map(([x,y], i) => (y - points[i][1]) / (x - points[i][0]))
  const tangents = points.map((_, i) => {
    if (!i) return slopes[0]
    if (i === slopes.length) return slopes[i-1]
    return slopes[i-1] * slopes[i] <= 0 ? 0 : (slopes[i-1] + slopes[i]) / 2
  })
  slopes.forEach((slope, i) => {
    if (!slope) { tangents[i] = tangents[i+1] = 0; return }
    const scale = Math.hypot(tangents[i] / slope, tangents[i+1] / slope)
    if (scale > 3) {
      tangents[i] *= 3 / scale
      tangents[i+1] *= 3 / scale
    }
  })
  let path = "M0 " + (255 - points[0][1])
  points.slice(1).forEach(([x,y], i) => {
    const [a,b] = points[i]
    const d = (x - a) / 3
    path += [" C", a+d, 255-b-d*tangents[i], x-d, 255-y+d*tangents[i+1], x, 255-y].join(" ")
  })
  return path
}

export function ToneCurveEditor({frameId, onChanged, raw}: {frameId:string; onChanged:()=>void; raw:boolean}) {
  const url = "/frames/" + frameId
  const [curves, setCurves] = useState<Curves | null>(null)
  const [channel, setChannel] = useState(0)
  const [selected, select] = useState(0)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const [retry, setRetry] = useState(0)
  const [review, setReview] = useState<Review | null>(null)
  const panel = useRef<HTMLElement>(null)
  const [previous, setPrevious] = useState<Curves | null>(null)
  const [draft, setDraft] = useState<Point[] | null>(null)
  const drag = useRef<{id:number; index:number; points:Point[]} | null>(null)
  const [key, label, color, name] = channels[channel]
  const points = draft ?? curves?.[key] ?? [[0,0], [255,255]]
  const index = Math.min(selected, points.length-1)
  const [x,y] = points[index]
  const interior = index > 0 && index < points.length-1
  const disabled = !curves || !!busy || !!review?.suggestion

  useEffect(() => {
    const controller = new AbortController()
    void api<{curves:Curves}>(url + "/tone-curve", {signal:controller.signal}).then(result => {
      if (!controller.signal.aborted) setCurves(result.curves)
    }).catch(() => {
      if (!controller.signal.aborted) setError("Couldn’t load curves.")
    })
    return () => controller.abort()
  }, [url, retry])

  useEffect(() => {
    if (review) panel.current?.scrollIntoView({block:"start"})
  }, [review])

  function failed(err:unknown) {
    if (err instanceof ApiError && err.status === 409) {
      setCurves(null)
      setReview(null)
      setPrevious(null)
      setError("This photo changed. Reload to continue.")
    } else setError(err instanceof Error ? err.message : "Couldn’t reach the editor.")
  }

  async function save(change:object, undo = false) {
    if (!curves || busy) return
    setError("")
    setBusy("Saving…")
    try {
      const saved = await api<{curves:Curves}>(url + "/tone-curve", {
        method:"PUT", body:JSON.stringify({expected:curves, ...change}),
      })
      setPrevious(undo ? null : curves)
      setCurves(saved.curves)
      setReview(null)
      onChanged()
    } catch (err) { failed(err) }
    finally { setBusy("") }
  }

  async function compare() {
    setBusy("Comparing…")
    setError("")
    try {
      const result = await api<Review>(url + "/camera-tone", {method:"POST"})
      if (JSON.stringify(curves) !== JSON.stringify(result.curves)) setPrevious(null)
      setCurves(result.curves)
      setReview(result)
    } catch (err) { failed(err) }
    finally { setBusy("") }
  }

  function commit(list:Point[]) {
    if (JSON.stringify(list) !== JSON.stringify(curves?.[key])) void save({curves:{[key]:list}})
  }
  function move(list:Point[], i:number, a:number, b:number):Point[] {
    const next = list.slice()
    const locked = i === 0 || i === list.length-1
    next[i] = [locked ? list[i][0] : clamp(a, list[i-1][0]+1, list[i+1][0]-1), clamp(b)]
    return next
  }
  function insert(a:number,b:number) {
    const next = [...points, [a,b] as Point].sort((p,q) => p[0]-q[0])
    const i = next.findIndex(p => p[0] === a)
    select(i)
    return {points:next,index:i}
  }
  function remove() {
    if (!interior) return
    select(index-1)
    commit(points.filter((_,i) => i !== index))
  }
  function position(event:React.PointerEvent<SVGSVGElement>) {
    const rect = event.currentTarget.getBoundingClientRect()
    return [clamp(Math.round((event.clientX-rect.left)*271/rect.width-8)),
      clamp(Math.round((rect.bottom-event.clientY)*271/rect.height-8))]
  }
  function cancel() {
    drag.current = null
    setDraft(null)
  }
  const proposal = review?.suggestion
  return <section ref={panel} className="mb-4 space-y-2 text-[12px] text-[var(--ink)]" data-testid="tone-curve-editor" id="tone-curve-editor" aria-label="Tone curve editor" aria-busy={!!busy}>
    {!proposal && <div className="flex items-center gap-1">
      {channels.map(([id,title,tint,full],i) => <button key={id} type="button"
        className="h-8 min-w-8 flex-1 rounded-md text-[12px] font-medium aria-pressed:bg-white/10 hover:bg-white/5"
        aria-pressed={i===channel} aria-label={full + " curve"} style={{color:tint}}
        disabled={!!draft || !!busy} data-testid={"curve-channel-"+title.toLowerCase()}
        onClick={() => {setChannel(i); select(0)}}>{title}</button>)}
      <Button disabled={disabled || !previous || !!draft} variant="ghost" size="sm" aria-label="Undo curve change" title="Undo curve change"
        onClick={() => previous && void save({curves:previous},true)}><Undo2 size={15}/></Button>
      <Button disabled={disabled || !!draft} size="sm" variant="ghost" data-testid="curve-reset" title="Reset all curves" aria-label="Reset all curves"
        onClick={() => void save({reset:true})}><RotateCcw size={15}/></Button>
    </div>}
    {proposal ? <div className="space-y-2">
      {(["current","suggested"] as const).map(mode => <figure key={mode} className="relative">
        <img className="w-full max-h-44 object-contain rounded-md bg-black/30" alt={mode === "current" ? "Current tone" : "Suggested camera tone"} src={"data:image/jpeg;base64,"+proposal[mode]}/>
        <figcaption className="absolute bottom-1 left-1 rounded bg-black/75 px-1.5 py-0.5 text-white">{mode === "current" ? "Current" : "Camera tone"}</figcaption>
      </figure>)}
      <p className="text-[var(--muted)]">Full frame before masks and grading. Only the luma curve will change.</p>
      <div className="flex gap-2">
        <Button size="sm" disabled={!!busy} onClick={() => setReview(null)}>Cancel</Button>
        <Button className="flex-1" size="sm" variant="primary" disabled={!!busy}
          onClick={() => {setChannel(0);select(0);void save({revision:review.revision, curves:{[master]:proposal.points}})}}>Apply camera tone</Button>
      </div>
    </div> : <>
      {raw && <Button size="sm" className="w-full" disabled={disabled || !!draft} onClick={()=>void compare()}>
        <Camera size={15}/>{busy === "Comparing…" ? busy : "Compare camera tone"}</Button>}
      {review && !busy && <p role="status" className="text-[var(--muted)]">No reliable improvement from the camera preview. Your curve is unchanged.</p>}
      <svg viewBox="-8 -8 271 271" data-testid="curve-canvas" aria-label={label+" curve graph"} role="img"
        className="block w-full max-w-[208px] mx-auto aspect-square touch-none rounded-lg bg-black/30"
        onPointerDown={e => {
          if (disabled || drag.current || e.button !== 0) return
          const [a,b] = position(e)
          const closest = points.reduce((best,p,i) => Math.hypot(p[0]-a,p[1]-b)<Math.hypot(points[best][0]-a,points[best][1]-b) ? i : best,0)
          const exact = points.findIndex(p => p[0] === a)
          const hit = Math.hypot(points[closest][0]-a,points[closest][1]-b) < 13 ? closest : exact
          const next = hit >= 0 ? {index:hit,points} : insert(a,b)
          select(next.index)
          drag.current = {id:e.pointerId,...next}
          setDraft(next.points)
          e.currentTarget.setPointerCapture(e.pointerId)
        }}
        onPointerMove={e => {
          const d = drag.current
          if (!d || d.id !== e.pointerId) return
          const [a,b] = position(e)
          d.points = move(d.points,d.index,a,b)
          setDraft(d.points)
        }}
        onPointerUp={e => {
          const d = drag.current
          if (!d || d.id !== e.pointerId) return
          cancel()
          commit(d.points)
        }}
        onLostPointerCapture={e=>{if(drag.current?.id===e.pointerId) cancel()}}
        onPointerCancel={e=>{if(drag.current?.id===e.pointerId) cancel()}}
        onDoubleClick={() => {if (!disabled && !draft) remove()}}>
        <path d="M0 0H255V255H0ZM64 0V255M128 0V255M192 0V255M0 64H255M0 128H255M0 192H255" stroke="#ffffff19" fill="none"/>
        <path d="M0 255L255 0" stroke="#ffffff45" strokeDasharray="4 5"/>
        <path d={spline(points)} stroke={color} strokeWidth="2.4" fill="none"/>
        {points.map(([a,b], i) => <circle key={i} cx={a} cy={255-b} r={i===index?5:3.5} stroke={color} strokeWidth={2} fill={i===index?color:"#191b1c"}/>)}
      </svg>
      <div className="flex items-center justify-between gap-1 text-[var(--muted)]">
        <select className="max-w-24 rounded bg-white/5 py-1.5" disabled={disabled || !!draft} aria-label="Curve point" value={index}
          onChange={e=>select(Number(e.target.value))}>{points.map((_,i)=><option key={i} value={i}>Point {i+1}</option>)}</select>
        <output className="font-mono tabular-nums" aria-label="Input to output">{x} → {y}</output>
        <Button size="sm" variant="ghost" disabled={disabled || !!draft || !interior} onClick={remove}>Remove</Button>
      </div>
      {(["Input","Output"] as const).map((title,i)=><label key={title} className="flex items-center gap-3">
        <span className="w-12">{title}</span>
        <input type="range" aria-label={"Curve "+title.toLowerCase()} value={i ? y : x} className="min-w-0 flex-1 accent-[var(--accent-tint)]"
          min={!i && interior ? points[index-1][0]+1 : 0} max={!i && interior ? points[index+1][0]-1 : 255}
          disabled={disabled || (!i && !interior)}
          onChange={e=>setDraft(move(points,index,i?x:+e.target.value,i?+e.target.value:y))}
          onPointerCancel={cancel}
          onKeyDown={e=>{if(e.key==="Escape"){e.preventDefault();cancel()}}}
          onBlur={()=>{if(draft){cancel();commit(draft)}}}
          onKeyUp={()=>{if(draft){cancel();commit(draft)}}}
          onPointerUp={()=>{if(draft){cancel();commit(draft)}}}/>
      </label>)}
      <Button className="w-full" size="sm" disabled={disabled || !!draft || points.length>=256} onClick={()=>{
        let i=1
        for(let j=2;j<points.length;j++) if(points[j][0]-points[j-1][0]>points[i][0]-points[i-1][0]) i=j
        commit(insert(Math.round((points[i-1][0]+points[i][0])/2),Math.round((points[i-1][1]+points[i][1])/2)).points)
      }}>Add point</Button>
      <div className="grid grid-cols-2 gap-1">
        {presets.map(([id,title])=><Button key={id} size="sm" disabled={disabled || !!draft} data-testid={"curve-preset-"+id}
          onClick={()=>{select(0);void save({preset:id,channel:name})}}>{title}</Button>)}
      </div>
    </>}
    {busy && <p className="sr-only" role="status">{busy}</p>}
    {error && <div role="alert">{error} {!curves && <Button size="sm" onClick={()=>{setError("");setRetry(r=>r+1)}}>Reload curves</Button>}</div>}
  </section>
}
