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
  const x = bbox[0] ?? 0
  const y = bbox[1] ?? 0
  const w = Math.max(0.02, bbox[2] ?? 0.2)
  const h = Math.max(0.02, bbox[3] ?? 0.2)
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

export function firstFaceBox(frame: { blink_faces?: { bbox?: number[] }[] | null }): number[] | null {
  for (const face of frame.blink_faces || []) {
    if (face.bbox && face.bbox.length >= 4) return face.bbox
  }
  return null
}

export type ZoomMode = "fit" | "fill" | "100" | "200" | "custom"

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
  const scale = mode === "fit" ? fit : mode === "fill" ? fill : mode === "100" ? 1 : mode === "200" ? 2 : clampZoom(customScale)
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
export type Inspection = { scale: 0 | 1 | 2; x: number; y: number }

export function boundedOffset(view: number, size: number, offset: number) {
  return size <= view ? (view-size)/2 : Math.min(0, Math.max(view-size, offset))
}

export function inspectionBox(w:number, h:number, imageW:number, imageH:number, focus?:Inspection) {
  if (!focus?.scale) return containBox(w,h,imageW,imageH)
  const width = imageW * focus.scale
  const height = imageH * focus.scale
  return {
    width, height, scale:focus.scale,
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
