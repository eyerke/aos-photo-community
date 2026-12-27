export type Filters = {text:string; stars:number; flag:string; label:string}
export const blank:Filters = {text:"",stars:0,flag:"all",label:""}
// Unsaved terms and the last visited photo stay in this session only.
export let last = {filters:blank,offset:0,photo:""}

export function rememberSearch(state:typeof last) {
  last=state
}

export type PhotoSet = "picked" | "five" | "all"
export function openPhotoSet(set:PhotoSet) {
  const filters={...blank}
  if(set==="picked")filters.flag="picked"
  if(set==="five")filters.stars=5
  last={filters,offset:0,photo:""}
}
