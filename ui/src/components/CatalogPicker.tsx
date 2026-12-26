import { invoke, isTauri } from "@tauri-apps/api/core"
import { FolderOpen } from "lucide-react"
import { Button } from "./ui/button.tsx"

type Props = {
  busy:boolean
  setBrowsing:(value:boolean)=>void
  onPick:(path:string)=>void
  onError:(message:string)=>void
}

export function CatalogPicker({busy,setBrowsing,onPick,onError}:Props) {
  if(!isTauri()) return null

  async function browse() {
    if(busy) return
    setBrowsing(true)
    try {
      const path=await invoke<string|null>("choose_photo_folder",{purpose:"catalog"})
      if(path===null) return
      if(!path?.toLowerCase().endsWith(".lrcat")) {
        onError("Choose a Lightroom Classic catalog ending in .lrcat.")
        return
      }
      onPick(path)
    } catch {
      onError("Couldn’t open the catalog picker. Paste the .lrcat path instead.")
    } finally {
      setBrowsing(false)
    }
  }
  return <Button type="button" variant="outline" aria-label="Browse for Lightroom catalog" disabled={busy}
    onClick={()=>void browse()}><FolderOpen size={15}/>Browse</Button>
}
