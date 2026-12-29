export function clampColumns(value: number): number {
  if (!Number.isFinite(value)) return 4
  return Math.min(12, Math.max(2, Math.round(value)))
}

export function virtualRange(scrollTop: number, viewport: number, rowHeight: number, rowCount: number, overscan = 3) {
  const rows = Math.max(0, rowCount)
  const height = Math.max(0, rowHeight)
  const total = rows * height
  if (height <= 0 || rows <= 0 || viewport <= 0) {
    return { start: 0, end: 0, offset: 0, total }
  }
  const first = Math.max(0, Math.floor(scrollTop / height))
  const start = Math.max(0, first - overscan)
  const visible = Math.ceil(viewport / height) + 1
  const end = Math.min(rows, first + visible + overscan)
  return { start, end, offset: start * height, total }
}

export function clampZoom(scale: number): number {
  if (!Number.isFinite(scale)) return 1
  return Math.min(8, Math.max(0.05, scale))
}

export function fitScale(viewW: number, viewH: number, imageW: number, imageH: number): number {
  if (viewW <= 0 || viewH <= 0 || imageW <= 0 || imageH <= 0) return 1
  return Math.min(viewW / imageW, viewH / imageH)
}

export function fillScale(viewW: number, viewH: number, imageW: number, imageH: number): number {
  if (viewW <= 0 || viewH <= 0 || imageW <= 0 || imageH <= 0) return 1
  return Math.max(viewW / imageW, viewH / imageH)
}

/** Letterbox a frame inside a view. Scale is uniform, so portraits stay portraits. */
export function containBox(viewW: number, viewH: number, imageW: number, imageH: number) {
  if (viewW <= 0 || viewH <= 0 || imageW <= 0 || imageH <= 0) {
    return { left: 0, top: 0, width: 0, height: 0, scale: 1 }
  }
  const scale = Math.min(viewW / imageW, viewH / imageH)
  const width = imageW * scale
  const height = imageH * scale
  return {
    left: (viewW - width) / 2,
    top: (viewH - height) / 2,
    width,
    height,
    scale,
  }
}

/** Map a 0–1 bbox from the photo onto a square cell that letterboxes the frame. */
export function containNormBox(cellW: number, cellH: number, imageW: number, imageH: number, bbox: number[]) {
  const placed = containBox(cellW, cellH, imageW, imageH)
  return {
    left: placed.left + (bbox[0] ?? 0) * placed.width,
    top: placed.top + (bbox[1] ?? 0) * placed.height,
    width: Math.max(2, (bbox[2] ?? 0) * placed.width),
    height: Math.max(2, (bbox[3] ?? 0) * placed.height),
  }
}

// Accumulate trackpad travel per paint. A one-pixel gesture should never
// have the same impact as a full click of a mouse wheel.
export function reviewWheelFactor(pixels:number) {
  return Math.exp(-Math.max(-120,Math.min(120,pixels))/540)
}

/** Keep the image point under the cursor fixed while the scale changes. */
export function zoomToward(
  scale: number,
  panX: number,
  panY: number,
  cursorX: number,
  cursorY: number,
  factor: number,
) {
  const next = clampZoom(scale * factor)
  const ratio = next / (scale || 1)
  return {
    scale: next,
    panX: cursorX - (cursorX - panX) * ratio,
    panY: cursorY - (cursorY - panY) * ratio,
  }
}

export function centerPan(viewW: number, viewH: number, imageW: number, imageH: number, scale: number) {
  return {
    panX: (viewW - imageW * scale) / 2,
    panY: (viewH - imageH * scale) / 2,
  }
}

/** Zoom so a normalized face box fills the stage with a little margin, then pan to its center. */
export function faceZoom(
  viewW: number,
  viewH: number,
  imageW: number,
  imageH: number,
  bbox: number[],
) {
  // Keep the detector box for matching. Center the zoom on its visible portion.
  const [left=0,top=0,width=.2,height=.2] = bbox
  const x = Math.max(0,left)
  const y = Math.max(0,top)
  const w = Math.max(.02,Math.min(1,left+width)-x)
  const h = Math.max(.02,Math.min(1,top+height)-y)
  const faceW = w * imageW
  const faceH = h * imageH
  const scale = clampZoom(Math.min(viewW / (faceW * 2.4), viewH / (faceH * 2.4), 4))
  const cx = (x + w / 2) * imageW
  const cy = (y + h / 2) * imageH
  return {
    scale,
    panX: viewW / 2 - cx * scale,
    panY: viewH / 2 - cy * scale,
  }
}

type FaceSource = {
  group_id?: string | null
  faces?: {bbox?: number[] | null; main?:boolean; person_key?:string|null; eyes_unmeasured?:boolean; eye_open_score?:number|null}[]
  blink_faces?: {bbox?: number[]; person_key?:string|null}[] | null
}

export function usableBox(box?:number[]|null): box is [number,number,number,number] {
  return !!box && box.length===4 && box.every(Number.isFinite) &&
    box[0]<1 && box[1]<1 && box[2]>0 && box[3]>0 && box[0]+box[2]>0 && box[1]+box[3]>0
}

export function sameBox(a:number[], b:number[]) {
  return a.every((v,i)=>Math.abs(v-b[i])<.00002)
}

type StoredFace = NonNullable<FaceSource["faces"]>[number]

function priorityFor(face:StoredFace) {
  const score = face.eye_open_score
  return face.eyes_unmeasured || score==null || !Number.isFinite(score) || score<0 || score>1
    ? 2 : score<.35 ? 0 : score<.55 ? 1 : 3
}

type AssessedFrame = FaceSource & {eyes:string|null}
export function uncertainEyes(frame:AssessedFrame) {
  return frame.eyes==="cant_tell" || !!frame.faces?.some(f=>priorityFor(f)===2)
}

export function hasEyeWarning(frame:AssessedFrame) {
  return frame.eyes==="closed" || frame.eyes==="partial" || !!frame.faces?.some(f=>priorityFor(f)<2)
}

export function eyeLabel(frame:AssessedFrame) {
  if (frame.eyes==="closed") return "Eyes closed"
  if (hasEyeWarning(frame)) return "Check eyes"
  if (uncertainEyes(frame)) return "Eyes uncertain"
  if (frame.eyes==="open") return "Eyes open"
  return frame.eyes==="no_faces" ? "No face" : "Eyes uncertain"
}

/** Include secondary faces. Keep older blink-only records inspectable. */
export function reviewFaces(frame:FaceSource) {
  const faces = (frame.faces ?? []).flatMap(face=>{
    if (!usableBox(face.bbox)) return []
    const priority = priorityFor(face)
    return [{box:face.bbox, key:face.person_key, priority}]
  })
  for (const blink of frame.blink_faces ?? []) {
    const box=blink.bbox
    if (usableBox(box) && !faces.some(f=>sameBox(f.box,box))) faces.push({box,key:blink.person_key,priority:0})
  }
  return faces.sort((a,b)=>a.priority-b.priority || a.box[0]-b.box[0] || a.box[1]-b.box[1])
}

export function firstFaceBox(frame:FaceSource) {
  return reviewFaces(frame)[0]?.box ?? null
}

// Keys describe spatial tracks inside one burst. Never infer identity across groups.
export function linkedBox(source:FaceSource, box:number[], other:FaceSource) {
  if (!source.group_id || source.group_id!==other.group_id) return null
  const faces = reviewFaces(source)
  const key = faces.find(f=>sameBox(f.box,box))?.key
  if (!key || faces.filter(f=>f.key===key).length!==1) return null
  const matches = reviewFaces(other).filter(f=>f.key===key)
  return matches.length===1 ? matches[0].box : null
}

export type ZoomMode = "fit" | "fill" | "100" | "200" | "custom" | "face"

export function placedImage(
  mode: ZoomMode,
  customScale: number,
  panX: number,
  panY: number,
  viewW: number,
  viewH: number,
  imageW: number,
  imageH: number,
) {
  const fit = fitScale(viewW, viewH, imageW, imageH)
  const fill = fillScale(viewW, viewH, imageW, imageH)
  const scale = mode === "fit" || mode === "face" ? fit : mode === "fill" ? fill : mode === "100" ? 1 : mode === "200" ? 2 : clampZoom(customScale)
  const centered = centerPan(viewW, viewH, imageW, imageH, scale)
  const pan = mode === "custom" ? { panX, panY } : centered
  return { scale, ...pan, width: imageW * scale, height: imageH * scale }
}

export type BurstFrame = { id: string; group_id: string | null }

export type BurstItem<T extends BurstFrame> =
  | { kind: "frame"; frame: T }
  | { kind: "stack"; groupId: string; frames: T[] }

export function burstItems<T extends BurstFrame>(frames: T[], expanded: ReadonlySet<string>, stacking: boolean): BurstItem<T>[] {
  if (!stacking) return frames.map((frame) => ({ kind: "frame", frame }))
  const items: BurstItem<T>[] = []
  const bursts = new Map<string,T[]>()
  for (const frame of frames) {
    if (!frame.group_id) continue
    const members = bursts.get(frame.group_id)
    if (members) members.push(frame)
    else bursts.set(frame.group_id,[frame])
  }
  for (const frame of frames) {
    const group = frame.group_id
    if (!group) {
      items.push({ kind: "frame", frame })
      continue
    }
    const members = bursts.get(group)
    if (!members) continue
    bursts.delete(group)
    if (members.length < 2 || expanded.has(group)) {
      for (const member of members) items.push({ kind: "frame", frame: member })
    } else {
      items.push({ kind: "stack", groupId: group, frames: members })
    }
  }
  return items
}

// Zoom levels refer to decoded preview pixels. A normalized focal point keeps
// separate before/after panes aligned through resizes and aspect changes.
export type Inspection = { width?:number; scale: 0 | 1 | 2; x: number; y: number }

export function boundedOffset(view: number, size: number, offset: number) {
  return size <= view ? (view-size)/2 : Math.min(0, Math.max(view-size, offset))
}

type Center = { x:number; y:number }
export type ReviewZoom = Center & { width?:number; scale:number; offsets?:Record<string,Center> }

// Each pane has its own JPEG dimensions and available space. Share the point
// in the photograph, never pixel offsets from the edge of another pane.
export function reviewCenter(zoom:ReviewZoom, id?:string):Center {
  const offset=id ? zoom.offsets?.[id] : undefined
  return {x:zoom.x+(offset?.x ?? 0),y:zoom.y+(offset?.y ?? 0)}
}

export function moveReview(zoom:ReviewZoom, center:Center, scale:number,
                           id:string|undefined, peers:readonly string[], independent=false):ReviewZoom {
  if (!id || peers.length<2) return {...center,scale}
  // Only retain manual alignment for photos still on screen.
  const offsets:Record<string,Center>={}
  for (const key of peers) {
    const shift=zoom.offsets?.[key]
    if (shift) offsets[key]=shift
  }
  if (independent) {
    offsets[id]={x:center.x-zoom.x,y:center.y-zoom.y}
    return {...zoom,scale,offsets}
  }
  return {x:center.x-(offsets[id]?.x ?? 0),y:center.y-(offsets[id]?.y ?? 0),scale,offsets}
}

export function visibleCenter(view:number, size:number, pan:number) {
  return size>0 ? (view/2-boundedOffset(view,size,pan))/size : .5
}

export type PhotoFocus = Inspection | { face:[number,number,number,number]; portrait:boolean }

export function inspectionBox(w:number, h:number, imageW:number, imageH:number, focus?:PhotoFocus) {
  if (focus && "face" in focus) {
    const [x,y,fw,fh]=focus.face
    const framing=focus.portrait ? 3.6 : 1.85
    // Work in normalized coordinates so a smaller proof still frames the same
    // eyes. Include shoulders in the wider view and stop at the photo edges.
    const scale=Math.max(Math.min(w/imageW,h/imageH),Math.min(w/(Math.max(.02,fw)*imageW),h/(Math.max(.02,fh)*imageH))/framing)
    const width=imageW*scale, height=imageH*scale
    return {width,height,scale,
      left:boundedOffset(w,width,w/2-(x+fw/2)*width),
      top:boundedOffset(h,height,h/2-(y+fh*(focus.portrait ? .85 : .5))*height)}
  }
  if (!focus?.scale) return containBox(w,h,imageW,imageH)
  const width = focus.width ?? imageW * focus.scale
  const height = imageH * width / imageW
  return {
    width, height, scale:width / imageW,
    left:boundedOffset(w,width,w/2-focus.x*width),
    top:boundedOffset(h,height,h/2-focus.y*height),
  }
}

export type SurveyFocus = Inspection & { faces?: boolean }
export const fit: SurveyFocus = { scale:0, x:.5, y:.5 }

export function faceBoxes(faces?:{bbox?:number[] | null}[] | null) {
  return (faces ?? []).flatMap(({bbox:b}) =>
    b && b.length>=4 && b.every(Number.isFinite) && b[2]>0 && b[3]>0 ? [b] : []
  ).sort((a,b)=>b[2]*b[3]-a[2]*a[3])
}

/** Follow displayed rows, including a short final row and collapsed bursts. */
export function gridTarget(key:string, index:number, count:number, columns:number, pageRows:number, whole=false) {
  if (!count) return null
  const last=count-1
  const width=Math.max(1,columns)
  const row=Math.floor(index/width)
  const page=Math.max(1,pageRows)
  switch(key) {
    case "Home": return whole ? 0 : row*width
    case "End": return whole ? last : Math.min(last,(row+1)*width-1)
    case "ArrowUp": return row ? index-width : index
    case "ArrowDown": return (row+1)*width>last ? index : Math.min(last,index+width)
    case "PageUp": return Math.max(0,index-page*width)
    case "PageDown": return Math.min(last,index+page*width)
    default: return null
  }
}
