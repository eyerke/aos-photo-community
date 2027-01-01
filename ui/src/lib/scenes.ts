import {api} from "./api.ts"
import type {Photo} from "./portraits.ts"

export const tools = [
  ["Exposure2012","Exposure",2,.05], ["Contrast2012","Contrast",40,1],
  ["Highlights2012","Highlights",55,1], ["Shadows2012","Shadows",55,1],
  ["Temperature","Warmth",2400,25], ["Tint","Tint",35,1],
  ["Texture","Texture",35,1], ["Clarity2012","Clarity",35,1],
] as const
export type Field = typeof tools[number][0]
export type Moves = Partial<Record<Field,number>>
export type Lesson = {
  id?:string; camera:string; scene:string; field:Field; change:number
  trained:number; held:number; before:number; after:number; improved?:number; input?:"Catalog"|"XMP"
}
export type Scenes = {revision:string; groups:string[][]; lessons:Lesson[]; exported:boolean}
export type Measure = {face:number[]|null; boxes:number[][]; light:number; clip:number}
export type Plan = {token:string; edits:Record<string,Moves>}

export function send<T>(path:string, body:unknown, signal?:AbortSignal) {
  return api<T>(path,{method:"POST",body:JSON.stringify(body),signal})
}
export function signed(field:Field,n:number) {
  const v = field==="Exposure2012" ? n.toFixed(2)+" EV" : Math.round(n)+(field==="Temperature"?" K":"")
  return (n>0?"+":"")+v
}
export function describe(m:Moves) {
  return tools.flatMap(([f,name]) => m[f] ? [name+" "+signed(f,m[f])] : []).join("  ·  ")
}
export function clock(r:Photo) {
  if (!r.time) return "No capture time"
  const date = new Date(r.time)
  return Number.isNaN(+date) ? "No capture time" : date.toLocaleTimeString([], {hour:"numeric",minute:"2-digit",second:"2-digit"})
}
export function title(r:Photo) {
  const v=r.scene || "Scene"
  return v==="ambient" ? "Ambient light" : v.charAt(0).toUpperCase()+v.slice(1)
}
export const tile = (path:string,raw:string) => "/engine"+path+"/"+raw+"/tile"
export const protectedPhoto = (r:Photo) => r.vote==="keep" || r.vote==="skip"

// Keep a large review from issuing hundreds of simultaneous RAW reads.
export async function pool<T>(items:T[],signal:AbortSignal,read:(item:T)=>Promise<void>) {
  let next=0
  async function worker(){
    while(!signal.aborted && next<items.length) await read(items[next++])
  }
  await Promise.all([worker(),worker()])
}

export async function proof(path:string,revision:string,raw:string,moves:Moves,signal:AbortSignal){
  const out=await send<{image:string}>(path+"/render",{revision,raw,moves},signal)
  return "data:image/webp;base64,"+out.image
}
