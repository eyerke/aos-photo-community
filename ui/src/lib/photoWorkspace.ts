import {readPreference,storePreference} from "./library.ts"
import {createContext, useContext, useCallback, useEffect, useLayoutEffect, useState} from "react"

export type PhotoPosition = { x:number; y:number; width:number }
type Surface = "edit" | "loupe"
type Position = PhotoPosition & { frame:string; surface:Surface }

// A single in-memory handoff per window. Never persist a photo URL or user data.
// The full loupe and the developed proof can have different pixel dimensions.
// Remember the visible image width in CSS pixels and the point under the center.
export function createWorkspace() {
  let photo:Position | undefined
  let last:{frame:string; surface:Surface; image:HTMLImageElement; clip:DOMRect; bounds:DOMRect} | undefined
  let dismiss:(()=>void) | undefined
  let strip:{id:string; offset:number} | undefined
  return {
    enter(frame:string, surface:Surface) {
      return photo?.frame===frame && photo.surface!==surface ? photo : undefined
    },
    remember(position:Position) { photo=position; dismiss?.() },
    leave(root:HTMLElement,surface:Surface) {
      const selector=surface==="loupe" ? '[data-testid="loupe-image"]' :
        '[data-view="after"][data-geometry="false"] [data-testid="after-image"]'
      const image=root.querySelector<HTMLImageElement>(selector)
      const frame=image?.closest<HTMLElement>("[data-frame-id]")?.dataset.frameId
      const pane=image?.closest(surface==="loupe" ? ".photo-stage" : ".inspection-pane")
      if(!pane || !image || !frame || !image.complete || !image.naturalWidth || getComputedStyle(image).visibility!=="visible")return
      last={frame,surface,image,clip:pane.getBoundingClientRect(),bounds:image.getBoundingClientRect()}
    },
    bridge(canvas:HTMLCanvasElement,frame:string|undefined,surface:Surface) {
      const old=last
      last=undefined
      if(!old || old.frame!==frame || old.surface===surface || !old.clip.width || !old.clip.height)return
      // During the route change, retain only the visible pixels of this exact
      // frame. A temporary canvas avoids another RAW request, even on a cold cache.
      const {clip,bounds,image}=old
      const ctx=canvas.getContext("2d")
      if(!ctx || !image.naturalWidth)return
      const ratio=Math.min(2,devicePixelRatio,3200/Math.max(clip.width,clip.height))
      canvas.width=Math.round(clip.width*ratio)
      canvas.height=Math.round(clip.height*ratio)
      Object.assign(canvas.style,{left:clip.x+"px",top:clip.y+"px",width:clip.width+"px",height:clip.height+"px"})
      ctx.scale(ratio,ratio)
      ctx.drawImage(image,bounds.x-clip.x,bounds.y-clip.y,bounds.width,bounds.height)
      canvas.hidden=false
      const close=()=>{
        window.clearTimeout(expiry)
        window.removeEventListener("resize",close)
        canvas.hidden=true
        canvas.width=canvas.height=0
        dismiss=undefined
      }
      const expiry=window.setTimeout(close,1800)
      window.addEventListener("resize",close)
      dismiss=close
      return close
    },
    stripOffset(id:string) { return strip?.id===id ? strip.offset : undefined },
    scroll(id:string,offset:number) { strip={id,offset} },
    clear() { dismiss?.(); last=undefined; photo=undefined; strip=undefined },
  }
}
export const Workspace = createContext<ReturnType<typeof createWorkspace> | null>(null)

export function useWorkspaceView(frame:string | undefined, surface:Surface) {
  const memory=useContext(Workspace)
  const root=useCallback((node:HTMLDivElement|null)=>{
    if(node)return ()=>memory?.leave(node,surface)
  },[memory,surface])
  const [entry]=useState(()=>frame && memory ? memory.enter(frame,surface) : undefined)
  const [remember]=useState(()=>(id:string,position:PhotoPosition)=>{
    memory?.remember({frame:id,surface,...position})
  })
  // Forget a prior zoom when jumping to a different frame, even if its
  // preview fails or the photographer switches back before it loads.
  useLayoutEffect(()=>{
    if(frame && frame!==entry?.frame) remember(frame,{width:0,x:.5,y:.5})
  },[frame,entry,remember])
  return {root,entry:entry?.frame===frame ? entry : undefined, remember}
}

// On a spacious window, opening either inspector uses the same footprint.
// A compact window keeps its own layout so the editor always opens with tools.
export function usePhotoInspector(surface:Surface) {
  const [wide,resize]=useState(()=>window.innerWidth>=1024)
  const [desktop,show]=useState(()=>(readPreference("studio-photo-inspector") ?? readPreference("studio-loupe-details"))!=="closed")
  const [compact,reveal]=useState(()=>surface==="edit" || window.innerWidth>=900)
  useEffect(()=>{
    const changed=()=>resize(window.innerWidth>=1024)
    window.addEventListener("resize",changed)
    return ()=>window.removeEventListener("resize",changed)
  },[])
  return [wide ? desktop : compact,(value:boolean)=>{
    if(!wide)return reveal(value)
    storePreference("studio-photo-inspector",value?"open":"closed")
    show(value)
  }] as const
}
