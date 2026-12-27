import {useLayoutEffect, useState} from "react"
import {typingTarget} from "../shortcuts.tsx"
import type {Frame} from "../lib/api.ts"

type Patch = NonNullable<Frame["blink_patch"]>

export function useProofReview(patch?:Patch|null) {
  const [pinned, pin] = useState(false)
  const [held, hold] = useState(false)
  const [outlined, outline] = useState(false)
  const [attempt, retry] = useState(0)
  const [image, loaded] = useState<HTMLImageElement|null>()
  const [previous, remember] = useState(patch?.id)
  if (previous !== patch?.id) {
    remember(patch?.id)
    pin(false)
    hold(false)
    outline(false)
    retry(0)
    loaded(undefined)
  }
  useLayoutEffect(()=>{
    if (!patch?.proof) return
    // Claim the shortcut before the shell can toggle Loupe. Keep keyboard
    // activation for native controls and ignore key repeat across navigation.
    const peek = (event:KeyboardEvent)=>{
      if (event.code!=="Space" || event.metaKey || event.ctrlKey || event.altKey ||
          event.defaultPrevented || typingTarget(event.target) ||
          document.querySelector('[role="dialog"]') ||
          (event.target instanceof Element && event.target.closest("button,a,[role=button]"))) return
      event.preventDefault()
      if (!event.repeat) {
        hold(true)
        loaded(undefined)
      }
    }
    const up = (event:KeyboardEvent)=>{if (event.code==="Space") hold(false)}
    window.addEventListener("keydown",peek,true)
    window.addEventListener("keyup",up,true)
    const release = ()=>hold(false)
    window.addEventListener("blur",release)
    document.addEventListener("visibilitychange",release)
    return ()=>{
      window.removeEventListener("keydown",peek,true)
      window.removeEventListener("keyup",up,true)
      window.removeEventListener("blur",release)
      document.removeEventListener("visibilitychange",release)
    }
  },[patch?.proof])
  const original = held || pinned
  const src = patch?.proof && !original
    ? "/engine"+patch.proof+(attempt ? "?retry="+attempt : "") : null
  const regions = patch?.regions ?? (patch?.region ? [patch.region] : [])
  function select(before:boolean) {
    hold(false)
    if (before) loaded(undefined)
    pin(before)
  }
  function tryAgain() {
    loaded(undefined)
    retry(n=>n+1)
  }
  return {original, select, outlined, outline, regions, src, image, loaded, tryAgain}
}

export type ProofReview = ReturnType<typeof useProofReview>
