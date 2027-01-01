// Describe the saved result on this frame. The controls for a future batch
// and the currently selected profile in the portrait archive are independent.
type Saved = {frame_id:string;preset:string;model_version:string;sliders:{source:string}[]}
type Look = {id:string;version:string;display_name:string;name:string}
export function appliedLook(id:string|undefined|null,saved:Saved|null,looks:Look[]) {
  if(!saved || saved.frame_id!==id) return
  const sources=new Set(saved.sliders.map(s=>s.source))
  if(sources.has("xmp")) return {label:"XMP",detail:"Includes settings read from a sidecar"}
  if(sources.size===1 && sources.has("raw")) return {label:"Original",detail:"Original settings"}
  if(sources.size===1 && sources.has("sync")) return {label:"Synced",detail:"Settings copied from another photo"}
  const match=looks.find(l=>l.id+"@"+l.version===saved.preset)
  const name=match?.display_name || match?.name || saved.preset || "Saved edit"
  const model=saved.model_version
  const personal=model?.startsWith("personal-")
  const label=personal ? "Personal" : match?.id==="ey" && name==="Starter Profile" ? "Starter" : name
  const detail=[personal?"Personal profile":"",name,model].filter(Boolean).join(" · ")
  return {label,detail}
}
