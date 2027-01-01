import { api, ApiError, type Job, type Shoot } from "./api.ts"
import { formatInt } from "./format.ts"

export type ImportResult = {
  shoot_id: string
  imported: number
  skipped?: string[]
  skip_reasons?: Record<string, string>
}
export type ImportTask = Job & { name: string; shoot_id: string | null; skipped: number }
export const cleanFolder = (path: string) => path.trim().replace(/\/+$/, "")

// A camera subfolder is a poor library title. Never use a volume, account
// name, or a standard system folder as the suggested project name.
export function shootTitle(path: string) {
  const parts = cleanFolder(path).split("/").filter(Boolean)
  const leaf = parts.at(-1) ?? ""
  if (!/^(raws?|jpe?gs?|originals?|dngs?|arw|cr[23]|nef|raf|dcim)$/i.test(leaf)) return leaf
  const parent = parts.at(-2)
  if (!parent || (parts.length <= 3 && /^(Volumes|Users)$/i.test(parts[0])) ||
    /^(~|\.{1,2}|\d{3}[a-z0-9_]{5}|users|volumes|desktop|documents|downloads|pictures|photos|dcim|raws?|originals?|private|tmp)$/i.test(parent)) return leaf
  return parent
}

export function importTarget(workflow:string) {
  if (workflow==="preview") return "edit?starter=1"
  if (workflow==="edit" || workflow==="edit_only") return "edit?review=1"
  return "cull"
}

export function importMessage(job: Pick<Job,"step"|"message"> | null) {
  const stage:Record<string,string> = {
    scan:"Checking the folder", signals:"Checking focus and exposure",
    grouping:"Grouping similar frames", rank:"Comparing frames", pick:"Flagging the strongest photos",
    edit:"Preparing edits", predict:"Adjusting light and color", render:"Rendering previews", import:"Adding photos",
  }
  if (!job) return "Preparing photos…"
  const label = stage[job.step]
  if (!label) return job.message || "Preparing photos…"
  const count = job.message?.match(/(\d+) of (\d+)/)
  return count ? label+" · "+formatInt(+count[1])+" of "+formatInt(+count[2]) : label
}

// The engine drops clean completions from /imports. Remember just job and shoot IDs
// and the requested workflow in this window. Never cache paths or previews.
const key = "studio-background-imports"
type Ticket = {id:string; workflow:string; shootId?:string}
export type ReadyImport = Ticket & { shootId:string }
function tickets():Ticket[] {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "[]")
    return Array.isArray(value) ? value.filter(item=>typeof item?.id==="string" && /^[\w-]+$/.test(item.id)) : []
  } catch { return [] }
}
function save(items:Ticket[]) {
  try {
    if(items.length) sessionStorage.setItem(key,JSON.stringify(items))
    else sessionStorage.removeItem(key)
  } catch { /* The engine still lists active jobs and all imported shoots. */ }
}
export function leaveImport(id:string,workflow:string) {
  save([...tickets().filter(item=>item.id!==id),{id,workflow}])
}
export function forgetImport(id:string) {
  save(tickets().filter(item=>item.id!==id))
}

export function acknowledgeShoot(shootId:string) {
  const items=tickets()
  if (items.some(item=>item.shootId===shootId)) save(items.filter(item=>item.shootId!==shootId))
}

export async function readyImports(active:ImportTask[],shoots:Shoot[],signal:AbortSignal) {
  const pending = tickets().filter(ticket=>!active.some(item=>item.id===ticket.id))
  const ready:ReadyImport[]=[]
  for(const ticket of pending) {
    try {
      let shootId:unknown=ticket.shootId
      if (!shootId) {
        const job=await api<Job>("/jobs/"+ticket.id,{signal,cache:"no-store"})
        if (signal.aborted) break
        if(job.status==="running") continue
        if (job.status==="done") shootId=job.result?.shoot_id
      }
      if (typeof shootId!=="string" || !shoots.some(s=>s.id===shootId)) {
        forgetImport(ticket.id)
        continue
      }
      const receipt={...ticket,shootId}
      // A dismissal may arrive while another job is being looked up.
      const current=tickets()
      if(!current.some(item=>item.id===ticket.id)) continue
      if(!ticket.shootId) save(current.map(item=>item.id===ticket.id ? receipt : item))
      ready.push(receipt)
    } catch(error) {
      if(signal.aborted) break
      if(error instanceof ApiError && error.status===404) forgetImport(ticket.id)
    }
  }
  const visible=new Set(tickets().map(item=>item.id))
  return ready.filter(item=>visible.has(item.id))
}
