import { contactSheet, quietFlags } from "./contactSheet.ts"
import { loadStrip } from "../edit/stripLoad.ts"
import { LABEL_COLOR, checkEyes } from "./review.ts"
import "../styles/darkroom.css"
import type {ComparePair} from "./useComparePair.ts"
import { Bookmark, Check, Copy, Flag, X, ScanEye, Star, Pin } from "lucide-react"
import { decisionSummary, frameV2Meta, reviewLabel, V2_STATE_META } from "./selection.ts"
import { Workspace, type PhotoPosition } from "../lib/photoWorkspace.ts"
import { memo, useContext, useCallback, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState } from "react"

import { PreviewMap } from "../components/PreviewMap.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { friendlyCamera } from "../lib/camera.ts"
import { previewUrl, type Frame } from "../lib/api.ts"
import { readNaturalSize } from "../lib/image.ts"
import { moveReview, reviewCenter, visibleCenter, reviewWheelFactor, fitScale, type ReviewZoom } from "./geometry.ts"
import { boundedOffset, type BurstItem, containNormBox, eyeLabel, linkedBox, reviewFaces, sameBox, faceZoom, placedImage, zoomToward, type ZoomMode } from "./geometry.ts"
import { prefetchUrls } from "./prefetch.ts"


export function InfoOverlay({ frame, proof }: { frame: Frame; proof?: boolean }) {
  const reason = decisionSummary(frame)
  return (
    <div
      data-testid="info-overlay"
      className="pointer-events-none absolute left-3 top-3 z-10 max-w-sm rounded-lg border border-[var(--line)] bg-black/80 px-3 py-2 text-[12px] text-[var(--ink)]"
    >
      <p className="font-medium">{frame.filename}</p>
      <p className="mt-1 text-[var(--muted)]">
        {friendlyCamera(frame.camera) || "Camera unknown"}
        {frame.lens ? ` · ${frame.lens}` : ""}
      </p>
      <p className="num mt-1 text-[var(--muted)]">
        {frame.iso != null ? `ISO ${frame.iso}` : "ISO —"}
        {" · "}
        {frame.shutter || "—"}
        {" · "}
        {frame.aperture != null ? `f/${frame.aperture}` : "f/—"}
        {" · "}
        {frame.focal != null ? `${frame.focal}mm` : "—"}
      </p>
      {proof ? <p className="mt-1">Eye repair preview</p> : <>
      <p className="mt-1">
        Score {frame.cull_score != null ? frame.cull_score.toFixed(2) : "—"}
        {" · "}
        Focus {frame.focus != null ? frame.focus.toFixed(2) : "—"}
        {frame.blur ? " · Soft" : " · Sharp"}
        {" · "}
        {eyeLabel(frame)}
      </p>
      <p className="mt-1 text-[var(--muted)]">{reason}</p>
      </>}
    </div>
  )
}

export type OverlayBox = { id: string; bbox: number[]; color: string }

type ZoomProps = {
  rememberPosition?:(id:string,position:PhotoPosition)=>void
  onProof?: (image: HTMLImageElement | null) => void
  active?: boolean
  peers?: readonly string[]
  thumbnail?: string
  detailId?: string
  src: string
  alt: string
  testId?: string
  mode: ZoomMode
  custom: ReviewZoom
  onCustom: (next: ReviewZoom) => void
  onMode: (mode: ZoomMode) => void
  zoomToken: number
  nudge: { factor: number; id: number } | null
  imageW?: number | null
  imageH?: number | null
  boxes?: OverlayBox[]
  faceBox?: number[] | null
}

// Keep the scheduler mounted per pane and reset geometry per photograph.
// Opening a pane starts at once. While stepping, show the screen JPEG now
// and wait a beat before asking the engine to develop a different RAW.
export function ZoomStage(props: ZoomProps) {
  const {src, thumbnail, zoomToken, nudge, mode, detailId} = props
  // Remember URLs only. Backtracking to a recently loaded photo can
  // revalidate immediately without retaining decoded photos in JavaScript.
  const recent = useRef(new Set<string>())
  const remember = useCallback((url:string) => {
    const seen = recent.current
    seen.delete(url)
    seen.add(url)
    if (seen.size > 24) seen.delete(seen.values().next().value!)
  }, [])
  const [detail, setDetail] = useState(src)
  const pending = !!thumbnail && src !== thumbnail && detail !== src
  useLayoutEffect(() => {
    if (!pending) return
    if (recent.current.has(src)) return setDetail(src)
    const request = new AbortController()
    // Race the delay with a read-only local check. A cache miss or an
    // unavailable engine must never add a second wait to a cold render.
    const timer = window.setTimeout(() => setDetail(src), 110)
    if (detailId) {
      void fetch("/engine/frames/"+encodeURIComponent(detailId)+"/detail", {
        method:"HEAD", cache:"no-store", signal:request.signal,
      }).then(response => {
        if (response.status === 200 && !request.signal.aborted) setDetail(src)
      }).catch(() => undefined)
    }
    return () => {
      request.abort()
      window.clearTimeout(timer)
    }
  }, [pending, src, detailId])

  // A deliberate inspection command takes priority over the navigation timer.
  const previous = useRef({zoomToken, nudge, mode})
  useLayoutEffect(() => {
    const last = previous.current
    previous.current = {zoomToken, nudge, mode}
    if (pending && (last.zoomToken !== zoomToken || last.nudge !== nudge || last.mode !== mode)) {
      setDetail(src)
    }
  }, [pending, src, zoomToken, nudge, mode])

  return <PhotoStage key={src} {...props} pending={pending} remember={remember}/>
}

function PhotoStage({ rememberPosition, onProof, detailId, peers=[], active=true, thumbnail, src, alt, testId, mode, custom, onCustom, onMode, zoomToken, nudge, boxes, faceBox, pending, remember }: ZoomProps & {
  pending:boolean
  remember:(url:string)=>void
}) {
  const box = useRef<HTMLDivElement>(null)
  const photo = useRef<HTMLImageElement>(null)
  const cursor = useRef<{x:number;y:number}|null>(null)
  const seen = useRef({zoomToken,nudge})
  const drag = useRef<{ x: number; y: number; panX: number; panY: number; scale: number; independent:boolean; moved:boolean } | null>(null)
  const [view, setView] = useState({ w: 800, h: 600 })
  // Sensor width/height are often landscape even when the preview JPEG is portrait.
  // Placement waits for the decoded pixels so a portrait frame is never forced into a landscape box.
  const [natural, setNatural] = useState({ w: 0, h: 0 })
  const [screen, setScreen] = useState<{w:number;h:number}|null>(null)
  const [failure, setFailure] = useState<"fallback" | "missing" | null>(null)

  useEffect(() => {
    const node = box.current
    if (!node) return
    const measure = () => {
      if (node.clientWidth > 0 && node.clientHeight > 0) setView({ w: node.clientWidth, h: node.clientHeight })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  const fallback = failure && thumbnail && thumbnail !== src ? thumbnail : undefined
  const source = pending ? undefined : fallback || src
  useLayoutEffect(() => {
    const image = photo.current
    if (!image || !source) return
    let current = true
    // Cached images can miss load. Wait for drawable pixels before
    // removing the screen preview, including when moving back a frame.
    const unavailable = () => {
      if (current) setFailure(source === src && thumbnail && thumbnail !== src ? "fallback" : "missing")
    }
    void image.decode().then(() => {
      if (!current) return
      const size = readNaturalSize(image)
      if (!size) return unavailable()
      setNatural(size)
      if (source === src) remember(src)
    }, unavailable)
    return () => {current = false}
  }, [source, src, remember, thumbnail])

  useLayoutEffect(()=>{
    const image = photo.current
    if (!image || !onProof) return
    let current = true
    // WebKit can dispatch load before an asynchronously decoded image is
    // drawable. Ignore late decodes after a frame or preview switch.
    void image.decode().then(()=>{
      if (current) onProof(image)
    },()=>{
      if (current) onProof(null)
    })
    return ()=>{current=false}
  },[src,onProof])

  const ready = natural.w > 0 && natural.h > 0
  // A face uses normalized coordinates, so keep the same person framed
  // while detail loads. Pixel zoom still waits for the real detail size.
  const dimensions = ready ? natural : screen
  const face = mode==="face" && dimensions && faceBox ? faceZoom(view.w,view.h,dimensions.w,dimensions.h,faceBox) : null
  const center=reviewCenter(custom,detailId)
  const actual=mode==="custom" && custom.width && dimensions ? custom.width/dimensions.w : custom.scale
  const position = face ?? {
    scale:actual,
    panX:view.w/2-center.x*(dimensions?.w ?? 1)*actual,
    panY:view.h/2-center.y*(dimensions?.h ?? 1)*actual,
  }
  const raw = placedImage(face ? "custom" : mode, position.scale, position.panX, position.panY,
    view.w, view.h, dimensions?.w ?? 1, dimensions?.h ?? 1)

  const placed = {
    ...raw,
    panX:boundedOffset(view.w,raw.width,raw.panX),
    panY:boundedOffset(view.h,raw.height,raw.panY),
  }

  const movable=placed.width>view.w+.5 || placed.height>view.h+.5
  const fitView=mode==="fit" || (mode==="face" && !face)
  useLayoutEffect(()=>{
    if (!ready || !detailId || !view.w || !view.h) return
    rememberPosition?.(detailId,{
      width:fitView ? 0 : placed.width,
      x:visibleCenter(view.w,placed.width,placed.panX),
      y:visibleCenter(view.h,placed.height,placed.panY),
    })
  },[rememberPosition,detailId,ready,view.w,view.h,fitView,placed.width,placed.height,placed.panX,placed.panY])
  function moveTo(point:{x:number;y:number},scale:number, independent=false) {
    const base = mode==="custom" ? custom : {x:.5,y:.5,scale}
    onCustom(moveReview(base,point,scale,detailId,peers,independent))
    onMode("custom")
  }
  function pan(next:{scale:number;panX:number;panY:number},independent=false) {
    moveTo({
      x:visibleCenter(view.w,natural.w*next.scale,next.panX),
      y:visibleCenter(view.h,natural.h*next.scale,next.panY),
    },next.scale,independent)
  }

  useEffect(() => {
    if (seen.current.zoomToken===zoomToken) return
    if (active && !ready) return
    const toggles = zoomToken - seen.current.zoomToken
    seen.current.zoomToken=zoomToken
    if (!active || toggles % 2 === 0) return
    if (mode === "100" || (mode === "custom" && Math.abs(custom.scale - 1) < 0.02)) {
      onMode("fit")
      return
    }
    const ratio = 1 / (placed.scale || 1)
    const next = zoomToward(placed.scale, placed.panX, placed.panY, cursor.current?.x ?? view.w/2, cursor.current?.y ?? view.h/2, ratio)
    pan(next)
    // Consume the token when we know the dimensions of this photograph.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zoomToken, ready, active])

  useEffect(() => {
    if (seen.current.nudge===nudge) return
    if (active && !ready) return
    seen.current.nudge=nudge
    if (!active || !nudge) return
    const x = cursor.current?.x ?? view.w/2
    const y = cursor.current?.y ?? view.h/2
    const next = zoomToward(placed.scale, placed.panX, placed.panY, x, y, nudge.factor)
    pan(next)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nudge, ready, active])

  const scrollZoom=useEffectEvent((x:number,y:number,pixels:number)=>{
    if (!ready || !pixels) return
    const factor=reviewWheelFactor(pixels)
    const next=zoomToward(placed.scale,placed.panX,placed.panY,x,y,factor)
    if (pixels>0 && next.scale<=fitScale(view.w,view.h,natural.w,natural.h)) {
      if (mode!=="fit") onMode("fit")
      return
    }
    pan(next)
  })
  useEffect(() => {
    const node=box.current
    if (!node || !ready) return
    let frame=0, pixels=0, x=0, y=0
    const onWheel=(event:WheelEvent)=>{
      if (!event.deltaY || (event.target as Element).closest(".preview-map")) return
      event.preventDefault()
      const rect=node.getBoundingClientRect()
      x=event.clientX-rect.left
      y=event.clientY-rect.top
      cursor.current={x,y}
      const unit=event.deltaMode===1 ? 18 : event.deltaMode===2 ? rect.height : 1
      pixels+=event.deltaY*unit*(event.ctrlKey ? 5 : 1)
      if (!frame) frame=requestAnimationFrame(()=>{
        scrollZoom(x,y,pixels)
        frame=0
        pixels=0
      })
    }
    node.addEventListener("wheel",onWheel,{passive:false})
    return ()=>{
      node.removeEventListener("wheel",onWheel)
      cancelAnimationFrame(frame)
    }
  },[ready])

  return (
    <div
      ref={box}
      data-photo-stage=""
      className="photo-stage relative h-full min-h-0 w-full overflow-hidden bg-black"
      style={{ touchAction: "none" }}
      data-gesture={!ready ? undefined : fitView ? "zoom" : movable ? "pan" : undefined}
      onDoubleClick={event=>{
        if (!ready) return
        if (!fitView) return onMode("fit")
        const bounds=photo.current!.getBoundingClientRect()
        const x=(event.clientX-bounds.left)/bounds.width
        const y=(event.clientY-bounds.top)/bounds.height
        if (x<0 || x>1 || y<0 || y>1) return
        moveTo({x,y},placed.scale<1 ? 1 : Math.min(8,placed.scale*2))
      }}
      onPointerDown={(event) => {
        if (event.button !== 0 || !event.isPrimary || !ready || !movable) return
        drag.current = { x: event.clientX, y: event.clientY, panX: placed.panX, panY: placed.panY, scale: placed.scale, independent:event.altKey, moved:false }
        event.currentTarget.setPointerCapture(event.pointerId)
      }}
      onPointerMove={(event) => {
        const rect = box.current?.getBoundingClientRect()
        if (rect) cursor.current = { x: event.clientX - rect.left, y: event.clientY - rect.top }
        if (!drag.current || !event.currentTarget.hasPointerCapture(event.pointerId)) return
        if (!drag.current.moved && Math.hypot(event.clientX-drag.current.x,event.clientY-drag.current.y)<3) return
        drag.current.moved=true
        pan({
          scale: drag.current.scale,
          panX: drag.current.panX + (event.clientX - drag.current.x),
          panY: drag.current.panY + (event.clientY - drag.current.y),
        },drag.current.independent)
      }}
      onLostPointerCapture={() => {drag.current = null}}
      onPointerLeave={()=>{cursor.current=null}}
      onPointerCancel={() => {drag.current = null}}
      onPointerUp={() => {drag.current = null}}
    >
      {thumbnail && !ready && !failure && <img alt="" src={thumbnail} draggable={false}
        className="loupe-photo absolute left-0 top-0 object-contain"
        onLoad={event => setScreen(readNaturalSize(event.currentTarget))}
        style={face || (screen && mode==="fill")
          ? {transform: `translate(${placed.panX}px, ${placed.panY}px)`, width: placed.width, height: placed.height}
          : {width:"100%", height:"100%"}}/>}
      <img
        ref={photo}
        src={source}
        alt={alt}
        data-testid={testId}
        data-photo-img=""
        draggable={false}
        decoding="async"
        className={`loupe-photo absolute left-0 top-0 ${!ready ? "invisible" : ""}`}
        style={
          ready
            ? { transform: `translate(${placed.panX}px, ${placed.panY}px)`, width: placed.width, height: placed.height, objectFit: "contain" }
            : { inset: 0, width: "100%", height: "100%", objectFit: "contain" }
        }
      />
      {active && ready && movable && mode!=="face" && photo.current &&
        <PreviewMap image={photo.current} linked={peers.length>1}
          box={{width:placed.width,height:placed.height,left:placed.panX,top:placed.panY,viewW:view.w,viewH:view.h}}
          move={(point,independent)=>moveTo(point,placed.scale,independent)}/>}
      {fallback && ready && <span role="status" className="preview-quality">Screen preview</span>}
      {failure === "missing" && (
        <span className="photo-missing" data-testid="photo-missing">
          Preview isn't available.
        </span>
      )}
      {ready &&
        (boxes || []).map((box) =>
          box.bbox && box.bbox.length >= 4 ? (
            <span
              key={box.id}
              data-testid="blink-box"
              className="pointer-events-none absolute border-2"
              style={{
                borderColor: box.color,
                left: placed.panX + box.bbox[0] * placed.width,
                top: placed.panY + box.bbox[1] * placed.height,
                width: Math.max(2, box.bbox[2] * placed.width),
                height: Math.max(2, box.bbox[3] * placed.height),
              }}
            />
          ) : null,
        )}
      {face && faceBox && <span aria-hidden="true" data-testid="active-face" className="active-face"
        style={{
          left:Math.max(3,placed.panX+Math.max(0,faceBox[0])*placed.width),
          top:Math.max(3,placed.panY+Math.max(0,faceBox[1])*placed.height),
          right:Math.max(3,view.w-placed.panX-Math.min(1,faceBox[0]+faceBox[2])*placed.width),
          bottom:Math.max(3,view.h-placed.panY-Math.min(1,faceBox[1]+faceBox[3])*placed.height),
        }}/>}
    </div>
  )
}

// Fit the selection to the preview, including rotated RAWs. The stage stays
// fixed for virtualization and remains clickable across the whole cell.
function GridPrint({frame, focused, selected, opacity, showEyeWarning}: {
  frame: Frame; focused: boolean; selected: boolean; opacity: number; showEyeWarning: boolean
}) {
  const [ratio, setRatio] = useState(() => frame.width && frame.height ? frame.width / frame.height : null)
  return <span className="tile-print" style={ratio ? {
    width: `min(100%, ${ratio * 100}cqh)`, height: `min(100%, ${100 / ratio}cqw)`,
  } : undefined}>
    <span className="block h-full" style={{opacity}}>
      <PhotoThumb className="h-full" src={previewUrl(frame.id)} eager={focused}
        onNatural={({w,h}) => setRatio(w / h)} />
    </span>
    {showEyeWarning && <span className="tile-eye-alert" title="Check eyes"><ScanEye size={15}/></span>}
    {selected && <span aria-hidden="true" className="tile-selection"><Check size={13} strokeWidth={3}/></span>}
  </span>
}

type GridProps = {
  items: BurstItem<Frame>[]
  selecting: boolean
  pictures: boolean
  picksOnly: boolean
  groupLookup: ReadonlyMap<string,Frame[]>
  frames: Frame[]
  columns: number
  automaticDensity: boolean
  stacking: boolean
  expanded: ReadonlySet<string>
  selected: ReadonlySet<string>
  focusId: string | null
  infantMode?: boolean
  onOpen: (id: string) => void
  onDecision: (id:string,change:{pick:number}|{rating:number})=>void
  decisionBusy: boolean
  onSelectFocus?: (id: string) => void
  onGridSize?: (columns: number, pageRows:number, rowsAbove:number) => void
  onMeta: (id: string) => void
  onShift: (id: string) => void
  onToggleStack: (groupId: string) => void
  onColumns: (delta: number) => void
}

function tileActions(cell: Element) {
  return [...cell.querySelectorAll<HTMLButtonElement>(".tile-controls button:enabled")]
    .filter(button=>button.getClientRects().length)
}

export function CullGrid({
  items,
  pictures,
  picksOnly,
  selecting,
  groupLookup,
  frames,
  columns: preferredColumns,
  automaticDensity,
  stacking,
  expanded,
  selected,
  focusId,
  infantMode = false,
  onOpen,
  onDecision,
  decisionBusy,
  onSelectFocus,
  onGridSize,
  onMeta,
  onShift,
  onToggleStack,
  onColumns,
}: GridProps) {
  const scroller = useRef<HTMLDivElement>(null)
  const quiet=useMemo(()=>quietFlags(frames),[frames])
  const [viewport, setViewport] = useState(800)
  const [width, setWidth] = useState(960)
  const [scrollTop, setScrollTop] = useState(0)
  // Install the shortcut in the same commit that exposes the active tile.
  useLayoutEffect(()=>{
    function focusActions(event:KeyboardEvent) {
      if(event.key!=="F2" || event.defaultPrevented || event.isComposing ||
        event.metaKey || event.ctrlKey || event.altKey || document.querySelector('[role="dialog"]')) return
      const node=scroller.current
      if(!node || !(event.target instanceof Element)) return
      const target=event.target===document.body ? node.querySelector('[data-focused=true]') : event.target
      if(!target || !node.contains(target)) return
      const cell=target.closest('[role="gridcell"]')
      if(!cell) return
      const actions=tileActions(cell)
      const start=actions.find(button=>button.closest(".tile-rating")) ?? actions[0]
      if(start) {
        event.preventDefault()
        start.focus()
      }
    }
    window.addEventListener("keydown",focusActions)
    return ()=>window.removeEventListener("keydown",focusActions)
  },[])
  const ownsFocus = useRef(false)
  const activeIndex = frames.findIndex(frame=>frame.id===focusId)
  const reserve = pictures ? 16 : 54
  const sheet = useMemo(()=>contactSheet(items.map(item=>{
    const f = item.kind==="stack" ? item.frames[0] : item.frame
    return f.width && f.height ? f.width/f.height : 1
  }),preferredColumns,width,viewport,reserve,automaticDensity),
    [items,preferredColumns,width,viewport,reserve,automaticDensity])
  const {columns,count:rowCount,offsets}=sheet
  const activeRow = Math.floor(activeIndex/columns)
  const activeTop = offsets[activeRow] ?? 0
  const activeBottom = offsets[activeRow+1] ?? 0
  const range = sheet.range(scrollTop)
  const pageRows = Math.max(1,sheet.rowAt(activeTop+viewport-12)-activeRow)
  const rowsAbove = Math.max(1,activeRow-sheet.rowAt(activeBottom-viewport+12))
  useLayoutEffect(()=>onGridSize?.(columns,pageRows,rowsAbove),[columns,pageRows,rowsAbove,onGridSize])

  useEffect(() => {
    const node = scroller.current
    if (!node) return
    const measure = () => {
      if (node.clientHeight > 0) setViewport(node.clientHeight)
      if (node.clientWidth > 0) setWidth(node.clientWidth)
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const node = scroller.current
    if (!node) return
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return
      event.preventDefault()
      onColumns(event.deltaY < 0 ? -1 : 1)
    }
    node.addEventListener("wheel", onWheel, { passive: false })
    return () => node.removeEventListener("wheel", onWheel)
  }, [onColumns])

  useLayoutEffect(() => {
    const node=scroller.current
    if(!node || activeRow<0) return
    if(activeTop<node.scrollTop) node.scrollTop=activeTop
    else if(activeBottom+12>node.scrollTop+node.clientHeight)
      node.scrollTop=activeBottom+12-node.clientHeight
    const target=node.querySelector<HTMLButtonElement>("[data-focused=true]")
    if(ownsFocus.current && target && !target.parentElement?.contains(document.activeElement)
        && (node.contains(document.activeElement) || document.activeElement===document.body)) {
      target.focus({preventScroll:true})
    }
  },[activeRow,activeTop,activeBottom,columns,focusId,viewport,items])

  useEffect(() => {
    const index = frames.findIndex((frame) => frame.id === focusId)
    const start = Math.max(0, index)
    prefetchUrls(frames.slice(start, start + 6).map((frame) => previewUrl(frame.id)))
  }, [focusId, frames])

  // Keep just the active row mounted outside the virtual window. Otherwise
  // Page Down or a trackpad scroll can remove the grid's only Tab stop.
  const rows=Array.from({length:Math.max(0,range.end-range.start)},(_,i)=>range.start+i)
  if(activeRow>=0 && activeRow<range.start) rows.unshift(activeRow)
  if(activeRow>=range.end && activeRow<rowCount) rows.push(activeRow)

  return (
    <div
      ref={scroller}
      data-testid="cull-grid"
      role="grid"
      tabIndex={-1}
      aria-label="Cull photos"
      aria-rowcount={rowCount}
      aria-colcount={columns}
      onFocusCapture={()=>{ownsFocus.current=true}}
      onBlurCapture={e=>{if(e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) ownsFocus.current=false}}
      onKeyDown={event=>{
        const target=event.target as HTMLElement
        const cell=target.closest('[role="gridcell"]')
        if(event.nativeEvent.isComposing || !target.closest(".tile-controls")) return
        if(!cell || event.metaKey || event.ctrlKey || event.altKey) return
        const actions=tileActions(cell)
        if(event.key==="Escape") {
          event.preventDefault()
          cell.querySelector<HTMLButtonElement>("[data-testid=cull-tile]")?.focus()
        } else if(actions.length && ["ArrowLeft","ArrowRight"].includes(event.key)) {
          event.preventDefault()
          const index=actions.findIndex(button=>button===target)
          actions[(index+(event.key==="ArrowRight"?1:-1)+actions.length)%actions.length].focus()
        }
      }}
      aria-multiselectable="true"
      className="h-full min-h-0 flex-1 overflow-auto px-3 pb-4 pt-3"
      onScroll={(event) => setScrollTop(event.currentTarget.scrollTop)}
    >
      <div style={{ height: range.total, position: "relative", marginInline:sheet.inset,
        marginTop:rowCount===1 && automaticDensity ? Math.max(0, Math.floor((viewport-range.total-32)*.44)) : 0 }}>
          {rows.map(rowIndex => {
            const rowHeight=offsets[rowIndex+1]-offsets[rowIndex]
            return <div key={rowIndex} role="row" aria-rowindex={rowIndex+1} className="absolute inset-x-0 grid"
              style={{top:offsets[rowIndex],gap:sheet.gap,gridTemplateColumns:sheet.template(rowIndex),height:rowHeight-12}}>
              {items.slice(rowIndex*columns,(rowIndex+1)*columns).map((item,column) => {
                if (item.kind === "stack") {
                  const cover = item.frames[0]
                  return (
                    <div key={"burst-"+item.groupId} role="gridcell" aria-colindex={column+1} className="min-h-0">
                    <button
                      type="button"
                      data-focused={cover.id===focusId}
                      tabIndex={cover.id===focusId?0:-1}
                      aria-expanded={false}
                      aria-label={`Expand burst of ${item.frames.length} photos, ${cover.filename}`}
                      data-testid="burst-stack"
                      className="h-full w-full overflow-hidden rounded-lg border border-[var(--line)] bg-[#141416] text-left"
                      onClick={() => onToggleStack(item.groupId)}
                    >
                      <div style={{height:Math.max(60,rowHeight-66)}}><PhotoThumb className="h-full" src={previewUrl(cover.id)} eager /></div>
                      <div className="px-2.5 py-2 text-[12px]">
                        <span className="num">{item.frames.length}</span> in this burst
                        <span className="mt-1 block text-[11px] text-[var(--faint)]">Expand</span>
                      </div>
                    </button>
                    </div>
                  )
                }
                const frame = item.frame
                const focused = frame.id === focusId
                const eyeWarning = checkEyes(frame)
                const isSelected = selecting && selected.has(frame.id)
                const groupFrames = groupLookup.get(frame.group_id || frame.id) || [frame]
                const v2 = frameV2Meta(frame, groupFrames, infantMode)
                const stMeta = V2_STATE_META[v2.state]
                const unscored = frame.cull_score == null && !frame.pick

                return (
                  <div className="review-cell" role="gridcell" aria-colindex={column+1} aria-selected={isSelected} data-selecting={selecting} key={frame.id}>
                  <button
                    type="button"
                    data-testid="cull-tile"
                    onFocus={event=>{
                      // Assistive navigation can focus a tile without firing a click or arrow key.
                      if (!focused && !selecting && event.currentTarget.matches(":focus-visible")) onSelectFocus?.(frame.id)
                    }}
                    aria-pressed={selecting?isSelected:undefined}
                    aria-keyshortcuts={selecting?undefined:"F2 Space"}
                    aria-description={selecting?undefined:"Hold Space to preview. Use arrows to browse."}
                    tabIndex={focused ? 0 : -1}
                    data-focused={focused ? "true" : "false"}
                    className="min-w-0 text-left"
                    aria-label={Array.from(new Set([`Frame ${frame.filename}`,unscored?"manual review":reviewLabel(v2),!unscored && v2.reasonChip,
                      frame.pick===1 && v2.state!=="mine" && v2.state!=="extra" ? "Flagged" : frame.pick===-1 ? "Rejected" : null,
                      frame.rating ? `${frame.rating} ${frame.rating===1?"star":"stars"}`:null,
                      frame.label,eyeWarning && eyeLabel(frame)].filter(Boolean))).join(", ")}
                    onClick={(event) => {
                      if (event.metaKey || event.ctrlKey) {
                        onMeta(frame.id)
                        return
                      }
                      if (event.shiftKey) {
                        onShift(frame.id)
                        return
                      }
                      if (selecting) return onMeta(frame.id)
                      onSelectFocus?.(frame.id)
                      onOpen(frame.id)
                    }}
                    onDoubleClick={selecting ? undefined : () => onOpen(frame.id)}
                  >
                    <span className="tile-stage" style={{height:rowHeight - reserve}}>
                      <GridPrint frame={frame} focused={focused} selected={isSelected}
                        showEyeWarning={pictures && !selecting && eyeWarning} opacity={selecting ? 1 : stMeta.opacity}/>
                      {!selecting && v2.groupSize > 1 && <span
                        className="num absolute right-2 top-2 rounded bg-black/70 px-1.5 py-0.5 text-[10px] font-medium text-[#A1A1AA] backdrop-blur-sm"
                        data-testid="cull-group-chip"
                        onClick={(event) => {
                          if (v2.groupSize > 1 && frame.group_id) {
                            event.stopPropagation()
                            onToggleStack(frame.group_id)
                          }
                        }}
                      >
                        {v2.rankLabel}
                      </span>}
                      {!selecting && frame.is_retouched_copy ? (
                        <span
                          className="absolute bottom-1 left-1 rounded bg-black/75 px-1 text-[10px] text-white"
                          data-testid="retouched-badge"
                          onClick={(event) => {
                            event.stopPropagation()
                            if (frame.parent_photo_id) onOpen(frame.parent_photo_id)
                          }}
                        >
                          Retouched Copy
                        </span>
                      ) : null}
                      {stacking && frame.group_id && expanded.has(frame.group_id) && (
                        <span
                          className="absolute bottom-1 left-1 rounded bg-black/70 px-1 text-[10px]"
                          onClick={(event) => {
                            event.stopPropagation()
                            if (frame.group_id) onToggleStack(frame.group_id)
                          }}
                        >
                          Collapse
                        </span>
                      )}
                    </span>
                    <span className="tile-caption">
                      <span className="tile-identity">
                        {frame.label && LABEL_COLOR[frame.label] && <span className="tile-label" title={frame.label+" label"} style={{color:LABEL_COLOR[frame.label]}}>
                          <Bookmark size={13} fill="currentColor" aria-hidden="true"/>
                        </span>}
                        <span className="truncate" title={frame.filename} data-testid="cull-filename">{frame.filename}</span>
                      </span>
                      {!selecting && !unscored && ((frame.pick===1 && !picksOnly) || v2.state==="rej") &&
                        <span className="tile-flag" data-state={v2.state}
                        data-subdued={quiet && frame.pick===1 && !frame.locked_manual && frame.user_pick==null}
                        data-testid="cull-state-pill" title={reviewLabel(v2)}>
                        {v2.state==="rej" ? <X size={13} aria-hidden="true"/> :
                          <Flag size={12} fill={v2.state==="extra" ? "none" : "currentColor"} aria-hidden="true"/>}
                        <span className="sr-only">{reviewLabel(v2)}</span>
                      </span>}
                      {!selecting && !unscored && v2.state!=="mine" && !v2.positiveReason &&
                        (eyeWarning || frame.blur || frame.duplicate_of || frame.misfire || frame.exposure_badge==="overexposed" || frame.exposure_badge==="underexposed") &&
                        <span className="tile-reason" title={v2.reasonChip}
                        style={{color:eyeWarning ? "var(--warn)" : stMeta.textColor}} data-testid="cull-reason">
                        {eyeWarning && <ScanEye size={13}/>}<span>{v2.reasonChip}</span>
                      </span>}
                      {!!frame.rating && <span className="tile-stars" aria-label={`${frame.rating} stars`}><Star size={12} fill="currentColor"/>{frame.rating}</span>}
                    </span>
                  </button>
                  {!selecting && <div className="tile-controls" role="group" aria-label={"Rate "+frame.filename}
                    onClickCapture={event=>{
                      // Disabling the action during a save would otherwise drop keyboard focus.
                      if(event.detail===0) event.currentTarget.parentElement
                        ?.querySelector<HTMLButtonElement>("[data-testid=cull-tile]")?.focus({preventScroll:true})
                    }}>
                    <button tabIndex={-1} aria-label={"Reject "+frame.filename} data-testid="tile-reject" disabled={decisionBusy}
                      title={frame.pick===-1 ? "Unflag · U" : "Reject · X"} aria-pressed={frame.pick===-1}
                      onClick={()=>onDecision(frame.id,{pick:frame.pick===-1?0:-1})}><X/></button>
                    <div className="tile-rating">
                      {[1,2,3,4,5].map(n=><button key={n} tabIndex={-1} disabled={decisionBusy} data-testid={"tile-rate-"+n}
                        aria-label={"Rate "+frame.filename+" "+n+(n===1?" star":" stars")} aria-pressed={frame.rating===n} data-lit={(frame.rating??0)>=n}
                        title={frame.rating===n ? "Clear rating" : n+(n===1?" star":" stars")}
                        onClick={()=>onDecision(frame.id,{rating:frame.rating===n?0:n})}><Star/></button>)}
                    </div>
                    <button tabIndex={-1} aria-label={"Flag "+frame.filename} data-testid="tile-pick" disabled={decisionBusy}
                      title={frame.pick===1 ? "Unflag · U" : "Flag · P"} aria-pressed={frame.pick===1}
                      onClick={()=>onDecision(frame.id,{pick:frame.pick===1?0:1})}><Flag/></button>
                  </div>}
                  </div>
                )
              })}
            </div>
          })}
      </div>
    </div>
  )
}

type StripEvent = {metaKey:boolean;ctrlKey:boolean;shiftKey:boolean}

// Keep unchanged thumbnails mounted without rebuilding every badge and button
// when a single frame changes or an editor slider moves.
const StripSlot = memo(function StripSlot({item,index,active,selected,reference,multiple,editFrames,src,activate}:{
  item:Frame;index:number;active:boolean;selected:boolean;reference:boolean;multiple:boolean;editFrames?:boolean
  src:string;activate:(id:string,index:number,event:StripEvent)=>void
}) {
  const marks=[item.pick===1?"Flagged":item.pick===-1?"Rejected":"",item.rating ? item.rating+(item.rating===1?" star":" stars"):"",item.label,
    selected?"Selected":"",reference?"Reference":"",item.is_retouched_copy?"Retouched copy":""].filter(Boolean)
  return (
    <button
      type="button"
      title={[item.filename,...marks].join(" · ")}
      aria-label={item.filename}
      aria-description={marks.join(", ")}
      aria-current={active ? "true" : undefined}
      data-testid={editFrames ? "filmstrip-frame" : "filmstrip-slot"}
      data-selected={selected ? "true" : "false"}
      data-active={active ? "true" : "false"}
      className="filmstrip-slot"
      onClick={event=>activate(item.id,index,event)}
    >
      <PhotoThumb src={src} eager={active} stripIndex={editFrames ? index : undefined} />
      {reference && <span className="strip-reference" aria-hidden="true"><Pin size={11} fill="currentColor"/></span>}
      <span className="strip-badges" aria-hidden="true">
        {item.pick===1 ? <Flag className="strip-pick" data-auto={!item.locked_manual && item.user_pick==null}/> : item.pick===-1 ? <X className="strip-reject"/> : null}
        {item.label && LABEL_COLOR[item.label] && <i className="strip-color" style={{background:LABEL_COLOR[item.label]}}/>}
        {!!item.rating && item.rating>0 && <span><Star/>{item.rating}</span>}
        {item.is_retouched_copy && <Copy data-testid="retouched-badge"/>}
      </span>
      {selected && (multiple || !active) && <i className="strip-selected" aria-hidden="true"><Check size={11}/></i>}
    </button>
  )
})

export function Filmstrip({
  frames,
  activeId,
  selected,
  onOpen,
  onMeta,
  editFrames,
  uniformSelection,
  picksOnly,
  referenceId,
  srcFor,
}: {
  frames: Frame[]
  activeId: string
  selected: ReadonlySet<string>
  onOpen: (id: string, index: number, event: { metaKey: boolean; ctrlKey: boolean; shiftKey: boolean }) => void
  onMeta: (id: string) => void
  editFrames?: boolean
  uniformSelection?: boolean
  picksOnly?: boolean
  referenceId?: string
  srcFor?: (frame: Frame) => string
}) {
  const handlers = useRef({onOpen,onMeta})
  useLayoutEffect(()=>{handlers.current={onOpen,onMeta}},[onOpen,onMeta])
  const activate = useCallback((id:string,index:number,event:StripEvent)=>{
    if(event.metaKey || event.ctrlKey) handlers.current.onMeta(id)
    else handlers.current.onOpen(id,index,event)
  },[])
  const strip = useRef<HTMLDivElement>(null)
  const memory=useContext(Workspace)
  const restored=useRef(false)
  const [range, setWindow] = useState({start:0, end:60, stride:74})
  const activeIndex = frames.findIndex(f=>f.id===activeId)
  const quiet=useMemo(()=>quietFlags(frames),[frames])
  const large = frames.length > 160
  const start = large ? Math.min(range.start, Math.max(0,frames.length-1)) : 0
  const end = large ? Math.min(frames.length,range.end) : frames.length
  const shown=frames.slice(start,end)
  const sources=shown.map(item=>srcFor ? srcFor(item) : previewUrl(item.id))
  const revision=editFrames ? sources.join("\n") : ""
  const travel=useRef({index:-1,direction:1})

  useLayoutEffect(()=>{
    if(!editFrames || !strip.current) return
    const last=travel.current
    if(activeIndex!==last.index) {
      last.direction=activeIndex<last.index ? -1 : 1
      last.index=activeIndex
    }
    return loadStrip(strip.current,activeIndex,last.direction)
  },[editFrames,activeIndex,revision,start])

  useLayoutEffect(()=>{
    const node = strip.current
    if (!node) return
    const update = (follow: boolean) => {
      const slot = node.querySelector<HTMLElement>(".filmstrip-slot")
      if (!slot || !node.clientWidth) return
      const style = getComputedStyle(node)
      const stride = slot.offsetWidth + parseFloat(style.columnGap)
      const viewport = node.clientWidth - 2 * parseFloat(style.paddingLeft)
      if (!restored.current && activeIndex>=0) {
        const offset=memory?.stripOffset(activeId)
        if(offset!=null) node.scrollLeft=activeIndex*stride-offset
        restored.current=true
      }
      if (follow && activeIndex >= 0) {
        const left = activeIndex * stride
        const right = left + slot.offsetWidth
        if (left < node.scrollLeft) node.scrollLeft = left
        else if (right > node.scrollLeft + viewport) node.scrollLeft = right - viewport
      }
      if(activeIndex>=0)memory?.scroll(activeId,activeIndex*stride-node.scrollLeft)
      if (!large) return
      const start = Math.max(0, Math.floor(node.scrollLeft / stride) - 8)
      const end = Math.ceil((node.scrollLeft+node.clientWidth) / stride) + 8
      setWindow(prev=>prev.start===start && prev.end===end && prev.stride===stride ? prev : {start,end,stride})
    }
    // Translate a mouse wheel into horizontal travel. Leave trackpad
    // swipes, browser zoom, and scrolling past either edge alone.
    const wheel = (event:WheelEvent) => {
      if(event.ctrlKey || event.metaKey || event.shiftKey || event.deltaX || !event.deltaY) return
      const unit = event.deltaMode===1 ? 18 : event.deltaMode===2 ? node.clientWidth : 1
      const old = node.scrollLeft
      node.scrollLeft += event.deltaY * unit
      if(node.scrollLeft!==old) event.preventDefault()
    }
    node.addEventListener("wheel",wheel,{passive:false})
    const scroll = () => update(false)
    const observer = new ResizeObserver(()=>update(true))
    observer.observe(node)
    node.addEventListener("scroll",scroll,{passive:true})
    update(true)
    return ()=>{observer.disconnect();node.removeEventListener("scroll",scroll);node.removeEventListener("wheel",wheel)}
  },[activeIndex,large,frames.length,range.stride,activeId,memory])
  return (
    <div id="photo-filmstrip" ref={strip} className="filmstrip"
      data-edit={editFrames} data-quiet={quiet} data-uniform={uniformSelection} data-picks={picksOnly} aria-label="Photos" role="group" data-testid="filmstrip">
      {start > 0 && <span aria-hidden="true" style={{flex:`0 0 ${start*range.stride-6}px`}}/>}
      {shown.map((item, offset) => (
        <StripSlot key={item.id} item={item} index={start+offset} active={item.id===activeId}
          selected={selected.has(item.id)} reference={referenceId===item.id} multiple={selected.size>1 || uniformSelection===false} editFrames={editFrames}
          src={sources[offset]} activate={activate}/>
      ))}
      {end < frames.length && <span aria-hidden="true" style={{flex:`0 0 ${(frames.length-end)*range.stride-6}px`}}/>}
    </div>
  )
}

type StageProps = {
  frames: Frame[]
  mode: ZoomMode
  custom: ReviewZoom
  onCustom: (next: ReviewZoom) => void
  onMode: (mode: ZoomMode) => void
  zoomToken: number
  nudge: { factor: number; id: number } | null
  info: boolean
  faceBox?: number[] | null
}

export function CompareView({ frames, pair, candidateNav, faceSource, info, mode, custom, onCustom, onMode, zoomToken, nudge, faceBox, activeId, onFocus }: StageProps & {pair:ComparePair;candidateNav?:React.ReactNode;faceSource?:Frame;activeId:string|null;onFocus:(id:string)=>void}) {
  const peers=frames.map(frame=>frame.id)
  const source = faceSource ?? frames.find(f=>f.id===activeId)
  return (<>
    <div className={`compare-panes grid min-h-0 flex-1 ${frames.length > 2 ? "grid-cols-2" : "grid-cols-1 md:grid-cols-2"}`} data-testid="compare-view" data-count={frames.length}>
      {frames.map((frame, index) => {
        const target = mode!=="face" || !source || !faceBox ? null :
          source.id===frame.id ? faceBox : linkedBox(source,faceBox,frame)
        const priority = target ? reviewFaces(frame).find(face=>sameBox(face.box,target))?.priority : undefined
        const status = priority==null ? null : ["Eyes closed","Partial blink","Eyes uncertain","Eyes open"][priority]
        const pinned=frame.id===pair.referenceId
        const browsing=!!pair.referenceId && !pinned
        return <div key={pair.swapped ? 1-index : index} className="compare-tile" data-reference={pinned} data-active={activeId===frame.id}
          onPointerDownCapture={event=>{
            if(activeId!==frame.id && event.currentTarget.contains(event.target as Node) && !(event.target as Element).closest("button")) onFocus(frame.id)
          }}>
          <div className="compare-photo" data-photo-stage="">
          <ZoomStage
            detailId={frame.id}
            peers={peers}
            active={frame.id===activeId}
            thumbnail={previewUrl(frame.id, frame.blink_patch ? "original" : "screen")}
            src={previewUrl(frame.id, frame.blink_patch ? "original" : "full")}
            alt={frame.filename}
            testId={index === 0 ? "loupe-image" : undefined}
            imageW={frame.width}
            imageH={frame.height}
            mode={mode}
            custom={custom}
            onCustom={onCustom}
            onMode={setZoomModeSafe(onMode)}
            zoomToken={zoomToken}
            nudge={nudge}
            faceBox={target}
          />
          {info && <InfoOverlay frame={frame} />}
          </div>
          <div className="compare-caption">
          <button className="compare-name" aria-description={"Position "+String.fromCharCode(65+index)} aria-pressed={activeId===frame.id} onClick={()=>onFocus(frame.id)}>
            <b aria-hidden="true">{String.fromCharCode(65+index)}</b>
            <span title={frame.filename}>{frame.filename}</span>
            {!!frame.rating && <small className="compare-stars">{frame.rating} <Star size={11} fill="currentColor" aria-label="stars"/></small>}
            {frame.pick===1 ? <Flag size={15} aria-label="Flagged"/> : frame.pick===-1 ? <X size={14} aria-label="Reject"/> : null}
          </button>
          {pair.canPin && <div className="compare-actions" role="group" aria-label={"Compare "+frame.filename}>
            {browsing && candidateNav}
            <button className="compare-pin" aria-pressed={pinned} aria-label={"Pin "+frame.filename}
              aria-keyshortcuts={activeId===frame.id ? "R" : undefined}
              title={pinned ? "Unpin reference" : "Pin this photo and browse the other with ← →"}
              onClick={()=>pair.toggle(frame.id)}>
              <Pin fill={pinned?"currentColor":"none"}/><span>{pinned?"Reference":"Pin"}</span>
            </button>
          </div>}
          </div>
          {mode==="face" && <div className="compare-eyes" data-priority={priority}>
            {target && source?.id!==frame.id && <small>Burst match</small>}
            <strong>{target ? status ?? "Face" : "No match · Fit"}</strong>
          </div>}
        </div>
      })}
    </div>
  </>)
}

function setZoomModeSafe(onMode: (mode: ZoomMode) => void) {
  return onMode
}

function BurstThumb({ frame, onOpen }: { frame: Frame; onOpen: (id: string) => void }) {
  const [hot, setHot] = useState(false)
  const [natural, setNatural] = useState({ w: 0, h: 0 })
  const [cell, setCell] = useState({ w: 1, h: 1 })
  const host = useRef<HTMLSpanElement>(null)
  const blinks = frame.blink_faces || []

  useEffect(() => {
    const node = host.current
    if (!node) return
    const measure = () => {
      if (node.clientWidth > 0 && node.clientHeight > 0) setCell({ w: node.clientWidth, h: node.clientHeight })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  return (
    <button type="button" className="min-w-0 overflow-hidden rounded border border-[var(--line)] text-left" onClick={() => onOpen(frame.id)}>
      <span ref={host} className="relative block min-h-0 min-w-0 overflow-hidden">
        <PhotoThumb src={previewUrl(frame.id, frame.blink_patch ? "original" : "screen")} onNatural={setNatural} />
        {hot &&
          natural.w > 0 &&
          blinks.map((face, index) => {
            if (!face.bbox || face.bbox.length < 4) return null
            const mapped = containNormBox(cell.w, cell.h, natural.w, natural.h, face.bbox)
            return (
              <span
                key={`${frame.id}-${index}`}
                data-testid="blink-box"
                className="pointer-events-none absolute border-2 border-red-500"
                style={{
                  left: mapped.left,
                  top: mapped.top,
                  width: mapped.width,
                  height: mapped.height,
                }}
              />
            )
          })}
      </span>
      <span className="flex items-center justify-between gap-1 px-1 py-1">
        <span className="truncate text-[11px]">{frame.filename}</span>
        <span
          data-testid="eye-badge"
          className="shrink-0 rounded bg-white/10 px-1 text-[10px]"
          onMouseEnter={() => setHot(true)}
          onMouseLeave={() => setHot(false)}
        >
          {eyeShort(frame.eyes)}
        </span>
      </span>
    </button>
  )
}

function eyeShort(eyes: string | null | undefined) {
  if (eyes === "open") return "Open"
  if (eyes === "closed") return "Blink"
  if (eyes === "partial") return "Partial"
  if (eyes === "no_faces") return "No face"
  return "Eyes ?"
}

export function SurveyView({ frames, active, onOpen, boxes, ...stage }: StageProps & { active: Frame; onOpen: (id: string) => void; boxes?: OverlayBox[] }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="survey-view">
      <div className="relative min-h-0 flex-1" data-photo-stage="">
        <ZoomStage
          src={previewUrl(active.id, active.blink_patch ? "original" : "full")}
          alt={active.filename}
          testId="loupe-image"
          mode="fit"
          custom={stage.custom}
          onCustom={stage.onCustom}
          onMode={stage.onMode}
          zoomToken={0}
          nudge={null}
          imageW={active.width}
          imageH={active.height}
          boxes={boxes}
          faceBox={stage.faceBox}
        />
        {stage.info && <InfoOverlay frame={active} />}
      </div>
      <div className="grid grid-cols-2 gap-2 border-t border-[var(--line)] p-2 sm:grid-cols-4">
        {frames.slice(0, 8).map((frame) => (
          <BurstThumb key={frame.id} frame={frame} onOpen={onOpen} />
        ))}
      </div>
    </div>
  )
}
