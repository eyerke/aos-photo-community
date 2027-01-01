import type { Turn } from "./studioConversations.ts"
import type { Plan } from "./studioTools.ts"

export function recentRequests(turns: Turn[]) {
  return turns.filter(t => t.role === "user" && t.text.trim() &&
    !/sk-|bearer\s|private key|\/Users\/|\/Volumes\/|\.(arw|cr[23]|dng|nef|raf|jpg|jpeg)\b/i.test(t.text))
    .slice(-6).map(t => t.text.slice(0,600))
}

export const fullSet = /^(?:please )?(?:now )?(?:do|edit|process|apply (?:it|this) to) (?:the |my )?(?:full set|whole (?:set|shoot)|entire (?:set|shoot)|rest|all of them)[.!]?$/i
export const airy = /^(?:(?:please|can you|could you|edit|make|the|this|my|photo|one|all|photos|whole|shoot|entire|set|full|to|look|it|a|more|feel|very|give|me|these|and) )*light (?:and|&) airy(?: look)?[.!]?$/i
export function localFollowUp(query:string, turns:Turn[]):Plan|undefined {
  if (airy.test(query)) {
    const scope = /\b(all|whole|shoot|set|entire|photos)\b/i.test(query) ? "shoot" : "frame"
    return {intent:"adjust", scope, changes:{Exposure2012:.28,Shadows2012:16,Contrast2012:-9,Highlights2012:-12,Vibrance:4},
      answer:"Light and airy · lift the shadows, soften contrast and protect bright areas."}
  }
  if (fullSet.test(query)) {
    const previous = turns.slice().reverse().find(t=>t.role==="user")
    if (previous && /^(?:edit (?:this|this one|this photo)|start (?:a |the )?first edit)[.!]?$/i.test(previous.text))
      return {intent:"starter",scope:"shoot"}
    return {intent:"help",answer:"Do you want first edits on the unedited photos, or a matching look across the shoot?"}
  }
}

export function proposedSet(plan:Plan, query:string, frames:{id:string;pick:number;misfire?:boolean|number;rating:number}[]) {
  const scope = plan.scope
  if (plan.intent !== "adjust" || !plan.changes || !["shoot","shortlist","stars"].includes(scope || "")) return
  const group = frames.filter(f=>!f.misfire && f.pick !== -1 &&
    (scope==="shoot" || (scope==="stars" ? f.rating===5 : f.pick===1))).map(f=>f.id)
  return { ...plan, group, query, scope:"group" }
}

export function toolSummary(name:string, data:Record<string,unknown>) {
  if (name==="shoot_summary" && typeof data.total==="number" && typeof data.edited==="number")
    return data.total.toLocaleString()+" photos · "+data.edited.toLocaleString()+" edited"
  if (name.startsWith("propose_")) return "Sent to External agents for review. No edits applied."
  if (Array.isArray(data.photos)) return data.photos.length+" photos returned."
  return "Local check complete."
}
