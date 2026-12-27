import {useEffect,useLayoutEffect,useMemo,useRef,useState,useSyncExternalStore} from "react"
import {measure,sampleImage,BINS,type Sample,type DisplayTransfer} from "../edit/meter.ts"
import type {LivePreview} from "../edit/livePreview.ts"
import {toggleWarnings,type Warnings} from "../edit/meter.ts"
import "../styles/meter.css"

type Bins=ReturnType<typeof measure>["bins"]

function drawHistogram(canvas: HTMLCanvasElement, bins: Bins) {
  const cssW = canvas.clientWidth || 280
  const cssH = canvas.clientHeight || 72
  const dpr = Math.max(1, window.devicePixelRatio || 1)
  const width=Math.round(cssW*dpr),height=Math.round(cssH*dpr)
  if(canvas.width!==width) canvas.width=width
  if(canvas.height!==height) canvas.height=height
  const context = canvas.getContext("2d")
  if (!context) return
  context.setTransform(dpr, 0, 0, dpr, 0, 0)
  context.clearRect(0, 0, cssW, cssH)
  const peak = Math.max(1, ...bins.r, ...bins.g, ...bins.b, ...bins.l)
  const light=getComputedStyle(canvas).getPropertyValue("--meter-theme").trim()==="light"
  const channels: { key: keyof Bins; color: string; width: number; alpha: number }[] = [
    { key: "r", color: "#e06a5f", width: 1, alpha: 0.8 },
    { key: "g", color: "#5fb98a", width: 1, alpha: 0.8 },
    { key: "b", color: "#8eb4e8", width: 1, alpha: 0.8 },
    { key: "l", color: light ? "#303138" : "#f2f0ec", width: 1.4, alpha: 0.95 },
  ]
  for (const channel of channels) {
    context.beginPath()
    bins[channel.key].forEach((count, index) => {
      const x = (index / (BINS - 1)) * cssW
      const y = cssH - (count / peak) * (cssH - 2) - 1
      if (index === 0) context.moveTo(x, y)
      else context.lineTo(x, y)
    })
    context.strokeStyle = channel.color
    context.globalAlpha = channel.alpha
    context.lineWidth = channel.width
    context.stroke()
    context.lineTo(cssW,cssH)
    context.lineTo(0,cssH)
    context.fillStyle=channel.color
    context.globalAlpha=channel.key==="l" ? .08 : .18
    context.fill()
  }
  context.globalAlpha = 1
}

function summary(bins: Bins | null) {
  if (!bins) return "Loading histogram"
  const count = (from: number, to: number) => bins.l.slice(from, to).reduce((a, b) => a + b, 0)
  const total = count(0, BINS)
  const percent = (n: number) => Math.round(100 * n / total)
  return "RGB and luminance histogram. Sampled brightness from 0 to 255. " +
    `Below 64, ${percent(count(0, 16))}%. From 64 to 191, ${percent(count(16, 48))}%. ` +
    `Above 191, ${percent(count(48, BINS))}%.`
}

type Props={src:string;preview?:LivePreview;warnings:Warnings;setWarnings:(value:Warnings)=>void}
const noop=()=>()=>{}
const none=()=>null

export function Histogram(props:Props) {
  const display=useSyncExternalStore(props.preview?.observe??noop,props.preview?.displayed??none)
  const src=display?.src || props.src
  return <Graph key={src} {...props} src={src} transfer={display?.transfer??null}/>
}

function percentage(n:number,count:number) {
  if(n===0) return "0%"
  if(n===count) return "100%"
  const pct=100*n/count
  return pct<.1 ? "<0.1%" : pct>99.9 ? ">99.9%" : +pct.toFixed(1)+"%"
}

function Graph({src,preview,transfer,warnings,setWarnings}:Props & {transfer:DisplayTransfer|null}) {
  const canvas=useRef<HTMLCanvasElement>(null)
  const [sample,setSample]=useState<Sample|null>(null)
  const stats=useMemo(()=>sample && measure(sample,transfer),[sample,transfer])
  const bins=stats?.bins
  const [failed, setFailed] = useState(false)
  const [attempt, retry] = useState(0)

  useEffect(() => {
    let live = true
    let image: HTMLImageElement | undefined
    let timer: number | undefined
    function read(attemptIndex: number) {
      if (!live) return
      const current = new Image()
      image = current
      function recover() {
        if (!live || image !== current) return
        current.onload = current.onerror = null
        if (attemptIndex === 2) setFailed(true)
        else timer = window.setTimeout(() => read(attemptIndex+1), attemptIndex ? 400 : 100)
      }
      current.onload = async () => {
        try {
          // WebKit can fire load before a preview is ready for canvas readback.
          await current.decode()
          if (!live || image !== current) return
          const next = sampleImage(current)
          if (!next) return recover()
          setSample(next)
          setFailed(false)
        } catch {
          recover()
        }
      }
      current.onerror = recover
      current.src = src
    }
    read(0)
    return () => {
      live = false
      window.clearTimeout(timer)
      if (image) image.onload = image.onerror = null
    }
  }, [src, attempt])

  const latest=useRef(bins)
  useLayoutEffect(()=>{
    latest.current=bins
    if(canvas.current && bins) drawHistogram(canvas.current,bins)
  },[bins])
  useEffect(()=>{
    const node=canvas.current
    if(!node) return
    const paint=()=>{if(latest.current) drawHistogram(node,latest.current)}
    const resize=new ResizeObserver(paint)
    resize.observe(node)
    const theme=new MutationObserver(paint)
    theme.observe(document.documentElement,{attributes:true,attributeFilter:["data-theme"]})
    return ()=>{resize.disconnect();theme.disconnect()}
  },[failed])

  function limit(key:keyof Warnings) {
    const shadow=key==="shadows"
    const value=stats ? percentage(stats[key],stats.count) : "–"
    const name=shadow ? "Black shadows" : "Clipped highlights"
    const help=shadow ? "Blue marks pixels with all channels at zero" : "Red marks pixels with any channel at 255"
    return <button type="button" className={shadow?"clip-shadow":"clip-highlight"} disabled={!preview}
      aria-label={name+", "+value+" of preview samples"} aria-pressed={!!preview && warnings[key]}
      title={name+" · "+value+" of samples. "+help+"."}
      onClick={()=>setWarnings({...warnings,[key]:!warnings[key]})}>{value}</button>
  }

  return <div data-testid="histogram" className="photo-meter">
    <div className="meter-controls">
      {limit("shadows")}
      <button type="button" disabled={!preview} aria-pressed={!!preview && (warnings.shadows||warnings.highlights)}
        aria-keyshortcuts="K" aria-label="Clipping warnings" title="Toggle preview clipping warnings (K)"
        onClick={()=>setWarnings(toggleWarnings(warnings))}>{!preview ? "Histogram" : transfer ? "Live estimate" : src.startsWith("blob:") ? "Preview" : "Clipping"}</button>
      {limit("highlights")}
    </div>
    {failed ? <button type="button" className="meter-retry" onClick={()=>{setFailed(false);retry(n=>n+1)}}>Retry histogram</button> :
      <canvas ref={canvas} role="img" aria-label={summary(bins??null)}/>}
  </div>
}
