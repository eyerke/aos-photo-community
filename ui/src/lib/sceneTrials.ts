import type {Field, Lesson, Moves} from "./scenes.ts"

export type Trials = Partial<Record<Field,{id:string; value?:number}>>

export function manualMoves(previous:Trials, next:Moves, field?:Field){
  const trials={...previous}
  if(field)delete trials[field]
  return {moves:next,trials:field?trials:{}}
}

export function tryMove(previous:Trials, moves:Moves, item:Lesson){
  const key=item.field
  const prior=previous[key]
  const next={...moves}
  const trials={...previous}
  if(!item.id)return {moves,trials}
  if(prior?.id===item.id){
    if(prior.value===undefined)delete next[key]
    else next[key]=prior.value
    delete trials[key]
  }else{
    trials[key]={id:item.id,value:prior?prior.value:moves[key]}
    next[key]=item.change
  }
  return {moves:next,trials}
}
