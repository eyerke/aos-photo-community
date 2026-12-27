import { useState } from "react"
import { GalleryHorizontal } from "lucide-react"
import { readPreference, storePreference } from "../lib/library.ts"

export function useStripVisibility(workspace:"review"|"edit") {
  const key="studio-filmstrip-"+workspace
  const [visible,show]=useState(()=>readPreference(key)!=="hidden")
  const toggle=<button type="button" aria-label="Filmstrip" title={visible?"Hide filmstrip":"Show filmstrip"}
    className="film-toggle" aria-expanded={visible}
    onClick={()=>{storePreference(key,visible?"hidden":"visible");show(!visible)}}>
    <GalleryHorizontal size={16}/>
  </button>
  return {visible,toggle}
}
